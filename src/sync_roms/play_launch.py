"""Build each emulator's command line for `play` and run it."""
import os
import re
import shutil
import subprocess

from . import play_games, play_library, play_tools, scummvm_unpack, shared, store

IMAGE_EXTS = (".po", ".2mg", ".hdv", ".dsk", ".do", ".woz", ".nib")
OTHER_LANGUAGES = "Other Languages"


class Missing(Exception):
    """The emulator's tool id (args[0]) isn't installed."""


def dosbox_conf(conf_text: str, mount_dir: str, top: str | None = None) -> str:
    """conf_text (LF line ends) with `mount c "<mount_dir>"` as the first line of [autoexec] (a new section at the
    end when there is none); with top, `C:\\<top>\\` in it becomes `C:\\`."""
    text = conf_text.replace("\r\n", "\n").replace("\r", "\n")
    if top:
        text = re.sub(re.escape("C:\\" + top + "\\"), lambda m: "C:\\", text, flags=re.IGNORECASE)
    mount = f'mount c "{mount_dir}"'
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.strip().lower() == "[autoexec]":
            lines.insert(i + 1, mount)
            return "\n".join(lines)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + "[autoexec]\n" + mount + "\n"


def _dirs(path: str) -> list[str]:
    return sorted(n for n in os.listdir(path) if os.path.isdir(os.path.join(path, n)))


def _top(game_dir: str) -> str:
    dirs = _dirs(game_dir)
    if len(dirs) != 1:
        raise FileNotFoundError(f"expected one top folder in {game_dir}")
    return dirs[0]


def variants(game_dir: str) -> list[str]:
    top = os.path.join(game_dir, _top(game_dir))
    return [v for v in _dirs(top) if v != OTHER_LANGUAGES]


def _dosbox(game, exe, lib, gd):
    if game.conf is None:
        raise FileNotFoundError("no DOSBox config")
    top = None
    mount = gd
    if game.system == "windows3x":
        name = _top(gd)
        mount = os.path.join(gd, name)
        if not os.path.isdir(os.path.join(mount, name)):
            top = name
    text = dosbox_conf(shared.read(game.conf), mount, top)
    path = os.path.join(lib, "play.conf")
    os.makedirs(lib, exist_ok=True)
    store.write_text(path, text)
    return [exe, "-conf", path]


def _scummvm(game, exe, lib, gd):
    entry = play_games._games_json().get(game.key.rpartition("/")[2])
    if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
        raise FileNotFoundError(f"no games.json entry for {game.key}")
    saves = os.path.join(lib, "saves")
    os.makedirs(saves, exist_ok=True)
    return [exe, "--no-fullscreen", f"--path={gd}", f"--savepath={saves}", entry["id"]]


def _bios(roms: str):
    key = "BIOS/apple2gs.zip"
    dest = os.path.join(roms, "apple2gs.zip")
    with scummvm_unpack.source(key) as path:
        if os.path.isfile(dest) and os.path.getsize(dest) == os.path.getsize(path):
            return
        os.makedirs(roms, exist_ok=True)
        shutil.copyfile(path, dest + ".part")
        os.replace(dest + ".part", dest)


def _apple2gs(game, exe, lib, gd):
    roms = os.path.join(store.data_dir(), "play", "mame-roms")
    _bios(roms)
    images = []
    for root, _, files in os.walk(gd):
        images += [os.path.join(root, f) for f in files if f.lower().endswith(IMAGE_EXTS)]
    images.sort(key=lambda p: (os.path.basename(p).lower(), p))
    if not images:
        raise FileNotFoundError(f"no disk image in {gd}")
    argv = [exe, "apple2gs", "-rompath", roms, "-flop3", images[0]]
    if len(images) > 1:
        argv += ["-flop4", images[1]]
    home = os.path.join(lib, "home")
    for sub, flag in (("cfg", "-cfg_directory"), ("nvram", "-nvram_directory"), ("state", "-state_directory")):
        os.makedirs(os.path.join(home, sub), exist_ok=True)
        argv += [flag, os.path.join(home, sub)]
    return argv + ["-skip_gameinfo"]


def _if(game, exe, lib, gd):
    names = []
    for root, _, files in os.walk(gd):
        rel = os.path.relpath(root, gd)
        names += [f if rel == "." else "/".join(rel.split(os.sep) + [f]) for f in files]

    def read(name):
        with open(os.path.join(gd, *name.split("/")), encoding="utf-8", errors="replace") as f:
            return f.read()
    story = play_games.pick_story(sorted(names), read)
    if story is None:
        raise FileNotFoundError(f"no story file in {gd}")
    return [exe, os.path.join(gd, *story.split("/"))]


def _dreamm(game, exe, lib, gd, variant=None):
    options = variants(gd)
    if variant is None:
        if not options:
            raise FileNotFoundError(f"no variant in {gd}")
        variant = options[0]
    return [exe, "-userpath", os.path.join(lib, "home"), "-option", "window/fullscreen=false", "-run", os.path.join(gd, _top(gd), variant) + os.sep]


BUILDERS = {"dos": _dosbox, "windows3x": _dosbox, "scummvm": _scummvm, "apple2gs": _apple2gs, "if": _if}


def prepare(game: play_games.Game, variant: str | None = None) -> list[str]:
    """Write the game's per-game files and return the command line, executable first.

    Raises:
        Missing: the emulator isn't installed.
        FileNotFoundError: no top folder, no games.json entry, no disk image, no story file, no dreamm variant or
            no DOSBox conf.
        s3.ERRORS, OSError: from the storage reads (conf, games.json, BIOS) and the local writes.
    """
    tool = play_tools.TOOL_OF[game.system]
    exe = play_tools.find(tool)
    if exe is None:
        raise Missing(tool)
    lib = os.path.abspath(play_library.folder(game.system, game.stem))
    gd = os.path.abspath(play_library.game_dir(game.system, game.stem))
    if game.system == "dreamm":
        return _dreamm(game, exe, lib, gd, variant)
    return BUILDERS[game.system](game, exe, lib, gd)


def run(argv: list[str], cwd: str) -> int:
    return subprocess.run(argv, cwd=cwd).returncode
