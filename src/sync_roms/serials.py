"""Redump serial lists of the PS1, PSP and PS2: a game's serial (what an emulator's save folder is named after) to its Redump
name, which is what storage's ROMs are named. The lists are kept in storage as `scrapes/<system>/serials.json`."""
import io
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from . import __version__, drivers, inventory, s3, store, ui

URL = "http://redump.org/datfile/{system}/serial"
SYSTEMS = ("psx", "psp", "ps2")
MAX_BYTES = 64 << 20
_loaded = {}
_missing = set()  # systems storage has no list of, as load found


def reset():
    """Forget the lists read so far (each system's is read once per run)."""
    _loaded.clear()
    _missing.clear()


def _key(system):
    return f"scrapes/{system}/serials.json"


def normalize(serial):
    return re.sub(r"[\s-]", "", serial).upper()


def parse(dat_xml):
    """{normalized serial: [game names]} from a Redump .dat's text."""
    out = {}
    for game in ET.fromstring(dat_xml).iter("game"):
        name = game.get("name")
        for node in game.iter("serial"):
            for part in (node.text or "").split(","):
                serial = normalize(part.split("/")[0])
                if serial and name and name not in out.setdefault(serial, []):
                    out[serial].append(name)
    return out


def download(system):
    """The text of the .dat in Redump's serial datfile of the system."""
    request = urllib.request.Request(URL.format(system=system), headers={"User-Agent": f"sync-roms/{__version__}"})
    with urllib.request.urlopen(request, timeout=60) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"the Redump list is larger than {MAX_BYTES >> 20} MiB")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".dat")]
        if not names:
            raise ValueError("no .dat in the download")
        return z.read(names[0]).decode("utf-8-sig")


def refresh(system, dry_run=False):
    """Download the system's serial list and write it to storage. Returns the number of serials; refuses (ValueError)
    when storage can't be written."""
    if not dry_run and not drivers.can_write():
        raise ValueError("storage is read-only")
    serials = parse(download(system))
    if not dry_run:
        s3.put_text(_key(system), json.dumps(serials, indent=1, sort_keys=True) + "\n")
        _loaded.pop(system, None)
        _missing.discard(system)
    return len(serials)


def load(system):
    """{serial: [names]} from storage's list, read once per run and again only when its storage tag changes. {} when
    there is none."""
    if system not in _loaded:
        _loaded[system] = _read(system)
    return _loaded[system]


def missing(system):
    """Whether storage has no serial list of the system (`sync-roms saves serials` fetches it)."""
    load(system)
    return system in _missing


def _read(system):
    key = _key(system)
    path = os.path.join(store.cache_dir(), "serials", f"{system}.json")
    try:
        tag = inventory.tag(key)
        if tag is None:
            _missing.add(system)
            return {}
        try:
            with open(path, encoding="utf-8") as f:
                cached = json.load(f)
            if cached.get("tag") == tag:
                return cached["serials"]
        except (OSError, ValueError, KeyError, AttributeError):
            pass
        s3.download((key, path + ".src", 0))
        with open(path + ".src", encoding="utf-8") as f:
            serials = json.load(f)
        os.remove(path + ".src")
        store.write_json(path, {"tag": tag, "serials": serials})
        return serials
    except (*s3.ERRORS, ValueError) as e:
        ui.warn(f"Couldn't read the {system} serial list ({e})")
        return {}


def _title(name):
    return name.split(" (")[0]


def pick(stems):
    """The stem to use of several of one game: USA, then Europe, then the first in sorted order. None when empty."""
    same = sorted(stems)
    for region in ("(USA", "(Europe"):
        for s in same:
            if region in s:
                return s
    return same[0] if same else None


def lookup(system, serial, stems):
    """The stem in stems (storage ROM stems of the system) that the serial names: exactly, else one with the same title
    (USA preferred, then Europe, then the rest in sorted order). None when there is none."""
    names = load(system).get(normalize(serial), [])
    for name in names:
        if name in stems:
            return name
    titles = {_title(n) for n in names}
    return pick(s for s in stems if _title(s) in titles)
