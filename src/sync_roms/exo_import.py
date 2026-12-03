"""`exo import`: put an eXoDOS pack's game zips in storage's `dos/` and their converted DOSBox Pure `.conf` files in
`os/dosbox/conf/`, an eXoWin3x pack's in `windows3x/` and `os/dosbox/conf/windows3x/`, an eXoAppleIIGS pack's zips
(no configs) in `apple2gs/`, or an eXoScummVM pack's zips in `scummvm/` and each game's version and id in
`os/scummvm/games.json`. The pack is only read."""
import os
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

from . import dosbox_conf, drivers, exo_conf, ignore, inventory, runtime, s3, scummvm_detect, scummvm_exo_meta, scummvm_games, scummvm_pick, store, ui, upload

BUCKET = "dos"
DOS = "eXo/eXoDOS/!dos/"  # each game's folder in the metadata zip
SCUMMVM_GAMES = ("eXo", "eXoScummVM")
SCUMMVM_METADATA = ("eXo", "util", "utilSVM.zip")
SCUMMVM_IMAGES = ("Content", "XOScummVMMetadata.zip")  # LaunchBox XML and pictures: eXo's metadata for what ScreenScraper misses
SCUMMVM_INDEX = "scummvm.txt"  # in the metadata zip: `name;id;exe` per game
NO_SCUMMVM = "ScummVM isn't installed: brew install --cask scummvm-app"


class PackKind(NamedTuple):
    kind: str
    bucket: str  # the storage folder of the zips
    games_dir: str  # the zips' folder in the pack, under its root
    metadata: str  # the metadata zip, under the root
    meta_dir: str  # each game's folder in the metadata zip ("" when it has none)
    conf_prefix: str | None  # where the converted configs go in storage; None: the pack has no configs


PACKS = {
    "eXoDOS": PackKind("dos", "dos", "eXo/eXoDOS", "Content/!DOSmetadata.zip", DOS, dosbox_conf.PREFIXES["dos"]),
    "eXoWin3x": PackKind("windows3x", "windows3x", "eXo/eXoWin3x", "Content/!Win3Xmetadata.zip", "eXo/eXoWin3x/!win3x/",
                         dosbox_conf.PREFIXES["windows3x"]),
    "eXoWin9x": PackKind("windows9x", "windows9x", "eXo/eXoWin9x", "Content/!Win9Xmetadata.zip", "", None),
    "eXoAppleIIGS": PackKind("apple2gs", "apple2gs", "eXo/eXoAppleIIGS", "Content/!AppleIIGSmetadata.zip", "", None),
}


class ExoMeta(NamedTuple):
    images: tuple[str, ...]  # the LaunchBox XML and pictures zip, under the pack's root
    xmls: tuple[str, ...]  # its LaunchBox XML members
    folders: tuple[str, ...]  # its picture folders, best first


EXO_META = {  # what `scummvm_exo_meta.fill` reads, per pack kind (names as in the real zips)
    "windows3x": ExoMeta(("Content", "XOWin3xMetadata.zip"), ("xml/Windows 3x.xml",),
                         ("Images/Windows 3x/Box - Front/", "Images/Windows 3x/Screenshot - Game Title/")),
    "windows9x": ExoMeta(("Content", "XOWin9xMetadata.zip"), ("xml/Windows 9x.xml",),
                         ("Images/Windows 9x/Box - Front/", "Images/Windows 9x/Screenshot - Game Title/")),
    "apple2gs": ExoMeta(("Content", "XOAppleIIGSMetadata.zip"), ("xml/all/Apple IIGS.xml",),
                        ("Images/Apple IIGS/Box - Front/", "Images/Apple IIGS/Screenshot - Game Title/")),
}


class Pack(NamedTuple):
    kind: str  # "dos", "scummvm", "windows3x" or "apple2gs"
    games: str  # the folder of the game zips
    metadata: str  # the zip holding each game's !dos folder (dos, windows3x), or utilSVM.zip with scummvm.txt (scummvm)
    images: str | None = None  # Content/XO<...>Metadata.zip (scummvm, windows3x, apple2gs), when the pack has it
    bucket: str = BUCKET
    meta_dir: str = DOS
    conf_prefix: str | None = dosbox_conf.PREFIX


class BatchResult(NamedTuple):
    uploaded: list[str]  # storage keys (zips and configs) now in storage
    failed: int
    report: dict


