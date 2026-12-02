"""Game ids read from the headers of ROMs in storage, to name a standalone emulator's save after its ROM.

GameCube and Wii discs carry a 6 character id (Dolphin's GCI codes are its first 4), 3DS media a 16 digit title id
(Azahar's save folders). Headers are read with `s3.read_range`; each result is kept in `cache/rom-ids.json` as
`{"source": inventory.source(), "ids": {key: [size, id or null]}}` and reread only when the listing reports another
size; a cache of another storage is started afresh."""
import json
import os
import struct
import zipfile

from . import inventory, m3u, s3, store, ui

KEY = "rom-ids.json"
DISC_SYSTEMS = ("gc", "wii")
CART_SYSTEMS = ("3ds", "n3ds")
DISC_EXTS = (".iso", ".gcm")
COMPRESSED_EXTS = (".rvz", ".wia")
CART_EXTS = (".3ds", ".cci")


class _RangeFile:
    """A read-only seekable file over `s3.read_range`, for `zipfile.ZipFile`."""

    def __init__(self, key, size):
        self.key, self.size, self.pos = key, size, 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=os.SEEK_SET):
        base = {os.SEEK_SET: 0, os.SEEK_CUR: self.pos, os.SEEK_END: self.size}[whence]
        self.pos = max(0, base + offset)
        return self.pos

    def read(self, n=-1):
        end = self.size if n is None or n < 0 else min(self.size, self.pos + n)
        if end <= self.pos:
            return b""
        data = s3.read_range(self.key, self.pos, end)
        self.pos += len(data)
        return data


def _ascii_id(raw):
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return None
    return text if len(text) == 6 and text.isalnum() else None


def _cart_id(head):
    if len(head) < 0x110 or head[0x100:0x104] != b"NCSD":
        return None
    return f"{struct.unpack_from('<Q', head, 0x108)[0]:016X}"


def _read_id(key):
    ext = os.path.splitext(key)[1].lower()
    if ext in DISC_EXTS:
        return _ascii_id(s3.read_range(key, 0, 6))
    if ext in COMPRESSED_EXTS:
        if s3.read_range(key, 0, 4) not in (b"RVZ\x01", b"WIA\x01"):
            return None
        return _ascii_id(s3.read_range(key, 0x58, 0x5E))
    if ext in CART_EXTS:
        return _cart_id(s3.read_range(key, 0, 0x110))
    return None


def _read_zip_id(key, size):
    with zipfile.ZipFile(_RangeFile(key, size)) as z:
        for info in z.infolist():
            if info.filename.lower().endswith(CART_EXTS):
                with z.open(info) as f:
                    return _cart_id(f.read(0x110))
    return None


def _wanted(system, key):
    ext = os.path.splitext(key)[1].lower()
    if system in DISC_SYSTEMS:
        return ext in DISC_EXTS + COMPRESSED_EXTS
    return ext in CART_EXTS + (".zip",)


def _load():
    """The cached ids of the storage in use: {key: [size, id or null]}."""
    try:
        with open(os.path.join(store.cache_dir(), KEY), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    ids = data.get("ids") if isinstance(data, dict) and data.get("source") == inventory.source() else None
    return ids if isinstance(ids, dict) else {}


def index(system):
    """{id: [storage keys]} of the system's ROMs, `{}` for a system without ids. A disc of a playlist storage holds maps
    to the playlist's key."""
    if system not in DISC_SYSTEMS + CART_SYSTEMS:
        return {}
    prefix = f"{system}/"
    try:
        listing = inventory.files(prefix)
    except s3.ERRORS as e:
        ui.warn(f"Couldn't list {prefix} for ROM ids ({e})")
        return {}
    cache = _load()
    changed = False
    ids = {}
    for key, size in listing.items():
        if not _wanted(system, key):
            continue
        entry = cache.get(key)
        if not (isinstance(entry, list) and len(entry) == 2 and entry[0] == size):
            try:
                if key.lower().endswith(".zip"):
                    rom_id = _read_zip_id(key, size)
                else:
                    rom_id = _read_id(key)
            except (zipfile.BadZipFile, struct.error, EOFError, ValueError):
                rom_id = None
            except s3.ERRORS as e:  # transient: not cached, tried again next run
                ui.warn(f"Couldn't read the header of {key} ({e})")
                continue
            entry = cache[key] = [size, rom_id]
            changed = True
        ids[key] = entry[1]
    if changed:
        try:
            os.makedirs(store.cache_dir(), exist_ok=True)
            store.write_json(os.path.join(store.cache_dir(), KEY), {"source": inventory.source(), "ids": cache})
        except OSError as e:
            ui.warn(f"Couldn't save {KEY} ({e})")
    playlist = {}
    for m3u_name, discs in m3u.disc_groups([k[len(prefix):] for k in listing if "/" not in k[len(prefix):]]).items():
        if prefix + m3u_name not in listing:
            continue
        for disc in discs:
            playlist[prefix + disc] = prefix + m3u_name
    out = {}
    for key, rom_id in sorted(ids.items()):  # a game's discs, without their playlist: Disc 1 first
        if rom_id is None:
            continue
        target = playlist.get(key, key)
        if target not in out.setdefault(rom_id, []):
            out[rom_id].append(target)
    return out
