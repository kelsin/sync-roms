"""The data of the Quests page: the Quests app's completed quests (quests_history), with their games' pictures."""
import os
import posixpath
import shutil
import tempfile

from . import collections_page, games_page, inventory, quests_history, s3, store

# The quest types of the history format, in its order; records of any other type are left out of the page.
TYPES = (("play_time", "Play time"), ("system_time", "System time"), ("game_time", "Game time"), ("bonus", "Bonus"),
         ("variety", "Variety"), ("sampler", "Sampler"), ("comeback", "Comeback"), ("new_game", "New game"))
LAYOUTS = ("spruce", "esde")  # the layouts the Quests app runs on, whose ROM folders its `game` paths name


def folder_buckets():
    """{ROM folder name: system bucket} of the spruce then esde layouts' folders, by exact name (spruce `ARCADE` is
    fbneo, esde `arcade` the arcade system); the first system with a folder name wins, and `ports` is left out. Known
    limit: a folder two systems share (spruce `MSX`: msx and msx2; esde `n3ds`: 3ds and n3ds) maps to the first."""
    out = {}
    systems = [s for s in store.repo_json("systems") if s["bucket"] != "ports"]
    for layout in LAYOUTS:
        for system in systems:
            folder = system["folders"].get(layout)
            if folder:
                out.setdefault(folder, system["bucket"])
    return out


def storage_key(game, folders):
    """The storage key `<bucket>/<file>` of a Quests `game` path `Roms/<folder>/<file>`, or None when it isn't one or
    its folder is no system's in folders (folder_buckets)."""
    if not isinstance(game, str):
        return None
    parts = game.split("/", 2)
    if len(parts) < 3 or parts[0].casefold() != "roms" or not parts[2]:
        return None
    bucket = folders.get(parts[1])
    return f"{bucket}/{parts[2]}" if bucket else None


def have_history():
    """True when the merged history file exists."""
    return os.path.isfile(quests_history.PATH())


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _file_title(game):
    return os.path.splitext(posixpath.basename(game.rstrip("/")))[0] or None


