"""Azahar (3DS: save data in the emulated SD card, save states)."""
import os
import re

ID = "azahar"
NAME = "Azahar"
PACKAGE = "org.azahar_emu.azahar"
SYSTEMS = ("n3ds", "3ds")
PULL = ("sdmc/Nintendo 3DS", "states")
SDMC = "sdmc/Nintendo 3DS"
STATE = re.compile(r"(?P<id>[0-9A-F]{16})\.\w+\.cst$", re.IGNORECASE)


def root(volume):
    return f"/storage/{volume}/3DS"


def _dirs(path):
    return [n for n in sorted(os.listdir(path)) if os.path.isdir(os.path.join(path, n))] if os.path.isdir(path) else []


def scan(local_root):
    from . import Found
    found = []
    base = os.path.join(local_root, *SDMC.split("/"))
    for id0 in _dirs(base):
        for id1 in _dirs(os.path.join(base, id0)):
            title = os.path.join(base, id0, id1, "title")
            for high in _dirs(title):
                for low in _dirs(os.path.join(title, high)):
                    data = os.path.join(title, high, low, "data")
                    files = []
                    for path, _, names in sorted(os.walk(data)):
                        rel = os.path.relpath(path, local_root).replace(os.sep, "/")
                        files += [(f"{rel}/{n}", "save") for n in sorted(names)]
                    if files:
                        found.append(Found(ID, SYSTEMS, ((high + low).upper(),), None, None, files))
    states = {}
    folder = os.path.join(local_root, "states")
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        m = STATE.match(name)
        if m:
            states.setdefault(m["id"].upper(), []).append((f"states/{name}", "state"))
    found += [Found(ID, SYSTEMS, (i,), None, None, files) for i, files in states.items()]
    return found


def place(rel, found_ids, local_root):
    """The path on the target: the stashed `<id0>/<id1>` becomes the target's only one (the first when several)."""
    parts = rel.split("/")
    prefix = SDMC.split("/")
    if parts[:2] != prefix or len(parts) < 4:
        return rel
    base = os.path.join(local_root, *prefix)
    for id0 in _dirs(base):
        for id1 in _dirs(os.path.join(base, id0)):
            return "/".join(prefix + [id0, id1] + parts[4:])
    return rel
