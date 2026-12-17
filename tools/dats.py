#!/usr/bin/env python3
"""Save ROM DAT files (Redump, No-Intro, arcade, [T-En] Collection) in storage under `os/dats/`, so they are downloaded once.

    uv run python tools/dats.py fetch [SYSTEM ...] [--refresh] [--dry-run]   Redump, arcade and [T-En] Collection DATs, downloaded
    uv run python tools/dats.py import PACK.zip [--dry-run]                  No-Intro DATs, from a daily pack zip
    uv run python tools/dats.py list                                         what storage holds per system

No-Intro's terms must be accepted by hand, so its pack (datomatic's daily download) is never fetched here.

To update the DATs:

    1. Redump, arcade and [T-En] Collection: `fetch --refresh` downloads every DAT again and replaces only those whose
       bytes changed (the [T-En] DATs come from the newest pack in archive.org item `Retroplay-En-ROMs-2025`).
    2. No-Intro: on https://datomatic.no-intro.org (Download > Daily), set Type to "P/C" (Parent/Clone), check only
       "No-Intro" under Set, prepare and download the pack, then `import` the zip (`--dry-run` first shows which
       DAT each system gets). It keeps one DAT per system and replaces the older one.
    3. `list` shows each system's DAT and version, and the systems still missing one.
"""
import argparse
import http.client
import io
import json
import os
import posixpath
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

import arcade_sets  # noqa: E402
from sync_roms import __version__, github, inventory, runtime, s3, ui, usersettings  # noqa: E402

REDUMP_URL = "http://redump.org/datfile/{id}/"
MAX_BYTES = 512 << 20
RAW_GITHUB = re.compile(r"https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)")
INDEX = "os/dats/index.json"
# what a failed or corrupt download or zip raises
BAD_DOWNLOAD = (ValueError, zipfile.BadZipFile, urllib.error.URLError, http.client.HTTPException, zlib.error, EOFError,
                RuntimeError, NotImplementedError)

