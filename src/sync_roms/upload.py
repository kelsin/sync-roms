"""Uploading ROMs to storage."""
import argparse
import functools
import mimetypes
import os
import queue
import tempfile
import threading
import time
import unicodedata
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from botocore.exceptions import BotoCoreError, ClientError

from . import diff, downloads, ignore, inventory, picker, previews, runtime, s3, scrape_plan, store, ui


UPLOAD_MULTIPART_AT = 64 * 1024 * 1024  # files this big go up as parallel parts
UPLOAD_PART = 32 * 1024 * 1024
DIRECT_WRITE_MAX = 64 * 1024  # run_copies writes files this small without a .part file and rename


def upload_workers():
    """Requests in flight at once. Uploads wait on the network, not the CPU, so run several per core.
    Capped low: dozens of simultaneous fresh TLS handshakes have crashed OpenSSL's certificate check."""
    return min(16, 4 * (os.cpu_count() or 4))


def local_roms(folder, bucket):
    """{relative path: size} of the files under folder that are ROMs of the storage folder bucket: not sync-roms's own
    files in a card's ROM folder, and not an ignored ROM (never uploaded: storage keeps its own copy, or none)."""
    return {p: n for p, n in diff.local_sizes(folder).items()
            if not ignore.is_ignored(f"{bucket}/{p}") and not downloads.never_uploaded(bucket, p) and not downloads.card_only(folder, p)}


def plan_rom_upload(root, bucket, existing):
    """(new, changed, same) lists of (key, path, size) for the ROM files under root, keyed bucket/relative path.

    existing: {key: size} listing of storage folder; a file whose size matches is the same.
    """
    new, changed, same = [], [], []
    local = local_roms(root, bucket)

    def loose(key):
        return unicodedata.normalize("NFC", key).lower()
    # a storage folder finds a name in any case or Unicode form (see s3.move_groups), when that is unambiguous
    found = {loose(k): k for k in existing} if len({loose(k) for k in existing}) == len(existing) and \
        len({loose(f"{bucket}/{r}") for r in local}) == len(local) else {}
    for rel, size in local.items():
        key, path = f"{bucket}/{rel}", os.path.join(root, *rel.split("/"))
        if key not in existing:
            key = found.get(loose(key), key)
        if key not in existing:
            new.append((key, path, size))
        elif existing[key] == size:
            same.append((key, path, size))
        else:
            changed.append((key, path, size))
    return new, changed, same


@functools.lru_cache(maxsize=None)
def queue_when_done_class():
    """The s3transfer subscriber that queues (n, job, future) when job n's transfer ends; built on first use since boto3 is slow to import."""
    from s3transfer.subscribers import BaseSubscriber

    class QueueWhenDone(BaseSubscriber):
        def __init__(self, done, n, job, moved=None):
            self.done, self.n, self.job, self.moved = done, n, job, moved  # moved(bytes) is called as parts go up

        def on_progress(self, future, bytes_transferred, **kwargs):
            if self.moved:
                self.moved(bytes_transferred)

        def on_done(self, future, **kwargs):
            self.done.put((self.n, self.job, future))

    return QueueWhenDone


class FailedUpload:
    """Stands in for a finished transfer of a job that failed before it could be queued."""
    def __init__(self, error):
        self.error = error

    def result(self):
        raise self.error


