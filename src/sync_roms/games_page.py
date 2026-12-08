"""The data of the games page: every game in storage, with its system, tags, collections, languages and genre."""
import os
import posixpath
import shutil
import tempfile

from . import collections, collections_page, inventory, languages, listedit, metafilter, names, s3, scrape_plan, store, tags, ui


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


def _system_metadata(bucket):
    """A system's scraped metadata; {} with a warning when its metadata.json is malformed (storage errors propagate)."""
    try:
        return scrape_plan.load_metadata(bucket)
    except ValueError as e:
        ui.warn(f"{bucket}: metadata.json is malformed ({e}), so its games have no scraped names or genres.")
        return {}


def page_data(art_dir=None, base=None, local=False):
    """The games page's data block (see docs/superpowers/specs/2026-11-29-games-page-design.md): the systems, tags,
    collections and genres as lists (systems and tags only those a game has), and a row per game that refers to them
    by index; `sprites` is collections_page.system_sprites of its systems (files in art_dir with one). With art_dir, each game's pictures (96 and 300 px) are written in its `games/` (collections_page._game_arts)
    and named in `img` as `{"s": "art/games/<hash>-s.webp", "l": ...-l.webp}`, so art_dir is the page's `art/`. With base (the `rom_base` setting, local page only) each game also has `u`, the links to its files (a playlist's discs after it). Each game also has `f`, its file names for a tooltip: the storage keys (`<system>/<file>`) with base or local, else only the file names. Raises (SystemExit or one of s3.ERRORS) when storage can't be reached."""
    s3.check_root()
    defined = tags.view_tags()
    loaded = collections.load_collections()
    found = {}  # bucket -> (system, rows, playlist groups, metadata)
    names.preload([system["bucket"] for system in store.repo_json("systems") if system["bucket"] != "ports"])
    for system in store.repo_json("systems"):
        if system["bucket"] == "ports":
            continue
        rows, groups = _rows(system)
        if rows:
            found[system["bucket"]] = (system, rows, groups, _system_metadata(system["bucket"]))
    metadata = {bucket: meta for bucket, (_, _, _, meta) in found.items()}

    all_keys = [key for _, rows, _, _ in found.values() for key, _ in rows]
    systems = sorted(found, key=lambda b: (store.short_name(found[b][0]).casefold(), b))
    carried = {t for key in all_keys for t in tags.view_tags_of(key) if t in defined}
    tag_ids = sorted(carried, key=lambda t: (defined[t]["name"].casefold(), t))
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

    art = collections_page._game_arts(all_keys, art_dir) if art_dir else {}

    games = []
    for bucket, (_, rows, groups, _) in found.items():
        for key, row_title in rows:
            game = {"t": names.scraped_name(metadata, key) or saved_titles.get(key) or row_title,
                    "s": system_index[bucket]}
            vals = values[key]
            if vals.get("year"):
                game["y"] = next(iter(vals["year"]))
            own_tags = sorted(tag_index[t] for t in tags.view_tags_of(key) if t in tag_index)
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
                game["img"] = art[key]
            game["f"] = [k if base or local else posixpath.basename(k) for k in groups.get(key, [key])]
            if base:
                game["u"] = [collections_page.rom_url(base, k) for k in groups.get(key, [key])]
            games.append((store.sort_key(game["t"]), key, game))
    games.sort(key=lambda g: g[:2])

    return {"systems": [[b, store.short_name(found[b][0])] for b in systems],
            "sprites": collections_page.system_sprites(systems, art_dir),
            "tags": [[t, defined[t]["name"], defined[t]["emoji"]] for t in tag_ids],
            "collections": [[c["id"], c["name"]] for c in loaded],
            "genres": genres,
            "flags": {"En": languages.US, **languages.LANGUAGE_FLAGS},
            "games": [game for _, _, game in games]}


TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "games-page")
TEMPLATE_FILES = ("page.html", "page.css", "page.js")


def write_public(out_dir, collections_url="../"):
    """Build the public games page in out_dir, emptied first: index.html (the template with page_data, the collections
    page its pills link to at collections_url and the ScreenScraper credit), page.css, page.js and every game's pictures in
    art/games/. Raises, as page_data does, when storage can't be reached, leaving out_dir as it was."""
    _write(out_dir, collections_url, None)


def write_local(page_path, games_dir=None, collections_url="../", quests_url=None):
    """Build the local games page in games_dir (default `games/` next to the collections page at page_path), linking to
    the collections page at collections_url and, when given, the local quests page at quests_url; with `rom_base` set
    each game links to its files there (see write_public; no credit and no link home). Raises, as page_data does, when
    storage can't be reached."""
    _write(games_dir or os.path.join(os.path.dirname(os.path.abspath(page_path)), "games"), collections_url,
           collections_page.rom_base() or None, local=True, quests_url=quests_url)


def update_local(page_path, games_dir, collections_url="../", quests_url=None):
    """Build the local games page as write_local does, unless games_dir already holds exactly that index.html and art/
    (the games' pictures are named by their image's version, so the same page means the same ones; the sprites are
    compared). True when written (missing or out of date)."""
    return _write(games_dir, collections_url, collections_page.rom_base() or None, only_if_changed=True, local=True,
                  quests_url=quests_url)


def _write(out_dir, collections_url, base, local=False, only_if_changed=False, quests_url=None):
    files = {}
    for name in TEMPLATE_FILES:
        with open(os.path.join(TEMPLATE_DIR, name), encoding="utf-8") as f:
            files[name] = f.read()
    if local:
        collections_page.check_ours(out_dir, lambda rel: rel in ("index.html", "page.css", "page.js") or (
            rel.startswith("art/") and collections_page.art_file(rel[len("art/"):])))
    parent = os.path.dirname(os.path.abspath(out_dir))
    os.makedirs(parent, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as staging:
        art_dir = os.path.join(staging, "art")
        data = page_data(art_dir, base, local)  # before out_dir is emptied, so storage that can't be reached leaves the old page
        data["collections_page"] = collections_url
        if quests_url:
            data["quests_page"] = quests_url
        if not base:
            data["credit"] = {"text": collections_page.CREDIT_TEXT, "url": collections_page.CREDIT_URL}
        html = collections_page.fill(files["page.html"], data)
        if only_if_changed:
            try:
                with open(os.path.join(out_dir, "index.html"), encoding="utf-8") as f:
                    if f.read() == html and collections_page.same_files(art_dir, os.path.join(out_dir, "art")):
                        return False
            except (OSError, ValueError):
                pass
        shutil.rmtree(out_dir, ignore_errors=True)
        os.makedirs(out_dir)
        if os.path.isdir(art_dir):
            os.rename(art_dir, os.path.join(out_dir, "art"))
    store.write_text(os.path.join(out_dir, "index.html"), html)
    for name in ("page.css", "page.js"):
        store.write_text(os.path.join(out_dir, name), files[name])
    if local:
        store.write_text(os.path.join(out_dir, collections_page.MARKER), "")
    return True
