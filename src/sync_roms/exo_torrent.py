"""An eXo pack's torrent: bencode decoding, its file list with aria2c indices, and where each file goes in storage."""
from typing import NamedTuple

import os

from . import inventory, picker, s3, ui

PACK_NAMES = ("eXoDOS", "eXoScummVM", "eXoAppleIIGS", "eXoWin3x", "eXoWin9x", "eXoDREAMM", "eXoIF")
GAME_BUCKETS = {"eXoDOS": "dos", "eXoScummVM": "scummvm", "eXoAppleIIGS": "apple2gs", "eXoWin3x": "windows3x",
                "eXoWin9x": "windows9x"}
NESTED = {"eXoWin9x"}  # packs whose game zips sit one folder deeper (eXo/<pack>/<year>/<game>.zip)


def bdecode(data):
    """Decode bencoded bytes: ints, bytes, lists and dicts (keys as str). Raises ValueError on bad input."""
    try:
        value, end = _decode(data, 0)
    except (IndexError, UnicodeDecodeError, RecursionError) as e:
        raise ValueError(f"bad bencode: {e}") from None
    if end != len(data):
        raise ValueError("bad bencode: trailing data")
    return value


def _decode(data, i):
    c = data[i:i + 1]
    if c == b"i":
        end = data.index(b"e", i)
        return int(data[i + 1:end]), end + 1
    if c in (b"l", b"d"):
        i += 1
        items = []
        while data[i:i + 1] != b"e":
            item, i = _decode(data, i)
            items.append(item)
        if c == b"l":
            return items, i + 1
        if len(items) % 2 or not all(isinstance(k, bytes) for k in items[::2]):
            raise ValueError("bad bencode: dictionary keys")
        return {k.decode("utf-8"): v for k, v in zip(items[::2], items[1::2])}, i + 1
    if c.isdigit():
        colon = data.index(b":", i)
        n = int(data[i:colon])
        if colon + 1 + n > len(data):
            raise ValueError("bad bencode: string runs past the end")
        return data[colon + 1:colon + 1 + n], colon + 1 + n
    raise ValueError(f"bad bencode at byte {i}")


def torrent_files(data):
    """{path under the torrent's top folder ('/'-separated): size} from its info dictionary (BEP 47 padding left out)."""
    try:
        return _torrent_files(bdecode(data))
    except (KeyError, TypeError, AttributeError, UnicodeDecodeError) as e:
        raise ValueError(f"not a torrent: bad {e.__class__.__name__}") from None


def _torrent_files(meta):
    info = meta.get("info") if isinstance(meta, dict) else None
    if not isinstance(info, dict):
        raise ValueError("not a torrent: no info dictionary")
    if "files" not in info:
        if not isinstance(info.get("length"), int) or not isinstance(info.get("name"), bytes):
            raise ValueError("not a torrent: no files")
        return {info["name"].decode("utf-8"): info["length"]}
    if not isinstance(info["files"], list):
        raise ValueError("not a torrent: files isn't a list")
    out = {}
    for f in info["files"]:
        if not isinstance(f, dict) or not isinstance(f.get("length"), int) or not isinstance(f.get("path"), list) \
                or not f["path"] or not all(isinstance(p, bytes) for p in f["path"]):
            raise ValueError("not a torrent: a files entry lacks a path or length")
        if isinstance(f.get("attr"), bytes) and b"p" in f["attr"]:
            continue
        out["/".join(p.decode("utf-8") for p in f["path"])] = f["length"]
    return out



class Torrent(NamedTuple):
    stem: str  # the archive folder name under os/exo/
    name: str  # info.name, the torrent's top folder
    pack: str  # e.g. "eXoWin9x"
    files: list[tuple[int, str, int]]  # (1-based aria2c index, path under the top folder, size); padding left out
    data: bytes


def parse(data, stem):
    """Torrent of data (stored under os/exo/<stem>/). Raises ValueError when it isn't one eXo pack's torrent."""
    meta = bdecode(data)
    try:
        info = meta["info"]
        name = info["name"].decode("utf-8")
        entries = info["files"]
        files = []
        for i, f in enumerate(entries, 1):
            if isinstance(f.get("attr"), bytes) and b"p" in f["attr"]:
                continue
            if not isinstance(f["length"], int) or not f["path"]:
                raise ValueError("a files entry lacks a path or length")
            files.append((i, "/".join(p.decode("utf-8") for p in f["path"]), f["length"]))
    except (KeyError, TypeError, AttributeError, UnicodeDecodeError) as e:
        raise ValueError(f"not an eXo pack torrent: bad {e.__class__.__name__}") from None
    found = sorted({n for _, rel, _ in files if (parts := rel.split("/"))[0] == "eXo" and len(parts) > 2
                    for n in PACK_NAMES if parts[1] == n})
    if len(found) != 1:
        raise ValueError(f"the torrent should hold exactly one of {', '.join(PACK_NAMES)} under eXo/, found "
                         + (", ".join(found) or "none"))
    torrent = Torrent(stem, name, found[0], files, data)
    seen = {}
    for _, rel, _ in files:
        key = storage_key(torrent, rel)
        if key and not key.startswith("os/exo/"):
            if key in seen:
                raise ValueError(f"two game zips are named {key.rsplit('/', 1)[1]}: {seen[key]} and {rel}")
            seen[key] = rel
    return torrent