REDUMP = {  # system id -> redump.org datfile id
    "psx": "psx", "ps2": "ps2", "psp": "psp", "ps3": "ps3", "saturn": "ss", "segacd": "mcd", "dreamcast": "dc",
    "gc": "gc", "wii": "wii", "3do": "3do", "pcfx": "pc-fx", "tg-cd": "pce", "neogeocd": "ngcd",
    "atarijaguarcd": "ajcd", "cdimono1": "cdi", "xbox": "xbox", "xbox360": "xbox360", "naomi": "naomi",
    "naomi2": "naomi2", "naomigd": "naomi", "triforce": "trf", "pc98": "pc-98",
}
REDUMP_BIOS = {"psx": "psx-bios", "ps2": "ps2-bios", "gc": "gc-bios", "xbox": "xbox-bios"}  # fetched with their system
ARCADE = ("mame", "fbneo", "arcade")  # URLs from arcade_sets.ITEMS[system]["dat"]
NO_INTRO = {
    "atari2600": r"Atari - Atari 2600", "atari5200": r"Atari - Atari 5200",
    "atari7800": r"Atari - Atari 7800 \(BIN\)", "atari800": r"Atari - 8-bit Family",
    "atarilynx": r"Atari - Atari Lynx \(LYX\)", "atarijaguar": r"Atari - Atari Jaguar \(J64\)",
    "atarist": r"Atari - Atari ST", "colecovision": r"Coleco - ColecoVision",
    "intellivision": r"Mattel - Intellivision", "channelf": r"Fairchild - Channel F",
    "odyssey2": r"Magnavox - Odyssey 2", "vectrex": r"GCE - Vectrex",
    "arcadia": r"Emerson - Arcadia 2001", "gamate": r"Bit Corporation - Gamate",
    "gamecom": r"Tiger - Game\.com", "supervision": r"Watara - Supervision",
    "megaduck": r"Welback - Mega Duck", "arduboy": r"Arduboy Inc - Arduboy",
    "gb": r"Nintendo - Game Boy", "sgb": r"Nintendo - Game Boy", "gbc": r"Nintendo - Game Boy Color",
    "gba": r"Nintendo - Game Boy Advance", "nes": r"Nintendo - Nintendo Entertainment System \(Headered\)",
    "fds": r"Nintendo - Family Computer Disk System \(FDS\)", "snes": r"Nintendo - Super Nintendo Entertainment System",
    "satellaview": r"Nintendo - Satellaview", "sufami": r"Nintendo - Sufami Turbo",
    "n64": r"Nintendo - Nintendo 64 \(BigEndian\)", "n64dd": r"Nintendo - Nintendo 64DD",
    "nds": r"Nintendo - Nintendo DS \(Decrypted\)", "3ds": r"Nintendo - Nintendo 3DS \(Decrypted\)",
    "n3ds": r"Nintendo - New Nintendo 3DS \(Decrypted\)", "virtualboy": r"Nintendo - Virtual Boy",
    "pokemini": r"Nintendo - Pokemon Mini", "amiibo": r"Nintendo - amiibo",
    "genesis": r"Sega - Mega Drive - Genesis", "sega32x": r"Sega - 32X",
    "mastersystem": r"Sega - Master System - Mark III", "mark3": r"Sega - Master System - Mark III",
    "sg1000": r"Sega - SG-1000 - SC-3000", "gamegear": r"Sega - Game Gear",
    "tg16": r"NEC - PC Engine - TurboGrafx[- ]16", "supergrafx": r"NEC - PC Engine SuperGrafx",
    "ngp": r"SNK - Neo ?Geo Pocket", "ngpc": r"SNK - Neo ?Geo Pocket Color",
    "wonderswan": r"Bandai - WonderSwan", "wonderswancolor": r"Bandai - WonderSwan Color",
    "msx": r"Microsoft - MSX", "msx2": r"Microsoft - MSX2", "c64": r"Commodore - Commodore 64",
    "psvita": r"Sony - PlayStation Vita \(NoNpDrm\)",
}


T_EN_ITEM = "Retroplay-En-ROMs-2025"
T_EN_METADATA = f"https://archive.org/metadata/{T_EN_ITEM}"
T_EN_DOWNLOAD = f"https://archive.org/download/{T_EN_ITEM}/{{name}}"
T_EN_PACK = re.compile(r"DATs/DATs \[T-En\] Collection - (\d{4}-\d\d-\d\d)\.zip")
_C = r" \[T-En\] Collection"
T_EN = {  # system id -> the stripped name of its [T-En] Collection DAT
    "wonderswan": r"Bandai - WonderSwan" + _C, "wonderswancolor": r"Bandai - WonderSwan Color" + _C,
    "msx": r"Microsoft - MSX" + _C, "msx2": r"Microsoft - MSX2" + _C,
    "xbox": r"Microsoft - XBOX" + _C, "xbox360": r"Microsoft - XBOX 360" + _C,
    "tg16": r"NEC - PC Engine" + _C, "tg-cd": r"NEC - PC Engine CD" + _C,
    "pc98": r"NEC - PC-9801" + _C, "pcfx": r"NEC - PC-FX" + _C,
    "nes": r"Nintendo - Famicom" + _C, "fds": r"Nintendo - Family Computer Disk System" + _C,
    "gb": r"Nintendo - Game Boy" + _C, "sgb": r"Nintendo - Game Boy" + _C,
    "gba": r"Nintendo - Game Boy Advance" + _C, "gbc": r"Nintendo - Game Boy Color" + _C,
    "gc": r"Nintendo - GameCube" + _C, "wii": r"Nintendo - Wii" + _C,
    "3ds": r"Nintendo - Nintendo 3DS" + _C, "n3ds": r"Nintendo - Nintendo 3DS" + _C,
    "nds": r"Nintendo - Nintendo DS" + _C,
    "n64": r"Nintendo - Nintendo 64" + _C, "n64dd": r"Nintendo - Nintendo 64DD" + _C,
    "pokemini": r"Nintendo - Pokemon Mini" + _C, "snes": r"Nintendo - Super Famicom" + _C,
    "virtualboy": r"Nintendo - Virtual Boy" + _C,
    "3do": r"Panasonic - 3DO Interactive Multiplayer" + _C,
    "dreamcast": r"Sega - Dreamcast" + _C, "gamegear": r"Sega - Game Gear" + _C,
    "segacd": r"Sega - Mega CD" + _C, "genesis": r"Sega - Mega Drive" + _C, "saturn": r"Sega - Saturn" + _C,
    "sg1000": r"Sega - SG-1000" + _C,
    "mastersystem": r"Sega - Master System" + _C, "mark3": r"Sega - Master System" + _C,
    "neogeocd": r"SNK - Neo Geo CD" + _C, "ngpc": r"SNK - Neo Geo Pocket Color" + _C,
    "psx": r"Sony - PlayStation" + _C, "ps2": r"Sony - PlayStation 2" + _C, "ps3": r"Sony - PlayStation 3" + _C,
    "psp": r"Sony - PlayStation Portable" + _C,
}


