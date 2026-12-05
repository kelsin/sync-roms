#!/usr/bin/env python3
"""Fill in ROM names from the No-Intro DATs saved in storage by `tools/dats.py`.

A zip is renamed to a DAT game's name when every file in it matches that game by CRC and size, and its own name is
the same title with only some of the game's (...) tags: a bare `Deadeus.zip` becomes `Deadeus (World) (Aftermarket).zip`.
Names that are already exact or retitled are left alone. A zip whose name has `[` (a fan translation) is renamed to a
[T-En] Collection name when its files are exactly that entry's files and only one entry fits.
"""
import argparse
import io
import os
import sys
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import dats  # noqa: E402
from sync_roms import inventory, runtime, s3, ui, upload, usersettings  # noqa: E402

UNREADABLE = (zipfile.BadZipFile, OSError, ValueError, *s3.ERRORS)


def split_name(stem):
    """(title, [tag groups]): the text before the first ' (' and each '(...)' group after it, without the brackets."""
    title, sep, rest = stem.partition(" (")
    if not sep:
        return stem, []
    tags = []
    for part in ("(" + rest).split(") ("):
        tags.append(part.strip("()"))
    return title, tags


def qualifies(stem, dat_name):
    """True when stem has no `[`, the same title as dat_name and a proper subset of its tags."""
    if "[" in stem:
        return False
    title, tags = split_name(stem)
    dat_title, dat_tags = split_name(dat_name)
    return title == dat_title and set(tags) < set(dat_tags)


def dat_keys(source):
    """{system: [DAT storage keys, sorted]} of the index entries from source, psvita left out."""
    found = {}
    for key, entry in dats.read_index().items():
        if entry.get("source") != source:
            continue
        for system in entry.get("systems", []):
            if system != "psvita":
                found.setdefault(system, []).append(key)
    return {system: sorted(keys) for system, keys in found.items()}


def no_intro_dats():
    return dat_keys("no-intro")


def t_en_dats():
    return dat_keys("t-en")


def load_dat(key):
    """{(crc32, size): {game names}} from a DAT, its <game> and <machine> entries."""
    out = {}
    root = ET.fromstring(s3.get_text(key).encode())
    for game in (*root.iter("game"), *root.iter("machine")):
        name = game.get("name")
        for rom in game.iter("rom"):
            crc, size = rom.get("crc"), rom.get("size")
            if name and crc and size:
                out.setdefault((int(crc, 16), int(size)), set()).add(name)
    return out


def load_dats(keys):
    """load_dat of each key, the names of one (CRC, size) merged."""
    out = {}
    for key in keys:
        for rom, names in load_dat(key).items():
            out.setdefault(rom, set()).update(names)
    return out


def load_t_en(keys):
    """{frozenset of (crc32, size): {entry names}} from [T-En] Collection DATs, docs (`_...`) and empty entries left out."""
    out = {}
    for key in keys:
        root = ET.fromstring(s3.get_text(key).encode())
        for machine in (*root.iter("game"), *root.iter("machine")):
            name = machine.get("name")
            if not name or name.startswith("_"):
                continue
            files = set()
            for rom in machine.iter("rom"):
                crc, size = rom.get("crc") or "", rom.get("size") or ""
                if len(crc) == 8 and size.isdigit():
                    try:
                        files.add((int(crc, 16), int(size)))
                    except ValueError:
                        pass
            if files:
                out.setdefault(frozenset(files), set()).add(name)
    return out


class _Remote(io.RawIOBase):
    """A read-only seekable file over s3.read_range."""

    def __init__(self, key, size):
        self.key, self.size, self.pos = key, size, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=os.SEEK_SET):
        base = {os.SEEK_SET: 0, os.SEEK_CUR: self.pos, os.SEEK_END: self.size}[whence]
        self.pos = max(0, base + offset)
        return self.pos

    def read(self, n=-1):
        end = self.size if n is None or n < 0 else min(self.size, self.pos + n)
        if end <= self.pos:
            return b""
        data = s3.read_range(self.key, self.pos, end)
        self.pos += len(data)
        return data

    def readinto(self, b):
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


def members(key, size):
    """[(CRC, file size)] of each non-directory member of the zip at key; raises on a bad zip."""
    with zipfile.ZipFile(io.BufferedReader(_Remote(key, size))) as z:
        return [(i.CRC, i.file_size) for i in z.infolist() if not i.is_dir()]


