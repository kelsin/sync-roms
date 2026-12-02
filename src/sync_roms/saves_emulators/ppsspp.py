"""PPSSPP (PSP saves in SAVEDATA/<dir>/, save states in PPSSPP_STATE/)."""
import os
import re
import struct

ID = "ppsspp"
NAME = "PPSSPP"
PACKAGE = "org.ppsspp.ppssppgold"
SYSTEMS = ("psp",)
PULL = ("SAVEDATA", "PPSSPP_STATE")
STATE = re.compile(r"(?P<id>[^_]+)_[^_]+_\d+\.(?:ppst|jpg)$", re.IGNORECASE)


def root(volume):
    return f"/storage/{volume}/PSP"


def parse_sfo(data):
    """The key/value pairs of a PARAM.SFO (a PSF file): strings as str, 32-bit numbers as int. ValueError when data
    isn't a whole PSF file."""
    try:
        return _parse_sfo(data)
    except (struct.error, ValueError) as e:
        raise ValueError(f"malformed PARAM.SFO: {e}") from None


def _parse_sfo(data):
    if data[:4] != b"\0PSF":
        raise ValueError("no PSF header")
    key_off, data_off, count = struct.unpack("<III", data[8:20])
    out = {}
    for i in range(count):
        koff, fmt, length, _, doff = struct.unpack("<HHIII", data[20 + 16 * i:36 + 16 * i])
        end = data.find(b"\0", key_off + koff)
        if end < 0:
            raise ValueError("a key runs past the end")
        key = data[key_off + koff:end].decode("ascii", "replace")
        raw = data[data_off + doff:data_off + doff + length]
        if len(raw) < length:
            raise ValueError(f"{key}'s value runs past the end")
        if fmt == 0x0404:
            out[key] = struct.unpack("<I", raw[:4])[0]
        else:
            out[key] = raw.split(b"\0")[0].decode("utf-8", "replace")
    return out


def _title(folder):
    try:
        with open(os.path.join(folder, "PARAM.SFO"), "rb") as f:
            return parse_sfo(f.read()).get("TITLE") or None
    except (OSError, ValueError):
        return None


def scan(local_root):
    from . import Found
    found = []
    base = os.path.join(local_root, "SAVEDATA")
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else ():
        folder = os.path.join(base, name)
        files = []
        for path, _, names in sorted(os.walk(folder)):
            rel = os.path.relpath(path, local_root).replace(os.sep, "/")
            files += [(f"{rel}/{n}", "save") for n in sorted(names)]
        if files:
            found.append(Found(ID, SYSTEMS, (name[:9].upper(),), _title(folder), None, files))
    base = os.path.join(local_root, "PPSSPP_STATE")
    states = {}
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else ():
        m = STATE.match(name)
        if m:
            states.setdefault(m["id"].upper(), []).append((f"PPSSPP_STATE/{name}", "state"))
    found += [Found(ID, SYSTEMS, (i,), None, None, files) for i, files in states.items()]
    return found


def place(rel, found_ids, local_root):
    return rel
