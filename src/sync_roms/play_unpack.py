"""Unpack a game's zip into the local library, once."""
import os
import shutil
import zipfile

from . import inventory, play_games, play_launch, play_library, s3, scummvm_unpack, store

MARGIN = 64 << 20


def _mib(n: int) -> str:
    return f"{n / (1 << 20):.1f} MiB"


def _tag(key: str):
    try:
        return inventory.tag(key)
    except s3.ERRORS:
        return None


def _entry(game):
    entry = play_games._games_json().get(game.key.rpartition("/")[2])
    if isinstance(entry, dict) and isinstance(entry.get("version"), str):
        return entry
    return None


def _generic(zf, partial: str) -> int:
    failures = 0
    for info in zf.infolist():
        if info.filename.endswith("/"):
            continue
        if not scummvm_unpack.safe(partial, info.filename):
            failures += 1
            print(f"  skipped unsafe path {info.filename!r}")
            continue
        try:
            scummvm_unpack._write(zf, info, os.path.join(partial, *info.filename.split("/")))
        except (OSError, zipfile.BadZipFile) as e:
            failures += 1
            print(f"  could not write {info.filename}: {e}")
    return failures


def _fail(root: str, partial: str) -> bool:
    """False, after removing the partial copy and the game's folder when nothing is left in it."""
    shutil.rmtree(partial, ignore_errors=True)
    try:
        os.rmdir(root)
    except OSError:
        pass
    return False


def ensure(game) -> bool:
    system, stem = game.system, game.stem
    done = play_library.played(system, stem)
    root = play_library.folder(system, stem)
    target = play_library.game_dir(system, stem)
    if done is not None and os.path.isdir(target):
        tag = _tag(game.key)
        if tag is not None and done.get("tag") != tag:
            print(f"  note: {game.key} changed in storage since it was unpacked (play reset to unpack again)")
        return True
    partial = target + ".partial"
    shutil.rmtree(partial, ignore_errors=True)
    try:
        entry = None
        if system == "scummvm":
            entry = _entry(game)
            if entry is None:
                print(f"  {game.title}: no games.json entry")
                return False
        tag = _tag(game.key)
        with scummvm_unpack.source(game.key) as path, zipfile.ZipFile(path) as zf:
            reason = play_games.CHECKS[system](zf) if system in play_games.CHECKS else None
            if reason:
                print(f"  {game.title}: {reason}")
                return _fail(root, partial)
            if entry:
                names = scummvm_unpack._members(zf, entry["version"], None)[0]
                size = scummvm_unpack.unpacked_size(zf, entry["version"])
            else:
                size = sum(i.file_size for i in zf.infolist())
            os.makedirs(root, exist_ok=True)
            free = shutil.disk_usage(root).free
            if free < size + MARGIN:
                print(f"  not enough space: {game.title} needs {_mib(size)} plus {_mib(MARGIN)} spare, "
                      f"{_mib(free)} free")
                return _fail(root, partial)
            os.makedirs(partial)
            if entry:
                bad = scummvm_unpack._members(zf, entry["version"], partial)[1]
                for name in bad:
                    print(f"  skipped unsafe path {name!r}")
                failures = len(bad) or scummvm_unpack.extract(zf, names, entry["version"], partial)
            else:
                failures = _generic(zf, partial)
        if failures:
            return _fail(root, partial)
        if os.path.exists(target):
            shutil.rmtree(target)
        os.replace(partial, target)
        store.write_json(os.path.join(root, play_library.FILE), {"tag": tag or "", "count": 0})
        play_library.update(system, stem, title=game.title)
        return True
    except (OSError, zipfile.BadZipFile, s3.ERRORS) as e:
        print(f"  could not unpack {game.title}: {e}")
        return _fail(root, partial)


def install(game) -> bool:
    """Unpack game (ensure) and write its local launch files (play_launch.write_files), without launching it. False,
    with the reason printed, when it can't be played or installed."""
    game = play_games.probe(game)
    if game.blocked:
        print(f"{game.title}: {game.blocked}")
        return False
    if not ensure(game):
        return False
    info = play_library.played(game.system, game.stem)
    if info is not None and not info.get("title"):  # unpacked before titles were kept
        play_library.update(game.system, game.stem, title=game.title)
    try:
        play_launch.write_files(game)
    except (FileNotFoundError, *s3.ERRORS) as e:
        print(f"can't install {game.title}: {e}")
        return False
    return True
