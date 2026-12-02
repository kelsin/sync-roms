"""`exo import`: put an eXoDOS pack's game zips in storage's `dos/` and their converted DOSBox Pure `.conf` files in
`os/dosbox/conf/`. The pack is only read."""
import os
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

from . import dosbox_conf, drivers, exo_conf, ignore, inventory, runtime, s3, ui, upload

BUCKET = "dos"
GAMES = ("eXo", "eXoDOS")
METADATA = ("Content", "!DOSmetadata.zip")
DOS = "eXo/eXoDOS/!dos/"  # each game's folder in the metadata zip


class Pack(NamedTuple):
    games: str  # the folder of the game zips
    metadata: str  # the zip holding each game's !dos folder


def find_pack(path):
    """The Pack at an eXoDOS root, or a failure naming what isn't there."""
    root = os.path.abspath(os.path.expanduser(path))
    games, metadata = os.path.join(root, *GAMES), os.path.join(root, *METADATA)
    missing = [name for name, ok in (("/".join(GAMES), os.path.isdir(games)), ("/".join(METADATA), os.path.isfile(metadata))) if not ok]
    if missing:
        ui.fail(f"{root} isn't an eXoDOS pack: no {' or '.join(missing)}", 2)
    return Pack(games, metadata)


def _dos_files(pack):
    """{short: [file names directly in its !dos folder]}."""
    folders = {}
    with zipfile.ZipFile(pack.metadata) as z:
        for name in z.namelist():
            parts = name[len(DOS):].split("/") if name.startswith(DOS) else []
            if len(parts) == 2 and parts[1]:
                folders.setdefault(parts[0], []).append(parts[1])
    return folders


def pairs(pack):
    """{zip file name: its !dos folder, or None}: a folder holding `<zip stem>.bat` is the zip's. Only the zips at the
    top of eXo/eXoDOS/ (not eXoDOS's own installed games or folders), and not those in ignored.json."""
    by_bat = {}
    for short, names in sorted(_dos_files(pack).items()):
        for name in names:
            if name.lower().endswith(".bat"):
                by_bat.setdefault(name[:-4], short)
    with os.scandir(pack.games) as entries:
        zips = sorted(e.name for e in entries if e.is_file() and e.name.lower().endswith(".zip")
                      and not ignore.is_ignored(f"{BUCKET}/{e.name}"))
    return {name: by_bat.get(os.path.splitext(name)[0]) for name in zips}


def convert_all(pack, pairs):
    """({conf key: text}, {kind: [(zip name, reason or "")]}) for the "subst", "approximate", "skipped" and "no conf"
    games: each paired zip's dosbox.conf converted."""
    confs, report = {}, {"subst": [], "approximate": [], "skipped": [], "no conf": []}
    done = 0
    bar = ui.ProgressBar(len(pairs), lambda: done / max(len(pairs), 1), glyph="⚙", unit="configs")
    try:
        with zipfile.ZipFile(pack.metadata) as z:
            names = set(z.namelist())
            for done, (name, short) in enumerate(pairs.items(), 1):
                member = f"{DOS}{short}/dosbox.conf"
                if short is None or member not in names:
                    report["no conf"].append((name, ""))
                else:
                    result = exo_conf.convert(short, z.read(member).decode("latin-1"))
                    if result.kind != "clean":
                        report.setdefault(result.kind, []).append((name, result.reason or ""))
                    if result.text is not None:
                        confs[dosbox_conf.conf_key(f"{BUCKET}/{name}")] = result.text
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
    planned = upload.plan_rom_upload(pack.games, BUCKET, inventory.files(BUCKET + "/"))
    zips = {os.path.join(pack.games, name) for name in pairs}  # by local path: the key may be storage's own spelling
    new, changed, same = ([job for job in jobs if job[1] in zips] for jobs in planned)
    listed = inventory.files(dosbox_conf.PREFIX)
    stored = sorted(k for k in confs if k in listed)
    with ThreadPoolExecutor(runtime.WORKERS) as ex:  # bytes, not text: a storage folder's text reads turn CRLF into LF
        data = dict(zip(stored, ex.map(s3.get_bytes, stored)))
    return {"zips_new": new, "zips_changed": changed, "zips_same": same,
            "confs": sorted(k for k, text in confs.items() if data.get(k) != conf_bytes(text))}


def import_command(args):
    pack = find_pack(args.path)
    print(ui.bold("💾 eXoDOS import") + ui.dim(f"  {os.path.dirname(os.path.dirname(pack.games))} → {s3.location()}/{BUCKET}/"))
    paired = pairs(pack)
    confs, report = convert_all(pack, paired)
    try:
        s3.check_root()
        print("☁️  Listing what's already there...")
        p = plan(pack, paired, confs)
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    new, changed = p["zips_new"], p["zips_changed"]
    print(f"\n⚙️  Configs converted: {ui.bold(str(len(confs)))} of {len(paired)}"
          f"  ({len(report['subst'])} with subst, {len(report['approximate'])} approximate,"
          f" {len(report['skipped'])} skipped, {len(report['no conf'])} with no conf)")
    for kind in [k for k in report if k != "subst"]:  # an unknown kind is listed too
        ui.print_head(report[kind], 20, lambda r, k=kind: f"{k}: {r[0]}" + (f"  {ui.dim(r[1])}" if r[1] else ""), indent=5,
                      paint=ui.yellow if kind == "skipped" else str)
    print(f"💿 New zips: {ui.bold(str(len(new)))} ({ui.human_size(sum(f[2] for f in new))})")
    print(f"♻️  Different size, would overwrite: {ui.bold(str(len(changed)))} ({ui.human_size(sum(f[2] for f in changed))})")
    print(f"⚡ Already there: {len(p['zips_same'])}")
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
    question = (f"☁️  Upload {len(new + changed)} zip(s) to {s3.location()}/{BUCKET}/ and {len(p['confs'])} config(s) to "
                f"{dosbox_conf.PREFIX}" + (f", overwriting {len(changed)} zip(s)" if changed else "") + "?")
    if ui.ASSUME_YES:
        print(f"{question} (--yes)")
    else:
        if not ui.has_terminal():
            ui.fail("Pass --yes to upload without a terminal to confirm on", 2)
        if not ui.confirm(question):
            print(ui.yellow("👋 Cancelled."))
            return 0
    with tempfile.TemporaryDirectory() as tmp:
        jobs = list(new + changed)
        for n, key in enumerate(p["confs"]):
            path = os.path.join(tmp, f"{n}.conf")
            data = conf_bytes(confs[key])
            with open(path, "wb") as f:
                f.write(data)
            jobs.append((key, path, len(data)))
        failed = upload.run_uploads(jobs)
    print(ui.green("\n🎉 Done!") if not failed else ui.red(f"\n⚠️  Done with {failed} failure(s)"))
    if new + changed and ui.confirm("Scrape the new DOS games now? It looks each one up on ScreenScraper, which takes hours for a whole pack", default=True):
        upload.scrape_uploaded(BUCKET)
    return 1 if failed else 0
