"""`exo import [TORRENT]`: bring storage in line with a stored eXo torrent. The files storage lacks (or holds at another
size) are downloaded with aria2c into a local staging folder in batches that fit the disk; each batch's game zips go to
the system's folder (with their DOSBox Pure configs, or their `games.json` entries for eXoScummVM) and its other files to
`os/exo/<stem>/`, and the manifest is written after each. The staging folder keeps what an interrupted or failed run
downloaded, for the next run to resume; a file goes from it once uploaded. Then the files the torrent dropped are deleted,
a renamed game's references carried to its new zip and a dropped game's removed. A rerun right after has nothing to do."""
import contextlib
import json
import os
import shutil

from . import (dosbox_conf, drivers, exo_download, exo_import, exo_plan, exo_refs, exo_tags, exo_torrent, external, ignore,
               inventory, picker, s3, scummvm_detect, scummvm_games, scummvm_unpack, shared, ui, upload)

TAG_PACKS = ("eXoDOS", "eXoScummVM")  # the packs `exo tags` reads


def import_command(args):
    return run(exo_torrent.resolve(args.torrent), dry_run=args.dry_run)


def _reads(torrent):
    """(metadata rel, images rel) of the pack files import reads, None for each the pack has none of."""
    if torrent.pack == "eXoScummVM":
        return "/".join(exo_import.SCUMMVM_METADATA), "/".join(exo_import.SCUMMVM_IMAGES)
    kind = exo_import.PACKS.get(torrent.pack)
    if kind is None:
        return None, None
    meta = exo_import.EXO_META.get(kind.kind)
    return kind.metadata, "/".join(meta.images) if meta else None


def _needs_metadata(torrent):
    """Whether importing the pack's games reads its metadata zip (configs, or ScummVM's index)."""
    kind = exo_import.PACKS.get(torrent.pack)
    return torrent.pack == "eXoScummVM" or bool(kind and kind.conf_prefix)


def _lenient(text):
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _dump(data):
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def _save_manifest(torrent, old, deleted=frozenset()):
    """Write os/exo/<stem>/manifest.json from a fresh listing; False (after a warning) when storage refused."""
    key = exo_torrent.archive_prefix(torrent) + "manifest.json"
    try:
        new = exo_plan.manifest_after(torrent, exo_plan.storage(torrent, old), old, deleted)
        shared.update(key, _lenient, {}, lambda _: new, _dump)
    except s3.ERRORS as e:
        ui.warn(f"Couldn't write {key}: {e}")
        return False
    return True


class _Paths:
    """Local paths of the pack files import reads: the staged copy when the batch downloaded it, else storage's (read
    in place from a folder, downloaded once per run from a bucket)."""

    def __init__(self, torrent, root, stack):
        self.torrent, self.root, self.stack, self.cache = torrent, root, stack, {}

    def get(self, rel, staged=()):
        if rel is None:
            return None
        if rel in staged:
            return os.path.join(self.root, *rel.split("/"))
        key = exo_torrent.archive_prefix(self.torrent) + rel
        if key not in self.cache:
            if key not in inventory.files(key.rsplit("/", 1)[0] + "/") and not inventory.uncached([key]):
                return None  # not in storage: a later batch may upload it
            self.cache[key] = self.stack.enter_context(scummvm_unpack.source(key))
        return self.cache[key]


def upload_files(torrent, root, rels):
    """Upload the archive files among rels (staged under root, the pack's top folder) to os/exo/<stem>/; failures."""
    prefix = exo_torrent.archive_prefix(torrent)
    jobs = []
    for rel in rels:
        key = exo_torrent.storage_key(torrent, rel)
        if key and key.startswith(prefix):
            path = os.path.join(root, *rel.split("/"))
            jobs.append((key, path, os.path.getsize(path)))
    return upload.run_uploads(jobs) if jobs else 0


def _confirm_renames(renames):
    """The renames the user keeps (all with --yes), None when the list is left with Esc."""
    labels = [f"{old.rsplit('/', 1)[-1]} → {new.rsplit('/', 1)[-1]}" for old, new in renames]
    if ui.ASSUME_YES:
        return list(renames)
    if not ui.has_terminal():
        ui.fail("Pass --yes to import without a terminal to confirm on", 2)
    states = picker.filter_list("Games eXo renamed: keep their tags, collections and scrapes on the new zip",
                                labels, multi=True, initial=[True] * len(labels))
    if states is None:
        return None
    return [r for r, on in zip(renames, states) if on]


