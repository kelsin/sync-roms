"""eXoScummVM's own metadata (LaunchBox XML and pictures in `XOScummVMMetadata.zip`) for the ScummVM zips ScreenScraper
doesn't know or calls non-games. A ScreenScraper entry is never overwritten. The pack's zip is only read."""
import os
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from . import inventory, s3, scrape_plan, scrape_state, scummvm_games, screenscraper, ui, upload

XMLS = ("xml/all/ScummVM.xml", "xml/all/ScummVM SVN.xml")
FOLDERS = ("Images/ScummVM/Box - Front/", "Images/ScummVM SVN/Box - Front/",
           "Images/ScummVM/Screenshot - Game Title/", "Images/ScummVM SVN/Screenshot - Game Title/")
FIELDS = (("name", "Title"), ("desc", "Notes"), ("developer", "Developer"), ("publisher", "Publisher"), ("genre", "Genre"))
SUFFIX = re.compile(r"-\d+$")


def games(xml_text):
    """{zip stem casefolded: {"name", "desc", "developer", "publisher", "genre", "releasedate"}} of a LaunchBox XML's
    games (stem: the `.bat` in ApplicationPath), empty fields left out."""
    found = {}
    for game in ET.fromstring(xml_text.lstrip("﻿").encode("utf-8")).iter("Game"):
        path = (game.findtext("ApplicationPath") or "").strip()
        if not path.lower().endswith(".bat"):
            continue
        meta = {field: text for field, tag in FIELDS if (text := (game.findtext(tag) or "").strip())}
        date = screenscraper._release_date((game.findtext("ReleaseDate") or "")[:10]) \
            or screenscraper._release_date((game.findtext("ReleaseYear") or "").strip())
        if date:
            meta["releasedate"] = date
        found[path.replace("\\", "/").rsplit("/", 1)[-1][:-4].casefold()] = meta
    return found


def _norm(text):
    """LaunchBox names a picture after the title with `: ' " / \\ ? * < > |` replaced by `_`."""
    return re.sub(r"""[:'"/\\?*<>|]""", "_", text).casefold()


def cover(names, stem, title=None, folders=FOLDERS):
    """The picture member for a game: its Box - Front, else its Screenshot - Game Title, in `Images/ScummVM/` before
    `Images/ScummVM SVN/`. Pictures are named after the game's title (`<title>-01.png`, perhaps in a region folder), so
    the zip stem and then title are tried."""
    wanted = [_norm(c) for c in (stem, title) if c]
    for folder in folders:
        for want in wanted:
            hits = sorted((n for n in names if n.startswith(folder) and not n.endswith("/")
                           and _norm(SUFFIX.sub("", os.path.splitext(n.rsplit("/", 1)[-1])[0])) == want),
                          key=lambda n: (n.count("/"), n))
            if hits:
                return hits[0]
    return None


def fill(pack, zips, dry_run, xmls=XMLS, folders=FOLDERS, images=None, system=scummvm_games.BUCKET):
    """Give each zip with no metadata.json entry, or a non-game result, eXo's entry and cover (scrapes/scummvm/covers/);
    a zip with an entry but no cover gets eXo's cover only, its entry untouched. One read and one write of metadata.json
    (only when an entry changed). Returns how many zips got an entry or a cover. `xmls`, `folders` (picture folders, best
    first), `images` (the zip, default `pack.images`) and `system` (the scrape folder) default to ScummVM's."""
    with zipfile.ZipFile(images or pack.images) as z:
        names = z.namelist()
        exo = {}
        for xml in xmls:
            if xml in names:
                exo.update(games(z.read(xml).decode("utf-8-sig")))
        s3.check_root()
        have = scrape_plan.load_metadata(system, fresh=True)
        notgames = scrape_state.notgames()
        covered = scrape_plan.scrape_index(scrape_plan.scrape_listing(system))
        todo, art = {}, {}
        for rom in zips:
            stem = os.path.splitext(rom)[0]
            entry = exo.get(stem.casefold())
            if not entry:
                continue
            if rom not in have or f"{system}/{rom}" in notgames:
                todo[rom] = entry
            elif "covers" not in covered.get(stem, {}):
                art[rom] = entry
        if not todo and not art:
            return 0
        member = {rom: cover(names, os.path.splitext(rom)[0], entry.get("name"), folders)
                  for rom, entry in {**art, **todo}.items()
                  if "covers" not in covered.get(os.path.splitext(rom)[0], {})}
        found = set(todo) | {rom for rom in art if member.get(rom)}
        if dry_run or not found:
            return len(found)
        jobs = []
        with tempfile.TemporaryDirectory() as tmp:
            for n, (rom, name) in enumerate(sorted((r, m) for r, m in member.items() if m)):
                stem = os.path.splitext(rom)[0]
                path = os.path.join(tmp, f"{n}{os.path.splitext(name)[1]}")
                with z.open(name) as src, open(path, "wb") as dst:
                    dst.write(src.read())
                jobs.append((f"{scrape_plan.SCRAPES}/{system}/covers/{stem}{os.path.splitext(name)[1].lower()}",
                             path, os.path.getsize(path)))
            if jobs:  # never over a cover another machine added since the cache was built
                taken = inventory.uncached([job[0] for job in jobs])
                jobs = [job for job in jobs if job[0] not in taken]
            if todo:
                for rom, entry in todo.items():
                    have[rom] = {**entry, **have.get(rom, {})}
                s3.put_text(scrape_plan.metadata_key(system), scrape_plan.dump_json(have))
            if jobs and upload.run_uploads(jobs, quiet=True):
                print(ui.yellow("  ⚠️  some eXo covers didn't upload"))
    if todo:
        scrape_state.clear_reviewed({f"{system}/{rom}" for rom in todo})
    return len(found)
