"""`sync-roms exo tags`, the logic: eXoDOS's and eXoScummVM's LaunchBox XML (Series and Genre of each game) read from the
pack's metadata zip, matched to the zips in storage, and turned into tag suggestions (through the repo's exo-tags.json)
and picks for collections named like a series, reviewed in one list (run) before they are saved."""
import contextlib
import json
import os
import re
import xml.etree.ElementTree as ET
import zipfile

from . import collections as collections_mod, edit, exo_torrent, inventory, names, picker, s3, scrape_plan, \
    scummvm_exo_meta, scummvm_unpack, store, tags, ui

DOS_XML = ("xml/all/MS-DOS.xml",)
_SUFFIXES = ("series", "universe", "games", "licensees", "variants")
_metadata = {}


@contextlib.contextmanager
def xml_source(torrent):
    """(a readable path of the torrent's archived LaunchBox XML zip in storage, its member names): eXoDOS's
    os/exo/<stem>/Content/XODOSMetadata.zip, eXoScummVM's Content/XOScummVMMetadata.zip. Fails naming the key when
    it isn't in storage."""
    if torrent.pack == "eXoDOS":
        zip_name, members = "XODOSMetadata.zip", DOS_XML
    elif torrent.pack == "eXoScummVM":
        zip_name, members = "XOScummVMMetadata.zip", scummvm_exo_meta.XMLS
    else:
        ui.fail(f"{torrent.pack} has no eXo tags metadata (only eXoDOS and eXoScummVM)", 2)
    key = f"os/exo/{torrent.stem}/Content/{zip_name}"
    s3.check_root()
    if key not in set(inventory.files(f"os/exo/{torrent.stem}/Content/", sizes=False)) and not inventory.uncached([key]):
        ui.fail(f"No eXo metadata zip in storage at {key}", 2)
    with scummvm_unpack.source(key) as path:
        yield path, members


def _split(text):
    return [part for p in (text or "").split(";") if (part := p.strip())]


def read_games(xml_text):
    """{bat stem casefolded: {"stem", "series", "genres", "genre"}} of a LaunchBox XML's games; `Playlist:` series are
    dropped and games not run by a .bat are skipped."""
    found = {}
    for game in ET.fromstring(xml_text.lstrip("﻿").encode("utf-8")).iter("Game"):
        path = (game.findtext("ApplicationPath") or "").strip()
        if not path.lower().endswith(".bat"):
            continue
        stem = path.replace("\\", "/").rsplit("/", 1)[-1][:-4]
        found[stem.casefold()] = {
            "stem": stem, "series": [s for s in _split(game.findtext("Series")) if not s.startswith("Playlist:")],
            "genres": _split(game.findtext("Genre")), "genre": (game.findtext("Genre") or "").strip()}
    return found


def pack_games(torrent):
    """({storage key: game}, how many of the torrent's games have no zip in storage): every XML of the pack matched,
    case ignored, to the top-level zips of the pack's storage folder (ignored ROMs aren't listed)."""
    bucket = "dos" if torrent.pack == "eXoDOS" else "scummvm"
    xml = {}
    with xml_source(torrent) as (path, members):
        try:
            with zipfile.ZipFile(path) as z:
                names = set(z.namelist())
                for member in members:
                    if member in names:
                        xml.update(read_games(z.read(member).decode("utf-8-sig")))
        except (zipfile.BadZipFile, ET.ParseError, UnicodeDecodeError, OSError) as e:
            ui.fail(f"Couldn't read the eXo metadata zip of {torrent.stem}: {e}", 2)
    zips = {}
    for key in inventory.files(f"{bucket}/", sizes=False):
        name = key[len(bucket) + 1:]
        if "/" not in name and name.lower().endswith(".zip"):
            zips[os.path.splitext(name)[0].casefold()] = key
    found = {zips[stem]: game for stem, game in xml.items() if stem in zips}
    return found, len(xml) - len(found)