def _conf_names(torrent, p, ignored):
    """The zip names whose configs are converted: the games downloaded, or every game when the metadata zip is."""
    kind = exo_import.PACKS.get(torrent.pack)
    if not kind or not kind.conf_prefix:
        return []
    if not any(f[1] == kind.metadata for f in p.files):
        return [g[1].rsplit("/", 1)[-1] for g in p.games]
    return [rel.rsplit("/", 1)[-1] for _, rel, _ in torrent.files
            if exo_torrent.game_zip(torrent.pack, rel) and exo_torrent.storage_key(torrent, rel) not in ignored]


def _size(items):
    return ui.human_size(sum(f[2] for f in items))


def _report(torrent, p, renames, conf_names, collisions):
    print(ui.bold(f"💾 {torrent.stem} import") + ui.dim(f"  {torrent.name} → {s3.location()}"))
    print(f"\n💿 Game zips to download: {ui.bold(str(len(p.games)))} ({_size(p.games)})")
    print(f"📄 Other files to download: {ui.bold(str(len(p.files)))} ({_size(p.files)})")
    changed = [f for f in p.games + p.files if f[3] in p.changed]
    print(f"♻️  Different size, would overwrite: {ui.bold(str(len(changed)))} ({_size(changed)})")
    ui.print_head(changed, 10, lambda f: f"overwrite {f[3]} {ui.dim(ui.human_size(f[2]))}", indent=5, paint=ui.yellow)
    print(f"🗑️  Dropped by the torrent, would delete: {ui.bold(str(len(p.deletions)))}")
    ui.print_head(p.deletions, 10, lambda k: f"delete {k}", indent=5, paint=ui.yellow)
    if renames:
        print(f"🔀 Renamed by eXo: {ui.bold(str(len(renames)))}")
        ui.print_head(renames, 10, lambda r: f"{r[0]} → {r[1].rsplit('/', 1)[-1]}", indent=5)
    if conf_names:
        print(f"⚙️  Configs to convert and check: {ui.bold(str(len(conf_names)))}")
    for first, later in collisions:
        ui.warn(f"{first} and {later} are both {exo_torrent.storage_key(torrent, first)}: only the first is imported")


def run(torrent, *, dry_run=False, offer_tags=True):
    """Import the torrent's gaps into storage, then delete what it dropped (see the module). Returns the exit code."""
    try:
        return _run(torrent, dry_run, offer_tags)
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)


def _run(torrent, dry_run, offer_tags):
    listing, manifest, others = exo_plan.load_state(torrent)
    ignored = ignore.keys()
    p = exo_plan.plan(torrent, listing, manifest, others, ignored)
    conf_names = _conf_names(torrent, p, ignored)
    _report(torrent, p, p.renames, conf_names, exo_plan.collisions(torrent))
    if not p.games and not p.files and not p.deletions:
        if not dry_run:
            if exo_plan.manifest_after(torrent, listing, manifest, set()) != manifest and drivers.can_write():
                _save_manifest(torrent, manifest)  # a pack with no manifest yet adopts what storage holds
            shutil.rmtree(exo_download.staging(torrent.stem), ignore_errors=True)  # nothing left to resume
        print(ui.green("\nNothing to do ✨"))
        return 0
    if dry_run:
        print(ui.yellow("\n🧪 Dry run — nothing downloaded or written"))
        return 0
    _check(torrent, p, conf_names)
    renames = p.renames
    if renames:
        renames = _confirm_renames(renames)
        if renames is None:
            print(ui.yellow("👋 Cancelled."))
            return 0
    carried = {new for old, new in renames if old in ignored}
    if carried:  # the new zip of an ignored game is ignored too (exo_refs.carry writes that), so it isn't downloaded
        ignored = ignored | carried
        p = exo_plan.plan(torrent, listing, manifest, others, ignored)
        conf_names = _conf_names(torrent, p, ignored)
    return _apply(torrent, p, renames, conf_names, offer_tags)


