"""Proper game names for every system (MAME and FBNeo file names are short codes like "1941j.zip"), and what a game list shows.

A game's name comes from the system's scraped metadata.json in storage, else the file name. A copy of each metadata file's names is kept in the data folder with the storage file's tag, and the file is
downloaded again once per run when that tag changes."""
import concurrent.futures
import json
import os
import threading

from . import inventory, s3, scrape_plan, shared, store, ui

KEY = "names.json"
SYSTEMS = ("mame", "arcade", "fbneo", "pico8", "ports")
_lock = threading.RLock()
_local_data = None  # names.json's contents, read once per run
_scraped = None  # {system: {ROM path: name}}, filled per system on first use this run
SHOW_FILES = False  # process-wide, like tagui.FILTER: game lists show file names instead of scraped names
SHOW_EXT = False  # ...and keep the extension on file names


def _local_path():
    return os.path.join(store.cache_dir(), KEY)


def _load_local():
    try:
        with open(_local_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_local(data):
    try:
        os.makedirs(store.cache_dir(), exist_ok=True)
        store.write_json(_local_path(), data, indent=2)
    except OSError as e:
        ui.warn(f"Couldn't save the local copy of {KEY} ({e})")


def _entry_names(entry):
    names = entry.get("names") if isinstance(entry, dict) else None
    if not isinstance(names, dict):
        return {}
    return {rom: name for rom, name in names.items() if isinstance(name, str)}


def _local():
    """The names.json copy, read once per run."""
    global _local_data
    with _lock:
        if _local_data is None:
            _local_data = _load_local()
        return _local_data


def _resolve(system, entry):
    """(names, new entry or None, whether the entry is gone, warning) for a system whose local entry is given.
    Touches no shared state, so workers can run it."""
    try:
        key = scrape_plan.metadata_key(system)
        tag = inventory.tag(key)
        if tag is not None and not (isinstance(entry, dict) and entry.get("tag") == tag):
            try:
                text = shared.read(key)
            except s3.ERRORS as e:
                if not s3.missing(e):
                    raise
                tag = None
            else:
                data = scrape_plan.parse_metadata(text, key)
                found = {rom: v["name"] for rom, v in data.items()
                         if isinstance(v, dict) and isinstance(v.get("name"), str) and v["name"]}
                return found, {"tag": tag, "names": found}, False, None
        if tag is None:
            return {}, None, entry is not None, None
    except (*s3.ERRORS, ValueError) as e:
        return _entry_names(entry), None, False, f"Couldn't check scraped names for {system} ({e}); using the local copy"
    return _entry_names(entry), None, False, None


def _apply(local, system, result):
    """Record a _resolve result in the local dict and _scraped; True when the local dict changed."""
    found, entry, gone, warning = result
    changed = False
    if entry is not None:
        local[system] = entry
        changed = True
    elif gone and system in local:
        del local[system]
        changed = True
    if warning:
        ui.warn(warning)
    _scraped[system] = found
    return changed


def _load(system):
    local = _local()
    result = _resolve(system, local.get(system))
    if _apply(local, system, result):
        _save_local(local)
    return result[0]


def preload(systems):
    """Load every listed system not loaded yet, checking storage tags and reading changed metadata in parallel,
    with one write of names.json."""
    global _scraped
    with _lock:
        if _scraped is None:
            _scraped = {}
        pending = [s for s in dict.fromkeys(systems) if s and s not in _scraped]
        if not pending:
            return
        local = _local()
        loaded = _scraped
        entries = [local.get(s) for s in pending]

    def work(args):
        with ui.silent_thread():
            return _resolve(*args)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(work, zip(pending, entries)))
    with _lock:
        if _scraped is not loaded or _local_data is not local:
            return  # reset() ran meanwhile: these results are stale
        changed = False
        for system, result in zip(pending, results):
            if system not in _scraped:
                changed = _apply(local, system, result) or changed
        if changed:
            _save_local(local)


def scraped_name(metadata, key):
    """The scraped `name` of a storage key from metadata ({system: metadata.json}), or None."""
    entry = metadata.get(key.partition("/")[0], {}).get(key.partition("/")[2])
    name = entry.get("name") if isinstance(entry, dict) else None
    return name if isinstance(name, str) and name else None


def scraped(key):
    """A storage key's scraped name, or None when its system has none for it."""
    global _scraped
    system, sep, rest = key.partition("/")
    if not sep:
        return None
    with _lock:
        if _scraped is None:
            _scraped = {}
        if system not in _scraped:
            _scraped[system] = _load(system)
        return _scraped[system].get(rest) or None


def title(key):
    """A storage key's canonical name: its scraped name, else the file name without extension
    (a PICO-8 cart also without .p8)."""
    name = scraped(key)
    if name:
        return name
    fallback = store.key_title(key)
    if key.startswith("pico8/"):
        fallback = fallback.removesuffix(".p8")
    return fallback


def toggle_files():
    """Switch game lists between scraped names and file names."""
    global SHOW_FILES
    SHOW_FILES = not SHOW_FILES


def toggle_ext():
    """Switch file extensions on or off in game lists."""
    global SHOW_EXT
    SHOW_EXT = not SHOW_EXT


def file_name(key):
    """A key's path under its system folder, subfolders kept, with its extension only while SHOW_EXT.
    A PICO-8 cart's extension is .p8.png."""
    system, _, rest = key.partition("/")
    if SHOW_EXT:
        return rest
    if system == "pico8" and rest.endswith(".p8.png"):
        return rest.removesuffix(".p8.png")
    return os.path.splitext(rest)[0]


def display(key):
    """What a game list shows for a key: its file name in file-name mode or when it has no scraped name, else the scraped name."""
    if SHOW_FILES:
        return file_name(key)
    return scraped(key) or file_name(key)


def search_text(key):
    """Text the / filter matches for a key: its scraped name, if any, and its file name with extension."""
    name = scraped(key)
    rest = key.partition("/")[2]
    return f"{name}\n{rest}" if name else rest


def reset():
    """Forget what was loaded, so the next lookup checks storage again."""
    global _scraped, _local_data
    with _lock:
        _scraped = None
        _local_data = None
