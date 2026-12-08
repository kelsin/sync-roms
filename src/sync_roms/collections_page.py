"""The data of the collections page (`sync-roms site page`): collections, their games, tags and pictures."""
import base64
import concurrent.futures
import hashlib
import io
import json
import os
import shutil
import tempfile
import urllib.parse

from . import collections, inventory, languages, metafilter, names, previews, s3, scrape_plan, store, tags, themeart, ui, usersettings

QUALITY = 80
BAND_WIDTH = 150
BAND_CROP = (50, 600, 343, 1050)  # the band's plain colour around the drawing in y 600..1050
GAME_WIDTHS = (("s", 96), ("l", 300))  # the published game pictures' suffixes and widths
CREDIT_TEXT = "Game art from ScreenScraper"
CREDIT_URL = "https://www.screenscraper.fr/"


def webp_bytes(path, width=None, crop=None):
    """The picture as WebP bytes, cropped to crop when given, then shrunk to width (never enlarged) when given; None when path is missing."""
    from PIL import Image
    if not os.path.exists(path):
        return None
    with Image.open(path) as image:
        image.load()
        if crop:
            image = image.crop(crop)
        if width and image.width > width:
            image = image.resize((width, max(1, round(image.height * width / image.width))), Image.LANCZOS)
        out = io.BytesIO()
        image.save(out, "WEBP", quality=QUALITY)
    return out.getvalue()


def webp_uri(path, width=None, crop=None):
    """A `data:` URI of the picture as WebP (see webp_bytes); None when path is missing."""
    data = webp_bytes(path, width, crop)
    return None if data is None else "data:image/webp;base64," + base64.b64encode(data).decode("ascii")


def _art(art_id, art_dir=None):
    """The collection's pictures by kind; a kind with no file is left out. Each is a `data:` URI, or with art_dir a
    file `<art_id>-<kind>.webp` written there and named `art/<art_id>-<kind>.webp`."""
    band = themeart.art_png(art_id)
    box = themeart.art_png(art_id, "art-box/Imgs_med")
    found = {"band": (band, BAND_WIDTH, BAND_CROP) if band else None,
             "box": (box, None, None) if box else None,
             "zelda": (os.path.join(themeart.ZELDA_ART, "Imgs_med", f"{art_id}.png"), None, None)}
    out = {}
    for kind, spec in found.items():
        data = webp_bytes(*spec) if spec else None
        if data is None:
            continue
        if art_dir is None:
            out[kind] = "data:image/webp;base64," + base64.b64encode(data).decode("ascii")
        else:
            name = f"{art_id}-{kind}.webp"
            os.makedirs(art_dir, exist_ok=True)
            with open(os.path.join(art_dir, name), "wb") as f:
                f.write(data)
            out[kind] = f"art/{name}"
    return out


def _finished(path):
    """{suffix: file} where the finished pictures of the cached thumbnail at path are kept (beside it, named for its
    version, so a replaced image or a changed width or quality makes new ones), or None when path isn't in the cache."""
    cache = os.path.join(store.cache_dir(), "preview-cache") + os.sep
    if not path.startswith(cache) or not path.endswith(".webp"):
        return None
    return {suffix: f"{path[:-len('.webp')]}.pg-{suffix}{width}q{QUALITY}.webp" for suffix, width in GAME_WIDTHS}


