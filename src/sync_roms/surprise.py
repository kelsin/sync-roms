"""Surprise: SLOTS random full English games per card, spread across its systems. Each sync replaces them (all of them
when nobody can be asked, else all but the ones the user marks to keep); the history, kept for ttl_days(), only puts games
picked before behind those that weren't."""
import datetime
import json
import os
import posixpath
import random
import re

from . import budget, frontend, inventory, kids, languages, m3u, names, picker, portmaster, previews, s3, scummvm_compat, scummvm_games, store, tagui, tags, ui, usersettings, vita

SLOTS = 10
RECOMMENDED_SHARE = 2 / 3
DEFAULT_TTL_DAYS = 183
COLLECTION = "Surprise"
NOT_FULL = ("Proto", "Beta", "Demo", "Sample", "Kiosk", "Pirate", "Hack", "Unl")
RERELEASE = ("Virtual Console", "Switch Online", "Classic Mini", "Mini Mix", "Mega Drive Mini", "Genesis Mini",
             "Collection", "Anthology", "Archives", "Sega Ages", "Sega Channel", "Evercade", "Steam", "GOG",
             "Retro-Bit", "Limited Run", "e-Reader", "QUByte Classics")


LABEL = "\U0001F381 Surprise"


def default_on(entry):
    """Surprise's default for a card's cards.json entry: on where the layout shows surprises (frontend collections, Spruce's
    collections file, or Onion's Surprise app) or isn't known yet."""
    layout = entry.get("layout") if isinstance(entry, dict) else None
    return layout is None or layout in frontend.FRONTEND_LAYOUTS or layout in ("onion", "muos", "spruce")


def enabled(entry):
    """Whether Surprise is on for a card's cards.json entry: its 'surprise' field when that is a bool, else default_on."""
    on = entry.get("surprise") if isinstance(entry, dict) else None
    return on if isinstance(on, bool) else default_on(entry)


def set_enabled(entry, on):
    """Save Surprise on or off in a cards.json entry: the layout's default as the field's absence, else the bool."""
    entry.pop("surprise", None)
    if on != default_on(entry):
        entry["surprise"] = on


def ttl_days():
    """Days before a surprise may come around again: the surprise_ttl_days setting, default 183."""
    days = usersettings.load_settings().get("surprise_ttl_days")
    return days if isinstance(days, int) and not isinstance(days, bool) and days >= 0 else DEFAULT_TTL_DAYS


def excluded_systems():
    """System ids Surprise never picks from, on every card: the surprise_excluded_systems setting."""
    ids = usersettings.load_settings().get("surprise_excluded_systems")
    return {i for i in ids if isinstance(i, str)} if isinstance(ids, list) else set()


def card_excluded_systems(entry):
    """System ids Surprise never picks from on this card: the card's surprise_excluded_systems."""
    ids = entry.get("surprise_excluded_systems") if isinstance(entry, dict) else None
    return {i for i in ids if isinstance(i, str)} if isinstance(ids, list) else set()


def chosen_tags(entry):
    """The tag ids Surprise picks from on this card: its surprise_tags when that names a tag, else the surprise_tags
    setting; None when neither limits it. Ids that aren't tags (deleted on another machine) are left out."""
    defined = tags.view_tags()
    for ids in (entry.get("surprise_tags") if isinstance(entry, dict) else None,
                usersettings.load_settings().get("surprise_tags")):
        found = {i for i in ids if isinstance(i, str) and i in defined} if isinstance(ids, list) else set()
        if found:
            return found
    return None


def _history_path():
    return os.path.join(store.data_dir(), "surprises.json")


def _read_history():
    """(entries, readable): readable is False when the file exists but isn't a JSON list."""
    try:
        with open(_history_path()) as f:
            data = json.load(f)
    except OSError:
        return [], True
    except ValueError:
        return [], False
    return (data, True) if isinstance(data, list) else ([], False)


def load_history():
    """Past surprises, [{"system", "bucket", "title", "card", "date"}]; empty when the file is missing or unreadable."""
    entries, readable = _read_history()
    if not readable and "surprises" not in store._warned:
        store._warned.add("surprises")
        ui.warn("surprises.json isn't a valid JSON list; ignoring it and leaving it untouched")
    return entries


def _date(entry):
    try:
        return datetime.date.fromisoformat(entry["date"])
    except (KeyError, TypeError, ValueError):
        return None


