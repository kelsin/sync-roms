"""The Lexaloffle PICO-8 BBS Featured listing: read a page, tell new carts from upgrades."""
import contextlib
import datetime
import http.client
import os
import re
import tempfile

from . import collections, drivers, github, ignore, inventory, s3, scrape_plan, scrape_state, screenscraper, store, surprise, tags, ui, usersettings

LISTING = "https://www.lexaloffle.com/bbs/?cat=7&sub=2&orderby=featured"
_CARTS = "https://www.lexaloffle.com/bbs/cposts/"
_THUMB = re.compile(r"/pico8_(.+)\.png$")
_NAME = re.compile(r"^(.*?)(?:-(\d+))?\.p8\.png$")
_FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.p8\.png")
_PNG = b"\x89PNG\r\n\x1a\n"
_HTTP_ERRORS = (OSError, http.client.HTTPException)
META = scrape_plan.metadata_key("pico8")
MEDIA = f"{scrape_plan.SCRAPES}/pico8/"
META_EVERY = 25  # carts put in storage between writes of META


def _fetch(url):
    """The body at url: the only request this module makes."""
    with github.get(url) as r:
        return r.read()


def page_url(n):
    return LISTING if n <= 1 else f"{LISTING}&page={n}"


def cart_url(file):
    return f"{_CARTS}{file[:2]}/{file}"


def identity(file):
    """(base, revision): molemole-1.p8.png -> ("molemole", 1); no suffix is revision 0."""
    m = _NAME.match(file)
    if not m:
        return file, 0
    return m.group(1), int(m.group(2) or 0)


def _value(text, i):
    """One JS value at text[i]: (value, next index). Empty slots are None."""
    c = text[i]
    if c in "'\"`":
        out = []
        i += 1
        while text[i] != c:
            if text[i] == "\\":
                i += 1
            out.append(text[i])
            i += 1
        return "".join(out), i + 1
    if c == "[":
        items = []
        i += 1
        while True:
            while text[i] in " \t\r\n":
                i += 1
            if text[i] == "]":
                return items, i + 1
            if text[i] == ",":
                items.append(None)
                i += 1
                continue
            item, i = _value(text, i)
            items.append(item)
            while text[i] in " \t\r\n":
                i += 1
            if text[i] == ",":
                i += 1
    j = i
    while text[j] not in ",]":
        j += 1
    return text[i:j].strip(), j


def parse_page(html):
    """The carts of one listing page, in page order.

    Each row of `pdat=[...]` is a JS array; the fields used are
    0 post id, 2 title, 3 thumbnail "/bbs/thumbs/pico8_<file stem>.png"
    (the cart is <stem>.p8.png), 7 author's user id, 8 author name
    (9..11 are the last comment's date, user id and name).
    """
    start = html.find("pdat=[")
    if start < 0:
        return []
    rows, _ = _value(html, start + len("pdat="))
    carts = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 9:
            continue
        m = _THUMB.search(row[3] or "")
        if not m:
            continue
        file = m.group(1) + ".p8.png"
        if not _FILE.fullmatch(file):
            ui.warn(f"Skipped a BBS cart whose file name isn't a plain name: {file!r}")
            continue
        carts.append({"post": row[0], "title": row[2], "author": row[8], "file": file})
    return carts


def classify(carts, keys, ignored):
    """(new, upgrades) among carts, given the `pico8/...` storage keys and ignored keys.

    An upgrade is (old key, cart): storage holds the same base at a lower revision.
    """
    skip = {identity(k.rsplit("/", 1)[-1])[0] for k in ignored}
    held = {}
    for key in keys:
        base, rev = identity(key.rsplit("/", 1)[-1])
        if base not in held or rev > held[base][0]:
            held[base] = (rev, key)
    new, upgrades, seen = [], [], set()
    for c in carts:
        base, rev = identity(c["file"])
        if base in skip or base in seen:
            continue
        seen.add(base)
        if base not in held:
            new.append(c)
        elif rev > held[base][0]:
            upgrades.append((held[base][1], c))
    return new, upgrades


