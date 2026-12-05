"""Images the list editors show beside the highlighted row."""
import atexit
import bisect
import io
import json
import os
import shutil
import tarfile
import tempfile
import threading

from . import blank_art, inventory, runtime, s3, scrape_plan, store, themeart

GAME_MEDIA = ("covers", "miximages", "titlescreens", "screenshots")
GAME_WIDTH = 300  # px: a game's picture is drawn this wide, at the right of its list, between the borders (filter_list preview_width)
_index_lock = threading.Lock()
_indexes = {}  # system -> scrape_index of its scrapes/ folder
OUTLINES = "_inc/systems/artwork-outline/"
_outlines = []  # [folder or None] once resolved this run


_LISTINGS = {}  # {cache folder: the file names in it, sorted}, listed once per run
_listings_lock = threading.Lock()


_blank = {}  # {image key: [version tag, blank]}, loaded from preview-cache/blank.json on first use
_blank_state = {"loaded": False, "dirty": False, "registered": False}
_blank_lock = threading.Lock()
_fresh = threading.local()  # (image key, version tag, bytes) of the last picture read for a verdict, so game_thumb needn't read it again


def _blank_path():
    return os.path.join(store.cache_dir(), "preview-cache", "blank.json")


def flush_blank():
    """Write the blank verdicts to preview-cache/blank.json when any changed since they were loaded or last written."""
    with _blank_lock:
        if not _blank_state["dirty"]:
            return
        try:
            os.makedirs(os.path.dirname(_blank_path()), exist_ok=True)
            store.write_json(_blank_path(), _blank)
            _blank_state["dirty"] = False
        except OSError:
            pass  # a cache: it is rebuilt


