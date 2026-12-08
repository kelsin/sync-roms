"""Tags on games: tags.json at the root of storage, one record per tagged game plus the tag definitions.

{"tags": {id: {"name", "emoji", "description"?}},
 "games": {bucket key: {"tags": [ids], "files"?: [keys], "variants"?: [{"bucket", "note", "files"?}]}},
 "declined": {bucket key: [tag ids]}}

The file is shared (see shared.py): read once per run, and every write changes a fresh copy of the storage file, so
machines editing different games merge. A record with no tags and no variants is removed. Titles are never stored
(names.title), nor the system (the part of the key before the first "/")."""
import copy
import json
import os
import threading

from . import m3u, names, s3, shared, store, usersettings

KEY = "tags.json"
_lock = threading.RLock()
_data = None  # the loaded file, None until loaded this run
_owner = {}  # {file key: key of the record it belongs to}
slug = store.slug


def _empty():
    return {"tags": {}, "games": {}, "declined": {}}


def _strings(value):
    return [s for s in value if isinstance(s, str)] if isinstance(value, list) else None


def _variant(v):
    if not isinstance(v, dict) or not isinstance(v.get("bucket"), str):
        return None
    out = {"bucket": v["bucket"], "note": v["note"] if isinstance(v.get("note"), str) else ""}
    if _strings(v.get("files")):
        out["files"] = _strings(v["files"])
    return out


def _tag(t):
    if not (isinstance(t, dict) and isinstance(t.get("name"), str) and isinstance(t.get("emoji"), str)
            and t["name"] and t["emoji"]):
        return None
    return {k: t[k] for k in ("name", "emoji", "description") if isinstance(t.get(k), str) and t[k]}


def _game(g):
    ids = _strings(g.get("tags")) if isinstance(g, dict) else None
    if ids is None:
        return None
    out = {"tags": sorted(set(ids))}
    if _strings(g.get("files")):
        out["files"] = _strings(g["files"])
    variants = [v for v in (_variant(v) for v in g["variants"]) if v] if isinstance(g.get("variants"), list) else []
    if variants:
        out["variants"] = variants
    return out if out["tags"] or variants else None


def _clean(data):
    """The data with anything malformed left out."""
    if not isinstance(data, dict):
        return _empty()
    tag_defs = data.get("tags") if isinstance(data.get("tags"), dict) else {}
    games = data.get("games") if isinstance(data.get("games"), dict) else {}
    declined = data.get("declined") if isinstance(data.get("declined"), dict) else {}
    out = {"tags": {i: t for i, t in ((i, _tag(t)) for i, t in tag_defs.items()) if t},
           "games": {k: g for k, g in ((k, _game(g)) for k, g in games.items()) if g},
           "declined": {}}
    for key, ids in declined.items():
        if _strings(ids):
            out["declined"][key] = sorted(set(_strings(ids)))
    return out


def parse(text):
    """The file's data; malformed parts are left out, bad JSON raises ValueError."""
    return _clean(json.loads(text))


def _lines(entries):
    return "{\n" + ",\n".join(f"    {json.dumps(k, ensure_ascii=False)}: {json.dumps(entries[k], ensure_ascii=False)}"
                              for k in sorted(entries)) + ("\n  }" if entries else "  }")


def dump(data):
    """The file's text: sorted, one tag and one game per line, a trailing newline."""
    parts = [f'  "{name}": {_lines(data[name]) if data[name] else "{}"}' for name in ("tags", "games", "declined")]
    return "{\n" + ",\n".join(parts) + "\n}\n"


def _set(data):
    global _data
    _data = data
    _owner.clear()
    for key, rec in data["games"].items():
        for f in rec.get("files", ()):
            _owner[f] = key


def load():
    """The tags data, read once per run."""
    with _lock:
        if _data is None:
            _set(shared.load(KEY, parse, _empty()))
        return _data


def reset():
    """Forget the loaded data, so the next load() checks storage again."""
    global _data
    with _lock:
        _data = None
        _owner.clear()


def all_tags():
    """{tag id: {"name", "emoji", ...}}."""
    return load()["tags"]


def record(key):
    """The game's record, None when it has none."""
    return load()["games"].get(key)


def tags_of(key):
    """The game's tag ids, sorted."""
    rec = record(key)
    return list(rec["tags"]) if rec else []


GENERATION_PREFIX = "gen-"


_generation_cache = {}  # (mtime_ns, size) of systems.json -> {bucket: generation}


