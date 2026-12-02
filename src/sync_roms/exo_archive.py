"""`exo archive`: copy an eXo pack's non-game files (and DREAMM's and IF's games) into storage's `os/exo/<pack>/`."""
import json
import os

from . import drivers, inventory, s3, shared, ui, upload

PACK_NAMES = ("eXoDOS", "eXoScummVM", "eXoAppleIIGS", "eXoWin3x", "eXoDREAMM", "eXoIF")
GAME_BUCKETS = {"eXoDOS": "dos", "eXoScummVM": "scummvm", "eXoAppleIIGS": "apple2gs", "eXoWin3x": "windows3x"}


def pack_name(root):
    """The one eXo/<name>/ folder of PACK_NAMES under root."""
    base = os.path.join(root, "eXo")
    if not os.path.isdir(base):
        ui.fail(f"{root} has no eXo/ folder: PATH is the folder holding eXo/ and Content/", 2)
    found = [n for n in PACK_NAMES if os.path.isdir(os.path.join(base, n))]
    if len(found) != 1:
        ui.fail(f"{base} should hold exactly one of {', '.join(PACK_NAMES)}, found "
                + (", ".join(found) or "none"), 2)
    return found[0]


def game_zip(pack, rel):
    """Whether rel is a game zip directly in eXo/<pack>/ of a pack whose games `exo import` takes (junk names aren't)."""
    parts = rel.split("/")
    return (pack in GAME_BUCKETS and len(parts) == 3 and parts[:2] == ["eXo", pack]
            and parts[2].lower().endswith(".zip") and not s3.junk(parts[2]))


def skipped(pack, rel):
    """Whether the file at rel ('/'-separated, from the pack's root) is left out of the archive."""
    parts = rel.split("/")
    name = parts[-1]
    if s3.junk(name) or name.lower().endswith(".bat") or rel == "Content/LaunchBox.zip":
        return True
    if rel.startswith("Content/Dependencies/"):
        return True
    return game_zip(pack, rel)


def _walk(root, pack):
    """Yield (rel, path, size, is_game) of every file under root, never descending into Content/Dependencies/."""
    stack = [("", root)]
    while stack:
        rel_dir, path = stack.pop()
        with os.scandir(path) as it:
            entries = sorted(it, key=lambda e: e.name)
        for e in entries:
            rel = f"{rel_dir}{e.name}"
            if e.is_dir(follow_symlinks=False):
                if rel + "/" != "Content/Dependencies/":
                    stack.append((rel + "/", e.path))
            elif e.is_file():
                yield rel, e.path, e.stat().st_size, skipped(pack, rel)


def scan(root, pack):
    """({rel: (path, size)} to archive, {game zip path: size} skipped as games)."""
    files, games = {}, {}
    for rel, path, size, _ in _walk(root, pack):
        if not skipped(pack, rel):
            files[rel] = (path, size)
        elif game_zip(pack, rel):
            games[rel] = size
    return files, games


def plan(root, pack, existing):
    out = {"new": [], "changed": [], "same": []}
    files, _ = scan(root, pack)
    for rel, (path, size) in files.items():
        key = f"os/exo/{pack}/{rel}"
        job = (key, path, size)
        have = existing.get(key)
        out["new" if have is None else "same" if have == size else "changed"].append(job)
    return out


def _parse(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("manifest.json isn't a JSON object")
    return data


def _lenient(text):
    """The stored manifest, or {} when it doesn't parse (it is replaced whole)."""
    try:
        return _parse(text)
    except ValueError:
        return {}


def _dump(data):
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def _total(jobs):
    return ui.human_size(sum(j[2] for j in jobs))


def archive_command(args):
    root = os.path.abspath(args.path)
    pack = pack_name(root)
    prefix = f"os/exo/{pack}/"
    print(ui.bold(f"🗄️  {pack} archive") + ui.dim(f"  {root} → {s3.location()}/{prefix}"))
    try:
        s3.check_root()
        print("☁️  Listing what's already there...")
        existing = inventory.files(prefix)
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    p = plan(root, pack, existing)
    _, games = scan(root, pack)
    print(f"\n📄 New files: {ui.bold(str(len(p['new'])))} ({_total(p['new'])})")
    print(f"♻️  Different size, would overwrite: {ui.bold(str(len(p['changed'])))} ({_total(p['changed'])})")
    print(f"⚡ Already there: {len(p['same'])}")
    if games:
        print(ui.dim(f"💿 {len(games)} game zip(s) left out: `exo import` puts them in {GAME_BUCKETS[pack]}/"))
    ui.print_head(p["changed"], 10, lambda f: f"overwrite {f[0]} {ui.dim(ui.human_size(f[2]))}", indent=5, paint=ui.yellow)
    jobs = p["new"] + p["changed"]
    if not jobs and (not p["same"] or not _manifest_stale(prefix, p, games)):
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
    question = (f"☁️  Upload {len(jobs)} file(s) ({_total(jobs)}) to {s3.location()}/{prefix}"
                + (f", overwriting {len(p['changed'])}" if p["changed"] else "") + "?")
    if ui.ASSUME_YES:
        print(f"{question} (--yes)")
    else:
        if not ui.has_terminal():
            ui.fail("Pass --yes to upload without a terminal to confirm on", 2)
        if not ui.confirm(question):
            print(ui.yellow("👋 Cancelled."))
            return 0
    failed = upload.run_uploads(jobs, quiet=False) if jobs else 0
    try:
        held = inventory.files(prefix)
    except s3.ERRORS as e:
        ui.fail(f"Couldn't list {prefix}: {e}", 3)
    files = {key[len(prefix):]: size for key, _, size in p["new"] + p["changed"] + p["same"] if held.get(key) == size}
    manifest = {"files": dict(sorted(files.items())), "games": dict(sorted(games.items()))}
    try:
        shared.update(prefix + "manifest.json", _lenient, {}, lambda data: manifest, _dump)
    except s3.ERRORS as e:
        ui.fail(f"Couldn't write {prefix}manifest.json: {e}", 3)
    print(ui.green("\n🎉 Done!") if not failed else ui.red(f"\n⚠️  Done with {failed} failure(s)"))
    return 1 if failed else 0


def _manifest_stale(prefix, p, games):
    """Whether the stored manifest differs from what a complete archive would list."""
    try:
        have = _lenient(shared.read(prefix + "manifest.json"))
    except s3.ERRORS:
        return True
    return have != {"files": {k[len(prefix):]: s for k, _, s in sorted(p["same"])}, "games": dict(sorted(games.items()))}
