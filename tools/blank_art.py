#!/usr/bin/env python3
"""Remove ScreenScraper's blank pictures (its empty miximage template and the like) from storage's scrapes, then give
the eXo systems eXo's own covers (Box - Front) where they have none: only games with a metadata.json entry that isn't a
non-game, so no entry is written.

A picture is blank when three or more covers, miximages, title screens or screenshots of a system have its exact bytes
and `blank_art.is_blank` says so. `plan` only reads. `apply` asks once, reads each blank again and deletes only those
still blank, with the Onion and Spruce box art of their ROMs, marks the lost types as not offered for those ROMs (so a
scrape doesn't fetch them again), fills the eXo covers (`scummvm_exo_meta.fill`) and remakes the box art (`scrape art`).
"""
import argparse
import contextlib
import hashlib
import os
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from sync_roms import (blank_art, exo_import, inventory, runtime, s3, scrape_art, scrape_plan,  # noqa: E402
                       scrape_state, scummvm_exo_meta, scummvm_unpack, store, ui, usersettings)

TYPES = ("covers", "miximages", "titlescreens", "screenshots")
ART = ((scrape_plan.ONION_TYPE, ".png"), *((t, ".qoi") for t in scrape_plan.SPRUCE_TYPES))  # made from a ROM's picture
SHARED = 3  # a blank is ScreenScraper's template: the same bytes for many ROMs
WORKERS = 16
SHOWN = 5
EXO_PACKS = {**{k.kind: name for name, k in exo_import.PACKS.items() if k.kind in exo_import.EXO_META},
             "scummvm": "eXoScummVM"}  # system: the eXo pack whose pictures it gets
FILL_ERRORS = (OSError, ValueError, zipfile.BadZipFile, *s3.ERRORS)


def _sha1(key):
    try:
        return key, hashlib.sha1(s3.get_bytes(key)).hexdigest()
    except (OSError, *s3.ERRORS):
        return key, None


def _blank(key):
    try:
        return blank_art.is_blank(s3.get_bytes(key))
    except (OSError, *s3.ERRORS):
        return False


def find_blanks(systems):
    """{system: [sorted keys of its blank pictures]}, systems with none left out. Only files sharing their size with two
    others are read, and is_blank runs once per group of three or more identical files."""
    found = {}
    for system in systems:
        by_size = defaultdict(list)
        for key, size in scrape_plan.scrape_listing(system).items():
            entry = scrape_plan.media_entry(key)
            if entry and entry[1] in TYPES:
                by_size[size].append(key)
        keys = [key for group in by_size.values() if len(group) >= SHARED for key in group]
        by_sha = defaultdict(list)
        with ThreadPoolExecutor(WORKERS) as ex:
            for key, digest in ex.map(_sha1, keys):
                if digest:
                    by_sha[digest].append(key)
        blanks = sorted(key for group in by_sha.values() if len(group) >= SHARED and _blank(group[0]) for key in group)
        if blanks:
            found[system] = blanks
    return found


def art_keys(system, blanks, listing):
    """The listed Onion and Spruce box art keys made from a blank, sorted: a stem's art is made from the first of
    scrape_plan.ONION_ART it has, so only a stem whose source is among the blanks loses its art."""
    blanks = set(blanks)
    index = scrape_plan.scrape_index(listing)
    base = f"{scrape_plan.SCRAPES}/{system}"
    found = []
    for stem in {scrape_plan.media_entry(key)[0] for key in blanks}:
        source = next((index[stem][t][0] for t in scrape_plan.ONION_ART if t in index.get(stem, {})), None)
        if source in blanks:
            found += [key for kind, ext in ART if (key := f"{base}/{kind}/{stem}{ext}") in listing]
    return sorted(found)