def _generations():
    """{system folder: generation}, parsed again only when systems.json changes."""
    st = os.stat(os.path.join(store.REPO_DATA, "systems.json"))
    sig = (store.repo_json, st.st_mtime_ns, st.st_size)  # repo_json too: tests replace it
    if sig not in _generation_cache:
        _generation_cache.clear()
        _generation_cache[sig] = {s["bucket"]: s["generation"] for s in store.repo_json("systems")
                                  if s.get("generation")}
    return _generation_cache[sig]


def generation_tags():
    """{"gen-N": {"name", "emoji"}} for each console generation systems.json has: read-only pseudo-tags, never
    stored."""
    return {f"{GENERATION_PREFIX}{n}": {"name": f"Generation {n}", "emoji": f"{n}\N{VARIATION SELECTOR-16}\N{COMBINING ENCLOSING KEYCAP}"}
            for n in sorted(set(_generations().values()))}


def generation_of(key):
    """The key's system's generation, None when it has none."""
    return _generations().get(key.split("/", 1)[0])


def view_tags():
    """all_tags() overlaid by the generation pseudo-tags."""
    return {**all_tags(), **generation_tags()}


def view_tags_of(key):
    """tags_of(key) plus the game's generation tag, sorted. A file of a record uses its record's tags and its own
    system's generation."""
    ids = {i for i in tags_of(owner(key)) if not i.startswith(GENERATION_PREFIX)}
    gen = generation_of(key)
    if gen:
        ids.add(f"{GENERATION_PREFIX}{gen}")
    return sorted(ids)


def matches(key, required, excluded):
    """Whether the game's view tags include every required tag and none of the excluded."""
    have = set(view_tags_of(key))
    return set(required) <= have and not set(excluded) & have


def emoji_of(key):
    """The emoji of the game's tags, joined with no separator, in tag-name order; a file of a record counts as
    its game."""
    return "".join(t["emoji"] for t in defs_of(key))


def defs_of(key):
    """The definitions ({"name", "emoji", "description"?, ...}) of the game's tags, in tag-name order; a file of a
    record counts as its game."""
    defs_all = view_tags()
    defs = [defs_all[i] for i in view_tags_of(key) if i in defs_all]
    return sorted(defs, key=lambda t: t["name"].casefold())


def games_with(required, excluded):
    """The keys of the records (and their files) that have every required tag and none of the excluded."""
    out = set()
    for key, rec in load()["games"].items():
        have = set(rec["tags"])
        if set(required) <= have and not set(excluded) & have:
            out.add(key)
            out.update(rec.get("files", ()))
    return out


def variant_index():
    """The variants of the games, both ways: (variants, parents).

    variants is {canonical bucket key: [variant entries as in the file]}. parents is {variant bucket key:
    {"bucket", "system", "title"} of its canonical game}."""
    variants, parents = {}, {}
    games = load()["games"]
    names.preload([key.partition("/")[0] for key, rec in games.items() if rec.get("variants")])
    for key, rec in games.items():
        for v in rec.get("variants", ()):
            variants.setdefault(key, []).append(dict(v))
            parents.setdefault(v["bucket"], {"bucket": key, "system": key.partition("/")[0], "title": names.title(key)})
    return variants, parents


def _tidy(data):
    """Drop records with no tags and no variants, and declined entries with no ids."""
    for key in [k for k, g in data["games"].items() if not g["tags"] and not g.get("variants")]:
        del data["games"][key]
    for key in [k for k, ids in data["declined"].items() if not ids]:
        del data["declined"][key]


def _write(change):
    """Apply change(data) to a fresh copy of the storage file; the cache becomes the result, which is returned."""
    def run(data):
        change(data)
        _tidy(data)

    with _lock:
        result = shared.update(KEY, parse, _empty(), run, dump)
        _set(result)
        return result


def _replace(ids, old, new):
    """ids with old swapped for new (or dropped when new is None), sorted and without duplicates."""
    return sorted({new if i == old else i for i in ids} - {None})


def owner(key):
    """The key of the record the game's tags live in: the record's for one of its files, else key."""
    load()
    return _owner.get(key, key)


