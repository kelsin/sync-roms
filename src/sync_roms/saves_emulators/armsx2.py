"""ARMSX2 (PS2 memory card folder `mcd001.ps2` and save states)."""
import os
import re
import unicodedata

ID = "armsx2"
NAME = "ARMSX2"
PACKAGE = "com.armsx2"
SYSTEMS = ("ps2",)
PULL = ("memcards/mcd001.ps2", "sstates")
CARD = "memcards/mcd001.ps2"
FOLDER = re.compile(r"B[A-Z]([A-Z]{4})-(\d{5})", re.IGNORECASE)
STATE = re.compile(r"([A-Z]{4})-(\d{5}) \([0-9A-F]+\)\.\w+\.p2s$", re.IGNORECASE)


def root(volume):
    return f"/storage/{volume}/PS2"


def _title(folder):
    """The save's title from icon.sys (0xC0, Shift-JIS full width), folded to ASCII."""
    try:
        with open(os.path.join(folder, "icon.sys"), "rb") as f:
            f.seek(0xC0)
            raw = f.read(68)
    except OSError:
        return None
    text = raw.split(b"\0")[0].decode("shift_jis", "replace")
    return unicodedata.normalize("NFKC", text).strip() or None


def scan(local_root):
    from . import Found
    found = []
    card = os.path.join(local_root, *CARD.split("/"))
    for name in sorted(os.listdir(card)) if os.path.isdir(card) else ():
        folder = os.path.join(card, name)
        m = FOLDER.match(name)
        if not (os.path.isdir(folder) and m):
            continue
        files = []
        for path, _, names in sorted(os.walk(folder)):
            rel = os.path.relpath(path, local_root).replace(os.sep, "/")
            files += [(f"{rel}/{n}", "save") for n in sorted(names)]
        if files:
            found.append(Found(ID, SYSTEMS, ((m[1] + m[2]).upper(),), _title(folder), None, files))
    base = os.path.join(local_root, "sstates")
    states = {}
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else ():
        m = STATE.match(name)
        if m:
            states.setdefault((m[1] + m[2]).upper(), []).append((f"sstates/{name}", "state"))
    found += [Found(ID, SYSTEMS, (i,), None, None, files) for i, files in states.items()]
    return found


def place(rel, found_ids, local_root):
    return rel