DATE = re.compile(r" \((\d{8}-\d{6})\)$")
REDUMP_SUFFIX = re.compile(r"(?: - | )Datfile \(\d+\) \((\d{4}-\d\d-\d\d)[^)]*\)$")


def redump_name(file_name):
    """A Redump DAT's name without ` - Datfile (<count>) (<date>)` (` Datfile ...` after `- BIOS`) and `.dat`."""
    name = re.sub(r"\.dat$", "", posixpath.basename(file_name), flags=re.I)
    return REDUMP_SUFFIX.sub("", name)


def no_intro_name(file_name):
    """(name, date) of a No-Intro pack member: without `.dat`, the date group and `(Parent-Clone)`."""
    name = re.sub(r"\.dat$", "", posixpath.basename(file_name), flags=re.I)
    m = DATE.search(name)
    date = m.group(1) if m else ""
    if m:
        name = name[:m.start()]
    return re.sub(r" \(Parent-Clone\)$", "", name), date


def t_en_name(file_name):
    """A [T-En] Collection DAT's name without `.dat` and the trailing ` (<date>)`."""
    name = re.sub(r"\.dat$", "", posixpath.basename(file_name), flags=re.I)
    return re.sub(r" \([^()]*\)$", "", name)


def newest_t_en_pack(files):
    """The name of the newest DAT pack among an archive.org item's `files`, None when there is none."""
    best = None
    for f in files:
        name = f.get("name") if isinstance(f, dict) else None
        m = T_EN_PACK.fullmatch(name) if isinstance(name, str) else None
        if m and (best is None or m.group(1) > best[0]):
            best = (m.group(1), name)
    return best[1] if best else None


def dat_version(data):
    """The version in a DAT's header (XML or clrmamepro), else a MAME DAT's `build`, else ''. Reads only the start of an
    XML DAT."""
    head = data[:65536].lstrip(b"\xef\xbb\xbf").lstrip()
    if head.startswith(b"<"):
        try:
            depth, build = 0, ""
            for event, el in ET.iterparse(io.BytesIO(data), events=("start", "end")):
                if event == "start":
                    depth += 1
                    if depth == 1:
                        build = (el.get("build") or "").strip()  # a MAME -listxml DAT has no header
                    elif depth == 2 and el.tag != "header":
                        return build
                else:
                    depth -= 1
                    if el.tag == "header" and depth == 1:
                        return (el.findtext("version") or "").strip()
            return build
        except ET.ParseError:
            return ""
    block = re.search(r"clrmamepro\s*\((.*?)\n\s*\)", head.decode("utf-8", "replace"), re.S)
    m = re.search(r'^\s*version\s+"?([^"\n]+?)"?\s*$', block.group(1), re.M) if block else None
    return m.group(1).strip() if m else ""