def norm(name, exo=False):
    """A name to compare a collection's with an eXo series: casefolded, on the eXo side without a trailing series word,
    split on non-alphanumerics, each word without a trailing `s`, joined."""
    words = name.casefold().split()
    if exo and words and words[-1] in _SUFFIXES:
        words.pop()
    return "".join(w[:-1] if w.endswith("s") else w for w in re.findall(r"[^\W_]+", " ".join(words)))


def _scraped_genre(key):
    bucket, _, rom = key.partition("/")
    if bucket not in _metadata:
        try:
            _metadata[bucket] = scrape_plan.load_metadata(bucket)
        except ValueError as e:
            ui.warn(f"Couldn't read {bucket}'s scraped metadata ({e}); its games count as having no genre")
            _metadata[bucket] = {}
    entry = _metadata[bucket].get(rom)
    genre = entry.get("genre") if isinstance(entry, dict) else None
    return genre.strip() if isinstance(genre, str) else ""


def suggest(games, mapping, collections, declined_picks):
    """The suggestions for games ({key: game}, see pack_games) under the repo's mapping: {"tags", "new_tags", "picks",
    "unknown_series", "unknown_genres", "bad_ids"} (see the design). Genre tags only for a game ScreenScraper gave no
    genre (or the genre eXo has itself)."""
    _metadata.clear()
    data = tags.load()
    known = set(data["tags"]) | set(mapping["tags"])
    out_tags, bad = {}, set()
    unknown = {"series": {}, "genres": {}}
    for key, game in sorted(games.items()):
        ids = []
        for kind, values in (("series", game["series"]), ("genres", game["genres"])):
            for value in values:
                if value not in mapping[kind]:
                    unknown[kind][value] = unknown[kind].get(value, 0) + 1
        for value in game["series"]:
            ids += mapping["series"].get(value, [])
        scraped = _scraped_genre(key)
        if not scraped or scraped == game["genre"]:
            for value in game["genres"]:
                ids += mapping["genres"].get(value, [])
        have = set(tags.tags_of(key)) | set(data["declined"].get(key, ()))
        bad.update(i for i in ids if i not in known)
        ids = sorted({i for i in ids if i in known} - have)
        if ids:
            out_tags[key] = ids
    new = sorted({i for ids in out_tags.values() for i in ids if i in mapping["tags"] and i not in data["tags"]})
    picks = {}
    for col in collections:
        want = norm(col["name"])
        if not want:
            continue
        held = set()
        for g in col["games"]:
            held.add(g["bucket"])
            held.update(g.get("files", ()))
        declined = set(declined_picks.get(col["id"], ()))
        keys = sorted(k for k, game in games.items()
                      if k not in held and k not in declined
                      and any(norm(s, exo=True) == want and not (s.split()[-1:] == ["variants"]
                                                                 and not mapping["series"].get(s))
                              for s in game["series"]))
        if keys:
            picks[col["id"]] = keys
    return {"tags": out_tags, "new_tags": new, "picks": picks, "unknown_series": unknown["series"],
            "unknown_genres": unknown["genres"], "bad_ids": sorted(bad)}


def _declined_path():
    return os.path.join(store.data_dir(), "exo-declined.json")


def load_declined_picks():
    """{collection id: [keys]}: the collection picks the user turned down (exo-declined.json), {} when there is none."""
    try:
        with open(_declined_path(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except ValueError as e:
        ui.fail(f"{_declined_path()} isn't valid JSON ({e})", 1)
    if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, list) and all(isinstance(i, str) for i in v)
            for k, v in data.items()):
        ui.fail(f"{_declined_path()} isn't valid JSON ({{collection id: [keys]}} expected)", 1)
    return data


def save_declined_picks(add):
    """Merge {collection id: [keys]} into exo-declined.json, each list sorted."""
    data = load_declined_picks()
    for col_id, keys in add.items():
        data[col_id] = sorted(set(data.get(col_id, ())) | set(keys))
    store.write_json(_declined_path(), dict(sorted(data.items())), **store.PRETTY)