def run_copies(todo, quiet=False):
    """run_uploads for a storage folder: copy (key, path, size[, shrink]) jobs into it. Returns the failure count."""
    if not quiet:
        print(ui.bold(f"\n📁 Copying {len(todo)} file(s)") + ui.dim(f"  to {runtime.ROOT}"))

    order = sorted(todo, key=lambda j: -j[2])
    moved = ui.ByteProgress([j[2] for j in order])
    names = [j[0] for j in order]
    bar = ui.ProgressBar(len(todo), moved.fraction, moved.total, active=lambda: moved.active(names), glyph="↑")

    def copy(n):
        job = order[n]
        moved.start(n)
        try:
            def write(tmp):
                if len(job) > 3:
                    procs.submit(scrape_plan.make_art, job[1], tmp, job[3]).result()  # QOI encoding holds the GIL
                else:
                    s3.copy_file(job[1], tmp, lambda b: moved.add(n, b))
            # a rename per file is the main cost on a network share; a small file cut short differs in size, so it's replanned
            s3.write_file(job[0], write, atomic=len(job) > 3 or job[2] > DIRECT_WRITE_MAX)
            return job, None
        except Exception as e:
            return job, e

    failed, futs = 0, []
    ex = ThreadPoolExecutor(runtime.WORKERS)
    procs = ProcessPoolExecutor(os.cpu_count() or 4)  # starts its workers only when art is converted
    try:
        finishing = queue.Queue()  # each future queues itself as it ends: a wait() per file would be O(files in flight)
        futs += [ex.submit(copy, n) for n in range(len(order))]
        index = {f: n for n, f in enumerate(futs)}
        for f in futs:
            f.add_done_callback(finishing.put)
        for finished in range(1, len(todo) + 1):
            f = ui.wait_drawing(bar, finished - 1, finishing.get)
            job, error = f.result()
            moved.finish(index[f])
            prog = ui.dim(f"[{finished}/{len(todo)}]")
            if error is None:
                if not quiet:
                    bar.say(f"  {prog} ✅ {job[0]}")
            else:
                failed += 1
                _say_failure(bar, quiet, f"  {prog} ❌ {ui.red(job[0])}: {str(error).strip()}")
            bar.draw(finished)
    except KeyboardInterrupt:
        ex.shutdown(wait=False, cancel_futures=True)
        procs.shutdown(wait=False, cancel_futures=True)
        running = [(n, f) for n, f in enumerate(futs) if f.running()]
        bar.say(ui.yellow(f"🛑 Interrupted — finishing {len(running)} copy(ies) in flight. ^C again to abort now."))
        try:
            while running:
                for n, f in [r for r in running if r[1].done()]:
                    running.remove((n, f))
                    moved.finish(n)
                bar.draw(sum(f.done() for f in futs))
                time.sleep(ui.POLL)
        except KeyboardInterrupt:
            bar.clear()
            print(ui.red("🛑 Aborted"))
            s3.remove_parts()
            downloads.hard_exit()
        raise
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
        procs.shutdown(wait=True, cancel_futures=True)
        bar.clear()
    return failed


def _say_failure(bar, quiet, line):
    """A failed file's line; quiet: through ui.failure under --quiet, so it is still seen."""
    if quiet and ui.QUIET:
        ui.failure(line)
    else:
        bar.say(line)


def run_uploads(todo, quiet=False):
    """Upload (key, path, size[, shrink]) jobs through one shared pool of requests, so small files and the parts of
    big ones all keep the connection busy. Biggest files start first so a long one never trails at the end.
    A 4th element (max width, max height) means: upload path shrunk to fit it, shrunk on every core while the others upload.
    quiet: no heading and no line per file, only the bar and the failures."""
    if runtime.ROOT:
        return run_copies(todo, quiet)
    workers = upload_workers()
    client = s3.s3_client(runtime.WRITE_PROFILE, connections=workers)
    try:
        client.head_bucket(Bucket=runtime.BUCKET)  # load the CA store and open one connection before the parallel handshakes
    except (ClientError, BotoCoreError):
        pass
    if not quiet:
        print(ui.bold(f"\n☁️  Uploading {len(todo)} file(s)") + ui.dim(f"  {workers} requests at once"))
    from boto3.s3.transfer import TransferConfig, create_transfer_manager
    config = TransferConfig(max_concurrency=workers, multipart_threshold=UPLOAD_MULTIPART_AT,
                            multipart_chunksize=UPLOAD_PART)
    done, failed = queue.Queue(), 0
    order = sorted(todo, key=lambda j: -j[2])
    moved = ui.ByteProgress([j[2] for j in order])
    names = [j[0] for j in order]
    bar = ui.ProgressBar(len(todo), moved.fraction, moved.total, active=lambda: moved.active(names), glyph="↑")
    try:
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(os.cpu_count() or 4) as shrinkers, \
                ProcessPoolExecutor(os.cpu_count() or 4) as procs, create_transfer_manager(client, config) as manager:
            sent = {}  # job n -> bytes sent (shrunk art is smaller than its file)

            def send(job, path, n):
                sent[n] = job[2] if path == job[1] else os.path.getsize(path)
                manager.upload(path, runtime.BUCKET, job[0],
                               {"ContentType": mimetypes.guess_type(path)[0] or "application/octet-stream"},
                               [queue_when_done_class()(done, n, job, lambda b: moved.add(n, b))])

            def shrink_and_send(job, n):
                moved.start(n)
                try:
                    art = os.path.join(tmp, f"{n}{os.path.splitext(job[0])[1]}")
                    procs.submit(scrape_plan.make_art, job[1], art, job[3]).result()  # QOI encoding holds the GIL
                    send(job, art, n)
                except Exception as e:
                    done.put((n, job, FailedUpload(e)))

            try:
                def submit_all():  # queueing blocks once the transfer queue is full, so it can't hold up the output
                    for n, job in enumerate(order):
                        try:
                            if len(job) > 3:
                                shrinkers.submit(shrink_and_send, job, n)
                            else:
                                send(job, job[1], n)
                        except Exception as e:
                            done.put((n, job, FailedUpload(e)))

                threading.Thread(target=submit_all, daemon=True).start()
                for i in range(1, len(todo) + 1):
                    n, job, future = ui.wait_drawing(bar, i - 1, done.get)
                    moved.finish(n)
                    prog = ui.dim(f"[{i}/{len(todo)}]")
                    try:
                        future.result()
                        inventory.wrote(job[0], sent[n])  # its ETag isn't known: a multipart upload's isn't the MD5
                        if not quiet:
                            bar.say(f"  {prog} ✅ {job[0]}")
                    except Exception as e:
                        failed += 1
                        _say_failure(bar, quiet, f"  {prog} ❌ {ui.red(job[0])}: {str(e).strip()}")
                    bar.draw(i)
            except KeyboardInterrupt:
                shrinkers.shutdown(wait=False, cancel_futures=True)
                procs.shutdown(wait=False, cancel_futures=True)
                raise
    except KeyboardInterrupt:
        bar.say(ui.yellow("🛑 Interrupted — dropping queued uploads, finishing the ones in flight..."))
        raise
    finally:
        bar.clear()
    return failed


