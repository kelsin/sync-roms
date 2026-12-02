"""Guest cards: a friend's card that sync only adds to. Pure helpers for what sync recognizes, seeds and deletes."""
import os
import re
import xml.etree.ElementTree as ET

from . import cardfs, downloads, m3u, scummvm_unpack, store, ui


def is_guest(entry):
    return isinstance(entry, dict) and entry.get("guest") is True


def unpacked_on_card(unpacked):
    """{key: its .scummvm file} of the unpacked ScummVM games ({key: (data folder, .scummvm file)}) on the card: the
    .scummvm file there and the folder holding sync's file list."""
    return {k: id_file for k, (folder, id_file) in (unpacked or {}).items()
            if os.path.isfile(id_file) and os.path.isfile(os.path.join(folder, scummvm_unpack.LIST))}


def named(dest, keys, disc_dir=None, folders=None, unpacked=None):
    """{storage key: card path as spelled on the card} for keys with a file on the card under a matching name (case and
    Unicode form left out), whatever its size. unpacked: {key: (data folder, .scummvm file)} of ScummVM games sync
    unpacks rather than copies: such a key is on the card as its .scummvm file (see unpacked_on_card)."""
    walks = list(downloads.walk_roms(dest, rename_temps=True))
    if disc_dir:
        walks += downloads.walk_roms(os.path.join(dest, disc_dir), rename_temps=True)
    on_card = {}
    for root, files in walks:
        for f in files:
            path = os.path.join(root, f)
            on_card.setdefault(downloads.name_key(os.path.relpath(path, dest)), path)
    discs = m3u.disc_keys(keys) if disc_dir else ()
    out = unpacked_on_card(unpacked)
    for k in keys:
        if k in (unpacked or {}):
            continue
        path = on_card.get(downloads.name_key(downloads.rom_rel(k, disc_dir, discs, folders)))
        if path:
            out[k] = path
    return out


def recognized(dest, keys, sizes, disc_dir=None, folders=None, unpacked=None):
    """{storage key: card path as spelled on the card} for keys whose current file is on the card under a matching name;
    an unpacked ScummVM game (unpacked, as in named) whenever it is on the card."""
    return {k: path for k, path in named(dest, keys, disc_dir, folders, unpacked).items()
            if k in (unpacked or {}) or downloads.is_current(path, sizes.get(k), disc_dir)}


def seed_games(seed):
    """The cards.json `games` value for a seed {bucket: {key: card path}}."""
    return store.sorted_list({b: [{"bucket": k, "title": store.key_title(k)} for k in sorted(keys)]
                              for b, keys in seed.items() if keys})


def save_seed(card, seed):
    """Make the seed the card's picks in one write, dropping what would add to them; other fields stay."""
    cards = store.load_cards()
    entry = {k: v for k, v in cards.get(card, {}).items()
             if k not in ("excluded", "collections", "systems_off", "surprises")}
    entry["games"] = seed_games(seed)
    cards[card] = entry
    store.write_cards(cards)


def apply_seed(systems, seed):
    """In memory (dry runs): each system's games become the seed's."""
    for s in systems:
        s["games"] = [{"bucket": k, "title": store.key_title(k)} for k in sorted(seed.get(s["bucket"], {}))]
        s["full_system"] = False


def deletions(seed, picked, skipped, unpacked=None):
    """Card paths of seeded ROMs no longer picked, leaving out the skipped buckets and any path a kept key was found at
    (systems that share a folder). unpacked: {key: (data folder, .scummvm file)}: such a game's paths are
    scummvm_unpack.remove_paths (only the files sync wrote), not its seed path."""
    kept = {path for b, keys in seed.items() for k, path in keys.items() if b in skipped or k in picked.get(b, set())}
    gone = sorted({(k, path) for b, keys in seed.items() if b not in skipped
                   for k, path in keys.items() if k not in picked.get(b, set()) and path not in kept})
    unpacked = unpacked or {}
    return [p for k, path in gone for p in (scummvm_unpack.remove_paths(*unpacked[k]) if k in unpacked else [path])]


def new_files(jobs):
    """The jobs (key, path, size) whose file isn't on the card yet."""
    return [j for j in jobs if cardfs.size(j[1]) is None]


def new_gamelist_entries(gamelists):
    """{gamelist path: {rom rel: tags}} without the ROMs the file already lists. A file that is there but doesn't
    parse is left out, with a warning: writing it would replace the friend's whole list."""
    out = {}
    for path, entries in gamelists.items():
        listed = set()
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
                # as scrape_plan.update_gamelist finds it
                m = re.search(r"<gameList\b[^>]*/>", text) or re.search(r"<gameList\b.*</gameList>", text, re.S)
                if not m:
                    raise ValueError("no <gameList>")
                listed = {downloads.name_key((g.findtext("path") or "").strip())
                          for g in ET.fromstring(m.group(0)).findall("game")}
            except (ET.ParseError, OSError, UnicodeDecodeError, ValueError) as e:
                ui.warn(f"{path} doesn't parse ({e}): left as it is")
                continue
        fresh = {rom: tags for rom, tags in entries.items() if downloads.name_key("./" + rom) not in listed}
        if fresh:
            out[path] = fresh
    return out


def remove_gamelist_entries(path, roms):
    """Take the <game> of each ROM (rel paths) out of a gamelist file, leaving every other entry. Returns how many
    there were. A file that doesn't parse is left as it is, with a warning."""
    if not os.path.exists(path):
        return 0
    try:
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
        m = re.search(r"<gameList\b[^>]*/>", text) or re.search(r"<gameList\b.*</gameList>", text, re.S)
        if not m:
            raise ValueError("no <gameList>")
        root = ET.fromstring(m.group(0))
    except (ET.ParseError, OSError, UnicodeDecodeError, ValueError) as e:
        ui.warn(f"{path} doesn't parse ({e}): left as it is")
        return 0
    gone = {downloads.name_key("./" + r) for r in roms}
    stale = [g for g in root.findall("game") if downloads.name_key((g.findtext("path") or "").strip()) in gone]
    if stale:
        for g in stale:
            root.remove(g)
        ET.indent(root, space="\t")
        store.replace_file(path, text[:m.start()] + ET.tostring(root, encoding="unicode") + text[m.end():], newline="")
    return len(stale)