def recent(history, today, ttl):
    """Bucket keys surprised within the last ttl days."""
    return {e["bucket"] for e in history
            if isinstance(e, dict) and isinstance(e.get("bucket"), str)
            and (d := _date(e)) is not None and (today - d).days <= ttl}


def save_history(entries, today):
    """Write entries to surprises.json, dropping ones past the TTL or with a bad date. An unreadable file is left alone."""
    if not _read_history()[1]:
        ui.warn(f"Not saving: {_history_path()} isn't valid JSON and would be overwritten. Fix or move it first.")
        return
    ttl = ttl_days()
    kept = [e for e in entries if (d := _date(e)) is not None and (today - d).days <= ttl]
    try:
        os.makedirs(store.data_dir(), exist_ok=True)
        store.write_json(_history_path(), kept, **store.PRETTY)
    except OSError as e:
        ui.warn(f"Couldn't save the surprise history: {e}")


def past_keys(bucket):
    """Recently surprised bucket keys under a system's folder."""
    return {k for k in recent(load_history(), datetime.date.today(), ttl_days()) if k.startswith(bucket + "/")}


def bios_names(system):
    """The file names of a system's BIOS files and BIOS ROM-folder zips (their paths carry folders)."""
    bios = system["bios"]
    return {posixpath.basename(f) for f in bios.get("files", []) + bios.get("rom_files", [])}


def is_candidate(key, system, bios):
    """Whether the bucket key is a full English game: no BIOS, prototype, beta, demo, hack, re-release or compilation."""
    base = posixpath.basename(key)
    if base in bios or "[BIOS]" in base:
        return False
    stem = languages.stem(key)
    if re.search(r"\[[bh][^\]]*\]", stem, re.I):
        return False
    groups = languages.paren_groups(stem)
    if any(p.startswith(NOT_FULL) for parts in groups for p in parts):
        return False
    if any(t in g for g in re.findall(r"\(([^)]*)\)", stem) for t in RERELEASE):
        return False
    return languages.english(stem) is not False


def units(system, keys, bios):
    """The candidate games among keys, each a list of its keys (a multi-disc game's playlist first, then its discs)."""
    keys = sorted(k for k in keys if not k.endswith("/") and not vita.is_extra(k))
    groups = m3u.file_groups(keys)
    out, seen = [], set()
    for k in keys:
        unit = groups.get(k, [k])
        if tuple(unit) not in seen:
            seen.add(tuple(unit))
            if is_candidate(unit[0], system, bios):
                out.append(unit)
    return out


def _surprise(system, unit):
    out = {"system": system, "bucket": unit[0], "title": names.title(unit[0])}
    if unit[1:]:
        out["files"] = unit[1:]
    return out


def pick(pools, kept, need, recommended, recent, others_current, rng):
    """Up to need new surprises from pools ({system bucket: [units]}): about two thirds (kept ones counted) from the
    recommended systems, spread evenly, slots passing on when a system runs out. Unused games come first, then ones
    surprised before (recent), then ones another card currently holds."""
    left = {b: list(u) for b, u in pools.items()}
    groups = {g: [b for b in sorted(left) if (b in recommended) == g] for g in (True, False)}
    for g in groups.values():
        rng.shuffle(g)
    kept_rec = sum(1 for k in kept if k["system"] in recommended)
    want_rec = min(max(round(SLOTS * RECOMMENDED_SHARE) - kept_rec, 0), need)
    out = []

    def tier(unit):
        return 2 if unit[0] in others_current else 1 if unit[0] in recent else 0

    given = dict.fromkeys(left, 0)
    for k in kept:
        if k["system"] in given:
            given[k["system"]] += 1

    def fill(group, slots):
        """Give each slot to the group's system with the fewest picks that still has games, so systems that run out
        pass their slots on and the rest stay even. Returns the unused slots."""
        while slots > 0:
            open_ = [b for b in groups[group] if left[b]]
            if not open_:
                break
            b = min(open_, key=given.__getitem__)
            best = min(map(tier, left[b]))
            unit = rng.choice([u for u in left[b] if tier(u) == best])
            left[b].remove(unit)
            given[b] += 1
            out.append(_surprise(b, unit))
            slots -= 1
        return slots

    rest = fill(False, need - want_rec + fill(True, want_rec))
    fill(True, rest)
    return out


