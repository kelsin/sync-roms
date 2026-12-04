"""What is in storage: every file's key and size (and, for a bucket, its ETag), read from a cache in the data folder.

Every command asks this module what storage holds; only file contents are read from storage itself. `sync-roms cache
update` builds the cache by reading storage (a bucket listing, or a walk of a storage folder that lists only folders
whose mtime changed and stats only new files, unless --full), and sync-roms's own writes to storage patch it as they go
(saved by flush()). Nothing refreshes it in the background and it never expires. A cache built from other storage
(another bucket or folder) is not used. Without a usable cache the reads go to storage."""
import bisect
import datetime
import json
import os
import re
import stat as statmode
import sys
import threading
import unicodedata
import time
from concurrent.futures import ThreadPoolExecutor

from . import runtime, s3, store, ui, usersettings

DECLINED = "storage_cache_declined"  # settings.json: the user said no to building the cache, so it isn't offered again
UPDATE_HINT = "sync-roms cache update"

_clock = time.time  # replaced by tests
# seconds: a folder mtime this close to now (or later) isn't stored. It is longer than the macOS SMB client serves a
# cached folder listing (up to 60 s, nsmb.conf dir_cache_max) plus slack between the share's clock and this one, so a
# stat can't show a new mtime that a stale listing doesn't reflect.
FRESH = 300
_lock = threading.RLock()
_tree = None  # the loaded cache (a Tree), False when there is none, None until read
_tree_path = None  # the file _tree was read from (the data folder can change, in tests)
_dirty = False  # patched since it was last saved
_stat = None  # the cache file's (st_mtime_ns, st_size) when _tree was read or last saved, None when there was none
_patches = []  # (change, keys) of every patch since _tree was read or last saved, replayed onto a newer file by flush()


class Tree:
    """The cache: source (where it was read from), updated (when), files {key: size}, etags {key: ETag} and, for a
    storage folder, dirs {folder: st_mtime_ns, or None when not trusted} of every folder the walk read ("" is the root)."""

    def __init__(self, source, updated, files, etags, dirs=None):
        self.source, self.updated, self.files, self.etags, self.dirs = source, updated, files, etags, dirs or {}
        self._keys = self._folders = None
        self.version = 0  # how many times it was patched

    def changed(self, listed=True):
        """The files changed; listed: in a way some listing depends on (the version moves on)."""
        self._keys = self._folders = None
        if listed:
            self.version += 1

    def under(self, prefix):
        """{key: size} of the keys starting with prefix, found by bisecting the sorted keys."""
        with _lock:  # a write on another thread may be patching the files
            if self._keys is None:
                self._keys = sorted(self.files)
            keys = self._keys
            lo = bisect.bisect_left(keys, prefix)
            hi = bisect.bisect_left(keys, prefix + "\U0010ffff") if prefix else len(keys)
            return {k: self.files[k] for k in keys[lo:hi]}

    def folders(self):
        if self._folders is None:
            self._folders = {k.split("/", 1)[0] for k in self.files if "/" in k}
        return self._folders


def path():
    return os.path.join(store.cache_dir(), "storage-cache.json")


def source():
    """Where reads would come from: the storage folder, or the bucket (with its endpoint, when it isn't AWS)."""
    if runtime.ROOT:
        return runtime.ROOT
    return f"s3://{runtime.BUCKET}" + (f" ({runtime.ENDPOINT})" if runtime.ENDPOINT else "")


def _whole(n):
    return isinstance(n, int) and not isinstance(n, bool)


def _file_stat(st):
    return st.st_mtime_ns, st.st_size


