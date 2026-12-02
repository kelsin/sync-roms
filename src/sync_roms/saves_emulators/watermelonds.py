"""WatermelonDS (DS saves and save states in one folder)."""
import os
import re

ID = "watermelonds"
NAME = "WatermelonDS"
PACKAGE = "me.magnum.melondualds"
SYSTEMS = ("nds",)
PULL = ("",)
FILE = re.compile(r"(?P<stem>.+)\.(?:(?P<save>sav)|ml\d+)$", re.IGNORECASE)


def root(volume):
    return f"/storage/{volume}/NDS"


def scan(local_root):
    from . import Found
    by_stem = {}
    folder = os.path.join(local_root, "NDS")
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        m = FILE.match(name)
        if m:
            by_stem.setdefault(m["stem"], []).append((f"NDS/{name}", "save" if m["save"] else "state"))
    return [Found(ID, SYSTEMS, (), None, stem, files) for stem, files in by_stem.items()]


def place(rel, found_ids, local_root):
    return rel
