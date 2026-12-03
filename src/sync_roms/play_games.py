"""The games `play` can list: what each system's storage holds and why one can't be played."""
import json
import os
import posixpath
import zipfile
from typing import NamedTuple

from . import inventory, names, s3, scummvm_compat, scummvm_unpack, shared

CONF = "os/dosbox/conf/"
IF_DIR = "os/exo/eXoIF/eXo/eXoIF/"
DREAMM_DIR = "os/exo/eXoDREAMM/eXo/eXoDREAMM/"
GAMES_JSON = "os/scummvm/games.json"
FOLDERS = {"dos": "dos/", "windows3x": "windows3x/", "scummvm": "scummvm/", "apple2gs": "apple2gs/",
           "if": IF_DIR, "dreamm": DREAMM_DIR}

DISK_EXTS = (".po", ".2mg", ".hdv", ".dsk", ".do", ".woz", ".nib")
FLOPPY_MAX = 1_000_000

GARGOYLE_EXTS = {"taf", "agx", "a3c", "acd", "blb", "blorb", "ulx", "glb", "gblorb", "hex", "jacl", "j2", "l9", "mag",
                 "plus", "saga", "tay", "gam", "t3", "z3", "z4", "z5", "z6", "z8", "zlb", "zblorb"}
IF_FOLDERS = ("Gargoyle", "Lectrote", "WinFrotz", "Level9", "TADS", "Magnetic", "Hugo", "Glulxe")


class Game(NamedTuple):
    system: str
    key: str
    stem: str
    title: str
    conf: str | None
    blocked: str | None


def story_file(zf: zipfile.ZipFile) -> str | None:
    """The member to launch in Gargoyle: the target of the best-ranked folder's launch.file that Gargoyle can play."""
    lower = {n.lower(): n for n in zf.namelist()}
    best = None
    for name in zf.namelist():
        parts = name.split("/")
        if len(parts) < 3 or parts[-1].lower() != "launch.file" or parts[1] not in IF_FOLDERS:
            continue
        try:
            line = zf.read(name).decode("utf-8", "replace").strip().splitlines()[0].strip()
        except (IndexError, KeyError, RuntimeError, zipfile.BadZipFile):
            continue
        target = line.replace("\\", "/")
        if target.rsplit(".", 1)[-1].lower() not in GARGOYLE_EXTS or "." not in target:
            continue
        member = lower.get(posixpath.join(posixpath.dirname(name), target).lower())
        if member is None:
            continue
        rank = IF_FOLDERS.index(parts[1])
        if best is None or rank < best[0]:
            best = (rank, member)
    return best[1] if best else None


def _apple2gs_block(key):
    try:
        with scummvm_unpack.source(key) as path, zipfile.ZipFile(path) as zf:
            sizes = [i.file_size for i in zf.infolist() if i.filename.lower().endswith(DISK_EXTS)]
    except (zipfile.BadZipFile, *s3.ERRORS):
        return "can't read the zip"
    if not sizes:
        return "no disk image"
    if any(s > FLOPPY_MAX for s in sizes):
        return "needs a hard-disk ROM (a2cffa2.zip in BIOS/)"
    if len(sizes) > 2:
        return "needs disk swapping"
    return None


def _windows3x_block(key):
    try:
        with scummvm_unpack.source(key) as path, zipfile.ZipFile(path) as zf:
            tops = {n.split("/")[0] for n in zf.namelist()}
            if len(tops) == 1:
                top = next(iter(tops))
                if any(n.upper().startswith(f"{top.upper()}/WINDOWS/") for n in zf.namelist()):
                    return None
    except (zipfile.BadZipFile, *s3.ERRORS):
        return "can't read the zip"
    return "no WINDOWS folder"


def _if_block(key):
    try:
        with scummvm_unpack.source(key) as path, zipfile.ZipFile(path) as zf:
            if story_file(zf):
                return None
    except (zipfile.BadZipFile, *s3.ERRORS):
        return "can't read the zip"
    return "needs a retro-computer emulator"


def _games_json():
    try:
        data = json.loads(shared.read(GAMES_JSON))
    except FileNotFoundError:
        s3.check_root()
        return {}
    except s3.ERRORS as e:
        if getattr(e, "response", {}).get("Error", {}).get("Code") in ("NoSuchKey", "404"):
            return {}
        raise
    return data if isinstance(data, dict) else {}


def _newest_release():
    def num(v):
        return tuple(int(p) if p.isdigit() else 0 for p in v.split("."))
    releases = [k for k in scummvm_compat.data() if k != "note"]
    return max(releases, key=num)


def listing() -> list[Game]:
    confs = set(inventory.files(CONF, sizes=False))
    games = []
    entries = None
    release = None
    for system, prefix in FOLDERS.items():
        for key in inventory.files(prefix, sizes=False):
            rest = key[len(prefix):]
            if "/" in rest or not rest.lower().endswith(".zip"):
                continue
            stem = rest[:-4]
            conf = None
            blocked = None
            if system in ("dos", "windows3x"):
                conf = CONF + ("windows3x/" if system == "windows3x" else "") + stem + ".conf"
                if conf not in confs:
                    conf, blocked = None, "no DOSBox config"
                elif system == "windows3x":
                    blocked = _windows3x_block(key)
            elif system == "scummvm":
                if entries is None:
                    entries, release = _games_json(), _newest_release()
                entry = entries.get(rest)
                if not isinstance(entry, dict):
                    blocked = "no games.json entry"
                elif scummvm_compat.data().get(release, {}).get(entry.get("id")) == "Broken":
                    blocked = f"broken in ScummVM {release}"
            elif system == "apple2gs":
                blocked = _apple2gs_block(key)
            elif system == "if":
                blocked = _if_block(key)
            games.append(Game(system, key, stem, names.title(key), conf, blocked))
    return sorted(games, key=lambda g: (g.system, g.title.lower(), g.key))


def find(query: str, system: str | None = None) -> list[Game]:
    q = query.lower()
    return [g for g in listing() if (system is None or g.system == system)
            and (q in g.title.lower() or q in g.stem.lower())]
