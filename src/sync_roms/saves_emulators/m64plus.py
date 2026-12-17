"""M64Plus FZ (a folder per game under GameData/, named `<header name> <country> <md5>`)."""
import os
import re

ID = "m64plus"
NAME = "M64Plus FZ"
PACKAGE = "org.mupen64plusae.v3.fzurita.pro"
SYSTEMS = ("n64",)
PULL = ("GameData",)
MD5 = re.compile(r"[0-9A-F]{32}$", re.IGNORECASE)


def root(volume):
    return f"/storage/{volume}/N64"


def _files(base, sub):
    """Relative `/`-separated paths of every file under `base/sub`, sorted."""
    top = os.path.join(base, sub)
    found = []
    for folder, _dirs, names in os.walk(top):
        rel = os.path.relpath(folder, base).replace(os.sep, "/")
        found.extend(f"{rel}/{name}" for name in names)
    return sorted(found)


def scan(local_root):
    from . import Found
    data = os.path.join(local_root, "GameData")
    if not os.path.isdir(data):
        return []
    found = []
    for folder in sorted(os.listdir(data)):
        base = os.path.join(data, folder)
        words = folder.rsplit(" ", 1)
        if not os.path.isdir(base) or not MD5.match(words[-1]):
            continue
        saves = _files(base, "SramData") + _files(base, "UserSaves")
        states = _files(base, "SlotSaves")
        autos = sorted(n for n in os.listdir(os.path.join(base, "AutoSaves"))
                       if n.endswith(".v2.sav")) if os.path.isdir(os.path.join(base, "AutoSaves")) else []
        if autos:
            states.append(f"AutoSaves/{autos[-1]}")
            if os.path.isfile(os.path.join(base, "AutoSaves", autos[-1] + ".complete")):
                states.append(f"AutoSaves/{autos[-1]}.complete")
        if not saves and not states:
            continue
        header = folder.rsplit(" ", 2)[0] if folder.count(" ") >= 2 else None
        title = os.path.splitext(os.path.basename(saves[0]))[0] if saves else header
        files = [(f"GameData/{folder}/{rel}", kind) for rel, kind in
                 [(r, "save") for r in saves] + [(r, "state") for r in states]]
        found.append(Found(ID, SYSTEMS, (words[-1].upper(),), title, None, files))
    return found


def place(rel, found_ids, local_root):
    return rel
