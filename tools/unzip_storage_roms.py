#!/usr/bin/env python3
"""One-off: unzip the single-ROM zips in a storage system folder in place, moving what names them onto the new files.

    tools/unzip_storage_roms.py SYSTEM... [--write] [--workers N]

A zip is unzipped when it holds exactly one file named like the zip (`<stem>.zip` holding `<stem>.<ext>`); others are
listed and left. Each ROM is streamed out of its zip into storage (zipfile checks its CRC), then its tags, metadata
entry, card picks, collections, surprise history and scrape state are moved onto the new name (upload.move_references,
in batches), and only then is the zip deleted. A run that stops is safe to rerun: a ROM already out at the right size
is just finished. Storage must be a folder. Without --write nothing is written.

A 3DS zip holding more than one file and exactly one game is split instead: the game (a .3ds/.cci, or a game CIA cut
to its content 0 as `<stem>.cxi`) into the system folder, update and DLC CIAs into os/3ds/install/, and every other
file into os/3ds/sd/<game title ID>/<its path in the zip>. The zip's references move to the game once it is out, and
the zip is deleted once every file is.
"""
import argparse
import os
import shutil
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from sync_roms import azahar, inventory, runtime, s3, ui, upload, usersettings  # noqa: E402

BATCH = 25
HEAD = 64 << 10  # a CIA's header, certificates, ticket and TMD fit in this
INSTALL_TYPES = ("0004000E", "0004008C")  # update, DLC


def _reader(z, info):
    """read(start, end) -> bytes of the member's start, read once into memory (re-read when more is asked for)."""
    buf = b""

    def read(a, b):
        nonlocal buf
        if b > len(buf) and len(buf) < info.file_size:
            with z.open(info) as f:
                buf = f.read(max(b, HEAD))
        return buf[a:b]
    return read


def split_plan(bucket, z, members, have, claimed):
    """(game name, [(member, target key, size, cut, already out)]) for a zip holding one 3DS game and its extras, or
    (None, why). cut is (offset, size) of the content 0 to take out of a game CIA, else None. A target in claimed
    (casefolded keys other zips of the run write) or written twice by this zip leaves the zip; a planned zip's targets
    are added to claimed."""
    games, parts = [], []
    for info in members:
        if info.filename.startswith("/") or ".." in info.filename.split("/"):
            return None, f"{info.filename} is an unsafe path"
        name, ext = os.path.basename(info.filename), os.path.splitext(info.filename)[1].lower()
        read = _reader(z, info)
        if ext in (".3ds", ".cci"):
            tid = azahar.title_id(read(0, 0x200), ext)
            if tid is None:
                return None, f"{info.filename} isn't an NCSD file"
            games.append((info, f"{bucket}/{name}", info.file_size, None, tid))
        elif ext == ".cia":
            tid = azahar.cia_title_id(read)
            if tid is None:
                return None, f"{info.filename} isn't a CIA"
            if tid[:8] in INSTALL_TYPES:
                parts.append((info, azahar.PREFIX_INSTALL + name, info.file_size, None))
                continue
            if tid[:8] != "00040000":
                return None, f"{info.filename} is title type {tid[:8]}"
            content = azahar.cia_content0(read)
            if content is None:
                return None, f"{info.filename} has no content 0"
            offset, size, encrypted = content
            if encrypted:
                return None, f"{info.filename}'s content 0 is encrypted"
            if read(offset + 0x100, offset + 0x104) != b"NCCH":
                return None, f"{info.filename}'s content 0 isn't an NCCH"
            games.append((info, f"{bucket}/{os.path.splitext(name)[0]}.cxi", size, (offset, size), tid))
        else:
            parts.append((info, None, info.file_size, None))
    if len(games) != 1:
        return None, f"{len(games)} games: " + ", ".join(m.filename for m in members[:3])
    info, game, size, cut, tid = games[0]
    parts = [(info, game, size, cut)] + [(m, k or f"{azahar.PREFIX_SD}{tid}/{m.filename}", n, c) for m, k, n, c in parts]
    out, mine = [], set()
    for info, key, size, cut in parts:
        if key.casefold() in claimed or key.casefold() in mine:
            return None, f"{key} is also the target of another file"
        mine.add(key.casefold())
        there = have.get(key)
        if there is not None and there != size:
            return None, f"{key} is already there at another size"
        out.append((info.filename, key, size, cut, there is not None))
    claimed |= mine
    return game[len(bucket) + 1:], out


def plan(bucket):
    """([(zip name, member, new name, member size, already out)], [(zip name, why)],
    [(zip name, game name, split_plan's parts)]) for the folder's zips."""
    todo, skipped, splits = [], [], []
    have = inventory.files(bucket + "/")
    extras, claimed = None, set()
    for key in sorted(k for k in have if k.lower().endswith(".zip") and "/" not in k[len(bucket) + 1:]):
        name = key[len(bucket) + 1:]
        try:
            with zipfile.ZipFile(s3.safe_join(runtime.ROOT, key)) as z:
                members = [i for i in z.infolist() if not i.is_dir()]
                if len(members) > 1:
                    if extras is None:
                        extras = inventory.files("os/3ds/")
                    game, parts = split_plan(bucket, z, members, {**have, **extras}, claimed)
                    if game is None:
                        skipped.append((name, parts))
                    else:
                        splits.append((name, game, parts))
                    continue
        except (OSError, zipfile.BadZipFile) as e:
            skipped.append((name, str(e)))
            continue
        stem = os.path.splitext(name)[0]
        if len(members) != 1 or "/" in members[0].filename or os.path.splitext(members[0].filename)[0] != stem:
            skipped.append((name, f"{len(members)} files: " + ", ".join(m.filename for m in members[:3])))
            continue
        member = members[0]
        new = member.filename
        if f"{bucket}/{new}".casefold() in claimed:
            skipped.append((name, f"{bucket}/{new} is also the target of another file"))
            continue
        out = have.get(f"{bucket}/{new}")
        if out is not None and out != member.file_size:
            skipped.append((name, f"{new} is already there at another size"))
            continue
        claimed.add(f"{bucket}/{new}".casefold())
        todo.append((name, member.filename, new, member.file_size, out is not None))
    return todo, skipped, splits


