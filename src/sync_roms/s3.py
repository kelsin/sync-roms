"""Storage plumbing: the S3 bucket, or a folder (e.g. a network share) in its place."""
import contextlib
import os
import shutil
import stat
import sys
import threading
import time
import unicodedata
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from botocore.exceptions import BotoCoreError, ClientError, ProfileNotFound

from . import clean, runtime, ui


def safe_join(base, rel):
    """base/rel, or ValueError if rel (a bucket key or part of one) is empty, absolute or climbs out of base."""
    parts = rel.replace("\\", "/").split("/")
    if not rel or rel.startswith("/") or ".." in parts:
        raise ValueError(f"unsafe path: {rel!r}")
    rel = _native(rel)
    path = os.path.join(base, rel)
    if os.path.commonpath([os.path.abspath(base), os.path.abspath(path)]) != os.path.abspath(base):
        raise ValueError(f"unsafe path: {rel!r}")
    return _on_disk(base, rel)


def _native(rel):
    """rel (a '/'-separated key) with the local separator, so a path made from a key has one spelling on Windows."""
    return rel.replace("/", os.sep) if os.sep != "/" else rel


def _on_disk(base, rel):
    """base/rel spelled the way the disk has it. Some network shares store accented names decomposed (NFD) and find a
    file only by that exact spelling, so a composed key misses it. A name that isn't there keeps rel's spelling, under
    its parent's on-disk spelling."""
    path = os.path.join(base, rel)
    if rel.isascii() or os.path.lexists(path):
        return path
    for form in ("NFD", "NFC"):
        other = os.path.join(base, unicodedata.normalize(form, rel))
        if other != path and os.path.lexists(other):
            return other
    head, tail = os.path.split(rel)
    return os.path.join(_on_disk(base, head), tail) if head else path


JUNK_NAMES = {".DS_Store"}  # macOS Finder litter, like ._ AppleDouble files: never listed, cached, synced or scraped


def litter(name):
    """Whether a file name is macOS litter: a ._ AppleDouble file or a JUNK_NAMES name, never a .part file (a write in
    flight)."""
    return (name.startswith("._") or name in JUNK_NAMES) and not name.endswith(".part")


def junk(key):
    """Whether a storage key or local path names OS litter (._ AppleDouble files, JUNK_NAMES), or one of sync-roms's
    own .part files, that sync-roms never treats as a file."""
    name = key.replace("\\", "/").rsplit("/", 1)[-1]
    return litter(name) or name.endswith(".part")


def folder_sizes(root, prefix="", sizes=True):
    """{key: size} of the files under root whose key starts with prefix (a folder, ending in /).
    Without sizes the values are None: a network share answers a name listing fast but each size is a round trip."""
    paths = [os.path.join(folder, name) for folder, _, files in os.walk(os.path.join(root, prefix)) for name in files
             if not junk(name)]
    keys = [os.path.relpath(path, root).replace(os.sep, "/") for path in paths]
    if not sizes:
        return dict.fromkeys(keys)
    with ThreadPoolExecutor(STAT_WORKERS) as ex:  # the stats wait on the network, so many at once
        return dict(zip(keys, ex.map(os.path.getsize, paths)))


STAT_WORKERS = 32  # parallel stats on a folder: each is a round trip on a network share

ERRORS = (ClientError, BotoCoreError, OSError)  # what a bucket or a folder can raise