def _game_art(bucket, art_dir):
    """The game's picture paths `{"s": "art/games/<hash>-s.webp", "l": "art/games/<hash>-l.webp"}` (files written in
    art_dir/games), or None when it has no scraped picture. The name is a hash of the bucket key and the thumbnail's file
    name (which carries the image's version), so it tells nothing of the ROM and a new picture changes the page.
    The encoded pictures are kept in preview-cache/ beside the thumbnail (and linked from there), so an image that hasn't
    changed isn't encoded again."""
    path = previews.game_thumb(bucket)
    if not path:
        return None
    name = hashlib.sha1((bucket + "\0" + os.path.basename(path)).encode()).hexdigest()[:16]
    kept = _finished(path)
    datas = None
    if not kept or not all(os.path.exists(f) for f in kept.values()):
        try:
            datas = {suffix: webp_bytes(path, width) for suffix, width in GAME_WIDTHS}
        except Exception:  # noqa: BLE001 -- art is cosmetic: an unreadable image just gets none
            return None
        if None in datas.values():
            return None
        if kept:
            try:
                for suffix, data in datas.items():
                    store.replace_file(kept[suffix], data)
                folder, thumb = os.path.split(path)
                stem = thumb.rsplit(".", 2)[0]
                # finished pictures of the image's older versions
                previews.remove_older(folder, {os.path.basename(f) for f in kept.values()}, stem + ".",
                                      lambda old: old.startswith(stem + ".") and ".pg-" in old)
            except OSError:
                pass  # only the cache is lost: the pictures are encoded again next time
    folder = os.path.join(art_dir, "games")
    os.makedirs(folder, exist_ok=True)
    for suffix, _ in GAME_WIDTHS:
        dest = os.path.join(folder, f"{name}-{suffix}.webp")
        if datas:
            with open(dest, "wb") as f:
                f.write(datas[suffix])
            continue
        try:
            os.link(kept[suffix], dest)
        except OSError:  # another file system: copied instead
            shutil.copyfile(kept[suffix], dest)
    return {suffix: f"art/games/{name}-{suffix}.webp" for suffix, _ in GAME_WIDTHS}


def _game_arts(buckets, art_dir):
    """{bucket: _game_art} for the distinct buckets, made in parallel."""
    buckets = sorted(set(buckets))
    print(f"🖼️  Preparing pictures for {len(buckets)} games (reading each from storage or the local cache and resizing it; nothing is uploaded yet)…", flush=True)
    total, done = len(buckets), [0]
    bar = ui.ProgressBar(total, lambda: done[0] / max(total, 1), unit="games")
    results = {}
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futures = {pool.submit(_game_art, b, art_dir): b for b in buckets}
            pending = set(futures)
            try:
                while pending:
                    finished, pending = concurrent.futures.wait(pending, timeout=ui.POLL)
                    for future in finished:
                        results[futures[future]] = future.result()
                    done[0] = len(results)
                    bar.draw(done[0])
            except KeyboardInterrupt:  # the queued pictures must not run on
                pool.shutdown(wait=False, cancel_futures=True)
                raise
    finally:
        bar.clear()
    return {b: results[b] for b in buckets}


def system_sprites(systems, art_dir=None):
    """{system: picture} of its Pixel console sprite for those of systems the ES-DE Pixel theme draws, for the title
    cards of games with no picture: a `data:` URI, or with art_dir a file `systems/<name>.png` written there (one per
    sprite) and named `art/systems/<name>.png`. Each is the pixel page's file of that sprite, byte for byte and under
    its name (its icon id, else its ES-DE name), so on the CDN it is the pixel page's picture."""
    from .custom_themes.esde import systems as esde_systems
    from .custom_themes.pixel.sprite import render
    folders = {s["bucket"]: s["folders"].get("esde") for s in store.repo_json("systems")}
    drawn = esde_systems.sprites("CONSOLES")
    out, made = {}, {}
    for system in sorted(systems):
        name = folders.get(system)
        if name not in drawn:
            continue
        stem = esde_systems.ICONS.get(name, name)
        if stem not in made:
            png = io.BytesIO()
            render(drawn[name](), 1, "sel").save(png, "PNG")
            if art_dir is None:
                made[stem] = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode("ascii")
            else:
                os.makedirs(os.path.join(art_dir, "systems"), exist_ok=True)
                with open(os.path.join(art_dir, "systems", f"{stem}.png"), "wb") as f:
                    f.write(png.getvalue())
                made[stem] = f"art/systems/{stem}.png"
        out[system] = made[stem]
    return out


def _tag_definitions(strict=False):
    try:
        return tags.view_tags()
    except (SystemExit, *s3.ERRORS):
        if strict:
            raise
        ui.warn("Storage isn't reachable, so the page has no tags.")
        return {}