def pack_at(pack_name, root, metadata, images):
    """The Pack of a game pack (a `GAME_BUCKETS` key) over a staged root: its games folder under root, its metadata and
    images at the given paths (a staged copy or storage's; None when the pack needs none)."""
    if pack_name == "eXoScummVM":
        return Pack("scummvm", os.path.join(root, *SCUMMVM_GAMES), metadata, images)
    if pack_name not in PACKS:
        raise ValueError(f"{pack_name} isn't a game pack")
    k = PACKS[pack_name]
    return Pack(k.kind, os.path.join(root, *k.games_dir.split("/")), metadata, images, k.bucket, k.meta_dir, k.conf_prefix)


def find_pack(path):
    """The Pack at an eXoDOS, eXoWin3x, eXoAppleIIGS or eXoScummVM root, or a failure naming what isn't there."""
    root = os.path.abspath(os.path.expanduser(path))
    svm_games, svm_metadata = os.path.join(root, *SCUMMVM_GAMES), os.path.join(root, *SCUMMVM_METADATA)
    for name, k in PACKS.items():
        games, metadata = os.path.join(root, *k.games_dir.split("/")), os.path.join(root, *k.metadata.split("/"))
        if os.path.isdir(games):
            if not os.path.isfile(metadata):
                ui.fail(f"{root} isn't an {name} pack: no {k.metadata}", 2)
            images = os.path.join(root, *EXO_META[k.kind].images) if k.kind in EXO_META else None
            return Pack(k.kind, games, metadata, images if images and os.path.isfile(images) else None,
                        k.bucket, k.meta_dir, k.conf_prefix)
    if os.path.isdir(svm_games) and os.path.isfile(svm_metadata):
        images = os.path.join(root, *SCUMMVM_IMAGES)
        return Pack("scummvm", svm_games, svm_metadata, images if os.path.isfile(images) else None)
    ui.fail(f"{root} isn't an eXo pack: no " + ", nor ".join(f"{k.games_dir} with {k.metadata} ({name})" for name, k in PACKS.items())
            + f", nor {'/'.join(SCUMMVM_GAMES)} with {'/'.join(SCUMMVM_METADATA)} (eXoScummVM)", 2)


def _dos_files(pack):
    """{short: [file names directly in its game folder of the metadata zip]}."""
    folders = {}
    with zipfile.ZipFile(pack.metadata) as z:
        for name in z.namelist():
            parts = name[len(pack.meta_dir):].split("/") if name.startswith(pack.meta_dir) else []
            if len(parts) == 2 and parts[1]:
                folders.setdefault(parts[0], []).append(parts[1])
    return folders


def pairs(pack, names=None):
    """{zip file name: its !dos folder, or None}: a folder holding `<zip stem>.bat` is the zip's. Only the zips at the
    top of eXo/eXoDOS/ (not eXoDOS's own installed games or folders), and not those in ignored.json. A pack with no
    configs pairs nothing. names: pair exactly those zip names instead of scanning pack.games (ignored ones still
    left out)."""
    by_bat = {}
    for short, files in sorted(_dos_files(pack).items() if pack.conf_prefix else ()):
        for name in files:
            if name.lower().endswith(".bat"):
                by_bat.setdefault(name[:-4], short)
    if names is None:
        with os.scandir(pack.games) as entries:
            names = [e.name for e in entries if e.is_file() and e.name.lower().endswith(".zip")]
    zips = sorted(n for n in names if not ignore.is_ignored(f"{pack.bucket}/{n}"))
    return {name: by_bat.get(os.path.splitext(name)[0]) for name in zips}


def convert_all(pack, pairs):
    """({conf key: text}, {kind: [(zip name, reason or "")]}) for the "subst", "approximate", "skipped" and "no conf"
    games: each paired zip's dosbox.conf converted."""
    confs, report = {}, {"subst": [], "approximate": [], "skipped": [], "no conf": []}
    if pack.conf_prefix is None:
        return confs, {}
    done = 0
    bar = ui.ProgressBar(len(pairs), lambda: done / max(len(pairs), 1), glyph="⚙", unit="configs")
    try:
        with zipfile.ZipFile(pack.metadata) as z:
            names = set(z.namelist())
            for done, (name, short) in enumerate(pairs.items(), 1):
                member = f"{pack.meta_dir}{short}/dosbox.conf"
                if short is None or member not in names:
                    report["no conf"].append((name, ""))
                else:
                    result = exo_conf.convert(short, z.read(member).decode("latin-1"), pack=os.path.basename(pack.games))
                    if result.kind != "clean":
                        report.setdefault(result.kind, []).append((name, result.reason or ""))
                    if result.text is not None:
                        confs[dosbox_conf.conf_key(f"{pack.bucket}/{name}")] = result.text
                bar.draw(done)
    finally:
        bar.clear()
    return confs, report