def missing(e):
    """Whether a storage error means the file isn't there."""
    return isinstance(e, FileNotFoundError) or (
        isinstance(e, ClientError) and e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"))


_root_checked = None  # the storage folder check_root found holding storage (or new and empty), so it isn't listed again


def check_root():
    """Raise FileNotFoundError when the storage folder is set but missing, or empty, not a mount point and known to have
    held storage (the storage cache of this folder lists files): an unmounted share whose mount point folder stays,
    not a missing file. An empty folder without that is new storage (the shared-file mirror isn't evidence: its tags
    come from whatever storage was used before)."""
    global _root_checked
    root = runtime.ROOT
    if root and not os.path.isdir(root):
        raise FileNotFoundError(f"{root} is missing")
    if not root or root == _root_checked:
        return
    from . import inventory  # imported here: it imports this module
    with os.scandir(root) as entries:
        empty = all(junk(e.name) for e in entries)
    tree = inventory.current()
    if empty and not os.path.ismount(root) and tree and tree.files:
        raise FileNotFoundError(f"{root} is empty")
    _root_checked = root


def root_problem():
    """The message for a storage folder check_root refuses (missing, or an empty unmounted share), else None."""
    try:
        check_root()
    except FileNotFoundError as e:
        return f"The storage folder {e} (is the share mounted?)"
    return None


def location():
    return runtime.ROOT or f"s3://{runtime.BUCKET}"


def access(write=False):
    """A short description of where files are stored and, for a bucket, which profiles are used."""
    if runtime.ROOT:
        return runtime.ROOT
    return f"read={runtime.PROFILE}  write={runtime.WRITE_PROFILE}" if write else f"{location()}  profile={runtime.PROFILE}"


_writing = set()  # keys write_file is writing, so an abort can remove their .part files


def remove_parts():
    """Remove the .part files of the writes in flight: a hard exit skips write_file's own cleanup."""
    for key in list(_writing):
        with contextlib.suppress(OSError):
            os.remove(safe_join(runtime.ROOT, key + ".part"))


def write_file(key, write, atomic=True):
    """Create the file for a key under the storage folder; write(tmp_path) fills a temporary file that then replaces it.
    Returns the file's tag (inventory.tag), taken from the temporary file: only this write's, whoever writes next.
    With atomic=False, write(path) fills the file itself (no rename), and a failed write removes it."""
    check_root()  # an unmounted share: never create the file on the local disk
    from . import inventory  # imported here: inventory reads storage through this module
    before = inventory.trusted([key])
    path = safe_join(runtime.ROOT, key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not atomic:
        try:
            write(path)
            tag = inventory.path_tag(safe_join(runtime.ROOT, key))  # a share may have stored another spelling
        except BaseException:
            with contextlib.suppress(OSError):
                os.remove(safe_join(runtime.ROOT, key))
                inventory.removed([key], before=before)  # an overwritten file is gone: the cache mustn't list it
            raise
        inventory.wrote(key, os.path.getsize(safe_join(runtime.ROOT, key)), before=before)
        return tag
    _writing.add(key)
    try:
        write(path + ".part")
        tmp = safe_join(runtime.ROOT, key + ".part")  # a share may have stored the new name in another spelling
        tag = inventory.path_tag(tmp)
        os.replace(tmp, tmp[:-len(".part")])
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(safe_join(runtime.ROOT, key + ".part"))
        raise
    finally:
        _writing.discard(key)
    path = safe_join(runtime.ROOT, key)
    inventory.wrote(key, os.path.getsize(path), before=before)
    return tag


def read_range(key, start, end):
    """Bytes start..end-1 of an object."""
    if runtime.ROOT:
        with open(safe_join(runtime.ROOT, key), "rb") as f:
            f.seek(start)
            return f.read(end - start)
    return s3_client().get_object(Bucket=runtime.BUCKET, Key=key, Range=f"bytes={start}-{end - 1}")["Body"].read()


def list_sizes(prefix, sizes=True):
    if runtime.ROOT:
        return folder_sizes(runtime.ROOT, prefix, sizes)
    return list_bucket(prefix)


def list_bucket(prefix):
    """{key: size} of the bucket's objects whose key starts with prefix."""
    pages = s3_client().get_paginator("list_objects_v2").paginate(Bucket=runtime.BUCKET, Prefix=prefix)
    return {o["Key"]: o["Size"] for page in pages for o in page.get("Contents", [])}


class _Ticker:
    """A progress line redrawn at most every ui.POLL seconds on a terminal, or printed every ui.PLAIN_INTERVAL seconds
    on a pipe, as clean.delete_appledouble shows its walk."""

    def __init__(self):
        self.tty = sys.stdout.isatty()
        self.last = time.monotonic()
        self.drawn = False

    def __call__(self, line, plain):
        now = time.monotonic()
        if now - self.last < (ui.POLL if self.tty else ui.PLAIN_INTERVAL):
            return
        self.last = now
        if self.tty:
            sys.stdout.write("\r\033[J" + ui.cut_cells(line, shutil.get_terminal_size().columns - 1))  # never wraps, so \r redraws it
            sys.stdout.flush()
            self.drawn = True
        else:
            print(plain)

    def done(self):
        if self.drawn:
            sys.stdout.write("\r\033[J")
            sys.stdout.flush()


def _scan_litter(path):
    """([subfolder paths], [litter file paths]) of one storage folder, leaving out symlinked folders and the folders
    macOS keeps for itself."""
    folders, found = [], []
    with os.scandir(path) as entries:
        for e in entries:
            if e.is_dir(follow_symlinks=False):
                if e.name not in clean.SKIPPED_FOLDERS:
                    folders.append(e.path)
            elif litter(e.name):
                found.append(e.path)
    return folders, found


def list_litter():
    """Sorted keys of the macOS litter files (litter) in all of storage, read from storage itself, never the cache
    (which leaves them out). A folder is walked in parallel, since each listing is a round trip on a network share, and
    a listing error raises; a bucket is one listing."""
    tick, found = _Ticker(), []
    try:
        if not runtime.ROOT:
            listed = 0
            for page in s3_client().get_paginator("list_objects_v2").paginate(Bucket=runtime.BUCKET):
                for o in page.get("Contents", []):
                    listed += 1
                    if litter(o["Key"].rsplit("/", 1)[-1]):
                        found.append(o["Key"])
                tick(f"  🧼 {listed:,} files listed · {len(found):,} macOS files",
                     f"progress: {listed} files listed, {len(found)} macOS file(s) found")
            return sorted(found)
        check_root()
        root = runtime.ROOT
        folders = 0
        with ThreadPoolExecutor(STAT_WORKERS) as ex:
            pending = {ex.submit(_scan_litter, root): root}
            try:
                while pending:
                    done, _ = wait(pending, timeout=ui.POLL, return_when=FIRST_COMPLETED)
                    for f in done:
                        folder = pending.pop(f)
                        subfolders, files = f.result()
                        folders += 1
                        found += files
                        pending.update((ex.submit(_scan_litter, p), p) for p in subfolders)
                        tick(f"  🧼 {folders:,} folders · {len(found):,} macOS files · {os.path.relpath(folder, root)}",
                             f"progress: {folders} folders checked, {len(found)} macOS file(s) found")
            finally:
                for f in pending:  # after an error: stop the listings still queued
                    f.cancel()
        return sorted(os.path.relpath(p, root).replace(os.sep, "/") for p in found)
    finally:
        tick.done()


def list_folders(prefix=""):
    """Names of the top-level folders in storage, or of those right under prefix (a folder, ending in /; none when it
    is missing): one listing, however many files they hold."""
    if runtime.ROOT:
        try:
            with os.scandir(safe_join(runtime.ROOT, prefix.rstrip("/")) if prefix else runtime.ROOT) as entries:
                return {e.name for e in entries if e.is_dir()}
        except FileNotFoundError:
            if not prefix:
                raise
            return set()
    pages = s3_client().get_paginator("list_objects_v2").paginate(
        Bucket=runtime.BUCKET, Delimiter="/", **({"Prefix": prefix} if prefix else {}))
    return {p["Prefix"][len(prefix):].rstrip("/") for page in pages for p in page.get("CommonPrefixes", [])}


def stat_sizes(keys):
    """{key: size} of the keys that exist as files in the storage folder, checked in parallel (one stat each, no folder walk);
    in a bucket, one listing per system folder."""
    keys = list(keys)
    if not runtime.ROOT:
        wanted = set(keys)
        listed = {}
        for folder in sorted({k.split("/", 1)[0] for k in wanted}):
            listed.update(list_bucket(folder + "/"))
        return {k: n for k, n in listed.items() if k in wanted and not k.endswith("/")}
    def size(key):
        try:
            st = os.stat(safe_join(runtime.ROOT, key))
        except (OSError, ValueError):
            return None
        return st.st_size if stat.S_ISREG(st.st_mode) else None
    with ThreadPoolExecutor(STAT_WORKERS) as ex:
        return {k: n for k, n in zip(keys, ex.map(size, keys)) if n is not None}


_s3 = {}


def s3_client(profile=None, connections=None):
    """Shared boto3 S3 client for a profile (one per connection pool size). Exits if the profile isn't configured.
    The default pool holds a connection for each ranged GET of the downloads in flight."""
    profile = profile or runtime.PROFILE
    key = profile if connections is None else (profile, connections)
    connections = connections or runtime.WORKERS * DOWNLOAD_PARTS
    if key not in _s3:
        import boto3  # slow to import, and a folder never needs it
        from botocore.config import Config
        try:
            session = boto3.Session(profile_name=profile)
        except ProfileNotFound:
            ui.fail(f"AWS profile '{profile}' not found; define it in ~/.aws/config and ~/.aws/credentials", 3)
        config = Config(max_pool_connections=connections, **({"s3": {"addressing_style": "path"}} if runtime.ENDPOINT else {}))
        _s3[key] = session.client("s3", endpoint_url=runtime.ENDPOINT, config=config)
    return _s3[key]


def copy_file(src, dst, callback=None, wrote=None):
    """Copy src to dst. callback(bytes) is called after each chunk is read, wrote(bytes) after it is written."""
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        while chunk := fin.read(1024 * 1024):
            if callback:
                callback(len(chunk))
            fout.write(chunk)
            if wrote:
                wrote(len(chunk))


FLUSH_BYTES = 32 * 1024 * 1024  # a download is fsynced after this much is written, so close() doesn't stall on a card
FLUSHERS = 2  # downloads fsynced at once: more scatters writes across the card
_flushing = threading.Semaphore(FLUSHERS)


class FlushingWriter:
    """A non-seekable file wrapper for a download, so s3transfer writes it in order (ranges are still fetched in
    parallel): a write past the end of a FAT/exFAT file makes the card zero-fill the gap, which is then written again.
    It fsyncs f every FLUSH_BYTES and reports bytes to wrote(bytes) once they are on disk: a file under FLUSH_BYTES is
    never fsynced and reports each write; one of size FLUSH_BYTES or more, or once fsynced, reports after each fsync.
    finish() fsyncs the rest of such a file."""
    def __init__(self, f, wrote, size=None):
        self.f, self.wrote, self.hold = f, wrote, (size or 0) >= FLUSH_BYTES
        self.dirty = self.pending = 0  # bytes since the last fsync, and not yet reported

    def write(self, data):
        n = self.f.write(data)
        self.dirty += len(data)
        self.pending += len(data)
        if self.dirty >= FLUSH_BYTES:
            self.sync()
        elif not self.hold:
            self.report()
        return n

    def sync(self):
        self.f.flush()
        with _flushing:
            os.fsync(self.f.fileno())
        self.dirty, self.hold = 0, True
        self.report()

    def report(self):
        if self.wrote and self.pending:
            self.wrote(self.pending)
        self.pending = 0

    def finish(self):
        if self.hold and self.dirty:
            self.sync()
        self.report()

    def seekable(self):
        return False


DOWNLOAD_PARTS = 2  # ranges of one file fetched at once (written in order): every download has its own pool, and the client's connections are shared


def _download_known(key, f, known, callback, wrote):
    """Download an object into f given its (size, ETag) from the cache, so no HEAD request goes first (ranged GETs carry
    If-Match). False when it changed since (S3 answers 412): f is emptied and the bytes reported are taken back."""
    from boto3.s3.transfer import TransferConfig, create_transfer_manager
    from s3transfer.exceptions import S3DownloadFailedError
    from s3transfer.subscribers import BaseSubscriber
    lock, got = threading.Lock(), [0, 0]  # bytes received and written, to take back on a 412

    def counted(i, report):
        def add(n):
            with lock:
                got[i] += n
            if report:
                report(n)
        return add

    class Known(BaseSubscriber):
        def on_queued(self, future, **kwargs):
            future.meta.provide_transfer_size(known[0])
            future.meta.provide_object_etag(known[1])

        def on_progress(self, bytes_transferred, **kwargs):
            received(bytes_transferred)

    received = counted(0, callback)
    try:
        config = TransferConfig(max_concurrency=DOWNLOAD_PARTS, preferred_transfer_client="classic")  # CRT can't be told
        with create_transfer_manager(s3_client(), config) as manager:
            out = FlushingWriter(f, counted(1, wrote), known[0])
            manager.download(runtime.BUCKET, key, out, subscribers=[Known()]).result()
        out.finish()
        return True
    except S3DownloadFailedError as e:
        cause = e.__context__
        if not (isinstance(cause, ClientError) and cause.response.get("Error", {}).get("Code") == "PreconditionFailed"):
            raise
    for report, n in ((callback, got[0]), (wrote, got[1])):
        if report and n:
            report(-n)
    f.seek(0)
    f.truncate()
    return False


def download(job, callback=None, wrote=None):
    """callback(bytes) is called as data arrives, wrote(bytes) as it is written to disk."""
    key, path, size = job
    root = runtime.ROOT
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        if root:
            with open(safe_join(root, key), "rb") as fin, open(path + ".part", "wb") as f:
                out = FlushingWriter(f, wrote, os.fstat(fin.fileno()).st_size)
                while chunk := fin.read(1024 * 1024):
                    if callback:
                        callback(len(chunk))
                    out.write(chunk)
                out.finish()
        else:
            from boto3.s3.transfer import TransferConfig
            from . import inventory  # imported here: inventory reads storage through this module
            known = inventory.known(key)
            with open(path + ".part", "wb") as f:
                if not (known and _download_known(key, f, known, callback, wrote)):
                    out = FlushingWriter(f, wrote, size)
                    s3_client().download_fileobj(runtime.BUCKET, key, out, Callback=callback,
                                                Config=TransferConfig(max_concurrency=DOWNLOAD_PARTS))
                    out.finish()
        os.replace(path + ".part", path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(path + ".part")
        raise


def get_text(key):
    """A storage file's text."""
    if runtime.ROOT:
        with open(safe_join(runtime.ROOT, key), encoding="utf-8") as f:
            return f.read()
    return s3_client().get_object(Bucket=runtime.BUCKET, Key=key)["Body"].read().decode("utf-8")


def get_bytes(key):
    """A storage file's bytes."""
    if runtime.ROOT:
        with open(safe_join(runtime.ROOT, key), "rb") as f:
            return f.read()
    return s3_client().get_object(Bucket=runtime.BUCKET, Key=key)["Body"].read()


def fetch_texts(keys):
    keys = sorted(keys)
    with ThreadPoolExecutor(runtime.WORKERS) as ex:
        return dict(zip(keys, ex.map(get_text, keys)))


def put_text(key, text):
    """Write text as the storage file of a key. Returns the tag (inventory.tag) of the file as written."""
    if runtime.ROOT:
        def write(tmp):
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
        return write_file(key, write)
    body = text.encode("utf-8")
    out = s3_client(runtime.WRITE_PROFILE).put_object(Bucket=runtime.BUCKET, Key=key, Body=body)
    from . import inventory
    inventory.wrote(key, len(body), out.get("ETag"))
    return out.get("ETag")


def put_file(key, path):
    if runtime.ROOT:
        return write_file(key, lambda tmp: shutil.copyfile(path, tmp))
    s3_client(runtime.WRITE_PROFILE).upload_file(path, runtime.BUCKET, key)
    from . import inventory
    inventory.wrote(key, os.path.getsize(path))


def list_with_etags(prefix):
    """{path under prefix: (size, etag)}. A folder has no ETags: its tag is "-" (like a multipart upload's has one), so the
    same path and size count as the same file and the rest is matched by content."""
    if runtime.ROOT:
        return {k[len(prefix):]: (size, "-") for k, size in folder_sizes(runtime.ROOT, prefix).items()}
    pages = s3_client().get_paginator("list_objects_v2").paginate(Bucket=runtime.BUCKET, Prefix=prefix)
    return {o["Key"][len(prefix):]: (o["Size"], o["ETag"]) for page in pages for o in page.get("Contents", [])
            if not o["Key"].endswith("/")}


def name_key(key):
    """A key as storage tells names apart: a folder (a share may ignore case and Unicode form) finds any case or form
    of a name, a bucket's keys are exact."""
    return unicodedata.normalize("NFC", key).casefold() if runtime.ROOT else key


def move_groups(moves):
    """(old key, new key) moves in groups that each run in order, so no move overwrites a file another still has to move:
    a chain (a → b, b → c) runs its last move first, and a cycle (a → b, b → a) first moves one file to a .part name
    in its folder. Groups don't touch each other's files. Keys are compared the way a storage folder finds names (any
    case or Unicode form), unless that would make two moves' keys the same."""
    def loose(key):
        return unicodedata.normalize("NFC", key).lower()
    fold = loose if len({loose(old) for old, _ in moves}) == len(moves) == len({loose(new) for _, new in moves}) else str
    by_old = {fold(old): (old, new) for old, new in moves}
    after = {k: fold(new) for k, (_, new) in by_old.items() if fold(new) != k}  # a case-only rename is a single move
    targets = set(after.values())
    groups, seen = [], set()
    for start in [k for k in by_old if k not in targets] + list(by_old):  # chain starts, then cycles
        if start in seen:
            continue
        walk, key = [], start
        while key in by_old and key not in seen:
            seen.add(key)
            walk.append(by_old[key])
            key = after.get(key)
        if key != start:
            groups.append(walk[::-1])
        else:
            tmp = walk[0][0] + ".part"
            groups.append([(walk[0][0], tmp), *walk[:0:-1], (tmp, walk[0][1])])
    return groups


def parked(group):
    """The temporary name a cycle's group parks a file under, else None."""
    return group[0][1] if len(group) > 1 and group[-1][0] == group[0][1] else None


def move_keys(moves, done=None):
    """Move storage objects server-side: copy each (old key, new key), then delete the old one, in the order
    move_groups gives. Returns the failure count; done, a list, gets the moves that went through."""
    from . import inventory
    client = None if runtime.ROOT else s3_client(runtime.WRITE_PROFILE)

    def move(job):
        old, new = job
        try:
            before = inventory.trusted([old, new])
            if runtime.ROOT:
                dest = safe_join(runtime.ROOT, new)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                os.replace(safe_join(runtime.ROOT, old), dest)
            else:
                client.copy({"Bucket": runtime.BUCKET, "Key": old}, runtime.BUCKET, new)
                client.delete_object(Bucket=runtime.BUCKET, Key=old)
            inventory.moved(old, new, before)  # here, not in the loop below, so a move that finishes after ^C is recorded too
            return job, None
        except ERRORS as e:
            return job, e

    def run(group):
        """The group's moves in order; after one fails the rest aren't tried, as they would overwrite its file."""
        out = []
        for job in group:
            out.append(move(job) if not out or out[-1][1] is None else (job, OSError(f"skipped: {out[-1][0][0]} wasn't moved")))
        (start, tmp), (_, name), error = group[0], group[-1], str(out[-1][1]).strip()
        if parked(group) and out[0][1] is None and out[-1][1] is not None:  # a cycle stopped with a file parked
            if out[1][1] is not None:  # the move onto its old name failed, so that name is free
                back = move((tmp, start))[1]
                note = f"moved back to {start}" if back is None else \
                    f"moving it back failed ({str(back).strip()}); left under this name: it should be named {start}"
            elif out[-2][1] is None:  # only the last step failed: its new name is free
                note = f"left under this name: it should be named {name}"
            else:
                note = f"left under this name: {name} still holds a file that wasn't moved; run the replace again, then delete this file"
            out[-1] = (out[-1][0], OSError(f"{error}; {note}"))
            if "left under" in note:
                left[tmp] = out[-1][1]
        return out

    groups = move_groups(moves)
    total, i, shown, left = sum(map(len, groups)), 0, 0, {}  # left: {parked key: error} of cycles that stopped part-way
    failed, futs, ok = 0, [], set()
    print(ui.bold(f"\n🚚 Moving {len(moves)} renamed file(s)"))
    ex = ThreadPoolExecutor(runtime.WORKERS)
    try:
        futs += [ex.submit(run, group) for group in groups]
        for f in futs:
            for job, error in f.result():
                i += 1
                prog = ui.dim(f"[{i}/{total}]")
                if error is None:
                    ok.add(job)
                    print(f"  {prog} ✅ {job[0]} → {job[1]}")
                else:
                    failed += 1
                    print(f"  {prog} ❌ {ui.red(job[0])}: {str(error).strip()}")
            shown += 1
    except KeyboardInterrupt:
        from . import downloads  # imported here: downloads reads storage through this module
        ex.shutdown(wait=False, cancel_futures=True)
        running = [f for f in futs if f.running()]
        unshown = [(f, g) for f, g in zip(futs[shown:], groups[shown:]) if parked(g)]  # cycles not printed yet

        def tell_parked(cut):
            """Print the parked file of each cycle not printed yet that stopped part-way (or, when cut, may have)."""
            for f, g in unshown:
                if parked(g) in left:
                    print(f"  ❌ {ui.red(parked(g))}: {str(left[parked(g)]).strip()}")
                elif cut and f.running():
                    print(ui.red(f"  ⚠️  {parked(g)} may be left under this name: it holds the file meant for {g[-1][1]}"))

        print(ui.yellow(f"🛑 Interrupted — finishing {len(running)} move(s) in flight. ^C again to abort now."))
        try:
            while any(f.running() for f in running):
                time.sleep(ui.POLL)
        except KeyboardInterrupt:
            print(ui.red("🛑 Aborted"))
            tell_parked(True)
            downloads.hard_exit()
        tell_parked(False)
        raise
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
    if done is not None:  # a cycle's first move went through both of its steps, by way of its parked name
        done += [(old, new) for old, new in moves if (old, new) in ok or {(old, old + ".part"), (old + ".part", new)} <= ok]
    return failed


def _remove(key):
    """Delete a storage folder file: None when it is gone, else the error's message."""
    try:
        try:
            os.remove(safe_join(runtime.ROOT, key))
        except FileNotFoundError:  # already gone, as a bucket delete of a missing object succeeds
            check_root()  # unless the share is unmounted
    except OSError as e:
        return str(e)


def delete_keys(keys, deleted=None):
    """Delete storage objects (or storage folder files) in batches of 1000. Returns the errors reported. deleted, a list,
    gets each batch's deleted keys as it goes, so a caller still knows them when a later batch raises."""
    from . import inventory
    errors = []
    for i in range(0, len(keys), 1000):
        batch = keys[i:i + 1000]
        if runtime.ROOT:
            before = inventory.trusted(batch)
            with ThreadPoolExecutor(STAT_WORKERS) as ex:  # each unlink is a round trip on a network share
                results = list(zip(batch, ex.map(_remove, batch)))
            errors += [{"Key": k, "Message": m} for k, m in results if m is not None]
            gone = [k for k, m in results if m is None]
            inventory.removed(gone, before)
            if deleted is not None:
                deleted += gone
            print(ui.dim(f"  deleted {min(i + 1000, len(keys))}/{len(keys)}"))
            continue
        out = s3_client(runtime.WRITE_PROFILE).delete_objects(
            Bucket=runtime.BUCKET, Delete={"Objects": [{"Key": k} for k in batch], "Quiet": True})
        failed = out.get("Errors", [])
        errors += failed
        failed_keys = {e.get("Key") for e in failed}
        inventory.removed(set(batch) - failed_keys)
        if deleted is not None:
            deleted += [k for k in batch if k not in failed_keys]
        print(ui.dim(f"  deleted {min(i + 1000, len(keys))}/{len(keys)}"))
    return errors