def discs(keys):
    """{playlist key: its discs} for those of keys that are an .m3u playlist in storage with no record yet: the files a
    new record gets, as the game lists fold a playlist's discs into its row (listedit.playlist_groups). Discs with no
    playlist are a row each, so their records get none. Each system's folder is listed once (from the storage cache when
    there is one), and only for a playlist; a folder that can't be listed gives none."""
    load()
    keys = list(keys)
    taken = set(keys) | set(_data["games"]) | set(_owner)  # a disc that is a record, or becomes one, isn't a file too
    wanted = [k for k in keys if k.lower().endswith(".m3u") and k not in _data["games"] and k not in _owner]
    out = {}
    for system in sorted({k.partition("/")[0] for k in wanted}):
        try:
            in_storage = store.folder_keys(system, say=False)
        except (*s3.ERRORS, SystemExit):  # storage can't be listed (ui.fail raises SystemExit): no files
            continue
        groups = m3u.file_groups(in_storage)
        out.update({k: [f for f in groups[k][1:] if f not in taken] for k in wanted
                    if k.partition("/")[0] == system and k in in_storage and groups.get(k, [None])[0] == k})
    return out


def _record(data, key, files):
    """The game's record, created when it has none: a new one gets files.get(key) (its other discs) as its files."""
    rec = data["games"].get(key)
    if rec is None:
        rec = data["games"][key] = {"tags": []}
        mine = [f for f in files.get(key, ()) if f not in data["games"]]  # another machine may have made one a record
        if mine:
            rec["files"] = mine
    return rec


def _change_one(data, key, add, remove, files):
    if key not in data["games"] and not add:
        return
    rec = _record(data, key, files)
    rec["tags"] = sorted((set(rec["tags"]) | set(add)) - set(remove))


def change_game_tags(key, add=(), remove=()):
    """The game gets the tags in add and loses those in remove; the others it has in storage are kept. A record made
    for a multi-disc game gets its other discs as files (discs)."""
    files = discs([key]) if add else {}
    return _write(lambda data: _change_one(data, key, add, remove, files))


def change_games_tags(changes):
    """change_game_tags for every game of {key: (add, remove)}, in one write."""
    files = discs([k for k, (add, _) in changes.items() if add])

    def change(data):
        for key, (add, remove) in changes.items():
            _change_one(data, key, add, remove, files)
    return _write(change)


def add_tags(pairs):
    """One write: each game of {key: [tag ids]} gets the ids, on top of the tags it has (a new record its discs)."""
    files = discs(pairs)

    def change(data):
        for key, ids in pairs.items():
            rec = _record(data, key, files)
            rec["tags"] = sorted({*rec["tags"], *ids})
    return _write(change)


def retag_games(tag_id, add=(), remove=(), files=None):
    """One write: the tag goes on the games in add (files: {key: the extra files its record gets}; a key it doesn't
    name gets its discs when its record is new) and off those in remove."""
    files = {**discs([k for k in add if not (files or {}).get(k)]), **{k: v for k, v in (files or {}).items() if v}}

    def change(data):
        for key in add:
            rec = _record(data, key, files)
            rec["tags"] = sorted({*rec["tags"], tag_id})
            if files.get(key) and "files" not in rec:
                rec["files"] = list(files[key])
        for key in remove:
            if key in data["games"]:
                data["games"][key]["tags"] = _replace(data["games"][key]["tags"], tag_id, None)
    return _write(change)


def define_tag(tag_id, fields):
    """Create the tag, or update the given fields of it (a field set to None is removed)."""
    def change(data):
        tag = data["tags"].setdefault(tag_id, {})
        tag.update({k: v for k, v in fields.items() if v is not None})
        for k, v in fields.items():
            if v is None:
                tag.pop(k, None)
    return _write(change)


def define_missing(defs):
    """One write: each {id: {"name", "emoji", ...}} of defs is created unless the id is already a tag or its emoji
    belongs to a tag (judged on the fresh file). Returns the sorted ids it skipped."""
    skipped = []

    def change(data):
        skipped.clear()
        for tag_id, fields in defs.items():
            if tag_id in data["tags"] or any(t.get("emoji") == fields["emoji"] for t in data["tags"].values()):
                skipped.append(tag_id)
            else:
                data["tags"][tag_id] = dict(fields)
    _write(change)
    return sorted(skipped)


def _retag(data, old, new):
    for rec in data["games"].values():
        rec["tags"] = _replace(rec["tags"], old, new)
    for key, ids in data["declined"].items():
        data["declined"][key] = _replace(ids, old, new)


def _retarget_limits(old, new):
    """The surprise_tags setting and every card's surprise_tags with old swapped for new (dropped when new is None);
    written only where something changed."""
    ids = usersettings.load_settings().get("surprise_tags")
    if isinstance(ids, list) and old in ids:
        usersettings.save_setting("surprise_tags", _replace(ids, old, new) or None)
    cards = store.load_cards()
    changed = False
    for entry in cards.values():
        ids = entry.get("surprise_tags") if isinstance(entry, dict) else None
        if isinstance(ids, list) and old in ids:
            kept = _replace(ids, old, new)
            if kept:
                entry["surprise_tags"] = kept
            else:
                del entry["surprise_tags"]
            changed = True
    if changed:
        store.write_cards(cards)


