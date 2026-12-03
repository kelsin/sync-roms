"""Build each emulator's command line for `play` and run it."""
import contextlib
import os
import re
import shutil
import subprocess

from . import play_games, play_library, play_tools, s3, scummvm_unpack, shared, store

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


def _offline(game) -> FileNotFoundError:
    return FileNotFoundError(f"{game.title} needs one launch with storage reachable (or play reset)")


def _write_conf(game, lib, gd):
    """Write lib/play.conf from the game's DOSBox conf in storage, unless it is there (kept as edited until a reset)."""
    path = os.path.join(lib, "play.conf")
    if os.path.isfile(path):
        return
    if game.conf is None:
        raise FileNotFoundError("no DOSBox config")
    top = None
    mount = gd
    if game.system == "windows3x":
        name = _top(gd)
        mount = os.path.join(gd, name)
        if not os.path.isdir(os.path.join(mount, name)):
            top = name
    try:
        conf = shared.read(game.conf)
    except s3.ERRORS as e:
        raise _offline(game) from e
    os.makedirs(lib, exist_ok=True)
    store.write_text(path, dosbox_conf(conf, mount, top))


def _write_scummvm_id(game):
    """Keep the game's ScummVM id from storage's games.json as `scummvm_id` in play.json, unless it is there."""
    if isinstance((play_library.played(game.system, game.stem) or {}).get("scummvm_id"), str):
        return
    try:
        entry = play_games._games_json().get(game.key.rpartition("/")[2])
    except s3.ERRORS as e:
        raise _offline(game) from e
    if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
        raise FileNotFoundError(f"no games.json entry for {game.key}")
    play_library.update(game.system, game.stem, scummvm_id=entry["id"])


def _roms() -> str:
    return os.path.join(store.data_dir(), "play", "mame-roms")


def _bios(roms: str):
    """Copy storage's Apple IIGS BIOS into roms when missing or of another size; a local copy is kept when storage
    can't be read."""
    key = "BIOS/apple2gs.zip"
    dest = os.path.join(roms, "apple2gs.zip")
    with contextlib.ExitStack() as stack:
        try:
            path = stack.enter_context(scummvm_unpack.source(key))
            size = os.path.getsize(path)
        except s3.ERRORS:
            if os.path.isfile(dest):
                return
            raise
        if os.path.isfile(dest) and os.path.getsize(dest) == size:
            return
        os.makedirs(roms, exist_ok=True)
        shutil.copyfile(path, dest + ".part")
        os.replace(dest + ".part", dest)


def write_files(game: play_games.Game) -> None:
    """Write the game's local launch files that are missing (dos and windows3x play.conf, scummvm `scummvm_id` in
    play.json, the apple2gs BIOS copy), reading storage only for those. Runs after the game is unpacked.

    Raises:
        FileNotFoundError: no top folder (windows3x), no DOSBox conf, no games.json entry, or storage unreachable for
            a file that was never written.
        s3.ERRORS: from the BIOS read (with no local copy) and the local writes.
    """
    lib = os.path.abspath(play_library.folder(game.system, game.stem))
    gd = os.path.abspath(play_library.game_dir(game.system, game.stem))
    if game.system in ("dos", "windows3x"):
        _write_conf(game, lib, gd)
    elif game.system == "scummvm":
        _write_scummvm_id(game)
    elif game.system == "apple2gs":
        _bios(_roms())


def _dosbox(game, exe, lib, gd):
    return [exe, "-conf", os.path.join(lib, "play.conf")]


def _scummvm(game, exe, lib, gd):
    saves = os.path.join(lib, "saves")
    os.makedirs(saves, exist_ok=True)
    game_id = play_library.played(game.system, game.stem)["scummvm_id"]
    return [exe, "--no-fullscreen", f"--path={gd}", f"--savepath={saves}", game_id]


def _apple2gs(game, exe, lib, gd):
    roms = _roms()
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
    """Write the game's missing launch files (write_files) and return the command line, executable first, built from
    the local files.

    Raises:
        Missing: the emulator isn't installed.
        FileNotFoundError: from write_files, or no top folder, no disk image, no story file or no dreamm variant.
        s3.ERRORS, OSError: from write_files and the local writes.
    """
    tool = play_tools.TOOL_OF[game.system]
    exe = play_tools.find(tool)
    if exe is None:
        raise Missing(tool)
    write_files(game)
    lib = os.path.abspath(play_library.folder(game.system, game.stem))
    gd = os.path.abspath(play_library.game_dir(game.system, game.stem))
    if game.system == "dreamm":
        return _dreamm(game, exe, lib, gd, variant)
    return BUILDERS[game.system](game, exe, lib, gd)


def run(argv: list[str], cwd: str) -> int:
    return subprocess.run(argv, cwd=cwd).returncode
