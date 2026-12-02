"""Names an emulator's game after the ROM in storage it belongs to, so saves from different emulators and devices of
one game land together."""
import os

from . import inventory, rom_ids, s3, serials

SERIAL_SYSTEMS = ("psp", "ps2")
_stems = {}
_index = {}


def reset():
    _stems.clear()
    _index.clear()


def stems(system):
    """{stem: key} of the system's ROMs in storage, listed once per run."""
    if system not in _stems:
        try:
            listing = inventory.files(f"{system}/")
        except s3.ERRORS:
            listing = {}
        _stems[system] = {os.path.splitext(k.rsplit("/", 1)[-1])[0]: k for k in listing}
    return _stems[system]


def _ids(system):
    if system not in _index:
        _index[system] = rom_ids.index(system)
    return _index[system]


def _by_id(system, found_id):
    """The key of the system's ROM whose header id is found_id (GameCube: its first 4 characters)."""
    for rom_id, keys in _ids(system).items():
        if not keys:
            continue
        rom_id = rom_id.upper()
        if rom_id == found_id or (system == "gc" and len(found_id) == 4 and rom_id[:4] == found_id):
            return keys[0]
    return None


def _stem(key):
    return os.path.splitext(key.rsplit("/", 1)[-1])[0]


def name(found):
    """`(system, game, key)` of the Found: the storage ROM it belongs to, else its first system with its title, id or
    stem (WatermelonDS has only that) and no key."""
    if found.stem:
        for system in found.systems:
            key = stems(system).get(found.stem)
            if key:
                return system, found.stem, key
    for system in found.systems:
        for found_id in found.ids:
            key = _by_id(system, found_id)
            if key:
                return system, _stem(key), key
    for system in found.systems:
        if system not in SERIAL_SYSTEMS:
            continue
        roms = stems(system)
        for found_id in found.ids:
            stem = serials.lookup(system, found_id, set(roms))
            if stem:
                return system, stem, roms.get(stem)
    return found.systems[0], found.title or (found.ids[0] if found.ids else found.stem), None


def group(founds):
    """{(system, game): [Found]}: the Founds merged by the game they name."""
    out = {}
    for found in founds:
        system, game, _key = name(found)
        out.setdefault((system, game), []).append(found)
    return out
