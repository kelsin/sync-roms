#!/usr/bin/env python3
"""Plan the MAME 2003-Plus (`mame`), FBNeo (`fbneo`) and MAME 0.139 (`arcade`) romsets in a storage folder.

Each system's archive.org item and DAT (parents, clones, BIOS) say which zips are real games: not a BIOS and not a
bootleg, hack, prototype, demo or the like (clones and regional releases are kept). For each system this writes, into
--out, the lists to hand to aria2c and to the clean step:

    <system>-urls.txt     real games the folder lacks (download into <root>/<system>/)
    <system>-bios-urls.txt  the BIOS zips its real games need that BIOS/<system>/ lacks (download into <root>/BIOS/<system>/)
    <system>-bios.txt     every BIOS zip its real games need (the `bios.rom_files` of systems.json)
    <system>-delete.txt   files in the folder to remove: bootlegs, hacks etc., `.aria2`/`.part` partials, litter

    uv run python tools/arcade_sets.py plan [SYSTEM ...] [--root /Volumes/roms] [--out DIR]
    uv run python tools/arcade_sets.py clean [SYSTEM ...] [--root /Volumes/roms] [--out DIR] [--apply]

`clean` lists what it would delete and only deletes with --apply. Only a storage folder is supported, not a bucket.
"""
import argparse
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

ITEMS = {
    "mame": {"item": "mame-2003-plus-reference-set", "prefix": "roms/",
             "dat": "https://raw.githubusercontent.com/libretro/mame2003-plus-libretro/master/metadata/mame2003-plus.xml"},
    "fbneo": {"item": "fbnarcade-fullnonmerged", "prefix": "arcade/",
              "dat": "https://raw.githubusercontent.com/libretro/FBNeo/master/dats/"
                     "FinalBurn%20Neo%20(ClrMame%20Pro%20XML%2C%20Arcade%20only).dat"},
    "arcade": {"item": "MAME0.139RomCollectionByGhostware", "prefix": "",
               "dat": "https://raw.githubusercontent.com/libretro/mame2010-libretro/master/metadata/mame2010.xml"},
}
# not a real game: the description or manufacturer says so (a clone that says so counts too)
NOT_REAL = re.compile(r"bootleg|hack|pirate|unlicensed|homebrew|prototype|\bdemo\b|(?-i:\(.*\bbl\b.*\))|conversion|not working"
                      r"|playchoice|\bmega[- ]?play|\bmegatech|\bnintendo super system|\bsample\b", re.I)
PARTIAL = (".aria2", ".part")


def fetch(url, path):
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "sync-roms-tools"})
        with urllib.request.urlopen(req) as r, open(path + ".tmp", "wb") as f:
            f.write(r.read())
        os.replace(path + ".tmp", path)
    return path


def load_dat(path):
    """{game name: {"parent": romof, "bios": bool, "real": bool}} from a MAME or clrmamepro XML DAT."""
    games = {}
    for g in ET.parse(path).getroot().iter("game"):
        text = (g.findtext("description") or "") + " " + (g.findtext("manufacturer") or "")
        games[g.get("name")] = {"parent": g.get("romof"), "bios": g.get("isbios") == "yes" or g.get("runnable") == "no",
                                "real": not NOT_REAL.search(text)}
    return games


def item_zips(item, prefix, work):
    """The set's zip file names (without the prefix) from the item's archive.org metadata."""
    path = fetch(f"https://archive.org/metadata/{item}", os.path.join(work, f"{item}.json"))
    with open(path) as f:
        names = [x["name"] for x in json.load(f)["files"]]
    return {n[len(prefix):] for n in names if n.startswith(prefix) and n.endswith(".zip") and "/" not in n[len(prefix):]}


def needed_bios(games, real, zips):
    """BIOS zips (in the set) that the real games' romof chains reach: a BIOS entry, or a parent the DAT doesn't list."""
    need = set()
    for z in real:
        parent = games[z[:-4]]["parent"]
        seen = set()
        while parent and parent not in seen:
            seen.add(parent)
            entry = games.get(parent)
            if (entry is None or entry["bios"]) and parent + ".zip" in zips:
                need.add(parent + ".zip")
            if entry is None:
                break
            parent = entry["parent"]
    return need


def plan_system(name, root, work):
    cfg = ITEMS[name]
    stored = os.path.join(root, "os", "dats", "arcade", f"{name}.dat")  # kept by tools/dats.py
    games = load_dat(stored if os.path.exists(stored) else fetch(cfg["dat"], os.path.join(work, f"{name}.dat")))
    zips = item_zips(cfg["item"], cfg["prefix"], work)
    real = {z for z in zips if z[:-4] in games and not games[z[:-4]]["bios"] and games[z[:-4]]["real"]}
    bios = needed_bios(games, real, zips)
    folder, bios_folder = os.path.join(root, name), os.path.join(root, "BIOS", name)
    have = set(os.listdir(folder)) if os.path.isdir(folder) else set()
    have_bios = set(os.listdir(bios_folder)) if os.path.isdir(bios_folder) else set()
    delete = []
    for f in sorted(have):
        if os.path.isdir(os.path.join(folder, f)):
            continue
        entry = games.get(f[:-4]) if f.endswith(".zip") else None
        if f.startswith("._") or f == ".DS_Store" or f.endswith(PARTIAL) or (entry and not entry["bios"] and not entry["real"]):
            delete.append(f)
    url = f"https://archive.org/download/{cfg['item']}/{cfg['prefix']}"
    return {"real": real, "bios": bios, "delete": delete, "url": url, "kept": len(real & have),
            "download": sorted(real - have), "bios_download": sorted(bios - have_bios)}


def write(path, lines):
    with open(path, "w") as f:
        f.write("".join(line + "\n" for line in lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "clean"])
    ap.add_argument("systems", nargs="*", choices=list(ITEMS), default=[])
    ap.add_argument("--root", default="/Volumes/roms", help="the storage folder")
    ap.add_argument("--out", default=os.path.expanduser("~/.sync-roms/cache/arcade-sets"), help="where the lists go")
    ap.add_argument("--apply", action="store_true", help="clean: really delete")
    args = ap.parse_args()
    work = os.path.join(args.out, "dats")
    status = 0
    for name in args.systems or list(ITEMS):
        p = plan_system(name, args.root, work)
        folder = os.path.join(args.root, name)
        if args.command == "plan":
            write(os.path.join(args.out, f"{name}-urls.txt"), [p["url"] + z for z in p["download"]])
            write(os.path.join(args.out, f"{name}-bios-urls.txt"), [p["url"] + z for z in p["bios_download"]])
            write(os.path.join(args.out, f"{name}-bios.txt"), sorted(p["bios"]))
            write(os.path.join(args.out, f"{name}-delete.txt"), p["delete"])
            print(f"{name}: {len(p['real'])} real games, {p['kept']} in {folder}, {len(p['download'])} to download; "
                  f"{len(p['bios'])} BIOS zips needed, {len(p['bios_download'])} to download; {len(p['delete'])} to clean")
            continue
        print(f"{name}: {len(p['delete'])} file(s) to delete from {folder}" + ("" if args.apply else " (dry run, --apply deletes)"))
        for f in p["delete"]:
            print("  " + f)
            if args.apply:
                try:
                    os.remove(os.path.join(folder, f))
                except OSError as e:
                    print(f"  failed: {e}", file=sys.stderr)
                    status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
