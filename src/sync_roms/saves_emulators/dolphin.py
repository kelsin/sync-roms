"""Dolphin (GameCube memory cards as GCI files)."""
import os
import struct

ID = "dolphin"
NAME = "Dolphin"
PACKAGE = "org.dolphinemu.dolphinemu"
SYSTEMS = ("gc",)
PULL = ("GC",)
REGIONS = {"E": "USA", "P": "EUR", "J": "JAP"}


def root(volume):
    return "/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files"


def _header(path):
    """(game code, title) from a GCI file: the code at 0, the first comment string at 0x40 plus the offset at 0x3C."""
    with open(path, "rb") as f:
        head = f.read(0x40)
        if len(head) < 0x40:
            return None
        f.seek(0x40 + struct.unpack(">I", head[0x3C:0x40])[0])
        raw = f.read(32)
    raw = raw.split(b"\0")[0]
    try:
        title = raw.decode("ascii")
    except UnicodeDecodeError:
        title = raw.decode("shift_jis", "replace")
    return head[:4].decode("ascii", "replace").upper(), title.strip() or None


def scan(local_root):
    from . import Found
    found = []
    base = os.path.join(local_root, "GC")
    for region in sorted(os.listdir(base)) if os.path.isdir(base) else ():
        for card in ("Card A", "Card B"):
            folder = os.path.join(base, region, card)
            for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
                if not name.lower().endswith(".gci"):
                    continue
                header = _header(os.path.join(folder, name))
                if header:
                    found.append(Found(ID, SYSTEMS, (header[0],), header[1], None,
                                       [(f"GC/{region}/{card}/{name}", "save")]))
    return found


def place(rel, found_ids, local_root):
    """The path on the target: the region folder from the game code's last letter, else the stashed one."""
    parts = rel.split("/")
    region = REGIONS.get(found_ids[0][-1:]) if found_ids else None
    if region and len(parts) == 4:
        parts[1] = region
    return "/".join(parts)