def _named(game, moves):
    """The keys of moves ({old key: (new key, title)}) that game names, its bucket first."""
    if not isinstance(game, dict):
        return []
    files = game["files"] if isinstance(game.get("files"), list) else []
    return [k for k in [game.get("bucket"), *files] if isinstance(k, str) and k in moves]


def _move(game, moves):
    """Rewrite game (a dict) in place when it names a key of moves, retitled when its bucket moves; True when it did."""
    named = _named(game, moves)
    if not named:
        return False
    bucket = game.get("bucket")
    if bucket in named:
        game["bucket"], game["title"] = moves[bucket]
    if isinstance(game.get("files"), list):
        game["files"] = [moves[k][0] if isinstance(k, str) and k in moves else k for k in game["files"]]
    return True


def _move_all(games, moves):
    return sum([_move(g, moves) for g in games if isinstance(g, dict)]) > 0


def _move_key(keys, moves):
    """Put each new key where its old key is in keys (a list of bucket keys), in place and listed once; True when one
    was there."""
    if not any(isinstance(k, str) and k in moves for k in keys):
        return False
    keys[:] = dict.fromkeys(moves[k][0] if isinstance(k, str) and k in moves else k for k in keys)
    return True


def retarget(old, new, title):
    """Move every personal reference to the cart key old onto new, retitled: first old's key in tags.json (as a game,
    one of its files, a variant or a declined entry), written only when it is there, since it is the one storage step
    and a failure leaves every reference on old; then the personal files (move_references)."""
    tags.retarget(old, new)  # from storage's copy, not this run's: nothing is written when it doesn't name old
    move_references({old: (new, title)})


def move_references(moves):
    """Move the personal references to each old key of moves ({old key: (new key, title)}, all at once, so chains and
    swaps work) onto its new key, retitled: cards' games (a full system's kept list too), exclusions and surprises, the
    surprise history and collections, each file saved only when it changed."""
    cards = store.load_cards()
    changed = False
    for card in cards.values():
        if not isinstance(card, dict):
            continue
        games = card.get("games")
        for entries in games.values() if isinstance(games, dict) else ():
            if isinstance(entries, dict):  # a full system: the list it replaced
                entries = entries.get("games")
            if isinstance(entries, list):
                changed |= _move_all(entries, moves)
        excluded = card.get("excluded")
        for keys in excluded.values() if isinstance(excluded, dict) else ():
            if isinstance(keys, list):
                changed |= _move_key(keys, moves)
        if isinstance(card.get("surprises"), list):
            changed |= _move_all(card["surprises"], moves)
    if changed:
        store.write_cards(cards)
    history = surprise.load_history()
    if _move_all(history, moves):
        surprise.save_history(history, datetime.date.today())
    for collection in collections.load_collections():
        if _move_all(collection["games"], moves):
            collections.save_collection(collection, backup=True)


def _named_by(game, keys):
    return isinstance(game, dict) and bool(_named(game, dict.fromkeys(keys)))


def _drop_games(games, keys):
    """Remove from games (a list, in place) the entries naming a key of keys; True when one went."""
    kept = [g for g in games if not _named_by(g, keys)]
    if len(kept) == len(games):
        return False
    games[:] = kept
    return True


def drop_references(keys):
    """Remove the personal references to each key of keys (games gone from storage): games naming one in cards' games
    (a full system's kept list too), exclusions and surprises, the surprise history and collections, each file saved
    only when it changed."""
    keys = set(keys)
    cards = store.load_cards()
    changed = False
    for card in cards.values():
        if not isinstance(card, dict):
            continue
        games = card.get("games")
        for entries in games.values() if isinstance(games, dict) else ():
            if isinstance(entries, dict):
                entries = entries.get("games")
            if isinstance(entries, list):
                changed |= _drop_games(entries, keys)
        excluded = card.get("excluded")
        for listed in excluded.values() if isinstance(excluded, dict) else ():
            if isinstance(listed, list) and any(k in keys for k in listed if isinstance(k, str)):
                listed[:] = [k for k in listed if not (isinstance(k, str) and k in keys)]
                changed = True
        if isinstance(card.get("surprises"), list):
            changed |= _drop_games(card["surprises"], keys)
    if changed:
        store.write_cards(cards)
    history = surprise.load_history()
    if _drop_games(history, keys):
        surprise.save_history(history, datetime.date.today())
    for collection in collections.load_collections():
        if _drop_games(collection["games"], keys):
            collections.save_collection(collection, backup=True)