def exo_packs(systems, stack):
    """{system: (Pack, its zip file names)} of the eXo systems among systems whose pictures zip storage holds at
    os/exo/<stem>/Content/<zip> (the stem isn't always the pack name). A bucket's zip is downloaded once, kept by
    stack."""
    wanted = [s for s in systems if s in EXO_PACKS]
    stems = sorted(inventory.subfolders("os/exo/")) if wanted else []
    found = {}
    for system in wanted:
        meta = exo_import.EXO_META.get(system)
        rel = "/".join(meta.images if meta else exo_import.SCUMMVM_IMAGES)
        keys = (f"os/exo/{stem}/{rel}" for stem in stems)
        key = next((k for k in keys if inventory.stat_one(k)), None)  # several holding it: the first, on purpose
        if key is None:
            print(ui.dim(f"{system}/: no os/exo/*/{rel} in storage, so no eXo covers"))
            continue
        prefix = f"{system}/"
        zips = sorted(k[len(prefix):] for k in inventory.files(prefix)
                      if k.lower().endswith(".zip") and "/" not in k[len(prefix):])
        path = stack.enter_context(scummvm_unpack.source(key))
        found[system] = (exo_import.pack_at(EXO_PACKS[system], "", None, path), zips)  # fill reads only the images
    return found


def _fill(system, pack, zips, dry_run, failures=None):
    """fill for covers only: the zips with a metadata.json entry that isn't a non-game, so fill never writes an entry.
    failures: as fill's."""
    have = scrape_plan.load_metadata(system, fresh=True)
    notgames = scrape_state.notgames()
    zips = [z for z in zips if z in have and f"{system}/{z}" not in notgames]
    if not zips:
        return 0
    meta = exo_import.EXO_META.get(system)
    if meta:
        return scummvm_exo_meta.fill(pack, zips, dry_run, meta.xmls, meta.folders, system=pack.bucket, failures=failures)
    return scummvm_exo_meta.fill(pack, zips, dry_run, failures=failures)


def exo_covers(systems, packs=None):
    """{system: games fill would give an eXo cover} of the eXo systems among systems, none left out. packs:
    exo_packs' answer, read here when not given."""
    with contextlib.ExitStack() as stack:
        packs = exo_packs(systems, stack) if packs is None else packs
        counts = {}
        for system, (pack, zips) in packs.items():
            try:
                counts[system] = _fill(system, pack, zips, True)
            except FILL_ERRORS as e:
                print(ui.yellow(f"⚠️  {system}/: can't read eXo's pictures: {e}"))
        return {s: n for s, n in counts.items() if n}


def _names(keys):
    names = [key.split("/", 3)[3] for key in keys]
    return ", ".join(names[:SHOWN]) + (", …" if len(names) > SHOWN else "")


def show(system, blanks, art):
    print(ui.bold(f"{system}/: {len(blanks)} blank picture(s)"))
    by_type = defaultdict(list)
    for key in blanks + art:
        by_type[key.split("/")[2]].append(key)
    for kind in (*TYPES, *(k for k, _ in ART)):
        if by_type[kind]:
            print(f"  {kind}: {len(by_type[kind])}  " + ui.dim(_names(by_type[kind])))


def mark_lost(system, deleted):
    """Mark each blank type deleted as not offered for the ROMs of its stem, keeping the types already marked. Returns
    how many ROMs were marked."""
    lost = defaultdict(set)
    for key in deleted:
        entry = scrape_plan.media_entry(key)
        if entry and entry[1] in TYPES:
            lost[entry[0]].add(entry[1])
    marked = scrape_state.nomedia()
    prefix = f"{system}/"
    count = 0
    for key in inventory.files(prefix):
        rom = key[len(prefix):]
        types = lost.get(os.path.splitext(rom)[0])
        if types:
            scrape_state.mark_nomedia(system, rom, set(marked.get(key, ())) | types)
            count += 1
    return count


def apply_system(system, blanks, listing):
    """Delete the blanks still blank and the box art made from them. Returns (deleted blank keys, deleted art count,
    error count)."""
    with ThreadPoolExecutor(WORKERS) as ex:
        still = [key for key, ok in zip(blanks, ex.map(_blank, blanks)) if ok]
    if len(still) < len(blanks):
        print(ui.yellow(f"  {system}/: {len(blanks) - len(still)} picture(s) no longer blank, left"))
    art = art_keys(system, still, listing)
    deleted = []
    try:
        errors = s3.delete_keys(still + art, deleted) if still else []
    except s3.ERRORS as e:  # deleted still holds the batches already gone, so their ROMs get marked
        errors = [{"Key": f"{system}/", "Message": str(e)}]
    for e in errors:
        print(ui.yellow(f"  ⚠️  couldn't delete {e.get('Key')}: {e.get('Message')}"))
    gone = set(deleted)
    return [key for key in still if key in gone], len([key for key in art if key in gone]), len(errors)


