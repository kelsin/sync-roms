"""3DS games' extras in storage, copied to an Android esde card for Azahar: update and DLC CIAs
(os/3ds/install/*.cia -> 3DS/Install/) and a game's SD-card files (os/3ds/sd/<title ID>/<path> -> 3DS/sdmc/<path>).
Files belong to a game when their title ID's last 8 hex digits equal the game's; install CIAs also by name (a DLC
shared by several games has its own title ID)."""
import json
import os
import struct

from . import downloads, inventory, s3, store, ui

PREFIX_INSTALL = "os/3ds/install/"
PREFIX_SD = "os/3ds/sd/"
GAME_EXTS = (".3ds", ".cci", ".cxi")
CACHE = "3ds-titles.json"
_SIGNATURE = {0x10003: 0x23C, 0x10004: 0x13C, 0x10005: 0x7C}


def title_id(header, ext):
    """The title ID (16 uppercase hex digits) in the first 0x200 bytes of a .3ds/.cci (NCSD) or .cxi (NCCH) file."""
    if ext.lower() in (".3ds", ".cci"):
        magic, at = b"NCSD", 0x108
    elif ext.lower() == ".cxi":
        magic, at = b"NCCH", 0x118
    else:
        return None
    if len(header) < at + 8 or header[0x100:0x104] != magic:
        return None
    return f"{struct.unpack_from('<Q', header, at)[0]:016X}"


def _align(n):
    return (n + 63) & ~63


def _tmd(read):
    """(TMD offset, TMD size, TMD header offset) of a CIA read through read(start, end) -> bytes; None when it doesn't parse."""
    head = read(0, 0x20)
    if len(head) < 0x20:
        return None
    header, cert, ticket, tmd = struct.unpack_from("<I4xIII", head, 0)
    at = _align(header) + _align(cert) + _align(ticket)
    kind = read(at, at + 4)
    if len(kind) < 4:
        return None
    sig = _SIGNATURE.get(struct.unpack(">I", kind)[0])
    return None if sig is None else (at, tmd, at + 4 + sig)


def cia_title_id(read):
    """The TMD's title ID of a CIA, read through read(start, end) -> bytes; None when the data doesn't parse."""
    found = _tmd(read)
    if found is None or found[1] < found[2] - found[0] + 0x4C + 8:
        return None
    start = found[2] + 0x4C
    raw = read(start, start + 8)
    return f"{struct.unpack('>Q', raw)[0]:016X}" if len(raw) == 8 else None


def cia_content0(read):
    """(offset, size, encrypted) of a CIA's content 0 (its first chunk record), read through read(start, end) -> bytes;
    None when the data doesn't parse."""
    found = _tmd(read)
    if found is None:
        return None
    at, tmd, header = found
    record = header + 0xC4 + 0x900
    if tmd < record - at + 0x30:
        return None
    raw = read(record, record + 0x30)
    if len(raw) < 0x30:
        return None
    _, _, kind, size = struct.unpack_from(">IHHQ", raw, 0)
    return at + _align(tmd), size, bool(kind & 0x0001)


def _cache_path():
    return os.path.join(store.cache_dir(), CACHE)