def _system_sizes(system):
    """(ROM sizes {key: bytes}, art bytes per ROM {key without extension: bytes}) of one system, from one listing of
    its folder and one of scrapes/<system>/ (inventory's, so the cache when there is one). Art is the scraped media
    only: not the Onion or Spruce pictures made from it, not metadata or state files."""
    roms = {k: v for k, v in inventory.files(f"{system}/").items() if isinstance(v, int)}
    art = {}
    for key, size in scrape_plan.scrape_listing(system).items():
        entry = scrape_plan.media_entry(key)
        if entry and entry[1] in scrape_plan.MEDIA_TYPES and isinstance(size, int):
            stem = f"{system}/{entry[0]}"
            art[stem] = art.get(stem, 0) + size
    return roms, art


def _sizes(systems, strict=False):
    """{system: _system_sizes}; {} (every size unknown) when storage isn't reachable, or with strict the error raised."""
    try:
        return {s: _system_sizes(s) for s in sorted(systems)}
    except (SystemExit, *s3.ERRORS):
        if strict:
            raise
        ui.warn("Storage isn't reachable, so the page has no sizes.")
        return {}


def _metadata(systems, strict=False):
    """{system: scraped metadata.json}; {} when storage isn't reachable (with strict, the error raised); a malformed
    file is {} for its own system, with a warning."""
    out = {}
    try:
        for system in sorted(systems):
            try:
                out[system] = scrape_plan.load_metadata(system)
            except ValueError as e:
                ui.warn(f"{system}: metadata.json is malformed ({e}), so its games have no scraped names or years.")
                out[system] = {}
    except (SystemExit, *s3.ERRORS):
        if strict:
            raise
        return {}  # the tags and sizes already warned about unreachable storage
    return out


def _years(metadata):
    """{system: {ROM path in the system folder: release year}} from the metadata (games with no year are left out)."""
    return {system: {rom: next(iter(v["year"])) for rom, entry in meta.items()
                     if (v := metafilter.values(entry)).get("year")}
            for system, meta in metadata.items()}


def _game_size(paths, listed):
    """{"rom", "art"} bytes of a game's files (listed: _system_sizes of its system), or None when storage has none of them."""
    if listed is None:
        return None
    roms, art = listed
    found = [p for p in paths if p in roms]
    if not found:
        return None
    return {"rom": sum(roms[p] for p in found), "art": sum(art.get(os.path.splitext(p)[0], 0) for p in found)}


def rom_url(base, path):
    """The link to a storage path under rom_base (from rom_base()): each segment quoted, so a space is %20."""
    return base + "/" + "/".join(urllib.parse.quote(part, safe="()") for part in path.split("/"))


def rom_base(public=False):
    """The `rom_base` setting without its trailing slash, for the local pages; None when unset, public or not http(s)."""
    base = None if public else usersettings.load_settings().get("rom_base")
    if not isinstance(base, str) or not base.strip():
        return None
    base = base.strip().rstrip("/")
    if not base.lower().startswith(("http://", "https://")):
        ui.warn("rom_base must start with http:// or https://, so the page has no ROM links.")
        return None
    return base