def scrape_uploaded(bucket):
    """Scrape the system's new ROMs and make their box art, so a `refresh` after an upload has nothing left to do.
    A failure here is a warning: the upload itself is done."""
    from . import commands
    yes = ["--yes"] if ui.ASSUME_YES else []
    try:
        inventory.refresh_etags(bucket + "/")  # the scrape looks the new ROMs up by hash, which needs their ETags
    except s3.ERRORS:
        pass
    try:
        for step in (["scrape", bucket, "--all", *yes], ["scrape", "art", bucket, "--for", "both"]):
            print(ui.bold("\n▶ sync-roms " + " ".join(step)))
            code = commands.run(step)
            if code:
                print(ui.yellow(f"⚠️  `sync-roms {' '.join(step)}` exited {code}; run `sync-roms refresh` to finish"))
                return
    except SystemExit as e:
        if e.code:
            print(ui.yellow(f"⚠️  Scraping stopped (exit {e.code}); run `sync-roms refresh` to finish"))
    finally:
        ui.ASSUME_YES = bool(yes)


def upload_command(args):
    """Upload the ROMs in one folder (default: the current directory) to storage folder of a system you pick."""
    folder = os.path.abspath(os.path.expanduser(args.dir or os.getcwd()))
    if not os.path.isdir(folder):
        ui.fail(f"{folder} is not a folder", 2)
    from . import chd
    chd.chd_command(argparse.Namespace(dir=folder, dry_run=args.dry_run), from_upload=True)  # unzip and convert first
    systems = sorted(store.load_manifest()["systems"], key=lambda s: s["name"].lower())
    names = [s["bucket"] for s in systems]
    if args.system:  # scripts name the system: no picker
        if args.system not in names:
            ui.fail(f"Unknown system {args.system!r}. Known: {', '.join(names[:8])}, … (see systems.json)", 2)
        i = names.index(args.system)
    else:
        guess = store.guess_system(systems, folder)
        i = picker.filter_list("☁️  Which system are you uploading?", [f"{s['name']}  ({s['bucket']}/)" for s in systems],
                               cursor=guess or 0, hint="/ filter · j/k move · Enter continue · Esc cancel",
                               preview=lambda k: previews.system(systems[k]))
    if i is None:
        print(ui.yellow("👋 Cancelled."))
        return 0
    bucket = systems[i]["bucket"]
    print(ui.bold(f"☁️  {'Replace' if args.replace else 'Upload'} {store.short_name(systems[i])}") + ui.dim(f"  {s3.access(True)}  {folder} → {s3.location()}/{bucket}/"))
    if args.replace:
        return replace_command(args, folder, systems[i])
    try:
        print("☁️  Listing what's already there...")
        existing = inventory.files(bucket + "/")
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    new, changed, same = plan_rom_upload(folder, bucket, existing)
    print(f"\n💿 New: {ui.bold(str(len(new)))} ({ui.human_size(sum(f[2] for f in new))})")
    print(f"♻️  Different size, would overwrite: {ui.bold(str(len(changed)))} ({ui.human_size(sum(f[2] for f in changed))})")
    print(f"⚡ Already there: {len(same)}")
    todo = new + changed
    if not todo:
        print(ui.green("Nothing to upload ✨"))
        return 0
    ui.print_head(changed, 10, lambda f: f"overwrite {f[0]} {ui.dim(ui.human_size(f[2]))}", indent=5, paint=ui.yellow)
    if args.dry_run:
        print(ui.yellow("\n🧪 Dry run — nothing uploaded"))
        for key, _, size in new[:20]:
            print(f"  {key} {ui.dim(ui.human_size(size))}")
        if len(new) > 20:
            print(ui.dim(f"  … and {len(new) - 20} more"))
        return 0
    question = f"☁️  Upload {len(todo)} file(s) to {s3.location()}/{bucket}/" + (f", overwriting {len(changed)}" if changed else "") + "?"
    if ui.ASSUME_YES:
        print(f"{question} (--yes)")
    else:
        if not ui.has_terminal():
            ui.fail("Pass --yes to upload without a terminal to confirm on", 2)
        if not ui.confirm(question):
            print(ui.yellow("👋 Cancelled."))
            return 0
    failed = run_uploads(todo)
    print(ui.green("\n🎉 Done!") if not failed else ui.red(f"\n⚠️  Done with {failed} failure(s)"))
    if len(todo) > failed:
        scrape_uploaded(bucket)
    return 1 if failed else 0


