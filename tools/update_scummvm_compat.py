#!/usr/bin/env python3
"""Write src/sync_roms/data/scummvm-compat.json: which games each ScummVM release runs, from the
compatibility pages on scummvm.org, for the releases `scummvm.versions` in systems.json names.

    tools/update_scummvm_compat.py [VERSION ...]
"""
import html
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "src", "sync_roms", "data")
URL = "https://www.scummvm.org/compatibility/{}/"
NOTE = ("Support level of each game (engine:gameid) per ScummVM release, from scummvm.org/compatibility/<release>/; "
        "only the releases systems.json scummvm.versions uses. Rebuilt by tools/update_scummvm_compat.py.")
ROW = re.compile(r'<td class="gameScummVmId">(.*?)</td>\s*<td class="gameSupportLevel[^>]*>(.*?)</td>', re.S)


def parse_page(text: str) -> dict[str, str]:
    """{engine:gameid: support level} of one release page."""
    return {html.unescape(re.sub(r"<.*?>", "", i)).strip(): re.sub(r"<.*?>", "", lv).strip() for i, lv in ROW.findall(text)}


def main(argv):
    with open(os.path.join(DATA, "systems.json"), encoding="utf-8") as f:
        scummvm = next(s for s in json.load(f) if s["bucket"] == "scummvm")
    versions = argv or sorted(set(scummvm["versions"].values()))
    out = {"note": NOTE}
    for v in versions:
        req = urllib.request.Request(URL.format(v), headers={"User-Agent": "sync-roms"})
        with urllib.request.urlopen(req, timeout=60) as r:
            games = parse_page(r.read().decode("utf-8"))
        if not games:
            sys.exit(f"{v}: no games found on the page")
        out[v] = dict(sorted(games.items()))
        print(f"{v}: {len(games)} games")
    with open(os.path.join(DATA, "scummvm-compat.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=0, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