def download(url, max_bytes=MAX_BYTES):
    """(bytes, the file name in Content-Disposition or '') of a URL."""
    request = github.authorize(urllib.request.Request(url, headers={"User-Agent": f"sync-roms/{__version__}"}))
    with urllib.request.urlopen(request, timeout=120) as r:
        data = r.read(max_bytes + 1)
        disposition = r.headers.get("Content-Disposition") or ""
    if len(data) > max_bytes:
        size = f"{max_bytes >> 20} MiB" if max_bytes % (1 << 20) == 0 else f"{max_bytes} bytes"
        raise ValueError(f"the download is larger than {size}")
    m = re.search(r'filename="?([^";]+)"?', disposition)
    return data, m.group(1) if m else ""


def github_date(url):
    """The YYYY-MM-DD of the last commit touching a raw.githubusercontent.com file, '' (with a warning) when unknown."""
    m = RAW_GITHUB.fullmatch(url)
    if not m:
        return ""
    owner, repo, ref, path = m.groups()
    query = urllib.parse.urlencode({"path": urllib.parse.unquote(path), "sha": ref, "per_page": 1})
    try:
        body, _ = download(f"https://api.github.com/repos/{owner}/{repo}/commits?{query}", max_bytes=1 << 20)
        return json.loads(body)[0]["commit"]["committer"]["date"][:10]
    except (*BAD_DOWNLOAD, OSError, KeyError, IndexError, TypeError, AttributeError) as e:
        ui.warn(f"{url}: no commit date for the version ({e})")
        return ""


def read_member(z, name):
    """A zip member's bytes, refusing one that unpacks past the size cap."""
    if z.getinfo(name).file_size > MAX_BYTES:
        raise ValueError(f"{name} is larger than {MAX_BYTES >> 20} MiB unpacked")
    return z.read(name)


def dat_member(archive, disposition=""):
    """(file name, bytes) of the DAT in a Redump download: the one .dat in a zip (nothing is extracted to disk), or,
    when it isn't a zip (the BIOS datfiles), the body itself named by Content-Disposition."""
    if not archive.startswith(b"PK\x03\x04"):
        if not disposition.lower().endswith(".dat"):
            raise ValueError("the download is no zip and has no .dat file name")
        return disposition, archive
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".dat")]
        if not names:
            raise ValueError("no .dat in the download")
        return names[0], read_member(z, names[0])


def read_index():
    try:
        return json.loads(s3.get_text(INDEX))
    except s3.ERRORS as e:
        if s3.missing(e):
            return {}
        raise


def write_index(touched):
    """Read the index again and write it with only this run's entries changed, so other machines' entries stay."""
    index = read_index()
    index.update(touched)
    s3.put_text(INDEX, json.dumps(index, indent=1, sort_keys=True) + "\n")


def stored(key):
    """The bytes of a storage file, None when it isn't there."""
    try:
        return s3.get_bytes(key)
    except s3.ERRORS as e:
        if s3.missing(e):
            return None
        raise


def put_bytes(key, data):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "dat")
        with open(path, "wb") as f:
            f.write(data)
        s3.put_file(key, path)


def save(index, touched, key, data, source, systems, fallback=""):
    """Write the DAT unless storage holds these bytes, and record it in both dicts. Returns whether it was written."""
    changed = stored(key) != data
    if changed:
        put_bytes(key, data)
    index[key] = touched[key] = {"source": source, "systems": sorted(set(systems)),
                                 "version": dat_version(data) or fallback}
    return changed


def have(index, source, system):
    return sum(1 for e in index.values() if e["source"] == source and system in e["systems"])


