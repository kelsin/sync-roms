"""The games `play` can list: what each system's storage holds and why one can't be played."""
import json
import os
import posixpath
import zipfile
from typing import Callable, NamedTuple

from . import inventory, names, play_library, runtime, s3, scummvm_compat, scummvm_unpack, shared, store, ui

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
    size: int | None = None


def pick_story(names: list[str], read: Callable[[str], str]) -> str | None:
    """The member to launch in Gargoyle: the target of the best-ranked folder's launch.file that Gargoyle can play.
    names are '/'-separated paths; read(name) is a member's text."""
    lower = {n.lower(): n for n in names}
    best = None
    for name in names:
        parts = name.split("/")
        if len(parts) < 3 or parts[-1].lower() != "launch.file" or parts[1] not in IF_FOLDERS:
            continue
        try:
            line = read(name).strip().splitlines()[0].strip()
        except (IndexError, OSError, KeyError, RuntimeError, zipfile.BadZipFile):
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


def story_file(zf: zipfile.ZipFile) -> str | None:
    return pick_story(zf.namelist(), lambda n: zf.read(n).decode("utf-8", "replace"))


def _apple2gs_block(zf):
    sizes = [i.file_size for i in zf.infolist() if i.filename.lower().endswith(DISK_EXTS)]
    if not sizes:
        return "no disk image"
    if any(s > FLOPPY_MAX for s in sizes):
        return "needs a hard-disk ROM (a2cffa2.zip in BIOS/)"
    if len(sizes) > 2:
        return "needs disk swapping"
    return None


def _windows3x_block(zf):
    names = zf.namelist()
    tops = {n.split("/")[0] for n in names}
    if len(tops) == 1 and any(n.upper().startswith(f"{next(iter(tops)).upper()}/WINDOWS/") for n in names):
        return None
    return "no WINDOWS folder"


def _if_block(zf):
    return None if story_file(zf) else "needs a retro-computer emulator"


CHECKS = {"windows3x": _windows3x_block, "apple2gs": _apple2gs_block, "if": _if_block}


def _check(game):
    with scummvm_unpack.source(game.key) as path:
        try:
            with zipfile.ZipFile(path) as zf:
                return CHECKS[game.system](zf)
        except zipfile.BadZipFile:
            return "can't read the zip"


def probe(game: Game) -> Game:
    """game with `blocked` set when its zip's contents can't be played (windows3x, apple2gs, if). Reads the zip, so
    it is for the one game about to be picked; results are cached by the zip's tag. Unchanged in a bucket (the
    launcher checks at launch time) and for the other systems."""
    if game.blocked is not None or game.system not in CHECKS or not runtime.ROOT:
        return game
    path = os.path.join(store.cache_dir(), "play-probe.json")
    cache = {}
    try:
        with open(path, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        pass
    if not isinstance(cache, dict):
        cache = {}
    try:
        tag = inventory.tag(game.key)
    except s3.ERRORS:
        tag = None
    hit = cache.get(game.key)
    if tag is not None and isinstance(hit, list) and len(hit) == 2 and hit[0] == tag:
        reason = hit[1]
    else:
        try:
            reason = _check(game)
        except s3.ERRORS:
            return game  # unreadable now: not cached, ensure reports it
        if tag is not None:
            cache[game.key] = [tag, reason]
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                store.write_json(path, cache)
            except OSError:
                pass
    return game._replace(blocked=reason) if reason else game


def _games_json():
    try:
        data = json.loads(shared.read(GAMES_JSON))
    except ValueError:
        ui.warn(f"{GAMES_JSON} isn't valid JSON; ScummVM games are blocked")
        return {}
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
    return max(releases, key=num) if releases else None


def reachable() -> bool:
    """Whether storage can be read now: a folder must be mounted; a bucket failure surfaces from listing()."""
    return not runtime.ROOT or s3.root_problem() is None


def key_for(system: str, stem: str) -> str:
    return FOLDERS[system] + stem + ".zip"


def _sort(games):
    return sorted(games, key=lambda g: (g.system, g.title.lower(), g.key))


def local_games(storage: list[Game] | None) -> list[Game]:
    """Rows for the games in the local library that storage doesn't list (all of them when storage is None)."""
    have = {(g.system, g.stem) for g in storage or ()}
    rows = []
    for system, stem, _ in play_library.local():
        if (system, stem) in have or system not in FOLDERS:
            continue
        conf = None
        if system in ("dos", "windows3x"):
            conf = CONF + ("windows3x/" if system == "windows3x" else "") + stem + ".conf"
        title = (play_library.played(system, stem) or {}).get("title")
        rows.append(Game(system, key_for(system, stem), stem, title if isinstance(title, str) and title else stem,
                         conf, None))
    return _sort(rows)


def listing() -> list[Game]:
    confs = inventory.files(CONF)
    games = []
    entries = None
    release = None
    for system, prefix in FOLDERS.items():
        for key, size in inventory.files(prefix).items():
            rest = key[len(prefix):]
            if not rest.lower().endswith(".zip") or "/" in rest:
                continue
            stem = rest[:-4]
            conf = None
            blocked = None
            if system in ("dos", "windows3x"):
                conf = CONF + ("windows3x/" if system == "windows3x" else "") + stem + ".conf"
                if conf not in confs:
                    conf, blocked = None, "no DOSBox config"
                elif size is not None and confs[conf] is not None:
                    size += confs[conf]
                else:
                    size = None
            elif system == "scummvm":
                if entries is None:
                    entries, release = _games_json(), _newest_release()
                entry = entries.get(rest)
                if not isinstance(entry, dict):
                    blocked = "no games.json entry"
                elif release and scummvm_compat.data().get(release, {}).get(entry.get("id")) == "Broken":
                    blocked = f"broken in ScummVM {release}"
            title = stem if system in ("if", "dreamm") else names.title(key)
            games.append(Game(system, key, stem, title, conf, blocked, size))
    return _sort(games)


def find(query: str, system: str | None = None) -> list[Game]:
    q = query.lower()
    return [g for g in listing() if (system is None or g.system == system)
            and (q in g.title.lower() or q in g.stem.lower())]
