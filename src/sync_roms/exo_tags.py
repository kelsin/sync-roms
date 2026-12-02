"""`sync-roms exo tags`, the logic: eXoDOS's and eXoScummVM's LaunchBox XML (Series and Genre of each game) read from the
pack's metadata zip, matched to the zips in storage, and turned into tag suggestions (through the repo's exo-tags.json)
and picks for collections named like a series. Nothing here asks or writes."""
import os
import re
import xml.etree.ElementTree as ET
import zipfile

from . import inventory, scrape_plan, scummvm_exo_meta, tags, ui

DOS_XML = ("xml/all/MS-DOS.xml",)
_SUFFIXES = ("series", "universe", "games", "licensees", "variants")
_metadata = {}


def xml_source(pack):
    """(the zip holding the pack's LaunchBox XML, its member names): eXoDOS's Content/XODOSMetadata.zip, eXoScummVM's
    pictures zip. Fails naming the zip when it isn't there."""
    if pack.kind == "dos":
        root = os.path.dirname(os.path.dirname(pack.games))
        path, members = os.path.join(root, "Content", "XODOSMetadata.zip"), DOS_XML
    else:
        path, members = pack.images, scummvm_exo_meta.XMLS
    if not path or not os.path.isfile(path):
        ui.fail(f"No eXo metadata zip at {path or 'Content/XOScummVMMetadata.zip'}", 2)
    return path, members


def _split(text):
    return [part for p in (text or "").split(";") if (part := p.strip())]


def read_games(xml_text):
    """{bat stem casefolded: {"stem", "series", "genres", "genre"}} of a LaunchBox XML's games; `Playlist:` series are
    dropped and games not run by a .bat are skipped."""
    found = {}
    for game in ET.fromstring(xml_text.lstrip("﻿").encode("utf-8")).iter("Game"):
        path = (game.findtext("ApplicationPath") or "").strip()
        if not path.lower().endswith(".bat"):
            continue
        stem = path.replace("\\", "/").rsplit("/", 1)[-1][:-4]
        found[stem.casefold()] = {
            "stem": stem, "series": [s for s in _split(game.findtext("Series")) if not s.startswith("Playlist:")],
            "genres": _split(game.findtext("Genre")), "genre": (game.findtext("Genre") or "").strip()}
    return found


def pack_games(pack):
    """({storage key: game}, how many of the pack's games have no zip in storage): every XML of the pack matched, case
    ignored, to the top-level zips of the pack's storage folder (ignored ROMs aren't listed)."""
    bucket = "dos" if pack.kind == "dos" else "scummvm"
    path, members = xml_source(pack)
    xml = {}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        for member in members:
            if member in names:
                xml.update(read_games(z.read(member).decode("utf-8-sig")))
    zips = {}
    for key in inventory.files(f"{bucket}/", sizes=False):
        name = key[len(bucket) + 1:]
        if "/" not in name and name.lower().endswith(".zip"):
            zips[os.path.splitext(name)[0].casefold()] = key
    found = {zips[stem]: game for stem, game in xml.items() if stem in zips}
    return found, len(xml) - len(found)


def norm(name, exo=False):
    """A name to compare a collection's with an eXo series: casefolded, on the eXo side without a trailing series word,
    split on non-alphanumerics, each word without a trailing `s`, joined."""
    words = name.casefold().split()
    if exo and words and words[-1] in _SUFFIXES:
        words.pop()
    return "".join(w[:-1] if w.endswith("s") else w for w in re.findall(r"[^\W_]+", " ".join(words)))


def _scraped_genre(key):
    bucket, _, rom = key.partition("/")
    if bucket not in _metadata:
        try:
            _metadata[bucket] = scrape_plan.load_metadata(bucket)
        except ValueError as e:
            ui.warn(f"Couldn't read {bucket}'s scraped metadata ({e}); its games count as having no genre")
            _metadata[bucket] = {}
    entry = _metadata[bucket].get(rom)
    genre = entry.get("genre") if isinstance(entry, dict) else None
    return genre.strip() if isinstance(genre, str) else ""


def suggest(games, mapping, collections, declined_picks):
    """The suggestions for games ({key: game}, see pack_games) under the repo's mapping: {"tags", "new_tags", "picks",
    "unknown_series", "unknown_genres", "bad_ids"} (see the design). Genre tags only for a game ScreenScraper gave no
    genre (or the genre eXo has itself)."""
    _metadata.clear()
    data = tags.load()
    known = set(data["tags"]) | set(mapping["tags"])
    out_tags, bad = {}, set()
    unknown = {"series": {}, "genres": {}}
    for key, game in sorted(games.items()):
        ids = []
        for kind, values in (("series", game["series"]), ("genres", game["genres"])):
            for value in values:
                if value not in mapping[kind]:
                    unknown[kind][value] = unknown[kind].get(value, 0) + 1
        for value in game["series"]:
            ids += mapping["series"].get(value, [])
        scraped = _scraped_genre(key)
        if not scraped or scraped == game["genre"]:
            for value in game["genres"]:
                ids += mapping["genres"].get(value, [])
        have = set(tags.tags_of(key)) | set(data["declined"].get(key, ()))
        bad.update(i for i in ids if i not in known)
        ids = sorted({i for i in ids if i in known} - have)
        if ids:
            out_tags[key] = ids
    new = sorted({i for ids in out_tags.values() for i in ids if i in mapping["tags"] and i not in data["tags"]})
    picks = {}
    for col in collections:
        want = norm(col["name"])
        held = set()
        for g in col["games"]:
            held.add(g["bucket"])
            held.update(g.get("files", ()))
        declined = set(declined_picks.get(col["id"], ()))
        keys = sorted(k for k, game in games.items()
                      if k not in held and k not in declined
                      and any(norm(s, exo=True) == want for s in game["series"]))
        if keys:
            picks[col["id"]] = keys
    return {"tags": out_tags, "new_tags": new, "picks": picks, "unknown_series": unknown["series"],
            "unknown_genres": unknown["genres"], "bad_ids": sorted(bad)}
