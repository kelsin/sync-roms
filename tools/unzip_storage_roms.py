#!/usr/bin/env python3
"""One-off: unzip the single-ROM zips in a storage system folder in place, moving what names them onto the new files.

    tools/unzip_storage_roms.py SYSTEM... [--write] [--workers N]

A zip is unzipped when it holds exactly one file named like the zip (`<stem>.zip` holding `<stem>.<ext>`); others are
listed and left. Each ROM is streamed out of its zip into storage (zipfile checks its CRC), then its tags, metadata
entry, card picks, collections, surprise history and scrape state are moved onto the new name (upload.move_references,
in batches), and only then is the zip deleted. A run that stops is safe to rerun: a ROM already out at the right size
is just finished. Storage must be a folder. Without --write nothing is written.
"""
import argparse
import os
import shutil
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from sync_roms import inventory, runtime, s3, ui, upload, usersettings  # noqa: E402

BATCH = 25


def plan(bucket):
    """([(zip name, member, new name, member size, already out)], [(zip name, why)]) for the folder's zips."""
    todo, skipped = [], []
    have = inventory.files(bucket + "/")
    for key in sorted(k for k in have if k.lower().endswith(".zip") and "/" not in k[len(bucket) + 1:]):
        name = key[len(bucket) + 1:]
        try:
            with zipfile.ZipFile(s3.safe_join(runtime.ROOT, key)) as z:
                members = [i for i in z.infolist() if not i.is_dir()]
        except (OSError, zipfile.BadZipFile) as e:
            skipped.append((name, str(e)))
            continue
        stem = os.path.splitext(name)[0]
        if len(members) != 1 or "/" in members[0].filename or os.path.splitext(members[0].filename)[0] != stem:
            skipped.append((name, f"{len(members)} files: " + ", ".join(m.filename for m in members[:3])))
            continue
        member = members[0]
        new = member.filename
        out = have.get(f"{bucket}/{new}")
        if out is not None and out != member.file_size:
            skipped.append((name, f"{new} is already there at another size"))
            continue
        todo.append((name, member.filename, new, member.file_size, out is not None))
    return todo, skipped


def extract(bucket, name, member, new):
    def write(tmp):
        with zipfile.ZipFile(s3.safe_join(runtime.ROOT, f"{bucket}/{name}")) as z, z.open(member) as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst, 8 << 20)  # a CRC mismatch raises at the end, and write_file drops the .part
    s3.write_file(f"{bucket}/{new}", write)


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
        todo, skipped = plan(bucket)
        size = sum(t[3] for t in todo)
        print(ui.bold(f"{bucket}/: {len(todo)} zip(s) to unzip ({ui.human_size(size)} unpacked), {len(skipped)} left as they are"))
        for name, why in skipped:
            print(ui.yellow(f"  leave {name}") + ui.dim(f"  {why}"))
        if not args.write:
            for name, _, new, _, out in todo[:10]:
                print(ui.dim(f"  {name} → {new}" + ("  (already out)" if out else "")))
            if len(todo) > 10:
                print(ui.dim(f"  … and {len(todo) - 10} more"))
            continue
        failed += run(bucket, todo, args.workers)
    if not args.write:
        print(ui.yellow("Dry run: nothing written (use --write)"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