def fetch_t_en(wanted, index, touched, refresh, dry_run):
    """Store the [T-En] Collection DATs of the wanted systems from the newest pack. Returns whether it failed."""
    if not any(s in T_EN and (refresh or have(index, "t-en", s) == 0) for s in wanted):
        return False
    if dry_run:
        print(f"would fetch t-en: {T_EN_METADATA}")
        return False
    try:
        pack = newest_t_en_pack(json.loads(download(T_EN_METADATA)[0])["files"])
        if not pack:
            raise ValueError(f"no DAT pack in {T_EN_ITEM}")
        raw, _ = download(T_EN_DOWNLOAD.format(name=urllib.parse.quote(pack)))
        found = set()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for member in z.namelist():
                if not member.lower().endswith(".dat"):
                    continue
                name = t_en_name(member)
                systems = [s for s, p in T_EN.items() if re.fullmatch(p, name, re.I)]
                if not any(s in wanted for s in systems):
                    continue
                found.update(systems)
                key = f"os/dats/t-en/{name}.dat"
                written = save(index, touched, key, read_member(z, member), "t-en", systems)
                print(f"t-en: {'wrote' if written else 'unchanged'} {key}")
        missing = sorted(s for s in wanted if s in T_EN and s not in found)
        if missing:
            ui.warn(f"t-en: no DAT for {', '.join(missing)} in {pack}")
            return True
    except (*s3.ERRORS, *BAD_DOWNLOAD, json.JSONDecodeError, KeyError, TypeError) as e:
        ui.warn(f"t-en: {e}")
        return True
    return False


def fetch(systems, refresh=False, dry_run=False):
    """Download the Redump, arcade and [T-En] Collection DATs of the systems (all when empty). Returns the exit code."""
    wanted = list(dict.fromkeys(systems or [*REDUMP, *ARCADE, *T_EN]))
    unknown = [s for s in wanted if s not in REDUMP and s not in ARCADE and s not in T_EN]
    for s in unknown:
        ui.warn(f"{s}: no Redump, arcade or T-En DAT for it")
    index = read_index()
    failed = bool(unknown)
    touched = {}
    jobs = []  # (system, source, url, redump id or None)
    for system in wanted:
        if system in REDUMP:
            ids = [REDUMP[system], *([REDUMP_BIOS[system]] if system in REDUMP_BIOS else [])]
            if refresh or have(index, "redump", system) < len(ids):
                jobs += [(system, "redump", REDUMP_URL.format(id=i), i) for i in ids]
        if system in ARCADE and (refresh or not have(index, "arcade", system)):
            jobs.append((system, "arcade", arcade_sets.ITEMS[system]["dat"], None))
    done = {}  # url -> (key, bytes), so systems sharing a Redump id download it once
    for system, source, url, _ in jobs:
        if dry_run:
            print(f"would fetch {system}: {url}")
            continue
        try:
            if url not in done:
                raw, disposition = download(url)
                if source == "redump":
                    member, data = dat_member(raw, disposition)
                    key = f"os/dats/redump/{redump_name(member)}.dat"
                    m = REDUMP_SUFFIX.search(re.sub(r"\.dat$", "", posixpath.basename(member), flags=re.I))
                    done[url] = (key, data, m.group(1) if m else "")
                else:
                    key = f"os/dats/arcade/{system}.dat"
                    kept = index.get(key, {}).get("version", "")
                    if dat_version(raw):
                        fallback = ""
                    elif kept and stored(key) == raw:
                        fallback = kept  # unchanged bytes: no lookup
                    else:
                        fallback = github_date(url) or kept
                    done[url] = (key, raw, fallback)
            key, data, fallback = done[url]
            systems_of = {*index.get(key, {}).get("systems", ()), system}
            written = save(index, touched, key, data, source, systems_of, fallback)
            print(f"{system}: {'wrote' if written else 'unchanged'} {key}")
        except (*s3.ERRORS, *BAD_DOWNLOAD) as e:
            ui.warn(f"{system}: {e}")
            failed = True
    failed = fetch_t_en(wanted, index, touched, refresh, dry_run) or failed
    if touched:
        write_index(touched)
    return 1 if failed else 0