def _check(torrent, p, conf_names):
    """Fail before any question when a tool or file the import needs is missing, or storage can't be written."""
    if (p.games or p.files) and not external.find_tool("aria2c"):
        ui.fail("aria2c isn't installed: run sync-roms install", 2)
    if torrent.pack == "eXoScummVM" and p.games and scummvm_detect.binary() is None:
        ui.fail(exo_import.NO_SCUMMVM, 2)
    meta_rel = _reads(torrent)[0]
    if _needs_metadata(torrent) and (p.games or conf_names) and meta_rel not in {rel for _, rel, _ in torrent.files}:
        ui.fail(f"{torrent.stem} has no {meta_rel}, which importing its games reads", 2)
    s3.check_root()
    if not drivers.can_write():
        ui.fail(f"Storage ({s3.location()}) can't be written", 3)


def _question(p, download):
    """The one question, worded from what the import will do."""
    parts = []
    if download:
        parts.append(f"download {len(download)} file(s) ({_size(download)}) and upload them to {s3.location()}"
                     + (f", overwriting {len(p.changed)}" if p.changed else ""))
    if p.deletions:
        parts.append(f"delete {len(p.deletions)} file(s) the torrent dropped" + ("" if download else f" from {s3.location()}"))
    text = ", and ".join(parts)
    return ("⬇️  " if download else "🗑️  ") + text[0].upper() + text[1:] + "?"


def _apply(torrent, p, renames, conf_names, offer_tags):
    download = sorted(p.games + p.files)
    meta_rel, images_rel = _reads(torrent)
    question = _question(p, download)
    if ui.ASSUME_YES:
        print(f"\n{question} (--yes)")
    else:
        if not ui.has_terminal():
            ui.fail("Pass --yes to import without a terminal to confirm on", 2)
        if not ui.confirm(f"\n{question}", default=True):
            print(ui.yellow("👋 Cancelled."))
            return 0
    staging = exo_download.staging(torrent.stem)
    held, resumed = exo_download.staged_files(torrent, download, staging)  # a staged file's bytes are free for it
    try:
        batches = exo_download.batches(download, exo_download.free_space(staging) + held,
                                       first={meta_rel, images_rel} - {None}, staged=resumed)
    except ValueError as e:
        ui.fail(f"Not enough free space in {staging}: {e}", 3)
    root = os.path.join(staging, torrent.name)
    bucket = _bucket(torrent)
    failed, uploaded, conf_done, storage_error = 0, [], not conf_names, None
    with contextlib.ExitStack() as stack:
        paths = _Paths(torrent, root, stack)
        for n, batch in enumerate(batches, 1):
            print(ui.bold(f"\n📦 Batch {n} of {len(batches)}: {len(batch)} file(s), {_size(batch)}"))
            try:
                exo_download.fetch(torrent, batch, staging)
                rels = [f[1] for f in batch]
                failed += upload_files(torrent, root, rels)
                if bucket:
                    names = [f[1].rsplit("/", 1)[-1] for f in batch if exo_torrent.game_zip(torrent.pack, f[1])]
                    result, conf_done = _import_games(torrent, root, paths, rels, names, conf_names, conf_done)
                    if result:
                        failed += result.failed
                        uploaded += [k for k in result.uploaded if k.startswith(bucket + "/")]
                size_of = exo_plan.held(exo_plan.storage(torrent))
                exo_download.remove_staged(torrent, [f[1] for f in batch if size_of(f[3]) == f[2]], staging)
            except RuntimeError as e:
                ui.failure(ui.red(f"❌ Download failed: {e}"))
                failed += 1
                break
            except s3.ERRORS as e:
                storage_error = e
                break
            finally:  # an interrupted run still records what it uploaded, and keeps the rest staged to resume
                if not _save_manifest(torrent, p.manifest):
                    failed += 1
    if not failed and storage_error is None:
        shutil.rmtree(staging, ignore_errors=True)
    if storage_error is not None:
        ui.fail(f"{storage_error}", 3)
    if failed:
        print(ui.red(f"\n⚠️  {failed} failure(s)"))
        if p.deletions:
            print(ui.yellow(f"🗑️  Nothing deleted: a rerun downloads what's left, then deletes the {len(p.deletions)} "
                            "file(s) the torrent dropped"))
    else:
        failed += _finish(torrent, p, renames)
        print(ui.green("\n🎉 Done!") if not failed else ui.red(f"\n⚠️  Done with {failed} failure(s)"))
    if uploaded:
        with contextlib.ExitStack() as stack:
            images = _Paths(torrent, root, stack).get(images_rel)
            exo_import.offer_scrape(exo_import.pack_at(torrent.pack, root, None, images), uploaded)
        if offer_tags and torrent.pack in TAG_PACKS and ui.confirm("Suggest tags from eXo's metadata now?", default=True):
            exo_tags.run([torrent])
    return 1 if failed else 0