def move_references(bucket, renames, same_bytes=False):
    """Move what names each renamed ROM ((old, new) paths in the storage folder bucket, moved at once, so chains and
    swaps work) onto its new name: its tags, metadata entry, card picks, collections and surprise history, scraped
    media and scrape state (its manual match moved, the rest forgotten, unless same_bytes says the files only changed
    name: then their hashes and not-offered media move too). A step that fails only warns: the files are
    already moved."""
    from . import bbs, names, scrape_state, tags
    keys = {f"{bucket}/{old}": f"{bucket}/{new}" for old, new in renames}
    stem = lambda p: os.path.splitext(p)[0]  # noqa: E731

    def metadata():
        meta = scrape_plan.load_metadata(bucket, fresh=True)
        moved = {new: meta.pop(old) for old, new in renames if old in meta}
        if moved:
            s3.put_text(scrape_plan.metadata_key(bucket), scrape_plan.dump_json({**meta, **moved}))
            names.reset()  # names loaded earlier in the run still have the old paths

    def media():
        """Media are named after the ROM's stem: a stem another ROM still uses (or one a ROM already has) stays put."""
        others = {stem(k[len(bucket) + 1:]) for k in inventory.files(bucket + "/", sizes=False) if k not in keys.values()}
        stems = {stem(old): stem(new) for old, new in renames}
        stems = {a: b for a, b in stems.items() if a != b and a not in others and b not in others}
        prefix, moves = f"{scrape_plan.SCRAPES}/{bucket}/", []
        for key in inventory.files(prefix, sizes=False):
            entry = scrape_plan.media_entry(key)
            if entry and entry[0] in stems:
                moves.append((key, f"{prefix}{entry[1]}/{stems[entry[0]]}{os.path.splitext(key)[1]}"))
        if moves and s3.move_keys(moves):
            ui.warn("Some scraped media weren't moved with their ROMs; `sync-roms refresh` scrapes them again")

    for what, step in (("tags", lambda: tags.retarget_many(keys)), ("metadata", metadata),
                       ("card picks, collections and surprise history",
                        lambda: bbs.move_references({old: (new, names.title(new)) for old, new in keys.items()})),
                       ("scraped media", media),
                       ("scrape state", lambda: scrape_state.move_roms(bucket, renames, same_bytes))):
        try:
            step()
        except (*s3.ERRORS, ValueError) as e:
            ui.warn(f"Couldn't move the {what} of the renamed ROMs ({e}); they still name the old file names")