def _blank_verdicts():
    if not _blank_state["loaded"]:
        _blank_state["loaded"] = True
        try:
            with open(_blank_path(), encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                _blank.update({k: v for k, v in loaded.items()
                               if isinstance(v, list) and len(v) == 2 and isinstance(v[1], bool)})
        except (OSError, ValueError):
            pass
        if not _blank_state["registered"]:
            _blank_state["registered"] = True
            atexit.register(flush_blank)
    return _blank


def _version_tag(image, size):
    """The version tag of the storage image: its ETag when known, else s<size>, else (a storage folder with no cache)
    the source file's own modification time and size, or None when that file is missing."""
    known = inventory.known(image)
    tag = known[1].strip('"') if known else (None if size is None else f"s{size}")
    if not tag:
        src = _source(image)
        if src is None:
            return None
        tag = "m" + inventory.path_tag(src).replace(".", "")
    return tag


def _is_blank(image, size):
    """Whether the storage image is ScreenScraper's blank template. The verdict is kept under the image's version tag;
    a failed read or an unknown version counts as not blank (and is not kept)."""
    try:
        tag = _version_tag(image, size)
    except (*s3.ERRORS, ValueError):
        tag = None
    with _blank_lock:
        cached = _blank_verdicts().get(image)
    if tag and cached and cached[0] == tag:
        _fresh.read = (None, None, None)
        return cached[1]
    try:
        data = _source_bytes(image)
    except (*s3.ERRORS, ValueError):
        return False
    if data is None:
        return False
    blank = blank_art.is_blank(data)
    _fresh.read = (image, tag, data)
    if tag:
        with _blank_lock:
            _blank[image] = [tag, blank]
            _blank_state["dirty"] = True
    return blank


def reset():
    flush_blank()
    with _blank_lock:
        _blank.clear()
        _blank_state["loaded"] = False
    _indexes.clear()
    _outlines.clear()
    with _listings_lock:
        _LISTINGS.clear()


def remove_older(folder, keep, prefix, is_old):
    """Delete the files in a cache folder whose names start with prefix and that is_old(name) says are of older
    versions, except the names in keep. The folder is listed once per run, sorted (the names keep are added), and only
    the names under prefix are checked, so a cold build isn't quadratic in a big folder."""
    with _listings_lock:
        if folder not in _LISTINGS:
            try:
                _LISTINGS[folder] = sorted(os.listdir(folder))
            except FileNotFoundError:
                _LISTINGS[folder] = []
        names = _LISTINGS[folder]
        for name in keep:
            i = bisect.bisect_left(names, name)
            if i == len(names) or names[i] != name:
                names.insert(i, name)
        lo = hi = bisect.bisect_left(names, prefix)
        while hi < len(names) and names[hi].startswith(prefix):
            hi += 1
        old = {n for n in names[lo:hi] if n not in keep and is_old(n)}
        names[lo:hi] = [n for n in names[lo:hi] if n not in old]
        for name in old:
            try:
                os.remove(os.path.join(folder, name))
            except FileNotFoundError:
                pass


def collection(art_id):
    """A collection's art file, or None when it has none."""
    return themeart.art_png(art_id) if art_id else None


def card_collection(art_id, entry):
    """A collection's art file as the card with entry (its cards.json entry) gets it, or None when it has none."""
    if not art_id:
        return None
    return themeart.card_art_png(art_id, entry.get("layout"))


def _index(system):
    with _index_lock:
        if system not in _indexes:
            _indexes[system] = scrape_plan.scrape_index(scrape_plan.scrape_listing(system, sizes=False))
        return _indexes[system]


def _image(key):
    """(key, size) of the first scraped image of the game at bucket key that isn't blank, or None (size is None when
    the listing has none)."""
    media = _index(key.split("/", 1)[0]).get(store.key_title(key), {})
    for kind in GAME_MEDIA:
        if kind in media and not _is_blank(*media[kind]):
            return media[kind]
    return None


def game(key):
    """A local file with the scraped image of the game at bucket key (e.g. gba/Game.zip), or None."""
    try:
        found = _image(key)
        return _source(found[0]) if found else None
    except (*s3.ERRORS, ValueError):
        return None


def _source(image):
    """A local path of the storage file image: in the storage folder or a download; None when it is missing."""
    if runtime.ROOT:
        path = s3.safe_join(runtime.ROOT, image)
        return path if os.path.isfile(path) else None
    return _download(image)


def _read(path):
    """The bytes of the file at path, or None when it is missing. It is opened without a stat first: on a network share
    each is a slow round trip."""
    try:
        with open(path, "rb") as f:
            return f.read()
    except (FileNotFoundError, NotADirectoryError):
        return None


def _source_bytes(image):
    """The bytes of the storage file image; None when a folder lacks it (a bucket raises)."""
    if runtime.ROOT:
        return _read(s3.safe_join(runtime.ROOT, image))
    return s3.get_bytes(image)  # read, not downloaded: a cached download outlives a re-scraped image


def game_thumb(key):
    """A local GAME_WIDTH px wide WebP of the game's scraped image (see game), or None. It is kept in preview-cache/
    under the image's storage version (its ETag when known, else its size), so a game seen before loads from local disk
    without touching storage and a replaced image gets a new one. Without either, the source file's modification time and size name it."""
    try:
        found = _image(key)
        if not found:
            return None
        image, size = found
        tag = _version_tag(image, size)
        if not tag:
            return None
        folder, name = os.path.split(s3.safe_join(os.path.join(store.cache_dir(), "preview-cache"), image))
        stem = os.path.splitext(name)[0]
        path = os.path.join(folder, f"{stem}.{tag}.webp")
        if os.path.exists(path):
            return path
        data = None
        held = getattr(_fresh, "read", (None, None, None))
        if held[0] == image and held[1] == tag:
            data = held[2]
        _fresh.read = (None, None, None)
        if data is None:
            data = _source_bytes(image)  # one read: Pillow's many small reads are each a slow round trip on a network share
        if data is None:
            return None
        from PIL import Image  # textual-image depends on Pillow
        picture = Image.open(io.BytesIO(data))
        picture.load()
        picture = picture.convert("RGBA" if picture.has_transparency_data else "RGB")
        picture = picture.resize((GAME_WIDTH, max(1, round(picture.height * GAME_WIDTH / picture.width))))
        os.makedirs(folder, exist_ok=True)
        out = io.BytesIO()
        picture.save(out, "WEBP", quality=85)
        store.replace_file(path, out.getvalue())
        # the same image's thumbnails of older versions (tags have no dots)
        remove_older(folder, {os.path.basename(path)}, stem + ".",
                     lambda old: old.startswith(stem + ".") and old.endswith(".webp")
                     and "." not in old[len(stem) + 1:-len(".webp")])
        return path
    except Exception:  # noqa: BLE001 -- previews are cosmetic: an unreadable or corrupt image just shows none
        return None


def game_pane(keys):
    """filter_list's preview arguments for a list whose rows are the games at bucket keys: each one's game_thumb."""
    return {"preview": lambda i: game_thumb(keys[i]) if i < len(keys) else None, "preview_width": GAME_WIDTH}


def _download(image):
    path = os.path.join(store.cache_dir(), "previews", image)
    if not os.path.exists(path):
        s3.download((image, path, None))
    return path


def _unpack(archive_path, part):
    """Write the theme's outline pictures flat into part (the archive's top folder is stripped)."""
    shutil.rmtree(part, ignore_errors=True)
    os.makedirs(part)
    with tarfile.open(archive_path, "r|gz") as archive:
        for member in archive:
            rel = member.name.split("/", 1)[1] if "/" in member.name else ""
            if not member.isfile() or not rel.startswith(OUTLINES) or not rel.endswith(".png"):
                continue
            with open(s3.safe_join(part, os.path.basename(rel)), "wb") as f:
                shutil.copyfileobj(archive.extractfile(member), f)


def _resolve_outlines():
    commit = themeart._stored_commit()
    if not commit:
        return None
    base = os.path.join(store.cache_dir(), "theme-art")
    folder = os.path.join(base, commit)
    if os.path.isdir(folder):
        return folder
    part = folder + ".part"
    try:
        if runtime.ROOT:
            _unpack(s3.safe_join(runtime.ROOT, themeart.ESDE_ARCHIVE), part)
        else:
            fd, tmp = tempfile.mkstemp(suffix=".tar.gz")
            os.close(fd)
            try:
                s3.download((themeart.ESDE_ARCHIVE, tmp, None))
                _unpack(tmp, part)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        try:
            os.rename(part, folder)
        except OSError:
            if not os.path.isdir(folder):  # else another process finished first
                raise
            shutil.rmtree(part, ignore_errors=True)
    except (*s3.ERRORS, *themeart.ARCHIVE_ERRORS, ValueError):
        shutil.rmtree(part, ignore_errors=True)
        return None
    for name in os.listdir(base):
        if name != commit:
            shutil.rmtree(os.path.join(base, name), ignore_errors=True)
    return folder


def system(system):
    """The theme's outline picture for a systems.json entry, or None when the theme has none."""
    name = system.get("folders", {}).get("esde")
    if not name:
        return None
    if not _outlines:
        _outlines.append(_resolve_outlines())
    if not _outlines[0]:
        return None
    path = os.path.join(_outlines[0], name + ".png")
    return path if os.path.exists(path) else None
