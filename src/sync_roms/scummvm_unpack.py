"""Unpack a picked eXoScummVM version from its zip onto a card, file by file, and say what removing a game means.

Only files the folder's `LIST` names are ever deleted: anything ScummVM or the firmware wrote there stays.
"""

import contextlib
import os
import tempfile
import zipfile

from . import cardfs, downloads, runtime, s3, scummvm_pick

LAYOUTS = ("spruce", "esde", "emudeck", "knulli", "muos")
LIST = ".sync-roms-files"


def paths(layout_name: str, dest: str, stem: str, game_id: str) -> tuple[str, str]:
    """`(data folder, .scummvm file path)` of a game on a card."""
    if layout_name in ("esde", "emudeck"):
        folder = os.path.join(dest, stem + ".scummvm")
        return folder, os.path.join(folder, stem + ".scummvm")
    folder = os.path.join(dest, stem)
    if layout_name == "knulli":
        return folder, os.path.join(folder, stem + ".scummvm")
    return folder, os.path.join(dest, stem + ".scummvm")


def played(layout_name: str, rel: str) -> str:
    """The path, in the ROM folder, of what the layout's frontend lists for the game whose zip is rel: the `.scummvm`
    folder on ES-DE (which treats it as a file), else the `.scummvm` file."""
    stem = os.path.splitext(rel)[0]
    return f"{stem}/{stem}.scummvm" if layout_name == "knulli" else f"{stem}.scummvm"


@contextlib.contextmanager
def source(key: str):
    """A path to open the zip of storage key at: the storage folder's file, or a temporary download from the bucket,
    deleted after."""
    if runtime.ROOT:
        yield s3.safe_join(runtime.ROOT, key)
        return
    with tempfile.TemporaryDirectory(prefix="sync-roms-scummvm-") as tmp:
        path = os.path.join(tmp, "game.zip")
        s3.download((key, path, None))
        yield path


def _rel(name: str, version: str) -> str:
    return name.partition("/")[2][len(version) + 1:]


def _plain(rel: str) -> bool:
    """Whether rel is a plain '/'-separated relative path: no root, drive, backslash, empty, `.` or `..` part."""
    if not rel or os.path.isabs(rel) or os.path.splitdrive(rel)[0] or "\\" in rel:
        return False
    return not any(part in ("", ".", "..") for part in rel.split("/"))


def safe(folder: str, rel: str) -> bool:
    """Whether rel is a plain relative path that stays inside folder."""
    if not _plain(rel):
        return False
    folder = os.path.normpath(folder)
    return os.path.commonpath([folder, os.path.join(folder, rel)]) == folder


def _on_card(folder: str, rel: str) -> str:
    """folder/rel with the local separator, so one file has one spelling on Windows too."""
    return os.path.join(folder, *rel.split("/"))


def _listed(folder: str) -> list[str]:
    return [line for line in cardfs.text(os.path.join(folder, LIST)).splitlines() if safe(folder, line)]


def _members(zf: zipfile.ZipFile, version: str, folder: str | None) -> tuple[list[str], list[str]]:
    """`(safe member names, unsafe ones)` under the version folder (folder None: plain relative paths, no folder)."""
    names = scummvm_pick.version_entries([i.filename for i in zf.infolist()], version)
    good = [n for n in names if (safe(folder, _rel(n, version)) if folder is not None else _plain(_rel(n, version)))]
    return good, [n for n in names if n not in good]


def plan(zf: zipfile.ZipFile, version: str, folder: str) -> tuple[list[zipfile.ZipInfo], list[str]]:
    """`(entries to write, card paths to delete)`: entries missing or of another size on the card; files of the
    folder's old LIST that this version lacks."""
    infos = {i.filename: i for i in zf.infolist()}
    todo, wanted = [], set()
    for name in _members(zf, version, folder)[0]:
        rel = _rel(name, version)
        wanted.add(downloads.name_key(rel))
        try:
            same = os.path.getsize(_on_card(folder, rel)) == infos[name].file_size
        except OSError:
            same = False
        if not same:
            todo.append(infos[name])
    stale = [_on_card(folder, rel) for rel in _listed(folder) if downloads.name_key(rel) not in wanted]
    return todo, stale