def _summary(found, mapping, cols):
    """Print the counts and unknown values; drop (warning) new tags whose emoji an existing tag has."""
    existing = {t["emoji"] for t in tags.all_tags().values()}
    taken = [i for i in found["new_tags"] if mapping["tags"][i]["emoji"] in existing]
    for i in taken:
        ui.warn(f"New tag {i!r} not created: its emoji {mapping['tags'][i]['emoji']} is another tag's")
        for key in list(found["tags"]):
            found["tags"][key] = [t for t in found["tags"][key] if t != i]
            if not found["tags"][key]:
                del found["tags"][key]
    found["new_tags"] = [i for i in found["new_tags"] if i not in taken]
    n_tags = sum(map(len, found["tags"].values()))
    n_picks = sum(map(len, found["picks"].values()))
    print(f"🏷️  Tag suggestions: {ui.bold(str(n_tags))} for {len(found['tags'])} game(s)")
    print(f"✨ New tags: {ui.bold(str(len(found['new_tags'])))}")
    ui.print_head([f"{mapping['tags'][i]['emoji']} {mapping['tags'][i]['name']}" for i in found["new_tags"]], 20)
    print(f"📚 Collection picks: {ui.bold(str(n_picks))} in {len(found['picks'])} collection(s)")
    ui.print_head([f"{cols[c]['name']}: {len(keys)}" for c, keys in sorted(
        found["picks"].items(), key=lambda p: store.sort_key(cols[p[0]]["name"]))], 20)
    for kind, label in (("unknown_series", "series"), ("unknown_genres", "genres")):
        unknown = sorted(found[kind].items(), key=lambda v: (-v[1], v[0]))
        if unknown:
            print(ui.yellow(f"❓ {len(unknown)} eXo {label} exo-tags.json doesn't list:"))
            ui.print_head(unknown, 20, lambda v: f"{v[0]}  ({v[1]} game(s))")
    if found["bad_ids"]:
        ui.warn(f"exo-tags.json names tag ids that aren't tags: {', '.join(found['bad_ids'])}")
    return n_tags, n_picks


def tags_command(args):
    """exo tags [TORRENT ...]: run for the named torrents, or every stored eXoDOS and eXoScummVM one."""
    return run(exo_torrent.resolve_many(args.torrents, ("eXoDOS", "eXoScummVM")), dry_run=args.dry_run)