def game_zip(pack, rel):
    """Whether rel is a game zip of a pack whose games `exo import` takes (junk names aren't)."""
    parts = rel.split("/")
    depth = 4 if pack in NESTED else 3
    return (pack in GAME_BUCKETS and len(parts) == depth and parts[:2] == ["eXo", pack]
            and parts[-1].lower().endswith(".zip") and not s3.junk(parts[-1]))


def skipped(pack, rel):
    """Whether the file at rel ('/'-separated, from the pack's root) is left out of the archive."""
    name = rel.split("/")[-1]
    if s3.junk(name) or name.lower().endswith(".bat") or rel == "Content/LaunchBox.zip":
        return True
    if rel.startswith("Content/Dependencies/"):
        return True
    return game_zip(pack, rel)


def archive_prefix(torrent):
    return f"os/exo/{torrent.stem}/"


def storage_key(torrent, rel):
    """Where rel goes in storage: None if skipped, <bucket>/<file name> for a game zip, else under the archive."""
    if game_zip(torrent.pack, rel):
        return f"{GAME_BUCKETS[torrent.pack]}/{rel.split('/')[-1]}"
    if skipped(torrent.pack, rel):
        return None
    return archive_prefix(torrent) + rel


def stored():
    """{stem: storage key} of the torrents at the top of os/exo/."""
    out = {}
    for key in inventory.files("os/exo/", sizes=False):
        rest = key[len("os/exo/"):]
        if "/" not in rest and rest.endswith(".torrent"):
            out[rest[:-len(".torrent")]] = key
    return out


def read_stored(stem):
    """The stored torrent os/exo/<stem>.torrent, parsed."""
    return parse(s3.get_bytes(stored()[stem]), stem)


def _stored_parsed():
    """[Torrent] of every stored torrent that parses (a bad one is skipped)."""
    out = []
    for stem in sorted(stored()):
        try:
            out.append(read_stored(stem))
        except ValueError:
            pass
    return out


def resolve(arg, *, packs=None):
    """The Torrent arg names: a local .torrent file, a stored name (os/exo/<arg> or <arg>.torrent), or, with no arg,
    one picked from the stored torrents (of packs when given)."""
    try:
        return _resolve(arg, packs)
    except s3.ERRORS as e:
        ui.fail(f"couldn't read storage: {e}", 3)
    except ValueError as e:
        ui.fail(f"{arg}: {e}", 2)


def _resolve(arg, packs):
    found = stored()
    listing = ", ".join(sorted(found)) or "none"
    if arg is None:
        stems = sorted(found)
        if packs is not None:
            stems = [t.stem for t in _stored_parsed() if t.pack in packs]
        if not stems:
            ui.fail(f"no eXo torrents in storage's os/exo/ ({listing})", 2)
        if not ui.has_terminal():
            ui.fail(f"name a torrent: {', '.join(stems)}", 2)
        i = picker.filter_list("eXo torrent", stems)
        if i is None:
            raise SystemExit(0)
        return read_stored(stems[i])
    if os.path.isfile(arg):
        with open(arg, "rb") as f:
            data = f.read()
        own = os.path.basename(arg)
        own = own[:-len(".torrent")] if own.endswith(".torrent") else own
        t = parse(data, own)
        for other in _stored_parsed():
            if other.name == t.name and other.pack == t.pack:
                return t._replace(stem=other.stem)
        return t
    base = arg[:-len(".torrent")] if arg.endswith(".torrent") else arg
    if base in found:
        return read_stored(base)
    ui.fail(f"no torrent {arg}: stored ones are {listing}", 2)


def resolve_many(args, packs):
    """Torrents for args, or with none every stored torrent of packs."""
    if args:
        return [resolve(a) for a in args]
    try:
        return [t for t in _stored_parsed() if t.pack in packs]
    except s3.ERRORS as e:
        ui.fail(f"couldn't read storage: {e}", 3)