def _bucket(torrent):
    return exo_torrent.GAME_BUCKETS.get(torrent.pack)


def _import_games(torrent, root, paths, rels, names, conf_names, conf_done):
    """Import the batch's staged game zips (names), and convert the configs of conf_names in the first batch that can
    read the metadata zip. Returns (BatchResult or None when there was nothing to do, whether the configs are done)."""
    needs = _needs_metadata(torrent)
    meta_rel = _reads(torrent)[0]
    metadata = paths.get(meta_rel, rels) if needs and (names or not conf_done) else None
    confs = conf_names if not conf_done and metadata is not None else []
    if needs and names and metadata is None:
        ui.warn(f"No {meta_rel} staged or in storage: {len(names)} game zip(s) not imported")
        return exo_import.BatchResult([], len(names), {}), conf_done
    if not names and not confs:
        return None, conf_done
    pack = exo_import.pack_at(torrent.pack, root, metadata, None)
    if torrent.pack == "eXoScummVM":
        result = exo_import.scummvm_batch(pack, names)
    else:
        result = exo_import.import_batch(pack, names, confs)
    _print_batch(result)
    return result, conf_done or bool(confs)


def _print_batch(result):
    report = result.report
    for kind, items in (report.get("convert") or {}).items():
        if kind != "subst" and items:
            ui.print_head(items, 10, lambda r, k=kind: f"{k}: {r[0]}" + (f"  {ui.dim(r[1])}" if r[1] else ""), indent=5,
                          paint=ui.yellow if kind == "skipped" else str)
    for kind, items in (report.get("kinds") or {}).items():
        if items and kind != "picked":
            ui.print_head(items, 10, lambda n, k=kind: f"{k}: {n}", indent=5, paint=ui.yellow)


def _finish(torrent, p, renames):
    """Carry the confirmed renames, delete what the torrent dropped and drop the dropped games' references; failures."""
    bucket = _bucket(torrent)
    name = lambda k: k.rsplit("/", 1)[-1]  # noqa: E731
    size_of = exo_plan.held(exo_plan.storage(torrent, p.manifest))
    planned = {g[3] for g in p.games}
    lost = [r for r in renames if r[1] in planned and size_of(r[1]) is None]  # e.g. an eXoScummVM zip that can't be read
    for old, new in lost:
        ui.warn(f"{name(new)} wasn't uploaded: {old} is kept, and its tags, collections and scrapes stay on it")
    renames = [r for r in renames if r not in lost]
    deletions = [k for k in p.deletions if k not in {old for old, _ in lost}]
    if renames:
        exo_refs.carry(bucket, [(name(old), name(new)) for old, new in renames])
    if not deletions:
        return 0
    games = [k for k in deletions if bucket and k.startswith(bucket + "/")]
    keys = list(deletions)
    kind = exo_import.PACKS.get(torrent.pack)
    if kind and kind.conf_prefix and games:
        held = inventory.files(kind.conf_prefix)
        keys += [c for k in games if (c := dosbox_conf.conf_key(k)) in held]
    print(f"\n🗑️  Deleting {len(keys)} file(s) the torrent dropped")
    deleted = []
    errors = s3.delete_keys(keys, deleted)
    for e in errors:
        ui.warn(f"Couldn't delete {e.get('Key')}: {e.get('Message')}")
    gone = set(deleted)
    dropped = [k for k in games if k in gone]
    if torrent.pack == "eXoScummVM" and dropped:
        scummvm_games.remove([name(k) for k in dropped])
    renamed = {old for old, _ in renames}
    if [k for k in dropped if k not in renamed]:
        exo_refs.drop(bucket, [name(k) for k in dropped if k not in renamed])
    return len(errors) + (0 if _save_manifest(torrent, p.manifest, gone) else 1)