def _read():
    """(the cache file as a Tree, or False when it is missing or corrupt; its stat, or None when it can't be opened)."""
    st = None
    try:
        with open(path()) as f:
            st = _file_stat(os.fstat(f.fileno()))
            data = json.load(f)
        files = {k: n for k, n in data["files"].items() if _whole(n)}
        etags = {k: e for k, e in (data.get("etags") or {}).items() if isinstance(e, str) and k in files}
        dirs = {k: n if _whole(n) else None for k, n in (data.get("dirs") or {}).items()}
        updated = data.get("updated")
        return Tree(str(data["source"]), updated if _whole(updated) or isinstance(updated, float) else 0, files, etags,
                    dirs), st
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False, st


def _load():
    """The cache on disk, read once per run; None when it is missing or corrupt (a size that isn't a whole number is dropped)."""
    global _tree, _tree_path, _stat
    if _tree is None or _tree_path != path():
        _tree_path = path()
        _tree, _stat = _read()
        _patches.clear()
    return _tree or None


def reset():
    """Forget the loaded cache, so the next read loads the file again (tests, and after the settings change)."""
    global _tree, _dirty
    with _lock:
        _tree, _dirty = None, False
        _patches.clear()


def current():
    """The cache when it was read from the storage in use, else None."""
    with _lock:
        tree = _load()
        return tree if tree and tree.source == source() else None


def version():
    """A value that changes whenever what the cache in use holds may have: a patch, or a cache read again or rebuilt.
    None when there is no cache. It changes with what Kids Mode hides too."""
    from . import kids  # kids imports store, which imports this module
    tree = current()
    return tree and (tree, tree.version, kids.stamp())


# --- Reads --------------------------------------------------------------------------------------------------------

def _unignored(listing, prefix="", ignored=False, kids=True):
    """listing without the ignored ROMs and the games Kids Mode hides (both kept with ignored; the hidden ones with
    kids=False too) and OS litter like .DS_Store (its keys are prefix + key)."""
    from . import ignore  # imported here: ignore checks its own file through this module
    from . import kids as kids_mode  # kids imports store, which imports this module
    hidden = frozenset() if ignored else ignore.keys() | (kids_mode.hidden() if kids else frozenset())
    return {k: v for k, v in listing.items() if prefix + k not in hidden and not s3.junk(k)}


def files(prefix, sizes=True, ignored=False):
    """{key: size} of the files whose key starts with prefix (a folder, ending in /). Without a cache it lists storage,
    and with sizes=False a storage folder's values are None (names list fast on a network share; each size is a stat).
    Ignored ROMs are left out here (unless ignored: what owns storage's files, like `exo import`, sees them too) and in
    every read below."""
    tree = current()
    if tree is None:
        s3.check_root()  # an unmounted share, not an empty one
        return _unignored(s3.list_sizes(prefix, sizes), ignored=ignored)
    return _unignored(tree.under(prefix), ignored=ignored)