def plan(system, dat, t_en=None):
    """(renames [(old file name, new file name)], skipped [(file name, reason)]), both sorted by old name."""
    prefix = f"{system}/"
    listing = inventory.files(prefix, sizes=True)
    # Scraped media follows a file by its stem, which upload.move_references won't move while another file shares it.
    stems = {}
    for key in listing:
        name = key[len(prefix):]
        if "/" not in name:
            stems.setdefault(s3.name_key(os.path.splitext(name)[0]), []).append(name)
    renames, skipped = [], []
    for key in sorted(listing):
        name = key[len(prefix):]
        if "/" in name or not name.lower().endswith(".zip"):
            continue
        stem = name[:-4]
        if ("[" in stem and not t_en) or ("[" not in stem and not dat):
            continue
        try:
            found = members(key, listing[key])
        except UNREADABLE as e:
            skipped.append((name, f"can't read: {e}"))
            continue
        if not found:
            continue
        if "[" in stem:
            names = set(t_en.get(frozenset(found), set())) if t_en else set()
        else:
            names = set.intersection(*(dat.get(m, set()) for m in found))
        if s3.name_key(stem) in {s3.name_key(n) for n in names}:
            continue
        names = sorted(names if "[" in stem else (n for n in names if qualifies(stem, n)))
        if not names:
            continue
        if len(names) > 1:
            skipped.append((name, "several DAT names: " + ", ".join(names)))
            continue
        others = [n for n in stems[s3.name_key(stem)] if n != name]
        if others:
            skipped.append((name, f"stem shared with {sorted(others)[0]}"))
            continue
        target = f"{names[0]}.zip"
        folded = s3.name_key(names[0])
        if folded in stems:
            skipped.append((name, f"already in storage: {target}"))
            continue
        stems[folded] = [target]
        renames.append((name, target))
    return sorted(renames), sorted(skipped)


def apply_renames(system, renames):
    """Move each (old file name, new file name) in storage, then their references and scrape state. A target that
    storage itself holds (inventory leaves out ignored ROMs and files added since the cache was built) is left out
    with a warning. Returns the number of failed moves."""
    moves, failed = [], 0
    for old, new in renames:
        try:
            present = inventory.tag(f"{system}/{new}") is not None
        except s3.ERRORS as e:
            ui.warn(f"couldn't check {new}: {e}")
            failed += 1
            continue
        if present:
            ui.warn(f"already in storage: {new}")
        else:
            moves.append((f"{system}/{old}", f"{system}/{new}"))
    done = []
    failed += s3.move_keys(moves, done)
    if done:
        prefix = f"{system}/"
        upload.move_references(system, [(o[len(prefix):], n[len(prefix):]) for o, n in done], same_bytes=True)
    return failed


def main(argv=None):
    try:
        return _main(argv)
    finally:
        inventory.flush()  # its storage writes patched the storage cache in memory only


def _main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("plan", "list the renames and the zips left as they are"), ("apply", "rename after asking once")):
        sub.add_parser(name, help=text).add_argument("systems", nargs="*", metavar="SYSTEM")
    args = parser.parse_args(argv)
    usersettings.apply_settings()
    if not (runtime.ROOT or runtime.BUCKET):
        parser.error("no storage set (the root or bucket setting)")
    problem = s3.root_problem()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    keys, t_keys = no_intro_dats(), t_en_dats()
    known = sorted(set(keys) | set(t_keys))
    unknown = [s for s in args.systems if s not in known]
    if unknown:
        ui.fail(f"No No-Intro or T-En DAT in storage for: {' '.join(unknown)}", 2)
    plans = []
    for system in args.systems or known:
        read = keys.get(system, []) + t_keys.get(system, [])
        try:
            dat = load_dats(keys.get(system, []))
            t_en = load_t_en(t_keys.get(system, []))
        except (ET.ParseError, ValueError, *s3.ERRORS) as e:
            ui.fail(f"Can't read {', '.join(read)}: {e}", 1)
        renames, skipped = plan(system, dat, t_en)
        print(ui.bold(f"{system}/: {len(renames)} rename(s), {len(skipped)} skipped"))
        for old, new in renames:
            print(f"  {system}/{old} → {new}")
        for name, why in skipped:
            print(ui.yellow(f"  skip {name}") + ui.dim(f"  {why}"))
        plans.append((system, renames))
    if args.command == "plan":
        return 0
    total = sum(len(r) for _, r in plans)
    if not total:
        print("Nothing to rename")
        return 0
    if not ui.confirm(f"Rename {total} file(s) in storage?", default=False):
        return 0
    failed = sum(apply_renames(system, renames) for system, renames in plans if renames)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
