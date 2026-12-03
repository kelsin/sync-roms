#!/usr/bin/env python3
"""Fill in ROM names from the No-Intro DATs saved in storage by `tools/dats.py`.

A zip is renamed to a DAT game's name when every file in it matches that game by CRC and size, and its own name is
the same title with only some of the game's (...) tags: a bare `Deadeus.zip` becomes `Deadeus (World) (Aftermarket).zip`.
Names that are already exact, retitled, or fan translations (`[`) are left alone.
"""
import io
import os
import sys
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import dats  # noqa: E402
from sync_roms import inventory, s3  # noqa: E402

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


def no_intro_dats():
    """{system: DAT storage key} from the index, psvita left out."""
    found = {}
    for key, entry in dats.read_index().items():
        if entry.get("source") != "no-intro":
            continue
        for system in entry.get("systems", []):
            if system != "psvita":
                found[system] = key
    return found


def load_dat(key):
    """{(crc32, size): {game names}} from a No-Intro DAT."""
    out = {}
    root = ET.fromstring(s3.get_text(key).encode())
    for game in root.iter("game"):
        name = game.get("name")
        for rom in game.iter("rom"):
            crc, size = rom.get("crc"), rom.get("size")
            if name and crc and size:
                out.setdefault((int(crc, 16), int(size)), set()).add(name)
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


def plan(system, dat):
    """(renames [(old file name, new file name)], skipped [(file name, reason)]), both sorted by old name."""
    prefix = f"{system}/"
    listing = inventory.files(prefix, sizes=True)
    taken = {s3.name_key(k) for k in listing}
    renames, skipped = [], []
    for key in sorted(listing):
        name = key[len(prefix):]
        if "/" in name or not name.lower().endswith(".zip"):
            continue
        try:
            found = members(key, listing[key])
        except UNREADABLE as e:
            skipped.append((name, f"can't read: {e}"))
            continue
        if not found:
            continue
        names = set.intersection(*(dat.get(m, set()) for m in found))
        stem = name[:-4]
        names = sorted(n for n in names if qualifies(stem, n))
        if not names:
            continue
        if len(names) > 1:
            skipped.append((name, "several DAT names: " + ", ".join(names)))
            continue
        target = f"{names[0]}.zip"
        folded = s3.name_key(prefix + target)
        if folded in taken:
            skipped.append((name, f"already in storage: {target}"))
            continue
        taken.add(folded)
        renames.append((name, target))
    return sorted(renames), sorted(skipped)