def replace_command(args, folder, system):
    """Make a storage folder match a local one: move renamed files, upload new and changed ones, and delete the rest
    that you pick."""
    bucket = system["bucket"]
    local = local_roms(folder, bucket)
    md5 = functools.lru_cache(maxsize=None)(lambda p: diff.file_md5(os.path.join(folder, *p.split("/"))))  # each file hashed once
    on_samples = set()  # storage paths of big bucket files matched on samples

    def same(p, r):
        if not diff.same_bytes(os.path.join(folder, *p.split("/")), f"{bucket}/{r}", local[p]):
            return False
        if diff.sampled(local[p]):
            on_samples.add(r)
        return True

    try:
        print("☁️  Listing what's already there...")
        remote = inventory.etags(bucket + "/")
        print("🔍 Matching files by content...")
        renames, new, changed, only_bucket = diff.plan_replace(
            local, remote, lambda p: diff.local_fingerprint(os.path.join(folder, *p.split("/"))),
            lambda p, size, etag: diff.bucket_fingerprint(f"{bucket}/{p}", size, etag),
            lambda p, etag: "-" not in etag and md5(p) != etag.strip('"'), md5,
            same)
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    print(f"\n💿 New: {ui.bold(str(len(new)))} ({ui.human_size(sum(local[p] for p in new))})")
    print(f"♻️  Different content, would overwrite: {ui.bold(str(len(changed)))} ({ui.human_size(sum(local[p] for p in changed))})")
    print(f"🚚 Renamed, would move in storage: {ui.bold(str(len(renames)))}")
    print(f"🗑️  Only in storage, not renames: {ui.bold(str(len(only_bucket)))} ({ui.human_size(sum(remote[p][0] for p in only_bucket))})")
    for old, newname in renames if args.dry_run else renames[:10]:
        print(ui.dim(f"     {old} → {newname}") + (ui.yellow("  (matched on samples)") if old in on_samples else ""))
    if len(renames) > 10 and not args.dry_run:
        print(ui.dim(f"     … and {len(renames) - 10} more"))
    ui.print_head(changed, 10, lambda p: f"overwrite {bucket}/{p} {ui.dim(ui.human_size(local[p]))}", indent=5, paint=ui.yellow)
    if args.dry_run:
        print(ui.yellow("\n🧪 Dry run — nothing changed"))
        for p in new[:20]:
            print(f"  {bucket}/{p} {ui.dim(ui.human_size(local[p]))}")
        if len(new) > 20:
            print(ui.dim(f"  … and {len(new) - 20} more"))
        for p in only_bucket[:20]:
            print(ui.red(f"  would ask about deleting {bucket}/{p} ") + ui.dim(ui.human_size(remote[p][0])))
        if len(only_bucket) > 20:
            print(ui.dim(f"  … and {len(only_bucket) - 20} more"))
        return 0
    delete = []
    if only_bucket:
        picked = picker.filter_list(f"🗑️  Delete from {s3.location()}/{bucket}/ (they match no local file) — tick to delete",
                             only_bucket, multi=True, initial=[False] * len(only_bucket),
                             extras=[[(ui.human_size(remote[p][0]), "dim")] for p in only_bucket],
                             hint="/ filter · j/k move · Space toggle · a toggle all shown · Enter done",
                             **previews.game_pane([f"{bucket}/{p}" for p in only_bucket]))
        delete = [f"{bucket}/{p}" for p, on in zip(only_bucket, picked) if on]
    uploads = [(f"{bucket}/{p}", os.path.join(folder, *p.split("/")), local[p]) for p in new + changed]
    if not (renames or uploads or delete):
        print(ui.green("\nNothing to do ✨"))
        return 0
    print(f"\nThis will move {len(renames)}, upload {len(uploads)} ({len(changed)} overwriting), "
          f"delete {len(delete)} and keep {len(only_bucket) - len(delete)} in {s3.location()}/{bucket}/")
    if not ui.confirm("☁️  Go ahead?", default=False):
        print(ui.yellow("👋 Cancelled."))
        return 0
    moved = []
    failed = s3.move_keys([(f"{bucket}/{old}", f"{bucket}/{n}") for old, n in renames], moved) if renames else 0
    if moved:
        move_references(bucket, [(old[len(bucket) + 1:], n[len(bucket) + 1:]) for old, n in moved],
                         same_bytes=True)
    failed += run_uploads(uploads) if uploads else 0
    if delete and failed:
        print(ui.yellow(f"\n⚠️  {failed} failure(s) above, so nothing was deleted; run it again once they are sorted"))
    elif delete:
        errors = s3.delete_keys(delete)
        failed += len(errors)
        for e in errors:
            print(ui.red(f"  ❌ {e.get('Key')}: {e.get('Message')}"))
    print(ui.green("\n🎉 Done!") if not failed else ui.red(f"\n⚠️  Done with {failed} failure(s)"))
    if uploads and failed < len(uploads):
        scrape_uploaded(bucket)
    return 1 if failed else 0