def main(argv=None):
    try:
        return _main(argv)
    finally:
        inventory.flush()  # its deletions and uploads patched the storage cache in memory only


def _main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan", help="list the blank pictures and the eXo covers to fill").add_argument(
        "systems", nargs="*", metavar="SYSTEM")
    applying = sub.add_parser("apply", help="delete the blanks and fill the eXo covers after asking once")
    applying.add_argument("systems", nargs="*", metavar="SYSTEM")
    applying.add_argument("--dry-run", action="store_true", help="only list, as plan does")
    applying.add_argument("--yes", action="store_true", help="don't ask (needed without a terminal)")
    args = parser.parse_args(argv)
    usersettings.apply_settings()
    if not (runtime.ROOT or runtime.BUCKET):
        parser.error("no storage set (the root or bucket setting)")
    problem = s3.root_problem()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    listing_only = args.command == "plan" or args.dry_run
    if not listing_only and not args.yes and not ui.has_terminal():
        ui.fail("Pass --yes to apply without a terminal to confirm on", 2)
    known = sorted(inventory.subfolders(f"{scrape_plan.SCRAPES}/"))
    unknown = [s for s in args.systems if s not in known]
    if unknown:
        ui.fail(f"No {scrape_plan.SCRAPES}/<system>/ in storage for: {' '.join(unknown)}", 2)
    systems = args.systems or known
    blanks = find_blanks(systems)
    listings = {s: scrape_plan.scrape_listing(s) for s in blanks}
    arts = {s: art_keys(s, keys, listings[s]) for s, keys in blanks.items()}
    for system, keys in blanks.items():
        show(system, keys, arts[system])
    with contextlib.ExitStack() as stack:
        packs = exo_packs(systems, stack)
        fills = exo_covers(systems, packs)
        for system in packs:
            covers = any(key.split("/")[2] == "covers" for key in blanks.get(system, ()))
            if fills.get(system) or covers:
                print(ui.bold(f"{system}/: {fills.get(system, 0)} eXo cover(s) to fill")
                      + (ui.dim("  (more once its blank covers are gone)") if covers else ""))
        if listing_only:
            return 0
        n_blank, n_art = sum(map(len, blanks.values())), sum(map(len, arts.values()))
        if not n_blank and not fills:
            print("Nothing to do")
            return 0
        parts = [f"delete {n_blank} blank picture(s) and {n_art} box art file(s)"] if n_blank else []
        parts += ["fill the eXo covers"] if fills else []
        question = " and ".join(parts) + " in storage?"
        question = question[0].upper() + question[1:]
        if not args.yes and not ui.confirm(question, default=False):
            return 0
        failed, touched, marked, deleted_blanks, deleted_art = 0, set(), 0, 0, 0
        for system, keys in blanks.items():
            gone, art_gone, errors = apply_system(system, keys, listings[system])
            failed += errors
            if gone or art_gone:
                touched.add(system)
            marked += mark_lost(system, gone)
            deleted_blanks, deleted_art = deleted_blanks + len(gone), deleted_art + art_gone
        scrape_state.flush()
        filled = 0
        for system, (pack, zips) in packs.items():
            failures = []
            try:
                count = _fill(system, pack, zips, False, failures)
            except FILL_ERRORS as e:
                print(ui.yellow(f"⚠️  {system}/: eXo's covers weren't filled: {e}"))
                failed += 1
                continue
            failed += len(failures)
            filled += count
            if count:
                touched.add(system)
    print(f"Deleted {deleted_blanks} blank picture(s) and {deleted_art} box art file(s), marked {marked} ROM(s), "
          f"filled {filled} eXo cover(s)")
    systems_known = {s["bucket"] for s in store.repo_json("systems")}
    for system in sorted(touched & systems_known):
        if scrape_art.art_command(argparse.Namespace(system=system, target="both", dry_run=False, replace=False,
                                                     workers=None)):
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