def page_data(art_dir=None, local=False):
    """The Quests page's data block: `systems` ([bucket or ROM folder, name]), `sprites`, `devices` ([its index as a
    string, its card's latest device name]: no card ids), `types` ([id, label], those done), `summary` (`done`, credited `seconds`, `first` and
    `last` completion, `types` and `devices` as [quests, seconds] by index), `quests` (newest first: `ty`, `s`,
    `d`, `t`, `at`, `from`, `tg`, `cr` [[title, seconds]], `img`) and `games` (per game: `t`, `s`, `n` quests, `sec`
    credited, `last`, `img`; most credited first). With art_dir, the pictures of the games storage holds are written
    in its `games/` as the games page does. local adds `id` and `f`, the quest's id and `game` path, for a tooltip. Raises
    FileNotFoundError without a history file, and (SystemExit or one of s3.ERRORS) when storage can't be reached."""
    if not have_history():
        raise FileNotFoundError(quests_history.PATH())
    s3.check_root()
    known = dict(TYPES)
    records = [r for r in quests_history.load() if r.get("type") in known]
    folders = folder_buckets()
    systems_by_bucket = {s["bucket"]: s for s in store.repo_json("systems")}

    def game_of(path):
        key = storage_key(path, folders)
        return key, key.partition("/")[0] if key else None

    buckets = set()
    for r in records:
        for path in [r.get("game"), *(c.get("game") for c in _credited(r))]:
            key, bucket = game_of(path)
            if bucket:
                buckets.add(bucket)
    metadata = {b: games_page._system_metadata(b) for b in sorted(buckets)}
    in_storage = set()
    for bucket in sorted(buckets):
        in_storage.update(inventory.files(bucket + "/", sizes=False))

    def title_of(path, saved=None):
        key, _ = game_of(path)
        scraped = metadata.get(key.partition("/")[0], {}).get(key.partition("/")[2]) if key else None
        name = scraped.get("name") if isinstance(scraped, dict) else None
        if isinstance(name, str) and name:
            return name
        if isinstance(saved, str) and saved:
            return saved
        return _file_title(path) if isinstance(path, str) else None

    def system_of(record):
        key, bucket = game_of(record.get("game"))
        if bucket:
            return bucket
        folder = record.get("system")
        if not isinstance(folder, str) or not folder:
            game = record.get("game")
            parts = game.split("/") if isinstance(game, str) else []
            folder = parts[1] if len(parts) > 2 and parts[0].casefold() == "roms" else None
        if not folder:
            return None
        return folders.get(folder, folder)

    latest = {}  # card -> (completed_at, device)
    for r in records:
        card, device = r.get("card"), r.get("device")
        if isinstance(card, str) and card and isinstance(device, str) and device:
            at = r.get("completed_at") if _number(r.get("completed_at")) else float("-inf")
            if card not in latest or at >= latest[card][0]:
                latest[card] = (at, device)
    devices = sorted(latest, key=lambda c: (latest[c][1].casefold(), c))
    device_index = {c: i for i, c in enumerate(devices)}
    type_ids = [t for t, _ in TYPES if any(r["type"] == t for r in records)]
    type_index = {t: i for i, t in enumerate(type_ids)}

    used_systems, rows, totals = set(), [], {}
    for r in records:
        credited = []
        for c in _credited(r):
            seconds = c.get("seconds") if _number(c.get("seconds")) else 0
            if isinstance(c.get("game"), str):
                credited.append((c["game"], seconds))
        system = system_of(r)
        quest = {"ty": type_index[r["type"]], "t": title_of(r.get("game"), r.get("title"))}
        if local:
            quest["id"] = r.get("id") if isinstance(r.get("id"), str) else None
        if system:
            used_systems.add(system)
            quest["s"] = system
        if r.get("card") in device_index:
            quest["d"] = device_index[r["card"]]
        at = r.get("completed_at") if _number(r.get("completed_at")) else None
        quest["at"] = at
        quest["from"] = r.get("assigned_at") if _number(r.get("assigned_at")) else None
        target = r.get("target")
        if _number(target) or isinstance(target, dict):
            quest["tg"] = target
        quest["cr"] = [[title_of(path), seconds] for path, seconds in credited]
        if local and isinstance(r.get("game"), str):
            quest["f"] = r["game"]
        # The picture is the first credited game's (a play time quest has no game of its own), else the quest's own.
        key = next((k for k in (game_of(path)[0] for path, _ in credited) if k), None) or game_of(r.get("game"))[0]
        rows.append((quest, key, r, sum(s for _, s in credited)))

        # Per-game totals: the quest's own game and every game it credited, each counted once per quest.
        mine = {}
        if isinstance(r.get("game"), str):
            mine[game_of(r["game"])[0] or r["game"]] = [r["game"], r.get("title"), 0]
        for path, seconds in credited:
            entry = mine.setdefault(game_of(path)[0] or path, [path, None, 0])
            entry[2] += seconds
        for gid, (path, saved, seconds) in mine.items():
            total = totals.setdefault(gid, {"path": path, "saved": saved, "n": 0, "sec": 0, "last": None})
            total["n"] += 1
            total["sec"] += seconds
            total["saved"] = total["saved"] or saved
            if at is not None and (total["last"] is None or at > total["last"]):
                total["last"] = at

    for total in totals.values():
        system = system_of({"game": total["path"]})
        if system:
            used_systems.add(system)
            total["system"] = system

    art_keys = sorted({k for k in [key for _, key, _, _ in rows] + list(totals) if k in in_storage})
    art = collections_page._game_arts(art_keys, art_dir) if art_dir and art_keys else {}

    def name(system):
        return store.short_name(systems_by_bucket[system]) if system in systems_by_bucket else system

    systems = sorted(used_systems, key=lambda s: (name(s).casefold(), s))
    system_index = {s: i for i, s in enumerate(systems)}

    quests = []
    for quest, key, r, seconds in rows:
        if "s" in quest:
            quest["s"] = system_index[quest["s"]]
        if art.get(key):
            quest["img"] = art[key]
        quests.append(quest)
    quests.sort(key=lambda q: (q["at"] is None, -(q["at"] or 0)))

    games = []
    for gid, total in totals.items():
        game = {"t": title_of(total["path"], total["saved"]), "n": total["n"], "sec": total["sec"],
                "last": total["last"]}
        if "system" in total:
            game["s"] = system_index[total["system"]]
        if art.get(gid):
            game["img"] = art[gid]
        if local:
            game["f"] = total["path"]
        games.append(game)
    games.sort(key=lambda g: (-g["sec"], store.sort_key(g["t"] or "")))

    times = [q["at"] for q in quests if q["at"] is not None]
    by_type = [[0, 0] for _ in type_ids]
    by_device = [[0, 0] for _ in devices]
    for quest, _, r, seconds in rows:
        by_type[quest["ty"]][0] += 1
        by_type[quest["ty"]][1] += seconds
        if "d" in quest:
            by_device[quest["d"]][0] += 1
            by_device[quest["d"]][1] += seconds
    summary = {"done": len(rows), "seconds": sum(s for _, _, _, s in rows),
               "first": min(times) if times else None, "last": max(times) if times else None,
               "types": by_type, "devices": by_device}

    return {"systems": [[s, name(s)] for s in systems],
            "sprites": collections_page.system_sprites([s for s in systems if s in systems_by_bucket], art_dir),
            "devices": [[str(i), latest[c][1]] for i, c in enumerate(devices)],
            "types": [[t, known[t]] for t in type_ids],
            "summary": summary,
            "quests": quests,
            "games": games}


