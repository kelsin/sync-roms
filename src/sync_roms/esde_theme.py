"""An ES-DE theme sync-roms builds from repo code on `esde` and `emudeck` cards: built into `cache/themes/esde/` and
copied into ES-DE's `themes/` folder. Sync never selects it: the user picks it in ES-DE. Each theme is a ThemeSpec."""
import hashlib
import os
from collections import namedtuple

from . import cardfs, downloads, frontend, store, ui

# name: the theme folder; label: what a skipped step names; sources: the files and folders the build reads;
# build(out_dir) -> the built folder; title: the theme's name in messages; art_folders: the folders under `systems/`
# where a collection's art goes ("" for `systems/` itself); tag(path=None): None, or a word the key ends with for an
# input that isn't a source file: with path, the one that build used, else the one wanted now.
ThemeSpec = namedtuple("ThemeSpec", "name label sources build title art_folders tag", defaults=(("",), None))
MARKER = ".sync-roms-build"  # the build's key, in the cached build and (written last) in the card's copy
OWNED = ".sync-roms-collections"  # the collection names sync-roms gave art in the card's copy
ROOT = os.path.dirname(os.path.abspath(__file__))


def _source_files(spec):
    for source in spec.sources:
        if os.path.isfile(source):
            yield source
            continue
        for folder, dirs, names in os.walk(source):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in names:
                if not name.endswith(".pyc"):
                    yield os.path.join(folder, name)


def _digest(spec):
    h = hashlib.sha256()
    for path in sorted(_source_files(spec)):
        try:
            rel = os.path.relpath(path, ROOT)
        except ValueError:  # on another Windows drive than the package (a test's copy): its whole path
            rel = path
        h.update(rel.replace(os.sep, "/").encode() + b"\0")
        with open(path, "rb") as f:
            h.update(f.read())
        h.update(b"\0")
    return h.hexdigest()


def _tagged(spec, digest, path=None):
    return f"{digest}-{spec.tag(path)}" if spec.tag else digest


def key(spec):
    """SHA-256 over the build's source files (their paths and bytes, in sorted path order), then the spec's tag."""
    return _tagged(spec, _digest(spec))


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def cache_root():
    return os.path.join(store.cache_dir(), "themes", "esde")


def _count(path):
    """The number of files under path, its marker left out."""
    return sum(len(names) for _, _, names in os.walk(path)) - os.path.exists(os.path.join(path, MARKER))


def cached(spec):
    """The built theme folder in the cache. Its marker holds the key and the build's file count: it is rebuilt when the
    key changed, a build stopped before its marker, or files have gone from it since. The marker's tag is the one the
    build used, so a build that couldn't use the wanted input is redone next time."""
    digest = _digest(spec)
    path = os.path.join(cache_root(), spec.name)
    if _read(os.path.join(path, MARKER)).split() != [_tagged(spec, digest), str(_count(path))]:
        spec.build(cache_root())
        store.write_text(os.path.join(path, MARKER), f"{_tagged(spec, digest, path)}\n{_count(path)}\n")
    return path


def dest(spec, layout_name, base):
    return os.path.join(frontend.esde_dir(layout_name, base), "themes", spec.name)


def shown(spec, layout_name, base):
    """The copy's path from ES-DE's data folder's parent, for messages."""
    es_dir = frontend.esde_dir(layout_name, base)
    return os.path.relpath(dest(spec, layout_name, base), os.path.dirname(os.path.normpath(es_dir))).replace(os.sep, "/")


def _kept(spec, target):
    """name_keys of the files in target that sync-roms writes there itself: the collection list and its names' art and
    theme folders (`<name>/theme.xml`)."""
    names = [name for name in _read(os.path.join(target, OWNED)).splitlines() if name]
    rels = [MARKER, OWNED] + ["/".join(filter(None, ("systems", folder, f"{name}.png")))
                              for name in names for folder in spec.art_folders] \
        + [f"{name}/theme.xml" for name in names]
    return {downloads.name_key(os.path.join(target, *rel.split("/"))) for rel in rels}


def install(spec, layout_name, base):
    """Bring the card's copy to the cached build: write the files that are missing or differ, remove the ones the build
    lacks except sync-roms's collection list and art, and write the marker last, so a stopped sync is finished by the
    next. Returns whether anything changed (False only when the card's marker
    already names this build)."""
    source = cached(spec)
    digest = _read(os.path.join(source, MARKER)).split()[0]
    target = dest(spec, layout_name, base)
    if _read(os.path.join(target, MARKER)).strip() == digest:
        return False
    wanted = set()
    for folder, _, names in os.walk(source):
        for name in names:
            rel = os.path.relpath(os.path.join(folder, name), source)
            if rel == MARKER:
                continue
            path = os.path.join(target, rel)
            wanted.add(downloads.name_key(path))
            with open(os.path.join(folder, name), "rb") as f:
                cardfs.write_bytes(path, f.read())
    keep = wanted | _kept(spec, target)
    for folder, _, names in os.walk(target, topdown=False):
        for name in names:
            path = os.path.join(folder, name)
            if downloads.name_key(path) not in keep:  # cards ignore case
                os.remove(path)
        if folder != target and not os.listdir(folder):
            os.rmdir(folder)
    store.replace_file(os.path.join(target, MARKER), (digest + "\n").encode())
    cardfs.clear()  # the card changed: later steps list it afresh
    return True


def describe(spec, layout_name, base):
    card = _read(os.path.join(dest(spec, layout_name, base), MARKER)).strip()
    if card == key(spec):
        return
    verb = f"would update {spec.title} for ES-DE in" if card else f"would install {spec.title} for ES-DE into"
    print(ui.dim(f"🎨 {verb} {shown(spec, layout_name, base)}"))


def wanted(layout_name, entry):
    """Whether sync puts the theme on this card: `esde` and `emudeck` cards with the `theme` flag on."""
    return layout_name in frontend.ESDE_LAYOUTS and store.card_flag(entry, "theme")


def step(spec, layout_name, base, entry, dry_run, problem=None, skipped=None):
    """Sync's step for the theme: on `esde`/`emudeck` with the card's `theme` flag on, install or update it (dry run:
    say so). problem is `frontend.emudeck_problem`'s answer for emudeck; skipped(spec.label) says it. Returns whether
    it changed anything."""
    if not wanted(layout_name, entry):
        return False
    if problem:
        if skipped:
            skipped(spec.label)
        return False
    if dry_run:
        describe(spec, layout_name, base)
        return False
    fresh = not os.path.exists(os.path.join(dest(spec, layout_name, base), MARKER))
    if not install(spec, layout_name, base):
        return False
    print(ui.green(f"🎨 {'Installed' if fresh else 'Updated'} {spec.title} for ES-DE"))
    return True