def _pools(chosen_systems, taken, tag_ids=None, layout_name=None):
    """{system bucket: [units]} of the candidates in storage for the run's systems, full systems
    included. Every unit sharing a key with taken is left out; with tag_ids, only units with a key that has any of those tags (generation tags included) stay; with
    layout_name (a device's card), ScummVM games the layout's release can't run are left out. None when storage couldn't be listed."""
    try:
        folders = inventory.folders()
    except (*s3.ERRORS, SystemExit) as e:
        ui.warn(f"Couldn't list storage for surprises, keeping the current ones: {e}")
        return None
    pools = {}
    for s in chosen_systems:
        bucket = s["bucket"]
        if bucket not in folders:
            continue
        try:
            keys = inventory.files(f"{bucket}/", sizes=False)
        except s3.ERRORS as e:
            ui.warn(f"Couldn't list {bucket} for surprises: {e}")
            continue
        if layout_name and bucket == scummvm_games.BUCKET:
            hide = scummvm_compat.hidden(layout_name, list(keys), set())
            keys = [k for k in keys if k not in hide]
        found = units(s, keys, bios_names(s))
        pools[bucket] = [u for u in found if not taken.intersection(u)
                         and (tag_ids is None or any(tag_ids.intersection(tags.view_tags_of(k)) for k in u))]
    return pools


def _current(entry, chosen_systems, layout_name):
    """(systems' names by bucket, the entry's saved surprises that are on those systems), systems in excluded_systems(),
    the card's own surprise_excluded_systems, the systems it has turned off (systems_off) and spruce's port zips left out,
    and the surprises Kids Mode hides dropped."""
    excluded = excluded_systems() | card_excluded_systems(entry) | store.systems_off(entry)
    names = {s["bucket"]: s["name"] for s in chosen_systems
             if s["bucket"] not in excluded and not portmaster.skip(s, layout_name)}
    saved = entry.get("surprises")
    return names, [x for x in (saved if isinstance(saved, list) else ())
                   if isinstance(x, dict) and x.get("system") in names and isinstance(x.get("bucket"), str)
                   and not kids.is_hidden(x["bucket"])]


def _size_column(entry, chosen_systems, current):
    """Each surprise's size on the card, its files' ROM bytes plus the scraped files the card's layout installs
    (budget.game_costs): ((text, "dim"), "…" while the size cache lacks them, blank when storage has none of its
    files) and, per surprise, its size in bytes (None when unknown)."""
    from .cardedit import SIZING, size_text  # cardedit imports this module
    systems = {s["bucket"]: s for s in chosen_systems}
    costs = {}
    for bucket in {x["system"] for x in current}:
        keys = [k for x in current if x["system"] == bucket for k in [x["bucket"], *x.get("files", ())]]
        costs[bucket] = budget.game_costs(entry, systems[bucket], keys)
    out, values = [], []
    for x in current:
        found, partial = costs[x["system"]]
        keys = [k for k in [x["bucket"], *x.get("files", ())] if k in found]
        total = sum(found[k] for k in keys)
        out.append((f"  {size_text(total)}" if keys else f"  {SIZING}" if partial else "", "dim"))
        values.append(total if keys else None)
    return out, values