def page_data(public=False, art_dir=None, strict=False):
    """{"tags", "systems", "sprites", "collections"} for the page (sprites: system_sprites of its systems, files in art_dir with one), collections in load_collections() order. public leaves the
    games' storage paths out (the private page's games also get `urls`, parallel to `paths`, when `rom_base` is set); art_dir writes the pictures there as files (see _art) instead of embedding them. Storage
    that can't be reached leaves tags, sizes and scraped names out with a warning, or with strict raises (SystemExit
    or one of s3.ERRORS)."""
    if strict:
        s3.check_root()
    defined = _tag_definitions(strict)
    system_names = {s["bucket"]: store.short_name(s) for s in store.repo_json("systems")}
    loaded = collections.load_collections()
    sizes = _sizes({g["bucket"].partition("/")[0] for c in loaded for g in c["games"]}, strict)
    metadata = _metadata({g["bucket"].partition("/")[0] for c in loaded for g in c["games"]}, strict)
    years = _years(metadata)
    game_art = _game_arts([g["bucket"] for c in loaded for g in c["games"]], art_dir) if art_dir else {}
    base = rom_base(public)
    used, out = set(), []
    for collection in loaded:
        games = []
        for game in collection["games"]:
            bucket = game["bucket"]
            system = bucket.partition("/")[0]
            used.add(system)
            title = game.get("title")
            paths = [bucket, *game.get("files", ())]
            entry = {"title": names.scraped_name(metadata, bucket) or (title if isinstance(title, str) and title else names.title(bucket)),
                     "system": system,
                     "tags": [t for t in tags.view_tags_of(bucket) if t in defined] if defined else []}
            if not public:
                entry["paths"] = paths
                if base:
                    entry["urls"] = [rom_url(base, p) for p in paths]
            if languages.translated(bucket):
                entry["flag"] = languages.flag(bucket)
            size = _game_size(paths, sizes.get(system))
            if size:
                entry["size"] = size
            year = years.get(system, {}).get(bucket.partition("/")[2])
            if year:
                entry["year"] = year
            if game_art.get(bucket):
                entry["img"] = game_art[bucket]
            games.append(entry)
        games.sort(key=lambda g: store.sort_key(g["title"]))
        art_id = collection.get("art") or collection["id"]
        out.append({"id": collection["id"], "name": collection["name"], "description": collection["description"],
                    "art": _art(art_id, art_dir), "size": {k: sum(g.get("size", {}).get(k, 0) for g in games) for k in ("rom", "art")},
                    "games": games})
        if not public:
            out[-1]["export"] = collections._file_data(collection)
    carried = {t for c in out for g in c["games"] for t in g["tags"]}
    shown = {i: t for i, t in defined.items() if not i.startswith(tags.GENERATION_PREFIX) or i in carried}
    return {"tags": {i: {"name": t["name"], "emoji": t["emoji"]} for i, t in shown.items()},
            "systems": {s: system_names.get(s, s) for s in sorted(used)},
            "sprites": system_sprites(used, art_dir),
            "collections": out}


TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "collections-page")
TEMPLATE_FILES = ("page.html", "page.css", "page.js")


def DEFAULT_PATH():
    """The page `site page` writes without --out: `collections/` of the site `site share` serves (SITE_GAMES is
    its games page, next to it, and the site's own index.html redirects to the games page)."""
    return os.path.join(store.data_dir(), "share", "collections", "collections", "index.html")


SITE_GAMES = "../games/index.html"
REDIRECT = ('<!doctype html>\n<meta charset="utf-8">\n<title>Collections</title>\n'
            '<meta http-equiv="refresh" content="0; url={url}">\n<a href="{url}">Continue</a>\n')


def write_redirect(site):
    """The site's index.html, sending to games/index.html (a folder link opens as a listing from disk), unless it already does."""
    html = REDIRECT.format(url="games/index.html")
    path = os.path.join(site, "index.html")
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == html:
                return
    except (OSError, ValueError):
        pass
    os.makedirs(site, exist_ok=True)
    store.write_text(path, html)


def template_files():
    """{"page.html", "page.css", "page.js": text}: the page's template files."""
    files = {}
    for name in TEMPLATE_FILES:
        with open(os.path.join(TEMPLATE_DIR, name), encoding="utf-8") as f:
            files[name] = f.read()
    return files


def fill(html, data):
    """html with data (JSON, `<` escaped) in its empty page-data block."""
    block = json.dumps(data).replace("<", "\\u003c")
    return html.replace('id="page-data">{}<', f'id="page-data">{block}<', 1)


def render(data=None, games="games/index.html", art_dir=None, quests=None):
    """The page: the template with its style and script inlined and data (default page_data(art_dir=art_dir)) in its
    data block. With art_dir the games' pictures are files there (`art/games/`, named in the data relative to the page);
    quests, when given, is its link to the local quests page."""
    files = template_files()
    html = files["page.html"]
    html = html.replace('<link rel="stylesheet" href="page.css">', f"<style>\n{files['page.css']}</style>", 1)
    html = html.replace('<script src="page.js"></script>', f"<script>\n{files['page.js']}</script>", 1)
    if data is None:
        data = page_data(art_dir=art_dir)
        data["games"] = games  # the local games page next to it (games_page.write_local)
        if quests:
            data["quests"] = quests  # the local quests page (quests_page.write_local), only when it is built
    return fill(html, data)