def _load_cache():
    try:
        with open(_cache_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _title_ids(sizes):
    """{key: title ID or None} for {key: size} of games and CIAs, reading only files new or changed since the cache."""
    cache = _load_cache()
    out, changed = {}, False
    for key, size in sizes.items():
        entry = cache.get(key)
        if isinstance(entry, list) and len(entry) == 2 and entry[0] == size and (entry[1] is None or isinstance(entry[1], str)):
            out[key] = entry[1]
            continue
        ext = os.path.splitext(key)[1].lower()
        try:
            if ext == ".cia":
                tid = cia_title_id(lambda a, b, key=key: s3.read_range(key, a, b))
            else:
                tid = title_id(s3.read_range(key, 0, 0x200), ext)
        except (*s3.ERRORS, struct.error) as e:
            ui.warn(f"Couldn't read the title ID of {key} ({e})")
            continue
        cache[key] = [size, tid]
        out[key] = tid
        changed = True
    if changed:
        try:
            os.makedirs(store.cache_dir(), exist_ok=True)
            store.write_json(_cache_path(), cache, indent=2)
        except OSError as e:
            ui.warn(f"Couldn't save the 3DS title ID cache ({e})")
    return out


def _listing(prefix):
    return {k: v for k, v in inventory.files(prefix).items()
            if not k.endswith("/") and os.path.basename(k) != ".DS_Store" and "__MACOSX" not in k.split("/")}


def _name(key):
    """(title, region) of a file name: the part before the first ` (` and the first parenthesized part after it."""
    name = os.path.basename(key)
    title, sep, rest = name.partition(" (")
    return (title if sep else os.path.splitext(name)[0]), rest.partition(")")[0]


def _name_match(cia_name, game_name):
    """Whether a CIA's (title, region) goes with a game's: the same region, and its title is the game's or its start
    before ` - `."""
    return cia_name[1] == game_name[1] and (game_name[0] == cia_name[0] or game_name[0].startswith(cia_name[0] + " - "))


def jobs(game_keys, card_base):
    """(install_jobs, sd_jobs, complete), download jobs (key, path, size) of the files that belong to the games: the
    matching top-level os/3ds/install/*.cia (by title ID, or by title and region)
    into card_base/3DS/Install/ and os/3ds/sd/<title ID>/<rel> into
    card_base/3DS/sdmc/<rel>. Sizes come from the listing (None for a folder listing without them). complete is False
    when a listing or a title ID couldn't be read (warned about), so the jobs may lack files that belong."""
    games = [k for k in game_keys if k.split("/", 1)[0] in ("3ds", "n3ds") and os.path.splitext(k)[1].lower() in GAME_EXTS]
    if not games:
        return [], [], True
    try:
        sizes = inventory.stat(games)
        game_ids = _title_ids(sizes)
        complete = len(game_ids) == len(sizes)
        wanted = {tid[-8:] for tid in game_ids.values() if tid}
        names = [_name(k) for k in games]
        install, sd = [], []
        cias = {k: v for k, v in _listing(PREFIX_INSTALL).items()
                if k.lower().endswith(".cia") and "/" not in k[len(PREFIX_INSTALL):]}
        ids = _title_ids({k: v for k, v in cias.items() if v is not None})
        complete = complete and len(ids) == len(cias)  # a CIA listed without a size can't be read either
        for k, size in sorted(cias.items()):
            if (ids.get(k) or "")[-8:] in wanted or any(_name_match(_name(k), n) for n in names):
                downloads.add_job(install, k, os.path.join(card_base, "3DS", "Install"), k[len(PREFIX_INSTALL):], size)
        for k, size in sorted(_listing(PREFIX_SD).items()):
            tid, _, rel = k[len(PREFIX_SD):].partition("/")
            if rel and len(tid) == 16 and tid[-8:].upper() in wanted:
                downloads.add_job(sd, k, os.path.join(card_base, "3DS", "sdmc"), rel, size)
    except s3.ERRORS as e:
        ui.warn(f"Couldn't list the 3DS install files ({e})")
        return [], [], False
    return install, sd, complete


def prune(card, install_dir, current, dry_run, keep=False):
    """Remove the files in install_dir that the card's saved azahar_installs list names but current doesn't (never
    another file), then save current as the list when it differs (no list counts as empty). The names removed (or, in a
    dry run, that would be). keep (--no-delete) removes nothing and leaves them in the list."""
    entry = store.saved_card(card)
    saved = entry.get("azahar_installs")
    saved = [n for n in saved if isinstance(n, str)] if isinstance(saved, list) else []
    removed = [n for n in saved if n not in current and os.path.isfile(os.path.join(install_dir, os.path.basename(n)))]
    if dry_run:
        return removed
    if keep:
        current = sorted({*current, *removed})
    for name in removed if not keep else ():
        os.remove(os.path.join(install_dir, os.path.basename(name)))
    if (entry.get("azahar_installs") or []) != sorted(current):
        store.update_card(card, azahar_installs=sorted(current))
    return removed