# --- sync-roms download pico8 ---------------------------------------------------------------------------------------

def _read_listing(keys, ignored, count):
    """((new, upgrades), carts, failed) from the listing's pages, read in turn until a page has no rows, an HTTP error
    (a warning, failed is True; the pages read are kept) or, with count, enough carts."""
    carts, n, failed = [], 1, False
    while True:
        try:
            rows = parse_page(_fetch(page_url(n)).decode("utf-8", "replace"))
        except _HTTP_ERRORS as e:
            ui.warn(f"Couldn't read page {n} of the PICO-8 BBS Featured listing ({e}); using the {n - 1} page(s) read")
            failed = True
            break
        if not rows:
            break
        carts += rows
        new, upgrades = classify(carts, keys, ignored)
        if count is not None and len(new) + len(upgrades) >= count:
            break
        n += 1
    return classify(carts, keys, ignored), carts, failed


def _media_moves(old_file, new_file):
    """(old key, new key) of the scrapes/pico8/ media named after old_file's stem."""
    old_stem, new_stem = os.path.splitext(old_file)[0], os.path.splitext(new_file)[0]
    moves = []
    for key in inventory.files(MEDIA, sizes=False):
        folder, _, name = key[len(MEDIA):].rpartition("/")
        stem, ext = os.path.splitext(name)
        if folder and stem == old_stem:
            moves.append((key, f"{MEDIA}{folder}/{new_stem}{ext}"))
    return moves


def _download(cart, tmp):
    """The cart's .p8.png saved in tmp; None (a warning) when what came isn't a PNG."""
    data = _fetch(cart_url(cart["file"]))
    if not data.startswith(_PNG):
        ui.warn(f"{cart['file']} from the BBS isn't a PNG; skipped")
        return None
    path = os.path.join(tmp, cart["file"])
    with open(path, "wb") as f:
        f.write(data)
    return path


