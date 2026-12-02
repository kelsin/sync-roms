"""`sync-roms saves manage`: list the user's stashes in storage, list their files, move them to another system and
delete them. A card folder holding files but no valid stash.json, and files above the card folders (save_store.broken),
are rows that can only be listed and deleted."""
from . import gamecols, inventory, picker, s3, save_store, saves, store, ui

KEY_HELP = [("Space/Tab", "pick the stash"), ("Enter", "list the stash's files"),
            ("m", "move the picked stashes (or this one) to another system"),
            ("d", "delete the picked stashes (or this one) from storage"), ("Esc", "done")]


HINT = "Enter files · m move · d delete · Esc done"  # fits 80 cells after the picker's "? help · "
REFUSED = "Only RetroArch stashes can move to another system"
BROKEN = "A folder without a valid stash.json can only be deleted"
FILES_SORT = picker.Sort(("name",))  # the files list's sort, for the run


def _note(text):
    if not picker.queue_note(text):
        ui.warn(text)


def _show_broken(row):
    picker.filter_list(f"💾 {row['key']} files", [k[len(row["key"]):] for k in row["files"]], hint="Esc back")


def _show_files(stash):
    if stash.get("broken"):
        return _show_broken(stash)
    files = stash["files"]
    try:
        sizes = inventory.stat([save_store.file_key(stash, f) for f in files])
    except s3.ERRORS:
        sizes = {}
    sizes = [sizes.get(save_store.file_key(stash, f)) for f in files]
    emulators = [f["core"] if f["emulator"] in saves.NAMES and f.get("core") else saves.emulator_name(f["emulator"])
                 for f in files]
    extras = [saves._pad([(f["kind"], "dim"), (ui.human_size(size) if size is not None else "", ""),
                          (emulator, "cyan")]) for f, size, emulator in zip(files, sizes, emulators)]
    values = {"kind": [f["kind"] for f in files], "size": sizes, "emulator": emulators}
    picker.filter_list(f"💾 {stash['game']} files", [f"{f['emulator']}/{f['rel']}" for f in files], extras=extras,
                       hint="Esc back", sort=FILES_SORT,
                       columns=[picker.Column("name", "File", True), picker.Column("kind", "Kind", True),
                                picker.Column("size", "Size", True, descending=True),
                                picker.Column("emulator", "Emulator", True)],
                       sort_value=lambda i, col: values[col][i] if col in values else None)


def _describe(stash, names):
    if stash.get("stray"):
        return f"{_where(stash)} (outside a card folder)"
    if stash.get("broken"):
        return f"{stash['key']} ({_what(stash)})"
    return f"{stash['game']} · {names.get(stash['system'], stash['system'])} · from {stash['card']}"


def _move(targets, systems, dry_run, moved):
    """Move the targets' RetroArch stashes to a picked system, noting the others."""
    stashes = [s for s in targets if not s.get("broken")]
    movable = [s for s in stashes if all(f["emulator"] == "retroarch" for f in s["files"])]
    if len(stashes) < len(targets):
        _note(BROKEN)
    if len(movable) < len(stashes):
        refused = [f"{s['game']} · {s['card']}" for s in stashes if s not in movable]
        _note(f"{REFUSED}: {', '.join(refused)}")
    if not movable:
        return
    current = next((n for n, s in enumerate(systems) if s["bucket"] == movable[0]["system"]), 0)
    pick = picker.filter_list("📦 Move to which system?", [s.get("name", s["bucket"]) for s in systems],
                              cursor=current, hint="Enter move · Esc cancel")
    if pick is None:
        return
    bucket = systems[pick]["bucket"]
    for stash in movable:
        if stash["system"] == bucket:
            continue
        try:
            new = save_store.move(stash, bucket, dry_run=dry_run)
        except ValueError as e:
            _note(f"{stash['game']}: {e}")
            continue
        except s3.ERRORS as e:
            ui.warn(f"Couldn't move {stash['key']}: {e}")
            continue
        moved.add(stash["key"])
        if dry_run:
            print(ui.dim(f"  {stash['key']} → {new}"))
        else:
            stash.update(key=new, system=bucket)