def run_surprise(card_name, setup, chosen_systems, interactive, dry_run, to_fetch=None, card_match=None, on_guest=None, keep_all=False):
    """The sync step that comes first: ask which of a card's surprises to keep (each starts marked to be replaced, and
    all of them are when not interactive), keep those and save them (the empty slots are filled later, by
    fill_surprises, after the card editor), then open the card editor when interactive (with Surprise off too). Systems in excluded_systems(), the card's own
    list or its systems_off are left out, and their current surprises dropped. A dry run changes nothing. Returns
    the surprises kept (on a dry run, the saved ones). to_fetch, card_match, on_guest: passed to the card editor.
    keep_all: keep every current surprise, ask nothing and open no card editor (`resync`)."""
    cards = store.load_cards()
    entry = store.saved_card(card_name, cards)
    if not enabled(entry):
        if entry.get("surprises") and not dry_run:
            entry.pop("surprises")
            store.write_cards(cards)
        if interactive and not dry_run and not keep_all:
            from . import cardedit  # cardedit imports much of the package
            cardedit.edit_card(card_name, setup, to_fetch, card_match, on_guest)
        return []
    _, current = _current(entry, chosen_systems, setup[1])
    if keep_all:
        kept = current
        if dry_run and current:
            print(f"\U0001F381 would keep all {len(current)} surprises")
    elif dry_run:
        kept = current
        if current:
            print("\U0001F381 would ask which surprises to replace" if interactive
                  else f"\U0001F381 would replace all {len(current)} surprises")
    elif interactive and current:
        sel = [False] * len(current)
        from . import gamecols  # gamecols imports modules that import this one
        sizes, size_bytes = _size_column(entry, chosen_systems, current)
        keys = [x["bucket"] for x in current]
        while True:  # t edits a game's tags, then the list opens again with the same picks
            session = {"sel": list(sel)}
            cols = gamecols.GameColumns([(x["system"], x.get("title") or x["bucket"], x["bucket"]) for x in current],
                                        extra_columns=[picker.Column("size", "Size", True, descending=True), picker.Column("tags", "Tags")],
                                        extra_values=lambda i, col: size_bytes[i] if col == "size" else None)
            states = picker.filter_list("\U0001F381 Surprises: keep ✅ or replace ⬜ (Enter to confirm)",
                                        [names.display(k) for k in keys],
                                        relabel=lambda: [names.display(k) for k in keys],
                                        search=[names.search_text(k) for k in keys],
                                        multi=True, initial=[False] * len(current), diff_marks=False,
                                        hotkeys=(tagui.TAG_KEY,), hint="Space toggle · Enter done · t tags",
                                        key_help=[tagui.KEY_HELP], session=session,
                                        **cols.kwargs([[size, tag] for size, tag in zip(sizes, tagui.column(keys))]),
                                        tag_info=tagui.summary(keys), **previews.game_pane(keys))
            if not isinstance(states, tuple):
                break
            sel = session["sel"]
            if states[1] is not None:
                x = current[states[1]]
                tagui.edit_game_tags(x["bucket"], x.get("title") or x["bucket"])
        kept = [] if states is None else [x for x, keep in zip(current, states) if keep]
    else:
        kept = []
    if not dry_run:
        if kept != entry.get("surprises"):
            store.update_card(card_name, surprises=kept)
        if interactive and not keep_all:
            from . import cardedit  # cardedit imports much of the package
            cardedit.edit_card(card_name, setup, to_fetch, card_match, on_guest)
    return kept


def fill_surprises(card_name, setup, chosen_systems, dry_run, rng=None, today=None):
    """The sync step that comes last before copying: pick the card's empty surprise slots (out of SLOTS) at random from
    chosen_systems (full systems included), save the card and the history. A dry run changes nothing and only previews
    the picks; when storage can't be listed nothing is picked. Returns the card's surprises after the step."""
    rng = rng or random.Random()
    today = today or datetime.date.today()
    cards = store.load_cards()
    entry = store.saved_card(card_name, cards)
    if not enabled(entry):
        return []
    names, kept = _current(entry, chosen_systems, setup[1])
    need = max(SLOTS - len(kept), 0)
    if not need:
        return kept
    chosen_systems = [s for s in chosen_systems if s["bucket"] in names]
    taken = {g["bucket"] for s in chosen_systems for g in s.get("games", ()) if g.get("bucket")}
    taken |= {k for x in kept for k in [x["bucket"]] + list(x.get("files", ()))}
    recommended = store.recommended_systems(setup[0], store.repo_json("systems")) if setup[0] else set()
    others_current = {x.get("bucket") for name, other in cards.items() if name != card_name and isinstance(other, dict)
                      and enabled(other) and isinstance(other.get("surprises"), list)
                      for x in other["surprises"] if isinstance(x, dict)}
    limit = chosen_tags(entry)
    pools = _pools(chosen_systems, taken, limit or None,
                   setup[1] if setup[0] else None)
    if pools is None:  # storage couldn't be listed: pick nothing
        return kept
    if limit and not any(pools.values()):
        ui.warn(f"No games have the tags Surprise is limited to ({', '.join(sorted(limit))}); nothing to pick.")
    new = pick(pools, kept, need, recommended, recent(load_history(), today, ttl_days()), others_current, rng)
    if new:
        print(f"\U0001F381 Surprise: {len(new)} new pick(s)" + (ui.dim(" (dry run: not saved)") if dry_run else ""))
        for x in new:
            print(f"  {x['title']}  {ui.dim(names[x['system']])}")
    if dry_run:
        return kept
    result = kept + new
    store.update_card(card_name, surprises=result)
    save_history(load_history() + [{"system": x["system"], "bucket": x["bucket"], "title": x["title"],
                                    "card": card_name, "date": today.isoformat()} for x in new], today)
    return result