def conf_bytes(text):
    """A converted conf as written to storage: latin-1, as its source was read, so every byte survives."""
    return text.encode("latin-1")


def plan(pack, pairs, confs):
    """The paired zips as upload plans them (new, changed by size, same) and the conf keys whose storage bytes are
    missing or differ. Only the zips of pairs are planned, never the other files under eXo/eXoDOS/."""
    planned = upload.plan_rom_upload(pack.games, pack.bucket, inventory.files(pack.bucket + "/")) if pairs else ([], [], [])
    zips = {os.path.join(pack.games, name) for name in pairs}  # by local path: the key may be storage's own spelling
    new, changed, same = ([job for job in jobs if job[1] in zips] for jobs in planned)
    listed = inventory.files(pack.conf_prefix) if confs else {}
    stored = sorted(k for k in confs if k in listed)
    with ThreadPoolExecutor(runtime.WORKERS) as ex:  # bytes, not text: a storage folder's text reads turn CRLF into LF
        data = dict(zip(stored, ex.map(s3.get_bytes, stored)))
    return {"zips_new": new, "zips_changed": changed, "zips_same": same,
            "confs": sorted(k for k, text in confs.items() if data.get(k) != conf_bytes(text))}


def _unpack(z, members, version, dest):
    """Write the members (under `<top>/<version>/`) of the open zip into dest, as paths relative to the version."""
    for name in members:
        rel = name.partition("/")[2][len(version) + 1:].split("/")
        if ".." in rel or not all(rel):
            continue
        path = os.path.join(dest, *rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with z.open(name) as src, open(path, "wb") as out:
            while chunk := src.read(1 << 20):
                out.write(chunk)


def _folders(names):
    """{folder path under the top folder: file names directly in it}, with every parent folder present."""
    folders = {}
    for name in names:
        parts = name.split("/")
        if name.endswith("/") or len(parts) < 3:
            continue
        for i in range(2, len(parts)):
            folders.setdefault("/".join(parts[1:i]), set())
        folders["/".join(parts[1:-1])].add(parts[-1])
    return folders


def scummvm_entries(pack, zips, exe):
    """({zip name: {"version", "id", "size"}}, {kind: [zip names]}) for the zips: the version to unpack, and the id
    ScummVM (`exe`) detects in it, else eXo's own. Kinds: "ambiguous" and "exo" (an entry is made), "none" and
    "no version" (none is), "bad zip" (a zip that can't be read: none is, and it isn't uploaded), and "picked"
    ("<zip>: <version>" of the zips with several versions). Each version is unpacked in a folder of its own, removed after."""
    with zipfile.ZipFile(pack.metadata) as z:
        index = scummvm_pick.parse_index(z.read(SCUMMVM_INDEX).decode("utf-8", "replace"))
    entries, report = {}, {"ambiguous": [], "exo": [], "none": [], "no version": [], "bad zip": [], "picked": []}
    done = 0
    bar = ui.ProgressBar(len(zips), lambda: done / max(len(zips), 1), glyph="🔍", unit="games")
    try:
        for done, name in enumerate(zips, 1):
            try:
                with zipfile.ZipFile(os.path.join(pack.games, name)) as z:
                    names = z.namelist()
                    folders = _folders(names)
                    version = scummvm_pick.pick_version(folders)
                    if version is None:
                        report["no version"].append(name)
                        bar.draw(done)
                        continue
                    if sum(1 for f in folders if "/" not in f and f != scummvm_pick.OTHER_LANGUAGES) > 1:
                        report["picked"].append(f"{name}: {version}")
                    members = scummvm_pick.version_entries(names, version)
                    with tempfile.TemporaryDirectory() as tmp:
                        _unpack(z, members, version, tmp)
                        detected = scummvm_detect.detect(tmp, exe)
                    exo = scummvm_pick.exo_id(index, version.rsplit("/", 1)[-1], os.path.splitext(name)[0])
                    game_id, how = scummvm_detect.choose(detected, exo)
                    if game_id is None:
                        report["none"].append(name)
                    else:
                        if how != "detected":
                            report[how].append(name)
                        size = sum(z.getinfo(m).file_size for m in members)
                        entries[name] = {"version": version, "id": game_id, "size": size}
            except (OSError, zipfile.BadZipFile) as e:
                report["bad zip"].append(name)
                bar.say(ui.yellow(f"⚠️  Can't read {name}: {e}"))
            bar.draw(done)
    finally:
        bar.clear()
    return entries, report


def scummvm_zips(pack):
    with os.scandir(pack.games) as found:
        return sorted(e.name for e in found if e.is_file() and e.name.lower().endswith(".zip")
                      and not ignore.is_ignored(f"{scummvm_games.BUCKET}/{e.name}"))


def _exo_fill(pack, zips):
    """eXo's own metadata and covers for the games ScreenScraper missed (after a scrape)."""
    if not pack.images:
        names = EXO_META[pack.kind].images if pack.kind in EXO_META else SCUMMVM_IMAGES
        print(ui.dim(f"No {'/'.join(names)} in the pack: eXo's own metadata isn't filled in"))
        return
    try:
        if pack.kind in EXO_META:
            meta = EXO_META[pack.kind]
            count = scummvm_exo_meta.fill(pack, zips, False, meta.xmls, meta.folders, system=pack.bucket)
        else:
            count = scummvm_exo_meta.fill(pack, zips, False)
    except (s3.ERRORS, OSError, ValueError, zipfile.BadZipFile) as e:
        print(ui.yellow(f"⚠️  eXo's metadata wasn't filled in: {e}"))
        return
    print(f"📝 Filled {count} game(s) from eXo's metadata" if count else ui.dim("No game needed eXo's metadata"))


def _scummvm_commit(pack, jobs, changed, entries):
    """Upload the zip jobs, then write the games.json entries of the zips storage really holds."""
    bucket = scummvm_games.BUCKET
    by_name = {os.path.basename(job[1]): job for job in jobs}
    failed = upload.run_uploads(jobs, quiet=False) if jobs else 0
    ok = dict(entries)
    listed = inventory.files(bucket + "/") if failed else {}
    if failed:  # only the zips storage really holds are written
        ok = {n: e for n, e in entries.items() if n not in by_name or listed.get(by_name[n][0]) == by_name[n][2]}
    if ok:
        try:
            scummvm_games.update(ok)
        except s3.ERRORS as e:
            ui.fail(f"Couldn't write {scummvm_games.KEY}: {e}", 3)
    uploaded = [j[0] for j in jobs if not failed or listed.get(j[0]) == j[2]]
    return BatchResult(uploaded, failed, {"entries": ok})


def _scummvm_plan(pack, names):
    """(new, changed, same) upload jobs of the named zips."""
    planned = upload.plan_rom_upload(pack.games, scummvm_games.BUCKET, inventory.files(scummvm_games.BUCKET + "/"))
    local = {os.path.join(pack.games, name) for name in names}
    return tuple([job for job in jobs if job[1] in local] for jobs in planned)


def scummvm_batch(pack, zip_names):
    """Detect only the named (staged) zips, upload them and write their games.json entries; no prompts."""
    exe = scummvm_detect.binary()
    if exe is None:
        ui.fail(NO_SCUMMVM, 2)
    try:
        s3.check_root()
        new, changed, _ = _scummvm_plan(pack, zip_names)
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    entries, report = scummvm_entries(pack, list(zip_names), exe)
    by_name = {os.path.basename(job[1]): job for job in new + changed}
    jobs = [by_name[n] for n in zip_names if n in by_name and n not in report["bad zip"]]
    result = _scummvm_commit(pack, jobs, changed, entries)
    return BatchResult(result.uploaded, result.failed, {**result.report, "kinds": report})


def offer_scrape(pack, keys):
    """Today's scrape question for the new games (storage keys), then eXo's own metadata for them (the pack's images
    may be a storage copy)."""
    bucket = pack.bucket
    names = [k.rsplit("/", 1)[-1] for k in keys]
    if pack.kind == "scummvm":
        question = "Scrape the new ScummVM games now? It looks each one up on ScreenScraper"
    else:
        system = next(x for x in store.repo_json("systems") if x["bucket"] == bucket)
        question = f"Scrape the new {store.short_name(system)} games now? It looks each one up on ScreenScraper, which takes hours for a whole pack"
    if ui.confirm(question, default=True):
        upload.scrape_uploaded(bucket)
        if pack.kind == "scummvm" or pack.kind in EXO_META:
            _exo_fill(pack, names)
    elif pack.kind == "scummvm":
        print(ui.dim("No scrape, so eXo's own metadata isn't filled in either"))


def scummvm_import(args, pack):
    bucket = scummvm_games.BUCKET
    print(ui.bold("💾 eXoScummVM import") + ui.dim(f"  {os.path.dirname(os.path.dirname(pack.games))} → {s3.location()}/{bucket}/"))
    zips = scummvm_zips(pack)
    try:
        s3.check_root()
        print("☁️  Listing what's already there...")
        new, changed, same = _scummvm_plan(pack, zips)
        known = scummvm_games.load()
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    by_name = {os.path.basename(job[1]): job for job in new + changed}
    detect = [n for n in zips if n in by_name or n not in known]
    print(f"\n💿 New zips: {ui.bold(str(len(new)))} ({ui.human_size(sum(f[2] for f in new))})")
    print(f"♻️  Different size, would overwrite: {ui.bold(str(len(changed)))} ({ui.human_size(sum(f[2] for f in changed))})")
    print(f"⚡ Already there: {len(same)}")
    print(f"🔍 Games to look up: {ui.bold(str(len(detect)))}")
    ui.print_head(changed, 10, lambda f: f"overwrite {f[0]} {ui.dim(ui.human_size(f[2]))}", indent=5, paint=ui.yellow)
    if not detect:
        print(ui.green("Nothing to upload ✨"))
        return 0
    if args.dry_run:
        print(ui.yellow("\n🧪 Dry run — nothing uploaded"))
        return 0
    exe = scummvm_detect.binary()
    if exe is None:
        ui.fail(NO_SCUMMVM, 2)
    entries, report = scummvm_entries(pack, detect, exe)
    print(f"\n🎯 Games with a version and id: {ui.bold(str(len(entries)))} of {len(detect)}")
    for kind, head in (("ambiguous", "several ids detected, took the first"), ("exo", "nothing detected, eXo's id"),
                       ("none", "uploaded, no id: sync skips it"), ("no version", "uploaded, no game files: sync skips it"),
                       ("bad zip", "can't be read: not uploaded")):
        if report[kind]:
            print(f"   {kind}: {len(report[kind])} ({head})")
            ui.print_head(report[kind], 20, lambda n, k=kind: f"{k}: {n}", indent=5, paint=ui.yellow)
    if report["picked"]:
        print(f"   versions picked: {len(report['picked'])}")
        ui.print_head(report["picked"], 20, str, indent=5)
    jobs = [by_name[n] for n in detect if n in by_name and n not in report["bad zip"]]
    try:
        s3.check_root()
    except FileNotFoundError as e:
        ui.fail(f"{e}", 3)
    if not drivers.can_write():
        ui.fail(f"Storage ({s3.location()}) can't be written", 3)
    question = (f"☁️  Upload {len(jobs)} zip(s) to {s3.location()}/{bucket}/ and write {len(entries)} game(s) to "
                f"{scummvm_games.KEY}" + (f", overwriting {len([j for j in jobs if j in changed])} zip(s)" if any(j in changed for j in jobs) else "") + "?")
    if ui.ASSUME_YES:
        print(f"{question} (--yes)")
    else:
        if not ui.has_terminal():
            ui.fail("Pass --yes to upload without a terminal to confirm on", 2)
        if not ui.confirm(question):
            print(ui.yellow("👋 Cancelled."))
            return 0
    result = _scummvm_commit(pack, jobs, changed, entries)
    failed = result.failed
    print(ui.green("\n🎉 Done!") if not failed else ui.red(f"\n⚠️  Done with {failed} failure(s)"))
    if jobs:
        offer_scrape(pack, [j[0] for j in jobs])
    return 1 if failed else 0


def _prepare(pack, zip_names, conf_names):
    """Convert the configs of conf_names and plan the zips of zip_names (None: every zip of the pack): the paired zips,
    the converted configs, the conversion report and the upload plan."""
    conf_pairs = pairs(pack, conf_names)
    zip_pairs = conf_pairs if zip_names == conf_names else pairs(pack, zip_names)
    confs, report = convert_all(pack, conf_pairs)
    s3.check_root()
    p = plan(pack, zip_pairs, confs)
    return {"paired": zip_pairs, "confs": confs, "convert": report, "plan": p}


def _commit(pack, prepared):
    """Upload the planned zips and the configs whose bytes differ; no prompts."""
    p, confs = prepared["plan"], prepared["confs"]
    with tempfile.TemporaryDirectory() as tmp:
        jobs = list(p["zips_new"] + p["zips_changed"])
        for n, key in enumerate(p["confs"]):
            path = os.path.join(tmp, f"{n}.conf")
            data = conf_bytes(confs[key])
            with open(path, "wb") as f:
                f.write(data)
            jobs.append((key, path, len(data)))
        failed = upload.run_uploads(jobs)
    listed = {}
    if failed:
        listed = {**inventory.files(pack.bucket + "/"), **(inventory.files(pack.conf_prefix) if pack.conf_prefix else {})}
    uploaded = [j[0] for j in jobs if not failed or listed.get(j[0]) == j[2]]
    return BatchResult(uploaded, failed, {
        "zips_new": len(p["zips_new"]), "zips_changed": len(p["zips_changed"]), "zips_same": len(p["zips_same"]),
        "confs": len(p["confs"]), "convert": prepared["convert"]})


def import_batch(pack, zip_names, conf_names):
    """Convert the configs of conf_names (none when the pack has no configs), plan and upload the staged zips of
    zip_names and the configs whose bytes differ; no prompts."""
    try:
        return _commit(pack, _prepare(pack, zip_names, conf_names if pack.conf_prefix else []))
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)