def _delete(targets, names, dry_run):
    """Ask, then delete the targets from storage; the ones that went (or would go)."""
    print(ui.yellow(f"🗑️  {len(targets)} stash(es) to delete:"))
    for stash in targets:
        print(ui.dim(f"  {_describe(stash, names)}"))
    if not ui.ASSUME_YES and not ui.confirm(f"Delete {len(targets)} stash(es) from storage? This can't be undone.",
                                            default=False):
        return []
    gone = []
    for stash in targets:
        try:
            save_store.delete(stash, dry_run=dry_run)
        except s3.ERRORS as e:
            ui.warn(f"Couldn't delete {stash['key']}: {e}")
            continue
        if dry_run:
            print(ui.dim(f"  would delete {_where(stash) if stash.get('stray') else stash['key']}"))
        gone.append(stash)
    return gone


def _where(row):
    """A stray row's files, by their folder: deleting it never deletes the folder."""
    return f"{len(row['files'])} file(s) in {row['key']}"


def _what(row):
    """What a broken row is: a card folder without a valid stash.json, or files above the card folders."""
    return f"{len(row['files'])} file(s), " + ("outside a card folder" if row.get("stray") else "no valid stash.json")


def _broken_cells(row):
    """A broken row's STASH_COLUMNS cells: only the Saves column, saying what it is."""
    return [("", ""), ("", "dim"), (_what(row), "red"), ("", "cyan")]


@picker.one_app
def _manage(rows, systems, dry_run):
    """The stash list until Esc; (deleted, moved) counts."""
    names = {s["bucket"]: s.get("name", s["bucket"]) for s in systems}
    session = {"sel": [False] * len(rows)}
    deleted, moved = set(), set()
    while rows:
        extras = [saves._pad(_broken_cells(r) if r.get("broken") else saves.stash_cells(r)) for r in rows]
        cols = gamecols.GameColumns([(r["key"].split("/")[2], r["key"], None) if r.get("broken") else (r["system"], r["game"], None)
                                     for r in rows],
                                    extra_columns=list(saves.STASH_COLUMNS),
                                    extra_values=lambda i, col: saves.stash_value(extras[i], col))
        state = picker.filter_list(
            "🗂️ Stashed saves", [r["key"] if r.get("broken") else saves.stash_label(r) for r in rows], multi=True, initial=[False] * len(rows),
            esc_asks=False, session=session, hotkeys=("enter", "m", "d"), hint=HINT, key_help=KEY_HELP,
            **{**cols.kwargs(extras), "sort": saves.NAME_SORT})
        if not isinstance(state, tuple):
            break
        key, i = state
        targets = [r for r, on in zip(rows, session["sel"]) if on] or ([rows[i]] if i is not None else [])
        if key == "enter" and i is not None:
            _show_files(rows[i])
        elif key == "m" and targets:
            _move(targets, systems, dry_run, moved)
            if not dry_run:
                session["sel"][:] = [False] * len(rows)
        elif key == "d" and targets:
            gone = {id(r) for r in _delete(targets, names, dry_run)}
            deleted.update(r["key"] for r in rows if id(r) in gone)
            if dry_run:  # nothing went: the rows stay listed
                continue
            kept = [n for n, r in enumerate(rows) if id(r) not in gone]
            if session.get("row") is not None:
                session["row"] = min(sum(1 for n in kept if n < session["row"]), max(len(kept) - 1, 0))
            session["sel"] = [session["sel"][n] for n in kept]
            rows[:] = [rows[n] for n in kept]
    return len(deleted), len(moved)


def manage_command(args):
    """`saves manage`: list the user's stashes in storage to inspect, move to another system and delete."""
    if not ui.has_terminal():
        ui.fail("`saves manage` needs a terminal to pick from", 2)
    user = save_store.user(args)
    where = f"{save_store.ROOT}/{user}/"
    try:
        good, bad = save_store.scan(user)
        rows = good + [dict(b, broken=True) for b in bad]
    except s3.ERRORS as e:
        ui.fail(f"Couldn't read the stashes in {where}: {e}", 1)
    if not rows:
        print(ui.yellow(f"↩️  No stashed saves in {where}"))
        return 0
    deleted, moved = _manage(rows, store.load_catalog()["systems"], args.dry_run)
    if not (deleted or moved):
        print(ui.yellow("↩️  Nothing changed"))
    elif args.dry_run:
        print(ui.yellow(f"🧪 Would delete {deleted} stash(es), move {moved}"))
    else:
        print(ui.green(f"🗑️  Deleted {deleted} stash(es), moved {moved}"))
    return 0