def merge_tag(src_id, dst_id):
    """Move src's games and declined suggestions to dst, then delete src. Raises ValueError when storage has no
    tag dst."""
    def change(data):
        if dst_id not in data["tags"]:
            raise ValueError(f"there is no tag {dst_id} in storage any more")
        data["tags"].pop(src_id, None)
        _retag(data, src_id, dst_id)
    result = _write(change)
    _retarget_limits(src_id, dst_id)
    return result


def delete_tag(tag_id):
    def change(data):
        data["tags"].pop(tag_id, None)
        _retag(data, tag_id, None)
    result = _write(change)
    _retarget_limits(tag_id, None)
    return result


def retarget(old_key, new_key):
    """A renamed ROM: its key as a record, a file, a variant bucket and a declined entry becomes new_key."""
    return retarget_many({old_key: new_key})


def retarget_many(moves):
    """Renamed ROMs ({old key: new key}, all at once, so chains and swaps work), in one write: each old key as a
    record, a file, a variant bucket and a declined entry becomes its new key."""
    swap = lambda k: moves.get(k, k)  # noqa: E731

    def change(data):
        games = {}
        for key, rec in data["games"].items():
            rec = copy.deepcopy(rec)
            if "files" in rec:
                rec["files"] = [swap(f) for f in rec["files"]]
            for v in rec.get("variants", ()):
                v["bucket"] = swap(v["bucket"])
                if "files" in v:
                    v["files"] = [swap(f) for f in v["files"]]
            key = swap(key)
            if key in games:  # the new key already had a record: both are kept
                have = games[key]
                have["tags"] = sorted(set(have["tags"]) | set(rec["tags"]))
                for field in ("files", "variants"):
                    if field in rec:
                        have[field] = have.get(field, []) + rec[field]
            else:
                games[key] = rec
        data["games"] = games
        declined = {moves[k]: data["declined"].pop(k) for k in list(data["declined"]) if k in moves}
        for key, ids in declined.items():
            data["declined"][key] = sorted(set(data["declined"].get(key, [])) | set(ids))
    return _write(change)


def forget_many(keys):
    """Games gone from storage (keys), in one write: each key's record goes, and the key leaves the other records' files,
    variants (a variant's own files too) and declined entries."""
    keys = set(keys)

    def change(data):
        for key in [k for k in data["games"] if k in keys]:
            del data["games"][key]
        for rec in data["games"].values():
            if "files" in rec:
                rec["files"] = [f for f in rec["files"] if f not in keys]
                if not rec["files"]:
                    del rec["files"]
            if "variants" in rec:
                rec["variants"] = [v for v in rec["variants"] if v["bucket"] not in keys]
                for v in rec["variants"]:
                    if "files" in v:
                        v["files"] = [f for f in v["files"] if f not in keys]
                if not rec["variants"]:
                    del rec["variants"]
        for key in [k for k in data["declined"] if k in keys]:
            del data["declined"][key]
    return _write(change)


def decline(pairs):
    """Remember {key: [tag ids]} as suggestions the user turned down."""
    def change(data):
        for key, ids in pairs.items():
            data["declined"][key] = sorted(set(data["declined"].get(key, [])) | set(ids))
    return _write(change)


def edit_variants(add, remove):
    """One write on a fresh copy of the file: each remove ({"game", "bucket"}) leaves the game's variants, each add
    ({"game", "bucket", "note", "files"?}) joins them unless that bucket is there. A game with no record is skipped,
    never created. Returns (the keys of the games changed, the keys skipped), both sorted."""
    changed, missing = set(), set()

    def change(data):
        changed.clear()
        missing.clear()
        for key in sorted({x["game"] for x in [*add, *remove]}):
            rec = data["games"].get(key)
            if rec is None:
                missing.add(key)
                continue
            gone = {r["bucket"] for r in remove if r["game"] == key}
            variants = [v for v in rec.get("variants", ()) if v["bucket"] not in gone]
            for a in add:
                if a["game"] == key and all(v["bucket"] != a["bucket"] for v in variants):
                    entry = {"bucket": a["bucket"], "note": a["note"]}
                    if a.get("files"):
                        entry["files"] = list(a["files"])
                    variants.append(entry)
            if variants != rec.get("variants", []):
                changed.add(key)
                if variants:
                    rec["variants"] = variants
                else:
                    rec.pop("variants", None)
    _write(change)
    return sorted(changed), sorted(missing)
