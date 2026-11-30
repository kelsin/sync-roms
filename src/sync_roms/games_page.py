"""The data of the games page: every game in storage, with its system, tags, collections, languages and genre."""
import os
import posixpath

from . import collections, collections_page, inventory, languages, listedit, metafilter, names, s3, scrape_plan, store, tags


def _rows(system):
    """[(key, row title)] of a system's games in storage: listedit's rows (discs folded into their playlist, Vita
    extras out) without its BIOS zips and folder keys; and the system's playlist groups."""
    in_storage = set(inventory.files(system["bucket"] + "/", sizes=False))
    bios = {posixpath.basename(k) for k in system.get("bios", {}).get("rom_files", ())}
    rows = [(key, title) for _, key, title, _ in listedit.system_rows({**system, "games": []}, in_storage)
            if not key.endswith("/") and posixpath.basename(key) not in bios]
    return rows, listedit.playlist_groups(in_storage)


def _indexes(items):
    return {item: i for i, item in enumerate(items)}


def page_data(art_dir=None):
    """The games page's data block (see docs/superpowers/specs/2026-11-29-games-page-design.md): the systems, tags,
    collections and genres as lists, and a row per game that refers to them by index. With art_dir, each game's
    96 px picture is written there (collections_page._game_arts) and named in `img`; `big` marks a game that also
    has the 300 px one. Raises (SystemExit or one of s3.ERRORS) when storage can't be reached."""
    s3.check_root()
    defined = tags.all_tags()
    loaded = collections.load_collections()
    found = {}  # bucket -> (system, rows, playlist groups, metadata)
    for system in store.repo_json("systems"):
        if system["bucket"] == "ports":
            continue
        rows, groups = _rows(system)
        if rows:
            found[system["bucket"]] = (system, rows, groups, scrape_plan.load_metadata(system["bucket"]))
    metadata = {bucket: meta for bucket, (_, _, _, meta) in found.items()}

    systems = sorted(found, key=lambda b: (store.short_name(found[b][0]).casefold(), b))
    tag_ids = sorted(defined, key=lambda t: (defined[t]["name"].casefold(), t))
    system_index, tag_index = _indexes(systems), _indexes(tag_ids)

    saved_titles, members = {}, []
    for collection in loaded:
        keys = set()
        for game in collection["games"]:
            keys.update([game["bucket"], *game.get("files", ())])
            title = game.get("title")
            if isinstance(title, str) and title:
                saved_titles.setdefault(game["bucket"], title)
        members.append(keys)

    values = {}  # key -> metafilter.values of its metadata entry
    for bucket, (_, rows, _, meta) in found.items():
        for key, _ in rows:
            values[key] = metafilter.values(meta.get(key.partition("/")[2]))
    genres = [g for g, _ in metafilter.counts(values, list(values), "genre")]
    genre_index = {g.casefold(): i for i, g in enumerate(genres)}

    all_keys = [key for _, rows, _, _ in found.values() for key, _ in rows]
    art = collections_page._game_arts(all_keys, art_dir, ("s",)) if art_dir else {}

    games = []
    for bucket, (_, rows, groups, _) in found.items():
        for key, row_title in rows:
            game = {"t": names.scraped_name(metadata, key) or saved_titles.get(key) or row_title,
                    "s": system_index[bucket]}
            vals = values[key]
            if vals.get("year"):
                game["y"] = next(iter(vals["year"]))
            own_tags = sorted(tag_index[t] for t in tags.tags_of(key) if t in tag_index)
            if own_tags:
                game["g"] = own_tags
            group = set(groups.get(key, [key]))
            in_collections = [i for i, keys in enumerate(members) if group & keys]
            if in_collections:
                game["c"] = in_collections
            codes, from_region = languages.codes(key)
            if codes:
                game["l"] = codes
                if from_region:
                    game["lr"] = 1
            if languages.translated(key):
                game["tr"] = 1
            if vals.get("genre"):
                game["n"] = genre_index[next(iter(vals["genre"])).casefold()]
            if art.get(key):
                name = posixpath.basename(art[key])
                game["img"] = name
                if os.path.exists(os.path.join(art_dir, "games", f"{name}-l.webp")):
                    game["big"] = 1
            games.append((store.sort_key(game["t"]), key, game))
    games.sort(key=lambda g: g[:2])

    return {"systems": [[b, store.short_name(found[b][0])] for b in systems],
            "tags": [[t, defined[t]["name"], defined[t]["emoji"]] for t in tag_ids],
            "collections": [[c["id"], c["name"]] for c in loaded],
            "genres": genres,
            "flags": {"En": languages.US, **languages.LANGUAGE_FLAGS},
            "games": [game for _, _, game in games]}