def newest(listing, prefix, pattern):
    """The key in the listing with the highest version (digit runs compared as numbers) among those under prefix whose
    name after it fully matches pattern, or None."""
    keys = [k for k in listing if k.startswith(prefix) and re.fullmatch(pattern, k[len(prefix):])]
    return max(keys, key=lambda k: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", k[len(prefix):])], default=None)


def cached(prefix):
    """files(prefix) from the cache only, or None when there is no cache (never reads storage)."""
    tree = current()
    return None if tree is None else _unignored(tree.under(prefix))


def stat(keys):
    """{key: size} of the keys that are files in storage."""
    tree = current()
    if tree is None:
        s3.check_root()  # an unmounted share, not an empty one
        return _unignored(s3.stat_sizes(keys))
    return _unignored({k: tree.files[k] for k in keys if k in tree.files and not k.endswith("/")})


def stat_one(key):
    """{key: size} when key is a file in storage, else {}: a bucket lists just that key, not its whole top folder."""
    have = stat([key]) if current() is not None or runtime.ROOT else files(key)
    return {k: n for k, n in have.items() if k == key}


def etags(prefix):
    """{path under prefix: (size, ETag)}, as s3.list_with_etags. A file whose ETag isn't known has "-", like a folder's."""
    tree = current()
    if tree is None:
        s3.check_root()  # an unmounted share, not an empty one
        return _unignored(s3.list_with_etags(prefix), prefix)
    return _unignored({k[len(prefix):]: (n, tree.etags.get(k, "-")) for k, n in tree.under(prefix).items()
                       if not k.endswith("/")}, prefix)


def refresh_etags(prefix):
    """Read the real ETags of the bucket files under prefix into the cache (one listing), for the files it holds: a file
    sync-roms uploaded is recorded without one. Nothing without a cache of a bucket."""
    if runtime.ROOT or current() is None:
        return
    listing = s3.list_with_etags(prefix)

    def change(tree):
        for name, (size, etag) in listing.items():
            if prefix + name in tree.files:  # the size too: an ETag beside a stale size breaks a ranged download
                tree.files[prefix + name], tree.etags[prefix + name] = size, etag
        return ()

    _patch(change, [])  # no keys: folder mtimes stay trusted


def known(key):
    """(size, ETag) of one bucket object from the cache, or None when the cache doesn't have both (never reads storage)."""
    with _lock:
        tree = current()
        if tree is not None and key in tree.files and tree.etags.get(key):
            return tree.files[key], tree.etags[key]
    return None


def path_tag(path):
    """The tag (see tag) of a file of a storage folder, by its path."""
    st = os.stat(path)
    return f"{st.st_mtime_ns}-{st.st_size}"


def tag(key):
    """A tag that changes whenever one storage file's contents do, read live (never from the cache): its
    ETag in a bucket, "<mtime_ns>-<size>" in a storage folder. None when the file doesn't exist."""
    s3.check_root()  # an unmounted share, not a missing file
    try:
        if runtime.ROOT:
            return path_tag(s3.safe_join(runtime.ROOT, key))
        return s3.s3_client().head_object(Bucket=runtime.BUCKET, Key=key)["ETag"]
    except s3.ERRORS as e:
        if s3.missing(e):
            return None
        raise


def uncached(keys):
    """The keys the cache doesn't list that are in storage itself: files added (by another machine, say) since the cache
    was built. One live check each (as tag), so it is for the few files a caller would otherwise treat as gone, before
    it removes shared state about them. Empty without a cache, when the reads above are storage's own."""
    tree = current()
    if tree is None:
        return set()
    keys = [k for k in _unignored(dict.fromkeys(keys), kids=False) if k not in tree.files]  # hidden isn't gone
    with ThreadPoolExecutor(s3.STAT_WORKERS) as ex:
        return {k for k, t in zip(keys, ex.map(tag, keys)) if t is not None}


def litter():
    """Sorted keys of the macOS litter files (._ AppleDouble files, .DS_Store) in all of storage, as s3.list_litter: read
    from storage itself, since the cache and every listing leave them out."""
    return s3.list_litter()


def folders():
    """Names of the top-level folders in storage."""
    tree = current()
    return s3.list_folders() if tree is None else set(tree.folders())


def subfolders(prefix):
    """Names of the folders right under prefix (a folder, ending in /), read from storage itself, never the cache: for
    the few folders a caller must not miss when the cache is stale (each eXo torrent's archive folder)."""
    s3.check_root()  # an unmounted share, not an empty folder
    return s3.list_folders(prefix)


# --- Patches from sync-roms's own writes ----------------------------------------------------------------------------

def _spellings(folder):
    return {folder, unicodedata.normalize("NFC", folder), unicodedata.normalize("NFD", folder)}


def _mtime(folder):
    """The storage folder's st_mtime_ns, or None when it can't be statted."""
    try:
        return os.stat(s3.safe_join(runtime.ROOT, folder) if folder else runtime.ROOT).st_mtime_ns
    except (OSError, ValueError):
        return None


def trusted(keys):
    """Called before sync-roms writes, moves or deletes keys in a storage folder: {folder: cached mtime} of the folders
    holding them (as the cache spells them) whose mtime is still the one the cache trusts. After the write, _patch
    stores their new mtime instead of dropping it, so the next update needn't list them (unless it runs within FRESH
    seconds), but only if the cache still holds the mtime seen here: a parallel write that dropped it in between wins.
    The race is accepted: another machine writing to one of them between this stat and the one after the write goes
    unseen until that folder changes again, and so does one writing right after the stat after the write when the share
    keeps coarse mtimes (1 to 2 seconds) and both land in the same tick. Empty for a bucket."""
    tree = current()
    if not runtime.ROOT or tree is None:
        return {}
    names = set().union(*(_spellings(k.rpartition("/")[0]) for k in keys)) & tree.dirs.keys()
    return {name: tree.dirs[name] for name in names
            if tree.dirs[name] is not None and _mtime(name) == tree.dirs[name]}


def _stored(tree, key):
    """(key as the cache spells it, whether storage is sure to spell it so). In a storage folder a share may store a name
    decomposed, whatever spelling the caller gave (a bucket's keys are exact): a file the cache has under another
    spelling of its folder or name keeps that key, and one it doesn't have goes under its folder as tree.dirs spells
    it. That is sure only for the key as given, when the cache has it or the file's name has one spelling: storage
    that keeps both spellings of a name apart may have made a second file or folder under the other one."""
    if not runtime.ROOT:
        return key, True
    folder, sep, name = key.rpartition("/")
    folders = _spellings(folder) & tree.dirs.keys() or _spellings(folder)
    found = {f + sep + n for f in folders for n in _spellings(name)} & tree.files.keys()
    if key in found:
        return key, True
    stored = min(found) if found else (folder if folder in folders else min(folders)) + sep + name
    return stored, stored == key and len(_spellings(name)) == 1


# root shared files no listing depends on: writing them leaves version() as it was (the ignore list isn't one)
UNLISTED = {"tags.json", "variants-checked.json"}


def _nearest_known(tree, key):
    """The spellings of key's folder that the cache knows, else of the nearest folder above it that it knows, and
    whether they are key's own folder."""
    folder, own = key, True
    while folder:
        folder = folder.rpartition("/")[0]
        names = _spellings(folder) & tree.dirs.keys()
        if names:
            return names, own
        own = False
    return set(), False


def _patch(change, keys, before=()):
    """Apply change to the cache, and stop trusting the mtimes of the keys' folders (spelled as given, NFC or NFD: a share
    may store a name decomposed), or of the nearest folder above that the cache knows, for a folder the write created:
    the next update lists them. A folder in before (from trusted(), taken before the write) holding a key gets its
    new mtime instead, if the cache still holds the mtime trusted() saw and change didn't return the key: it returns
    the keys the cache couldn't be patched for under a spelling storage is sure to use."""
    global _dirty
    after = {name: _mtime(name) for name in before}  # outside the lock: each stat is a round trip on a network share
    with _lock:
        tree = current()
        if tree is not None:
            unsure = change(tree)
            marks = {}
            for k in keys:
                names, own = _nearest_known(tree, k)
                direct = own and k not in unsure
                for name in names:
                    mtime = after[name] if direct and name in after and tree.dirs[name] == before[name] else None
                    marks[name] = mtime if marks.get(name, mtime) == mtime else None
            tree.dirs.update(marks)
            tree.changed(not keys or not set(keys) <= UNLISTED)
            _patches.append((change, keys))
            _dirty = True


def wrote(key, size, etag=None, before=()):
    """A file was written to storage (its ETag, when known); before is what trusted() gave before the write."""
    def change(tree):
        name, sure = _stored(tree, key)
        tree.files[name] = size
        if etag:
            tree.etags[name] = etag
        else:
            tree.etags.pop(name, None)
        return () if sure else [key]
    _patch(change, [key], before)


def removed(keys, before=()):
    """Files were deleted from storage."""
    keys = list(keys)

    def change(tree):
        missing = []
        for k in keys:
            name = _stored(tree, k)[0]
            if name not in tree.files:
                missing.append(k)
            tree.files.pop(name, None)
            tree.etags.pop(name, None)
        return missing
    _patch(change, keys, before)


def relist(prefix):
    """List prefix (a folder, ending in /) in storage itself and make the cache's keys under it match (no-op without a
    cache): another machine's writes there show up, files it deleted go."""
    if current() is None:
        return
    s3.check_root()  # an unmounted share, not an empty folder
    listing = _unignored(s3.list_sizes(prefix), kids=False)  # the cache keeps what Kids Mode hides

    def change(tree):
        old = tree.under(prefix)
        for k in old:
            tree.files.pop(k, None)
            tree.etags.pop(k, None)
        tree.files.update(listing)
        return ()
    with _lock:
        tree = current()
        keys = sorted(set(listing) | set(tree.under(prefix)))
    _patch(change, keys)


def moved(old, new, before=()):
    """A file was moved in storage (its ETag is dropped: a copy can change it)."""
    def change(tree):
        src = _stored(tree, old)[0]
        if src not in tree.files:
            return [old, new]
        size = tree.files.pop(src)
        tree.etags.pop(src, None)
        dst, sure = _stored(tree, new)  # after the pop: a move that only respells the name isn't an overwrite
        tree.files[dst] = size
        tree.etags.pop(dst, None)
        return () if sure else [new]
    _patch(change, [old, new], before)


def _save(tree):
    global _stat
    files = dict(sorted(tree.files.items()))
    os.makedirs(store.cache_dir(), exist_ok=True)
    store.write_json(path(), {"source": tree.source, "updated": tree.updated, "files": files,
                              "etags": {k: tree.etags[k] for k in files if k in tree.etags},
                              "dirs": dict(sorted(tree.dirs.items()))}, separators=(",", ":"))
    _stat = _file_stat(os.stat(path()))
    _patches.clear()


def _replay(tree):
    """Apply this run's patches to a cache another process saved since it was read, not trusting the mtimes of their
    keys' folders (or of the nearest folder above that the cache knows)."""
    for change, keys in _patches:
        change(tree)
        for k in keys:
            tree.dirs.update(dict.fromkeys(_nearest_known(tree, k)[0]))
    tree.changed()


def flush():
    """Save the patches made this run. Called as sync-roms exits. When another process saved the cache since it was
    read, the patches are applied to that file instead, so its changes aren't lost; when that file is gone or is for
    other storage, nothing is saved."""
    global _dirty, _tree
    with _lock:
        if _dirty and _tree and _tree_path == path():
            try:
                try:
                    st = _file_stat(os.stat(path()))
                except FileNotFoundError:
                    st = None
                tree = _tree
                if st != _stat:
                    tree = _read()[0]
                    if not tree or tree.source != source():
                        ui.warn(f"The storage cache changed while sync-roms ran, so this run's changes to it weren't "
                                f"saved; run {UPDATE_HINT}")
                        tree = None
                    else:
                        _replay(tree)
                if tree:
                    _save(tree)
                    _tree = tree
            except OSError as e:
                ui.warn(f"Couldn't save the storage cache ({e}); run {UPDATE_HINT}")
        _dirty = False


# --- Building it ----------------------------------------------------------------------------------------------------

def _progress(text):
    """Redraw one progress line on a terminal (None clears it); nothing on a pipe."""
    if sys.stdout.isatty():
        sys.stdout.write("\r\033[K" + (text or ""))
        sys.stdout.flush()


def _read_bucket():
    """({key: size}, {key: ETag}) of the whole bucket, in one listing."""
    sizes, tags = {}, {}
    pages = s3.s3_client().get_paginator("list_objects_v2").paginate(Bucket=runtime.BUCKET)
    for page in pages:
        for o in page.get("Contents", []):
            if s3.junk(o["Key"]):
                continue
            sizes[o["Key"]], tags[o["Key"]] = o["Size"], o["ETag"]
        _progress(f"  📋 {len(sizes):,} files listed")
    _progress(None)
    return sizes, tags


def _read_folder(root, old=None):
    """({key: size}, dirs) of every file and folder under root (dirs as a Tree's). Every folder is statted, and one whose
    mtime is the one old stored isn't listed: its files and subfolders come from old (a folder's mtime changes when an
    entry is added to, removed from or renamed in it, not when a subfolder changes). The others are listed as os.walk
    would (a symlinked folder isn't followed), and a listing error raises. A file old has keeps its cached size; the rest
    are statted (in parallel: each is a round trip on a network share), and so are the folders old has, before the walk.
    A folder's mtime is taken before it is listed, and isn't kept, or trusted, when it is within FRESH seconds of now (as
    one stored after sync-roms's own write can be)."""
    known, stored, inside = (old.files, old.dirs, {}) if old else ({}, {}, {})
    if stored:  # folder: ([file keys], [subfolders]) in old
        for k in known:
            inside.setdefault(k.rpartition("/")[0], ([], []))[0].append(k)
        for d in stored:
            if d:
                inside.setdefault(d.rpartition("/")[0], ([], []))[1].append(d)

    def stat(folder):
        """(now, the folder's stat) or, when the stat fails, None: the walk stats it again and raises."""
        try:
            return _clock(), os.stat(os.path.join(root, folder) if folder else root)
        except OSError:
            return None

    with ThreadPoolExecutor(s3.STAT_WORKERS) as ex:  # the folders old knows, up front: each is a round trip
        ahead = dict(zip(stored, ex.map(stat, stored)))
    paths, out, dirs, stack, listed = [], {}, {}, [""], 0
    while stack:
        folder = stack.pop()
        path = os.path.join(root, folder) if folder else root
        now, st = ahead.get(folder) or (_clock(), os.stat(path))
        if statmode.S_ISDIR(st.st_mode) and stored.get(folder) == st.st_mtime_ns and st.st_mtime_ns < (now - FRESH) * 1e9:
            keys, subfolders = inside.get(folder, ([], []))
            out.update((k, known[k]) for k in keys if not s3.junk(k))
            stack.extend(subfolders)
            dirs[folder] = st.st_mtime_ns
        else:
            listed += 1
            prefix = folder + "/" if folder else ""
            with os.scandir(path) as entries:
                for e in entries:
                    if e.is_dir():  # a symlinked folder is named, as os.walk does, but not read
                        if not e.is_symlink():
                            stack.append(prefix + e.name)
                    elif not s3.junk(e.name):
                        if prefix + e.name in known:
                            out[prefix + e.name] = known[prefix + e.name]
                        else:
                            paths.append(os.path.join(path, e.name))
            dirs[folder] = st.st_mtime_ns if st.st_mtime_ns < (now - FRESH) * 1e9 else None
        _progress(f"  📋 {len(dirs):,} folders checked, {listed:,} listed, {len(paths) + len(out):,} files found")
    _progress(None)

    def size(p):
        try:
            st = os.stat(p)
        except OSError:
            return None
        return st.st_size if statmode.S_ISREG(st.st_mode) else None

    with ThreadPoolExecutor(s3.STAT_WORKERS) as ex:
        for i, (p, n) in enumerate(zip(paths, ex.map(size, paths)), 1):
            if n is not None:
                out[os.path.relpath(p, root).replace(os.sep, "/")] = n
            if i % 500 == 0 or i == len(paths):
                _progress(f"  📏 {i:,}/{len(paths):,} files sized")
    _progress(None)
    return out, dirs


def update(full=False):
    """Read all of storage into the cache and save it. Returns (added, removed, changed) file counts against the cache
    it replaces. In a storage folder only folders whose mtime changed are listed and only new files are statted (the rest
    keep their cached files and sizes), unless full (a bucket listing has every size anyway). A storage folder that is
    missing (an unmounted share) or lists empty when the cache has files raises FileNotFoundError and keeps the cache."""
    global _tree, _tree_path, _dirty
    src = source()
    if runtime.ROOT:
        s3.check_root()
        (sizes, dirs), tags = _read_folder(runtime.ROOT, None if full else current()), {}
    else:
        (sizes, tags), dirs = _read_bucket(), {}
    with _lock:
        old = current()
        before = old.files if old else {}
        if before and not sizes:
            raise FileNotFoundError(f"{src} listed empty; keeping the cache")
        tree = Tree(src, _clock(), sizes, tags, dirs)
        _save(tree)
        _tree, _dirty = tree, False
        _tree_path = path()
    return (sum(k not in before for k in sizes), sum(k not in sizes for k in before),
            sum(k in before and before[k] != n for k, n in sizes.items()))


def update_command(full=False):
    print(ui.bold("📇 Updating the storage cache") + ui.dim(f"  from {source()}"))
    try:
        added, gone, changed = update(full)
    except s3.ERRORS as e:
        ui.fail(f"Couldn't read storage: {e}", 3)
    tree = current()
    print(ui.green(f"✅ {len(tree.files):,} files, {ui.human_size(sum(tree.files.values()))}")
          + ui.dim(f"  ({added:,} new, {gone:,} gone, {changed:,} changed)"))
    return 0


def prepare():
    """Before a command reads storage: when there is no cache for the storage in use, offer (on a terminal, until the
    user says no once) to build it now."""
    if current() is not None or usersettings.load_settings().get(DECLINED) or not sys.stdin.isatty():
        return
    tree = _load()
    print(ui.yellow(f"📇 The storage cache is for {tree.source}, not {source()}." if tree else
                    "📇 There's no storage cache yet: without it every command lists storage, which is slow."))
    print(ui.dim(f"   Build or refresh it any time with: {UPDATE_HINT}"))
    if ui.confirm("📇 Build it now?", default=True):
        update_command()
        print()
    else:
        usersettings.save_setting(DECLINED, True)
        print(ui.dim(f"   Not asking again. {UPDATE_HINT} builds it."))


def _ago(seconds):
    for unit, n in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= n:
            count = int(seconds // n)
            return f"{count} {unit}{'s' if count != 1 else ''} ago"
    return "just now"


def status_command():
    """Print where the cache was read from, when, and its files and bytes per top-level folder."""
    tree = _load()
    print(ui.bold("📇 Storage cache") + ui.dim(f"  {path()}"))
    if tree is None:
        print(ui.yellow(f"   None yet: every command lists storage. Build it with: {UPDATE_HINT}"))
        return 0
    when = datetime.datetime.fromtimestamp(tree.updated).strftime("%Y-%m-%d %H:%M") if tree.updated else "unknown"
    print(f"   from {tree.source}  ·  updated {when}" + ui.dim(f" ({_ago(max(0, _clock() - tree.updated))})" if tree.updated else ""))
    if tree.source != source():
        print(ui.yellow(f"   ⚠️  Not used: storage is now {source()}. Rebuild it with: {UPDATE_HINT}"))
    totals = {}
    for k, n in tree.files.items():
        top = k.split("/", 1)[0] if "/" in k else ""
        count, size = totals.get(top, (0, 0))
        totals[top] = (count + 1, size + n)
    print(f"   {len(tree.files):,} files · {ui.human_size(sum(tree.files.values()))}\n")
    rows = [((name + "/") if name else "(top level)", f"{count:,} files", ui.human_size(size))
            for name, (count, size) in sorted(totals.items())]
    widths = [max((len(r[i]) for r in rows), default=0) for i in range(2)]
    for name, count, size in rows:
        print(f"   {name:<{widths[0]}}  {count:<{widths[1]}}  {size}")
    print(ui.dim(f"\n   Refresh it after changing storage outside sync-roms: {UPDATE_HINT}"))
    return 0