def _credited(record):
    credited = record.get("credited")
    return [c for c in credited if isinstance(c, dict)] if isinstance(credited, list) else []


SITE_QUESTS = "../quests/index.html"  # the local quests page, as the site `site share` serves' other pages link to it
TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "quests-page")
TEMPLATE_FILES = ("page.html", "page.css", "page.js")


def write_public(out_dir):
    """Build the public Quests page in out_dir, emptied first: index.html (the template with page_data and the
    ScreenScraper credit), page.css, page.js and the games' pictures in art/. Raises, as page_data does, leaving
    out_dir as it was."""
    _write(out_dir, public=True)


def write_local(out_dir, collections_url=None, games_url=None):
    """Build the local Quests page in out_dir (no credit; links to the collections and games pages at those URLs
    when given). Raises, as page_data does."""
    _write(out_dir, collections_url=collections_url, games_url=games_url)


def update_local(out_dir, collections_url=None, games_url=None):
    """Build the local Quests page as write_local does, unless out_dir already holds exactly that index.html and art/.
    True when written."""
    return _write(out_dir, collections_url=collections_url, games_url=games_url, only_if_changed=True)


def _write(out_dir, public=False, collections_url=None, games_url=None, only_if_changed=False):
    files = {}
    for name in TEMPLATE_FILES:
        with open(os.path.join(TEMPLATE_DIR, name), encoding="utf-8") as f:
            files[name] = f.read()
    if not public:
        collections_page.check_ours(out_dir, lambda rel: rel in ("index.html", "page.css", "page.js") or (
            rel.startswith("art/") and collections_page.art_file(rel[len("art/"):])))
    parent = os.path.dirname(os.path.abspath(out_dir))
    os.makedirs(parent, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as staging:
        art_dir = os.path.join(staging, "art")
        data = page_data(art_dir, local=not public)  # before out_dir is emptied, so a failure leaves the old page
        if public:
            data["credit"] = {"text": collections_page.CREDIT_TEXT, "url": collections_page.CREDIT_URL}
        if collections_url:
            data["collections_page"] = collections_url
        if games_url:
            data["games_page"] = games_url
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
    if not public:
        store.write_text(os.path.join(out_dir, collections_page.MARKER), "")
    return True