def extract(bucket, name, member, new):
    def write(tmp):
        with zipfile.ZipFile(s3.safe_join(runtime.ROOT, f"{bucket}/{name}")) as z, z.open(member) as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst, 8 << 20)  # a CRC mismatch raises at the end, and write_file drops the .part
    s3.write_file(f"{bucket}/{new}", write)


def write_part(bucket, name, member, key, at=None):
    """Stream the zip's member to key; with at, (offset, size), only those bytes of it. The member is read to its end
    either way, so zipfile checks its CRC."""
    def write(tmp):
        with zipfile.ZipFile(s3.safe_join(runtime.ROOT, f"{bucket}/{name}")) as z, z.open(member) as src, open(tmp, "wb") as dst:
            if at is None:
                shutil.copyfileobj(src, dst, 8 << 20)
                return
            skip, left = at
            while skip:
                chunk = src.read(min(skip, 8 << 20))
                if not chunk:
                    raise OSError(f"{member} ends early")
                skip -= len(chunk)
            while left:
                chunk = src.read(min(left, 8 << 20))
                if not chunk:
                    raise OSError(f"{member} ends early")
                dst.write(chunk)
                left -= len(chunk)
            while src.read(8 << 20):
                pass
    s3.write_file(key, write)


def split(bucket, name, game, parts):
    """Write a split zip's missing files, move its references to the game once the game is out and delete the zip once
    every file is. 1 when a file failed, else 0."""
    failed = False
    for member, key, _, at, out in parts:
        if out:
            print(ui.dim(f"  already out: {key}"))
            continue
        try:
            write_part(bucket, name, member, key, at)
        except (OSError, zipfile.BadZipFile, *s3.ERRORS) as e:
            failed = True
            ui.warn(f"{name}: {member}: {e}")
            if key == parts[0][1]:
                return 1  # no game, no references to move
            continue
        print(f"  {name}: {member} → {key}")
    upload.move_references(bucket, [(name, game)])
    if failed:
        return 1
    for e in s3.delete_keys([f"{bucket}/{name}"]):
        ui.warn(f"Couldn't delete {e['Key']}: {e['Message']}")
    return 0


def finish(bucket, done):
    """Move the references of the batch's ROMs, then delete their zips."""
    if not done:
        return
    upload.move_references(bucket, [(old, new) for old, new in done])
    errors = s3.delete_keys([f"{bucket}/{old}" for old, _ in done])
    for e in errors:
        ui.warn(f"Couldn't delete {e['Key']}: {e['Message']}")
    done.clear()


def run(bucket, todo, workers):
    done, failed, total = [], 0, len(todo)
    ready = [(name, new) for name, _, new, _, out in todo if out]
    for pair in ready:
        print(ui.dim(f"  already out: {pair[1]}"))
    done += ready
    with ThreadPoolExecutor(workers) as ex:
        jobs = {ex.submit(extract, bucket, name, member, new): (name, new) for name, member, new, _, out in todo if not out}
        try:
            for n, job in enumerate(as_completed(jobs), len(ready) + 1):
                name, new = jobs[job]
                try:
                    job.result()
                except (OSError, zipfile.BadZipFile, *s3.ERRORS) as e:
                    failed += 1
                    ui.warn(f"{name}: {e}")
                    continue
                print(f"  [{n}/{total}] {new}")
                done.append((name, new))
                if len(done) >= BATCH:
                    finish(bucket, done)
        except KeyboardInterrupt:
            for job in jobs:
                job.cancel()
            raise
        finally:
            finish(bucket, done)  # the ROMs already out keep their names moved, also when stopped
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("systems", nargs="+", metavar="SYSTEM", help="storage system folder (e.g. 3ds)")
    parser.add_argument("--write", action="store_true", help="unzip and move the references (default: only list)")
    parser.add_argument("--workers", type=int, default=3, help="zips unzipped at once (default 3)")
    args = parser.parse_args(argv)
    usersettings.apply_settings()
    if not runtime.ROOT:
        ui.fail("Storage must be a folder for this script", 2)
    s3.check_root()
    failed = 0
    for bucket in args.systems:
        todo, skipped, splits = plan(bucket)
        size = sum(t[3] for t in todo) + sum(p[2] for s in splits for p in s[2])
        print(ui.bold(f"{bucket}/: {len(todo)} zip(s) to unzip, {len(splits)} to split ({ui.human_size(size)} unpacked), "
                      f"{len(skipped)} left as they are"))
        for name, why in skipped:
            print(ui.yellow(f"  leave {name}") + ui.dim(f"  {why}"))
        if not args.write:
            for name, _, parts in splits:
                print(ui.dim(f"  split {name}:"))
                for member, key, _, _, out in parts:
                    print(ui.dim(f"    {member} → {key}" + ("  (already out)" if out else "")))
            for name, _, new, _, out in todo[:10]:
                print(ui.dim(f"  {name} → {new}" + ("  (already out)" if out else "")))
            if len(todo) > 10:
                print(ui.dim(f"  … and {len(todo) - 10} more"))
            continue
        failed += run(bucket, todo, args.workers)
        for name, game, parts in splits:
            failed += split(bucket, name, game, parts)
    if not args.write:
        print(ui.yellow("Dry run: nothing written (use --write)"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