def import_pack(pack, dry_run=False):
    """Store the No-Intro DATs of a daily pack zip that NO_INTRO names. Returns the exit code."""
    best = {}  # stripped name -> (date, member name, bytes)
    with zipfile.ZipFile(pack) as z:
        for member in z.namelist():
            if not member.lower().endswith(".dat"):
                continue
            name, date = no_intro_name(member)
            if not any(re.fullmatch(p, name, re.I) for p in NO_INTRO.values()):
                continue
            if name in best:
                ui.warn(f"{name}: two DATs in the pack, keeping the later one")
                if date <= best[name][0]:
                    continue
            try:
                best[name] = (date, member, read_member(z, member))
            except BAD_DOWNLOAD as e:
                ui.warn(f"{name}: {e}")
    index, touched = read_index(), {}
    written = unchanged = 0
    matched = set()
    names = {}  # system -> the stripped names matching it
    for name in best:
        for s, p in NO_INTRO.items():
            if re.fullmatch(p, name, re.I):
                names.setdefault(s, []).append(name)
    clash = {s for s, n in names.items() if len(n) > 1}
    for s in sorted(clash):
        ui.warn(f"{s}: more than one DAT matches ({', '.join(sorted(names[s]))}), storing none for it")
    for name, (date, _, data) in sorted(best.items()):
        systems = [s for s, p in NO_INTRO.items() if re.fullmatch(p, name, re.I) and s not in clash]
        if not systems:
            continue
        matched.update(systems)
        key = f"os/dats/no-intro/{name}.dat"
        if dry_run:
            print(f"would write {key} ({', '.join(systems)})")
        elif save(index, touched, key, data, "no-intro", systems, date):
            written += 1
        else:
            unchanged += 1
    if not dry_run:
        write_index(touched)
        print(f"{written} written, {unchanged} unchanged")
    missing = [s for s in NO_INTRO if s not in matched]
    if missing:
        print(f"No No-Intro DAT for: {' '.join(missing)}")
    return 0


def list_dats():
    index = read_index()
    for source, systems in (("redump", REDUMP), ("no-intro", NO_INTRO), ("arcade", ARCADE), ("t-en", T_EN)):
        for system in systems:
            found = [f"{k} ({e['version'] or '?'})" for k, e in sorted(index.items())
                     if e["source"] == source and system in e["systems"]]
            print(f"{source} {system}: {', '.join(found) if found else 'missing'}")
    return 0


def main(argv=None):
    try:
        return _main(argv)
    finally:
        inventory.flush()  # its storage writes patched the storage cache in memory only


def _main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("fetch", help="download the Redump, arcade and [T-En] Collection DATs")
    p.add_argument("systems", nargs="*", metavar="SYSTEM")
    p.add_argument("--refresh", action="store_true", help="download again, replacing a DAT whose bytes changed")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("import", help="store the DATs of a No-Intro daily pack zip",
                       description='Store the DATs of a No-Intro daily pack zip, downloaded from datomatic with Type set '
                                   'to "P/C" (Parent/Clone) and only "No-Intro" checked under Set.')
    p.add_argument("pack", metavar="PACK.zip")
    p.add_argument("--dry-run", action="store_true")
    sub.add_parser("list", help="the stored DATs per system")
    args = parser.parse_args(argv)
    usersettings.apply_settings()
    if not (runtime.ROOT or runtime.BUCKET):
        parser.error("no storage set (the root or bucket setting)")
    problem = s3.root_problem()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    if args.command == "fetch":
        return fetch(args.systems, args.refresh, args.dry_run)
    if args.command == "import":
        return import_pack(args.pack, args.dry_run)
    return list_dats()


if __name__ == "__main__":
    sys.exit(main())