def import_command(args):
    pack = find_pack(args.path)
    if pack.kind == "scummvm":
        return scummvm_import(args, pack)
    bucket = pack.bucket
    system = next(x for x in store.repo_json("systems") if x["bucket"] == bucket)
    print(ui.bold(f"💾 {os.path.basename(pack.games)} import") + ui.dim(f"  {os.path.dirname(os.path.dirname(pack.games))} → {s3.location()}/{bucket}/"))
    try:
        print("☁️  Listing what's already there...")
        prepared = _prepare(pack, None, None)
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    paired, confs, report, p = prepared["paired"], prepared["confs"], prepared["convert"], prepared["plan"]
    new, changed = p["zips_new"], p["zips_changed"]
    if pack.conf_prefix:
        print(f"\n⚙️  Configs converted: {ui.bold(str(len(confs)))} of {len(paired)}"
              f"  ({len(report['subst'])} with subst, {len(report['approximate'])} approximate,"
              f" {len(report['skipped'])} skipped, {len(report['no conf'])} with no conf)")
    else:
        print()
    for kind in [k for k in report if k != "subst"]:  # an unknown kind is listed too
        ui.print_head(report[kind], 20, lambda r, k=kind: f"{k}: {r[0]}" + (f"  {ui.dim(r[1])}" if r[1] else ""), indent=5,
                      paint=ui.yellow if kind == "skipped" else str)
    print(f"💿 New zips: {ui.bold(str(len(new)))} ({ui.human_size(sum(f[2] for f in new))})")
    print(f"♻️  Different size, would overwrite: {ui.bold(str(len(changed)))} ({ui.human_size(sum(f[2] for f in changed))})")
    print(f"⚡ Already there: {len(p['zips_same'])}")
    if pack.conf_prefix:
        print(f"📝 Configs to write: {ui.bold(str(len(p['confs'])))}")
    ui.print_head(changed, 10, lambda f: f"overwrite {f[0]} {ui.dim(ui.human_size(f[2]))}", indent=5, paint=ui.yellow)
    if not new + changed + p["confs"]:
        print(ui.green("Nothing to upload ✨"))
        return 0
    if args.dry_run:
        print(ui.yellow("\n🧪 Dry run — nothing uploaded"))
        return 0
    try:
        s3.check_root()
    except FileNotFoundError as e:
        ui.fail(f"{e}", 3)
    if not drivers.can_write():
        ui.fail(f"Storage ({s3.location()}) can't be written", 3)
    question = (f"☁️  Upload {len(new + changed)} zip(s) to {s3.location()}/{bucket}/"
                + (f" and {len(p['confs'])} config(s) to {pack.conf_prefix}" if pack.conf_prefix else "") + (f", overwriting {len(changed)} zip(s)" if changed else "") + "?")
    if ui.ASSUME_YES:
        print(f"{question} (--yes)")
    else:
        if not ui.has_terminal():
            ui.fail("Pass --yes to upload without a terminal to confirm on", 2)
        if not ui.confirm(question):
            print(ui.yellow("👋 Cancelled."))
            return 0
    failed = _commit(pack, prepared).failed
    print(ui.green("\n🎉 Done!") if not failed else ui.red(f"\n⚠️  Done with {failed} failure(s)"))
    if new + changed:
        offer_scrape(pack, [j[0] for j in new + changed])
    return 1 if failed else 0