def same_files(a, b):
    """True when the art folders a and b hold the same files, `games/` left out, with the same bytes (a missing folder
    counts as empty). The games' pictures in art/games/ are named by version, so the same page means the same ones:
    only the collections' art (named by id) and the sprites in systems/ (named by system) need comparing."""
    def files(root):
        found = []
        for d, subdirs, names in os.walk(root):
            if d == root and "games" in subdirs:
                subdirs.remove("games")
            found += [os.path.relpath(os.path.join(d, n), root) for n in names]
        return sorted(found)
    names = files(a)
    if names != files(b):
        return False
    for name in names:
        with open(os.path.join(a, name), "rb") as x, open(os.path.join(b, name), "rb") as y:
            if x.read() != y.read():
                return False
    return True



MARKER = ".sync-roms-page"  # in every art/ and games/ folder the local pages write: only those are ever replaced


def check_ours(folder, allowed):
    """ui.fail unless folder is missing, holds MARKER or holds only files allowed (relative path, `/`-separated) accepts
    (a folder written before the marker), so a page written next to the user's own art/ or games/ never deletes them."""
    if not os.path.isdir(folder) or os.path.exists(os.path.join(folder, MARKER)):
        return
    for d, _, fs in os.walk(folder):
        for f in fs:
            if not allowed(os.path.relpath(os.path.join(d, f), folder).replace(os.sep, "/")):
                ui.fail(f"{folder} wasn't made by sync-roms and would be replaced: write the page somewhere else with --out")


def art_file(rel):
    """True for a file the local pages write in their art/: `<id>-<kind>.webp`, `games/<hash>-<s|l>.webp` or
    `systems/<name>.png`."""
    if rel.count("/") == 1 and rel.startswith("systems/"):
        return rel.endswith(".png")
    return rel.endswith(".webp") and (rel.count("/") == 0 or (rel.count("/") == 1 and rel.startswith("games/")))


def _write_local(path, games, only_if_changed, quests=None):
    """Write the local page and its pictures (`art/` beside it, replaced whole); True when written."""
    folder = os.path.dirname(os.path.abspath(path))
    check_ours(os.path.join(folder, "art"), art_file)
    os.makedirs(folder, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        art_dir = os.path.join(staging, "art")
        html = render(games=games, art_dir=art_dir, quests=quests)
        if os.path.isdir(art_dir):
            store.write_text(os.path.join(art_dir, MARKER), "")
        existing = os.path.join(folder, "art")
        if only_if_changed:
            try:
                with open(path, encoding="utf-8") as f:
                    unchanged = f.read() == html
            except (OSError, ValueError):
                unchanged = False
            if unchanged and same_files(art_dir, existing):
                return False
        shutil.rmtree(existing, ignore_errors=True)
        if os.path.isdir(art_dir):
            os.rename(art_dir, existing)
    store.write_text(path, html)
    return True


def write_page(path, games="games/index.html", quests=None):
    """Write the page to path (folders made, atomically) with its pictures in `art/` beside it; games is its link to the
    local games page, quests (when given) to the local quests page."""
    _write_local(path, games, False, quests)


def update_page(path, games="games/index.html", quests=None):
    """Write the page unless path already holds exactly it and its pictures. True when written (missing or out of date)."""
    return _write_local(path, games, True, quests)


def write_public(out_dir):
    """Build the public page in out_dir, emptied first: index.html (the template's page with its data, no game paths
    and no links elsewhere: the site's nav bar, see pages_site, has them), page.css, page.js and art/*.webp. Raises (see page_data's strict) when storage can't be
    reached, rather than writing a page with its tags, sizes or scraped names missing."""
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir)
    files = template_files()
    data = page_data(public=True, art_dir=os.path.join(out_dir, "art"), strict=True)
    data["credit"] = {"text": CREDIT_TEXT, "url": CREDIT_URL}
    store.write_text(os.path.join(out_dir, "index.html"), fill(files["page.html"], data))
    for name in ("page.css", "page.js"):
        store.write_text(os.path.join(out_dir, name), files[name])