def add_carts(todo, fetch, tmp, source=None):
    """Put carts in pico8/ and write their metadata: todo is [(old key or None, cart)], a cart {"file", "title",
    "author"} (a None title: a new cart gets no entry, an upgrade keeps the old one's). fetch(cart, tmp) returns the
    cart's file, or None (skipped, already warned); source: where fetch gets them, for its warning. (keys of the new
    carts added, upgrades done, exit code 0 or 1); META is written every META_EVERY carts and at the end, and a stop or
    Ctrl-C still writes it."""
    added, upgraded, code = [], 0, 0
    pending = []  # (old key or None, cart, key) of the carts put in storage since META was last written

    def finish():
        """Write META with the pending carts, then move the upgrades off their old revisions. False, with the pending
        carts taken back out (so the next run adds them again with their titles), when META couldn't be written."""
        nonlocal upgraded, code
        if not pending:
            return True
        done = pending[:]
        pending.clear()
        titles = {}
        try:  # re-read, so entries another machine wrote since are kept; only this run's changes are applied
            meta = scrape_plan.load_metadata("pico8", fresh=True)
            for old, c, key in done:
                entry = {} if c["title"] is None else {"name": c["title"], "developer": c["author"]}
                previous = {}
                if old is not None:
                    previous = meta.pop(old[len("pico8/"):], {})
                    entry = screenscraper.qualify({**previous, **entry}) if previous.get("qualifier") and entry \
                        else {**previous, **entry}
                titles[key] = entry.get("name") or previous.get("name") or c["file"].removesuffix(".p8.png")
                if entry:
                    meta = scrape_plan.merge_metadata(meta, {c["file"]: entry})
            s3.put_text(META, scrape_plan.dump_json(meta))
        except (*s3.ERRORS, ValueError) as e:
            keys = [key for _, _, key in done]
            ui.warn(f"Couldn't write {META} ({e}); removing {', '.join(keys)} again and stopping")
            with contextlib.suppress(*s3.ERRORS):
                s3.delete_keys(keys)
            code = 1
            return False
        for old, c, key in done:
            if old is None:
                added.append(key)
                continue
            old_file = old[len("pico8/"):]
            moves = _media_moves(old_file, c["file"])
            if moves and s3.move_keys(moves):
                code = 1
            scrape_state.move_roms("pico8", [(old_file, c["file"])])
            try:
                retarget(old, key, titles[key])
            except (*s3.ERRORS, ValueError) as e:  # the references still name the old revision, so it stays
                ui.warn(f"Couldn't move cards, collections and tags from {old} to {key} ({e}); keeping {old}")
                code = 1
                upgraded += 1
                continue
            try:  # last, so a failure here leaves only a duplicate file: the new cart is complete
                errors = s3.delete_keys([old])
            except s3.ERRORS as e:
                errors = [e]
            if errors:
                ui.warn(f"Couldn't delete {old} from storage ({errors[0]}); delete it by hand")
                code = 1
            upgraded += 1
        return True
    try:  # a stop (or Ctrl-C) still writes META for the carts already put in storage
        for old, c in todo:
            file, key = c["file"], f"pico8/{c['file']}"
            try:
                path = fetch(c, tmp)
            except _HTTP_ERRORS as e:
                ui.warn(f"Couldn't download {file} from {source} ({e}); stopping" if source else
                        f"Couldn't get {file} ({e}); stopping")
                code = 1
                break
            if path is None:
                continue
            try:
                s3.put_file(key, path)
            except s3.ERRORS as e:
                ui.warn(f"Couldn't write {file} to {s3.location()} ({e}); stopping")
                code = 1
                break
            pending.append((old, c, key))
            if len(pending) >= META_EVERY and not finish():
                break
    finally:
        finish()
    return added, upgraded, code


def download_pico8(args):
    """Add the BBS Featured carts storage doesn't have to pico8/, and newer revisions of those it has. Exit code."""
    usersettings.ensure_bucket()
    if problem := s3.root_problem():
        ui.warn(problem)
        return 3
    if not args.dry_run and not drivers.can_write():
        ui.fail(f"No write access to {s3.location()}: `download pico8` adds files to storage")
    keys = set(inventory.files("pico8/", sizes=False))
    (new, upgrades), carts, failed = _read_listing(keys, ignore.keys(), args.count)
    order = {c["file"]: i for i, c in enumerate(carts)}
    todo = sorted([(None, c) for c in new] + upgrades, key=lambda job: order[job[1]["file"]])[:args.count]
    if not todo:
        if not failed:
            print(ui.green(f"✅ storage has every Featured PICO-8 cart ({len(carts)} listed)"))
        return 1 if failed else 0
    print(ui.bold(f"🕹️  PICO-8 BBS Featured: {len(carts)} carts listed"))
    for old, c in todo:
        print(f"  new: {c['file']}" if old is None else f"  upgrade: {old} → {c['file']}")
    print(f"  {sum(old is None for old, _ in todo)} new, {sum(old is not None for old, _ in todo)} upgrade(s)")
    if args.dry_run:
        print(ui.dim("🧪 Dry run: nothing downloaded or written"))
        return 1 if failed else 0
    if not args.yes:
        if not ui.has_terminal():
            ui.fail("Pass --yes to download pico8 without a terminal to confirm on", 2)
        if not ui.confirm(f"Add these to {s3.location()}?"):
            return 1 if failed else 0
    try:
        scrape_plan.load_metadata("pico8", fresh=True)  # readable before anything is downloaded
    except (*s3.ERRORS, ValueError) as e:
        ui.warn(f"Couldn't read {META} ({e})")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        added, upgraded, code = add_carts(todo, _download, tmp, "the BBS")
    print(ui.green(f"✅ Added {len(added)} and upgraded {upgraded} PICO-8 cart(s) in {s3.location()}"))
    return 1 if failed else code