def _write(zf: zipfile.ZipFile, info: zipfile.ZipInfo, target: str):
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = os.path.join(os.path.dirname(target), "." + os.path.basename(target) + ".sync-tmp")
    try:
        with zf.open(info) as src, open(tmp, "wb") as out:
            while chunk := src.read(1 << 20):
                out.write(chunk)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def extract(zf: zipfile.ZipFile, names: list[str], version: str, folder: str) -> int:
    """Write the members `names` (under the version folder) into folder file by file; returns the failure count."""
    infos = {i.filename: i for i in zf.infolist()}
    failures = 0
    for name in names:
        try:
            _write(zf, infos[name], _on_card(folder, _rel(name, version)))
        except (OSError, zipfile.BadZipFile) as e:
            failures += 1
            print(f"  could not write {name}: {e}")
    return failures


def unpack(source, entry: dict, layout_name: str, dest: str, stem: str, dry_run: bool) -> int:
    """Unpack the entry's version into the game's folder; returns the failure count (a dry run writes nothing)."""
    version, game_id = entry["version"], entry["id"]
    folder, id_file = paths(layout_name, dest, stem, game_id)
    failures = 0
    try:
        with zipfile.ZipFile(source) as zf:
            todo, stale = plan(zf, version, folder)
            if dry_run:
                return 0
            for name in _members(zf, version, folder)[1]:
                failures += 1
                print(f"  skipped unsafe path {name!r}")
            failures += extract(zf, [i.filename for i in todo], version, folder)
            for path in stale:
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
                except OSError as e:
                    failures += 1
                    print(f"  could not delete {path}: {e}")
                    continue
                parent = os.path.dirname(path)
                while parent != folder and os.path.commonpath([folder, parent]) == folder and not os.listdir(parent):
                    os.rmdir(parent)
                    parent = os.path.dirname(parent)
            if not failures:
                rels = [_rel(n, version) for n in _members(zf, version, folder)[0]]
                cardfs.write_text(os.path.join(folder, LIST), "".join(r + "\n" for r in rels))
        if not failures and (layout_name != "muos" or not os.path.exists(id_file)):
            cardfs.write_text(id_file, game_id + "\n")
    except (OSError, zipfile.BadZipFile) as e:
        print(f"  could not unpack {stem}: {e}")
        return failures + 1
    return failures


def remove(layout_name: str, dest: str, stem: str, game_id: str) -> list[str]:
    """The card paths deleting a game means, in order: its LIST's files, the `.scummvm` file, the LIST (last, so a failed
    delete leaves the game tracked), then its folders once empty (deepest first). Never a file the LIST doesn't name."""
    return remove_paths(*paths(layout_name, dest, stem, game_id))


def remove_paths(folder: str, id_file: str) -> list[str]:
    """remove()'s paths for a game's data folder and `.scummvm` file."""
    data = {_on_card(folder, rel) for rel in _listed(folder)} - {os.path.join(folder, LIST), id_file}
    out = [p for p in [*sorted(data), id_file, os.path.join(folder, LIST)] if os.path.exists(p)]
    gone = set(out)
    dirs = []

    def empties(path: str) -> bool:
        ok = True
        for name in os.listdir(path):
            full = os.path.join(path, name)
            if os.path.isdir(full) and not os.path.islink(full):
                ok = empties(full) and ok
            elif full not in gone:
                ok = False
        if ok:
            dirs.append(path)
        return ok

    if os.path.isdir(folder):
        empties(folder)
    return out + dirs


def unpacked_size(zf: zipfile.ZipFile, version: str) -> int:
    infos = {i.filename: i for i in zf.infolist()}
    return sum(infos[n].file_size for n in _members(zf, version, None)[0])