def run(torrents, dry_run=False):
    """The suggestions for the packs of torrents, as one list to toggle (all checked) after a summary; Enter (after
    a yes) adds the checked ones and turns down the others. --yes takes them all, --dry-run stops after the summary."""
    try:
        s3.check_root()
        games = {}
        for torrent in torrents:
            found, missing = pack_games(torrent)
            print(ui.bold(f"💾 {torrent.stem}") + ui.dim(f"  {len(found) + missing} game(s) read, {len(found)} in storage, "
                                                f"{missing} not in storage"))
            games.update(found)
        mapping = store.repo_json("exo-tags")
        cols = {c["id"]: c for c in collections_mod.load_collections()}
        found = suggest(games, mapping, list(cols.values()), load_declined_picks())
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    except ValueError as e:  # tags.json in storage isn't valid JSON
        ui.fail(f"{e}", 1)
    n_tags, n_picks = _summary(found, mapping, cols)
    if not n_tags + n_picks:
        print("🏷️  No new eXo suggestions.")
        return 0
    if dry_run:
        print(ui.yellow("\n🧪 Dry run — nothing saved"))
        return 0
    if not ui.ASSUME_YES and not ui.has_terminal():
        ui.fail("Pass --yes to save every suggestion without a terminal to review them on", 2)
    defs = {**tags.all_tags(), **{i: mapping["tags"][i] for i in found["new_tags"]}}
    rows = []  # (sort key, toggler row, kind, id)
    pairs = [("tag", key, i) for key, ids in found["tags"].items() for i in ids]
    pairs += [("collection", key, c) for c, keys in found["picks"].items() for key in keys]
    for kind, key, ident in pairs:
        title = names.title(key)
        name = defs[ident]["name"] if kind == "tag" else cols[ident]["name"]
        rows.append(((name.casefold(), kind == "collection", store.sort_key(title), key), kind, ident,
                     ({"bucket": "", "games": [{"bucket": key}]}, key, title, edit.game_label(key))))
    rows.sort(key=lambda r: r[0])
    for n, row in enumerate(rows):  # each row has its own listing (named by its number, as the toggler keys them)
        row[3][0]["bucket"] = str(n)

    def cell(kind, ident):
        if kind == "collection":
            return f"  📚 {cols[ident]['name']}"
        return f"  {defs[ident]['emoji']} {defs[ident]['name']}" + (" (new)" if ident in found["new_tags"] else "")
    if not ui.ASSUME_YES:
        edit.toggle_games("🏷️  eXo suggestions — ✅ add it, ⬜ don't suggest it again", [r[3] for r in rows],
                          notes=False, tag_filter=False,
                          extra_columns=[picker.Column("tag", "Tag", True, searchable=True)],
                          extra_cells=[[(cell(kind, ident), "")] for _, kind, ident, _ in rows],
                          extra_values=lambda n, col: cell(*rows[n][1:3]).strip().casefold() if col == "tag" else None)
    accepted, declined, picks, declined_picks = {}, {}, {}, {}
    for _, kind, ident, (entry, key, _, _) in rows:
        if kind == "tag":
            (accepted if entry["games"] else declined).setdefault(key, []).append(ident)
        else:
            (picks if entry["games"] else declined_picks).setdefault(ident, []).append(key)
    new = sorted({i for ids in accepted.values() for i in ids} & set(found["new_tags"]))
    n_add, n_decline = sum(map(len, accepted.values())), sum(map(len, declined.values()))
    n_pick, n_decline_pick = sum(map(len, picks.values())), sum(map(len, declined_picks.values()))
    if not ui.confirm(f"🏷️  Add {n_add} tag(s) (creating {len(new)} new tag(s)), add {n_pick} game(s) to collections "
                      f"and turn down {n_decline + n_decline_pick}?", default=True):
        print("Nothing was saved.")
        return 0
    try:
        for i in tags.define_missing({i: mapping["tags"][i] for i in new}):
            ui.warn(f"New tag {i!r} not created: it or its emoji is already a tag in storage")
        if accepted:
            tags.add_tags(accepted)
        if declined:
            tags.decline(declined)
    except (*s3.ERRORS, ValueError) as e:  # ValueError: tags.json in storage isn't valid JSON
        ui.fail(f"Couldn't save the tags in storage: {e}", 1)
    try:
        fresh = {c["id"]: c for c in collections_mod.load_collections()}
        for col_id, keys in picks.items():
            col = fresh.get(col_id)
            if col is None:
                ui.warn(f"Collection {cols[col_id]['name']!r} is gone; its picks weren't added")
                continue
            held = {k for g in col["games"] for k in (g["bucket"], *g.get("files", ()))}
            col["games"] = col["games"] + [{"title": names.title(k), "system": k.partition("/")[0], "bucket": k}
                                           for k in keys if k not in held]
            collections_mod.save_collection(col)
        if declined_picks:
            save_declined_picks(declined_picks)
    except OSError as e:
        ui.fail(f"Couldn't save the collections: {e}", 1)
    print(f"🏷️  Added {n_add} tag(s) to {len(accepted)} game(s) ({len(new)} new tag(s)), {n_pick} game(s) to "
          f"{len(picks)} collection(s); turned down {n_decline + n_decline_pick}.")
    return 0
