"""RetroArch saves and states on a card (muOS: Pickles ones, through muos_saves; an Android card over adb, through
android, with its standalone emulators' saves): reading them, stashing them in storage (save_store), copying them back
(`saves stash` and `saves apply`)."""
import datetime
import filecmp
import json
import os
import re
import shutil

from . import adb, android, muos_saves, picker, s3, store, ui
from .saves_emulators import EMULATORS

STATE = re.compile(r"^(?P<stem>.+)\.state(\d+|\.auto)?$")
STASH_KEYS = ("system", "game", "card", "layout", "core", "stashed", "files")


def classify(name):
    """(stem, kind) of a RetroArch file name (save, state or thumbnail), or None for anything else. A save is
    `.srm` or Gambatte's `.rtc` (a game's clock); macOS `._` files are none."""
    if name.startswith("._"):
        return None
    c = _classify(name)
    return c if c and c[0] not in ("", ".", "..") else None


def beside_roms(layout):
    """Whether the layout's RetroArch saves and states sit in its ROM folders (ROCKNIX): they are never ROMs there."""
    return layout.get("retroarch", {}).get("dir") == layout["roms_dir"]


def _classify(name):
    for ext in (".srm", ".rtc"):
        if name.endswith(ext):
            return name[:-4], "save"
    m = STATE.match(name)
    if m:
        return m.group("stem"), "state"
    if name.endswith(".png"):
        m = STATE.match(name[:-4])
        if m:
            return m.group("stem"), "thumbnail"
    return None


def _listdir(folder):
    """Sorted names in folder; a folder that can't be read is warned about and counts as empty."""
    try:
        return sorted(os.listdir(folder))
    except OSError as e:
        ui.warn(f"Can't read {folder}: {e.strerror or e}")
        return []


def broken_links(base, layout, retroarch_dir=None):
    """Paths on the way to the layout's saves and states folders (the RetroArch folder and each folder before a
    {core} or {system}) that exist but aren't folders, typically a symlink to somewhere not on this machine."""
    root = _base(base, layout, retroarch_dir)
    found = [root]
    for template in (layout["retroarch"]["saves"], layout["retroarch"]["states"]):
        path = root
        for part in template.split("/"):
            if "{" in part:
                break
            path = os.path.join(path, part)
            found.append(path)
    return sorted({p for p in found if os.path.lexists(p) and not os.path.isdir(p)})


def _broken_hint(paths):
    return (f"{', '.join(paths)} is a link to somewhere that isn't a folder here; pass the real folder with "
            "`--retroarch DIR`")


def _base(base, layout, retroarch_dir):
    return retroarch_dir or os.path.join(base, *filter(None, layout["retroarch"]["dir"].split("/")))


def rom_stems(base, layout_name, layout, systems, skip_saves=False):
    """{stem: {system ids}} of every file in the card's ROM folders (skip_saves: not RetroArch saves, states and
    thumbnails, which sit in the ROM folders on ROCKNIX)."""
    stems = {}
    for s in systems:
        folder = s["folders"].get(layout_name)
        if not folder:
            continue
        root = os.path.join(base, *layout["roms_dir"].split("/"), folder)
        for dirpath, dirs, files in os.walk(root, followlinks=True):
            dirs[:] = [d for d in dirs if d != ".media"]  # NextUI's art
            for f in files:
                if f.startswith("._") or (skip_saves and classify(f)):
                    continue
                stems.setdefault(os.path.splitext(f)[0], set()).add(s["bucket"])
    return stems


def minui_name(srm_name, rom_names):
    """MinUI's name for a RetroArch save: the ROM's full file name plus `.sav` ("Game.srm" -> "Game.gba.sav"). Among
    ROMs with that stem a playlist (.m3u) or cue sheet wins; None when there is none or several remain."""
    stem = srm_name[:-4] if srm_name.endswith(".srm") else srm_name
    found = [r for r in rom_names if os.path.splitext(r)[0] == stem]
    for ext in (".m3u", ".cue"):
        first = [r for r in found if r.lower().endswith(ext)]
        if first:
            found = first
            break
    return f"{found[0]}.sav" if len(found) == 1 else None


def retroarch_name(sav_name):
    """RetroArch's name for a MinUI save ("Game.gba.sav" -> "Game.srm"): the ROM's extension goes."""
    stem = sav_name[:-4] if sav_name.endswith(".sav") else sav_name
    return re.sub(r"\.[A-Za-z0-9]{1,5}$", "", stem) + ".srm"


def _minui(layout):
    return layout.get("save_naming") == "minui"


def rom_names(base, layout_name, layout, system):
    """File names in the card's ROM folder of one system."""
    folder = system["folders"].get(layout_name)
    if not folder:
        return []
    root = os.path.join(base, *layout["roms_dir"].split("/"), folder)
    names = []
    for _, dirs, files in os.walk(root, followlinks=True):
        dirs[:] = [d for d in dirs if not d.startswith(".")]  # NextUI's .media art
        names += [f for f in files if not f.startswith(".")]
    return names


def _folders(root, template, systems, layout_name):
    """[(folder, system id or None, core or None)] of a layout's saves or states path template; a {core} parent
    is listed first as a core-less folder (RetroArch with sort by core off)."""
    if "{tag}-{core}" in template:
        # a core folder per system: "<tag>-<core>" next to its siblings
        parts = template.split("/")
        parent = os.path.join(root, *parts[:-1])
        if not os.path.isdir(parent):
            return []
        names = _listdir(parent)
        return [(os.path.join(parent, n), s["bucket"], n[len(tag) + 1:])
                for s in systems if (tag := store.folder_tag(s["folders"].get(layout_name)))
                for n in names if n.startswith(f"{tag}-") and len(n) > len(tag) + 1
                and os.path.isdir(os.path.join(parent, n))]
    if "{core}" in template:
        parent = os.path.join(root, *template.split("{core}")[0].split("/"))
        if not os.path.isdir(parent):
            return []
        return [(parent, None, None)] + [(os.path.join(parent, c), None, c) for c in _listdir(parent)
                                         if os.path.isdir(os.path.join(parent, c))]
    if "{system}" in template:
        # a folder shared by several systems is scanned once, for the first in systems order
        return [(os.path.join(root, *template.format(system=s["folders"][layout_name]).split("/")),
                 s["bucket"], None) for s in systems if s["folders"].get(layout_name)]
    if "{tag}" in template:
        return [(os.path.join(root, *template.format(tag=store.folder_tag(s["folders"].get(layout_name))).split("/")),
                 s["bucket"], None) for s in systems if store.folder_tag(s["folders"].get(layout_name))]
    return [(os.path.join(root, *template.split("/")), None, None)]


def scan(base, layout_name, layout, systems, retroarch_dir=None):
    """({(system, stem): [entry]}, skipped): the card's RetroArch files by game. skipped counts files whose game
    isn't on the card."""
    root = _base(base, layout, retroarch_dir)
    ra = layout["retroarch"]
    in_rom_folders = beside_roms(layout)  # ROCKNIX: saves live in the ROM folders, so a ROM must be there
    stems = rom_stems(base, layout_name, layout, systems, skip_saves=in_rom_folders)
    folders = {s["bucket"]: s["folders"].get(layout_name) for s in systems}
    games, skipped, seen = {}, 0, set()
    for template in (ra["saves"], ra["states"]):
        rows = _folders(root, template, systems, layout_name)
        owners = {}
        for folder, system, _ in rows:
            owners.setdefault(folder, set()).add(system)
        for folder, system, core in rows:
            if folder in seen or not os.path.isdir(folder):
                continue
            seen.add(folder)
            # a NextUI tag folder (Saves/FBN) shared by systems with their own ROM folders: the ROM picks the system
            shared = owners[folder] if len({folders.get(b) for b in owners[folder]}) > 1 else None
            for name in _listdir(folder):
                path = os.path.join(folder, name)
                if _minui(layout) and system != "psx" and name.endswith(".sav"):
                    name = retroarch_name(name)
                c = classify(name)
                if not c or not os.path.isfile(path):
                    continue
                stem, kind = c
                if shared:  # a NextUI state keeps the ROM's extension ("Game.zip.state")
                    found = (stems.get(stem) or stems.get(retroarch_name(stem)[:-4], set())) & shared
                else:
                    if _minui(layout) and stem not in stems and (alt := retroarch_name(stem)[:-4]) in stems:
                        stem = alt  # a NextUI state keeps the ROM's extension ("Game.gba.state")
                    found = {system} if system else stems.get(stem, set())
                    if system and in_rom_folders and system not in stems.get(stem, set()):
                        found = set()
                if len({folders[b] for b in found}) != 1:
                    skipped += 1
                    continue
                # systems sharing a ROM folder (WS, NGP) are one candidate: the first in systems order
                found = {next(s["bucket"] for s in systems if s["bucket"] in found)}
                st = os.stat(path)
                games.setdefault((next(iter(found)), stem), []).append(
                    {"path": path, "name": name, "kind": kind, "core": core, "size": st.st_size,
                     "mtime": st.st_mtime})
    return games, skipped


def stash_root():
    """Folder holding every stash."""
    return os.path.join(store.data_dir(), "saves")


def write_stash(card, layout_name, system, stem, core, entries, now=None, dry_run=False):
    """Copy entries into a new stash folder for the game and write its stash.json; returns the folder."""
    now = (now or datetime.datetime.now()).replace(microsecond=0)
    base = os.path.join(stash_root(), system, stem, f"{now.strftime('%Y%m%d-%H%M%S')}-{card}")
    path, n = base, 1
    while os.path.exists(path):
        n += 1
        path = f"{base}-{n}"
    if dry_run:
        return path
    os.makedirs(path)
    for e in entries:
        shutil.copy2(e["path"], os.path.join(path, e["name"]))
    store.write_json(os.path.join(path, "stash.json"),
                     {"system": system, "game": stem, "card": card, "layout": layout_name, "core": core,
                      "stashed": now.isoformat(), "files": [_file(e) for e in entries]},
                     **store.PRETTY)
    return path


def _file(entry):
    """An entry as stash.json lists it; a Pickles one (muOS) also keeps its ROM dir and core."""
    f = {"name": entry["name"], "kind": entry["kind"]}
    if "rel" in entry:
        f.update(rel=entry["rel"], core=entry["core"])
    return f


def _unsafe(name):
    return name in ("", ".", "..") or any(c and c in name for c in ("/", os.sep, os.altsep))


def _bad_pickles(data):
    """Whether a stash's Pickles paths (each file's `rel`, its core) could leave the card's Pickles folder."""
    rels = [f["rel"] for f in data["files"] if "rel" in f]
    if not rels:
        return False
    return not isinstance(data["core"], str) or _unsafe(data["core"]) or _unsafe(data["game"]) \
        or any(not isinstance(r, str) or os.path.isabs(r) or "\\" in r
               or any(_unsafe(p) for p in r.split("/") if p) for r in rels)


def load_stashes(systems=None):
    """Every readable stash as {"dir", **stash.json}, optionally only of those system ids; by game, then newest."""
    out = []
    for dirpath, _, files in os.walk(stash_root()):
        if "stash.json" not in files:
            continue
        try:
            with open(os.path.join(dirpath, "stash.json"), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or any(k not in data for k in STASH_KEYS):
            continue
        if not all(isinstance(data[k], str) for k in ("game", "system", "stashed")) \
                or not isinstance(data["files"], list) \
                or any(not isinstance(f, dict) or not isinstance(f.get("name"), str)
                       or any(c and c in f["name"] for c in ("/", os.sep, os.altsep)) for f in data["files"]) \
                or _bad_pickles(data):
            continue
        if systems is None or data["system"] in systems:
            out.append({"dir": dirpath, **data})
    out.sort(key=lambda s: s["stashed"], reverse=True)
    out.sort(key=lambda s: (store.sort_key(s["game"]), s["system"]))
    return out


def target_dir(base, layout_name, layout, system, kind, core, retroarch_dir=None):
    """Folder on the card for a file of this kind; ValueError when the path needs a core and there is none."""
    template = layout["retroarch"]["saves" if kind == "save" else "states"]
    if "{core}" in template and core is None:
        raise ValueError("needs a core")
    folder = system["folders"].get(layout_name)
    if "{system}" in template and not folder:
        raise ValueError("system has no folder in this layout")
    tag = store.folder_tag(folder)
    if "{tag}" in template and not tag:
        raise ValueError("system has no tag in this layout")
    rel = template.format(system=folder, core=core, tag=tag)  # core "": the {core} parent (sort by core off)
    return os.path.join(_base(base, layout, retroarch_dir), *[p for p in rel.split("/") if p])


def core_folders(base, layout, retroarch_dir=None):
    """Names of the core subfolders already holding saves or states (empty without {core} in the layout)."""
    root = _base(base, layout, retroarch_dir)
    names = set()
    for template in (layout["retroarch"]["saves"], layout["retroarch"]["states"]):
        if "{core}" not in template or "{tag}" in template:
            continue
        parent = os.path.join(root, *template.split("{core}")[0].split("/"))
        if os.path.isdir(parent):
            names.update(c for c in _listdir(parent) if os.path.isdir(os.path.join(parent, c)))
    return sorted(names)


def file_state(src, dst):
    """What copying src to dst would do: "new" with no dst, else "same" or "differs" by their bytes."""
    if not os.path.exists(dst):
        return "new"
    return "same" if filecmp.cmp(src, dst, shallow=False) else "differs"


def plan_apply(stash, base, layout_name, layout, system, core, retroarch_dir=None):
    """[(src, dst, "new" | "same" | "differs")] for copying a stash's RetroArch files (each `rel` under stash["dir"])
    to the card, by file name into its own `core` folder, else core's."""
    plan, roms = [], None
    for f in stash["files"]:
        src = os.path.join(stash["dir"], *f["rel"].split("/"))
        name = f["rel"].rsplit("/", 1)[-1]
        if _minui(layout) and f["kind"] == "save" and system["bucket"] != "psx" and name.endswith(".srm"):
            roms = rom_names(base, layout_name, layout, system) if roms is None else roms
            renamed = minui_name(name, roms)
            if renamed:
                name = renamed
            else:
                several = sum(os.path.splitext(r)[0] == name[:-4] for r in roms) > 1
                ui.warn(f"{'several ROMs share the name of' if several else 'no ROM on the card for'} {name}; "
                        "copied under its RetroArch name")
        own = f.get("core")
        dst = os.path.join(target_dir(base, layout_name, layout, system, f["kind"], core if own is None else own,
                                      retroarch_dir), name)
        plan.append((src, dst, file_state(src, dst)))
    return plan


# --- saves stash / saves apply ------------------------------------------------------------------------

TYPE_CORE = "Type a name…"
NO_CORE = "No core folder (sort by core off)"


def card_setup(args):
    """(base, card name, its saved (device or None for Full, layout name), catalog) of the command's card: args.card
    (a folder, or a saved card's name found at /Volumes), else the current folder. Exits 2 when it is no saved card, has no usable layout or is no folder."""
    if args.card and not os.path.isdir(os.path.expanduser(args.card)) and os.sep not in args.card:
        base = os.path.join("/Volumes", args.card)
    else:
        base = os.path.abspath(os.path.expanduser(args.card or os.getcwd()))
    name = os.path.basename(base)
    cards = store.load_cards()
    if name not in cards:
        ui.fail(f"No card named {name!r}. Set it up with `sync-roms cards new {name} --device ID|full --layout NAME`", 2)
    catalog = store.load_catalog()
    setup = _saved_setup(cards, name, catalog)
    if not os.path.isdir(base):
        ui.fail(f"No folder {base}: give the card's mounted folder, e.g. `/Volumes/{name}`", 2)
    return base, name, setup, catalog


def _saved_setup(cards, name, catalog):
    setup = picker.saved_setup(cards[name], catalog["devices"], catalog["layouts"], name)
    if not setup:
        ui.fail(f"{name!r} has no usable layout. Set it with `sync-roms cards set {name} --layout NAME`", 2)
    return setup


def _card(args, what):
    """(base, card name, layout name, layout, device or None for Full, catalog, android.Session or None) of the
    command's card: a folder (args.card, else the current folder named after a card), else an Android card over adb
    (args.card naming it, else the device picked), staged in the session's base. Exits 2 when it isn't a set-up card,
    or without a terminal; 1 when the device's connection is lost."""
    cards = store.load_cards()
    if args.card and (os.path.isdir(args.card) or args.card not in cards) or \
            not args.card and os.path.basename(os.getcwd()) in cards:
        base, name, (device, layout_name), catalog = card_setup(args)
        if not ui.has_terminal():
            ui.fail(f"`saves {what}` needs a terminal to pick from", 2)
        return base, name, layout_name, catalog["layouts"][layout_name], device, catalog, None
    if args.card and not android.is_android(cards[args.card]):
        ui.fail(f"{args.card!r} isn't an Android card: pass its mounted folder", 2)
    if args.retroarch:
        ui.fail("--retroarch only applies to a mounted card", 2)
    catalog = store.load_catalog()
    if args.card:
        _saved_setup(cards, args.card, catalog)
    if not ui.has_terminal():
        ui.fail(f"`saves {what}` needs a terminal to pick from", 2)
    if not args.card:
        adb.require(mounted=True)
    try:
        target = android.resolve(args.card, cards, catalog["layouts"]["esde"]["roms_dir"],
                                 getattr(args, "dry_run", False))
    except adb.AdbError as e:
        ui.fail(f"Lost the connection to the device: {e}", 1)
    device, layout_name = _saved_setup(cards, target.card, catalog)
    try:
        session = android.open_session(target, catalog["layouts"][layout_name], layout_name, catalog["systems"])
    except adb.AdbError as e:
        ui.fail(f"Lost the connection to {target.model or target.serial}: {e}", 1)
    args.retroarch = session.retroarch_dir
    return session.base, target.card, layout_name, session.layout, device, catalog, session


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _counts(kinds):
    """"N saves · M states" of a list of kinds (thumbnails count as neither)."""
    return f"{_plural(kinds.count('save'), 'save')} · {_plural(kinds.count('state'), 'state')}"


def _states_note(cores):
    """Print that states only load in the core they came from, for the cores (None: unknown) of stashes with states."""
    known = sorted(c for c in cores if c)
    if known:
        print(ui.yellow(f"⚠️  States only load in the core they came from: {', '.join(known)}"))
    if None in cores:
        print(ui.yellow("⚠️  States only load in the core they were made with"))


def _rel_prefix(entry):
    """"<ROM dir>/" of a Pickles entry with one, else "" (saves manage's file list)."""
    return f"{entry['rel']}/" if entry.get("rel") else ""


NAME_SORT = picker.Sort(("name", "system", "year"))  # the stash, apply and manage lists' sort, for the run
NAMES = {"retroarch": "RetroArch", "pickles": "Pickles"}  # with each emulator module's NAME


def emulator_name(emulator):
    """RetroArch, Pickles or the emulator module's NAME; an id no module knows, as it is."""
    return NAMES.get(emulator) or (EMULATORS[emulator].NAME if emulator in EMULATORS else emulator)


def _pad(cells):
    """A row's extras with the two spaces between columns the lists use."""
    return [("  " + text, color) for text, color in cells]


@picker.one_app
def pick_stash(games, names):
    """The picked `(system, game)` keys of games ({key: [Entry]}), none on at first; None on Esc or nothing picked.
    Every file of a picked game is stashed, so there is no file screen."""
    from . import gamecols  # gamecols imports modules that import this one
    keys = sorted(games, key=lambda k: (store.sort_key(k[1]), names.get(k[0], k[0])))
    cores = [", ".join(sorted({e["core"] for e in games[k] if e.get("core")})) for k in keys]
    emulators = [", ".join(sorted({emulator_name(e["emulator"]) for e in games[k]})) for k in keys]
    values = {"core": cores, "emulator": emulators}
    cols = gamecols.GameColumns([(system, game, None) for system, game in keys],
                                extra_columns=[picker.Column("kinds", "Saves"), picker.Column("core", "Core", True),
                                               picker.Column("emulator", "Emulator", True)],
                                extra_values=lambda i, col: values[col][i] or None if col in values else None)
    extras = [_pad([(_counts([e["kind"] for e in games[k]]), ""), (core, "cyan"), (emulator, "")])
              for k, core, emulator in zip(keys, cores, emulators)]
    state = picker.filter_list("💾 Games to stash", [game for _, game in keys], multi=True, initial=[False] * len(keys),
                               esc_asks=False, hint="Space toggle · Enter stash every save and state of them",
                               **{**cols.kwargs(extras), "sort": NAME_SORT})
    return [k for k, on in zip(keys, state or []) if on] or None


def stash_command(args):
    """`saves stash [CARD]`: upload every save and state of the picked games (RetroArch's, muOS: Pickles'; over adb
    also the set-up emulators') to storage, one stash per game per card."""
    from . import save_store  # save_store imports modules that import this one
    user = save_store.user(args)
    base, card, layout_name, layout, _, catalog, session = _card(args, "stash")
    try:
        return _stash(args, user, base, card, layout_name, layout, catalog, session)
    finally:
        if session:
            session.close()


def _entry(e, emulator):
    """A RetroArch or Pickles scan entry as a save_store Entry: its file name as rel; Pickles' ROM dir as pickles_rel."""
    out = {"path": e["path"], "emulator": emulator, "rel": e["name"], "kind": e["kind"]}
    if e["core"] is not None:
        out["core"] = e["core"]
    if emulator == "pickles":
        out["pickles_rel"] = e["rel"]
    return out


def _unique_rels(entries):
    """Entries of one game whose `<emulator>/<rel>` repeats (one file name in two cores, or two Pickles ROM dirs) get
    their core and ROM dir in front of the name, so no file of the stash overwrites another."""
    seen = {}
    for e in entries:
        seen.setdefault((e["emulator"], e["rel"]), []).append(e)
    for same in seen.values():
        if len(same) > 1:
            for e in same:
                e["rel"] = "/".join(filter(None, (e.get("core"), e.get("pickles_rel"), e["rel"])))
    return entries


def _card_games(args, base, card, layout_name, layout, systems):
    """({(system, stem): [Entry]}, skipped, the note on skipped files, what was looked for) of the card's RetroArch
    (muOS: Pickles) files."""
    if "pickles" in layout:
        if args.retroarch:
            ui.warn("--retroarch is ignored on muOS cards")
        games, skipped = muos_saves.scan(base, layout, systems)
        note = ui.dim(f"  skipped {_plural(skipped, 'file')} whose game isn't on the card (no system's folder, "
                      "or no single ROM of its name)")
        emulator = "pickles"
    else:
        games, skipped = scan(base, layout_name, layout, systems, args.retroarch)
        note = ui.dim(f"  skipped {_plural(skipped, 'file')} whose game isn't on the card (no ROM, or in several systems)")
        broken = broken_links(base, layout, args.retroarch)
        if broken:
            ui.warn(_broken_hint(broken))
        emulator = "retroarch"
    return {k: [_entry(e, emulator) for e in v] for k, v in games.items()}, skipped, note, emulator


def _emulator_games(session):
    """{(system, game): [Entry]} of the session's set-up emulators, named by saves_match."""
    from . import saves_match  # saves_match imports modules that import this one
    founds = [f for eid, local in session.emulators.items() for f in EMULATORS[eid].scan(local)]
    games = {}
    for key, group in saves_match.group(founds).items():
        for found in group:
            local = session.emulators[found.emulator]
            for rel, kind in found.files:
                e = {"path": os.path.join(local, *rel.split("/")), "emulator": found.emulator, "rel": rel, "kind": kind}
                if found.ids:
                    e["ids"] = list(found.ids)
                games.setdefault(key, []).append(e)
    return games


def _stash(args, user, base, card, layout_name, layout, catalog, session):
    from . import save_store, saves_match  # they import modules that import this one
    systems = catalog["systems"]
    games, skipped, note, card_emulator = _card_games(args, base, card, layout_name, layout, systems)
    if session and session.emulators:
        saves_match.reset()
        for key, entries in _emulator_games(session).items():
            games.setdefault(key, []).extend(entries)
    if not games:
        looked = [emulator_name(card_emulator)] + [EMULATORS[i].NAME for i in (session.emulators if session else ())]
        print(ui.yellow(f"↩️  No {' or '.join(looked)} saves or states on {card}"))
        if skipped:
            print(note)
        return 0
    picked = pick_stash(games, {s["bucket"]: s.get("name", s["bucket"]) for s in systems})
    if not picked:
        print(ui.yellow("↩️  Nothing stashed"))
        return 0
    now = datetime.datetime.now()  # one time for the run, so its stashes stay one run
    failed, files = 0, 0
    for system, game in picked:
        entries = _unique_rels(games[(system, game)])
        try:
            folder = save_store.write(user, system, game, card, layout_name, entries, now, dry_run=args.dry_run)
            if args.dry_run:
                old = _has_stash(folder)
        except (OSError, *s3.ERRORS) as e:
            ui.warn(f"Couldn't stash {game}: {e}")
            failed += 1
            continue
        files += len(entries)
        if args.dry_run:
            print(ui.dim(f"  {folder}: {', '.join(e['emulator'] + '/' + e['rel'] for e in entries)}"
                         + (" (replaces the stash there)" if old else "")))
    where = f"{save_store.ROOT}/{user}/"
    done = f"{files} file(s) of {len(picked) - failed} game(s) to {where}"
    if args.dry_run:
        print(ui.yellow(f"🧪 Would stash {done}"))
    elif files:
        print(ui.green(f"💾 Stashed {done}"))
    if skipped:
        print(note)
    if not args.dry_run:
        _states_note({e.get("core") for k in picked for e in games[k]
                      if e["kind"] == "state" and e["emulator"] in NAMES})
    if failed:
        ui.fail(f"{failed} game(s) not stashed", 1)
    return 0


def _has_stash(folder):
    """Whether storage holds a stash in the card folder (a dry run's "replaces")."""
    from . import inventory  # inventory imports modules that import this one
    s3.check_root()
    inventory.relist(folder)
    return bool(inventory.files(folder, sizes=False))


def _target_system(stash, by_id, layouts, stems):
    """The system a stash goes to on the card: among its own system and those sharing its ROM folder in the stash's
    layout (WS, NGP), the one whose folder on the card has a ROM of the stash's game; else its own. None when its
    system is gone."""
    own = by_id.get(stash["system"])
    if not own:
        return None
    folder = own["folders"].get(stash.get("layout")) if stash.get("layout") in layouts else None
    candidates = [own] + [s for s in by_id.values()
                          if folder and s is not own and s["folders"].get(stash["layout"]) == folder]
    found = stems.get(stash["game"], set())
    return next((s for s in candidates if s["bucket"] in found), own)


@picker.one_app
def pick_apply(labels, extras, games, locked, notes):
    """Indexes of the picked stashes; picking two of one game (`games`, per row) keeps the list open. Locked rows (an
    emulator not set up) show their note and can't be picked. None on Esc or nothing picked."""
    from . import gamecols  # gamecols imports modules that import this one
    session = {}
    while True:
        cols = gamecols.GameColumns([(system, stem, None) for system, stem, _ in games],
                                    extra_columns=[picker.Column("from", "From"),
                                                   picker.Column("stashed", "Stashed", True, descending=True),
                                                   picker.Column("kinds", "Saves"),
                                                   picker.Column("emulator", "Emulator", True),
                                                   picker.Column("found", "On card")],
                                    extra_values=lambda i, col: extras[i][1][0].strip() if col == "stashed" else
                                    extras[i][3][0].strip() or None if col == "emulator" else None)
        state = picker.filter_list("📥 Saves to apply", labels, multi=True, initial=[False] * len(labels),
                                   esc_asks=False, session=session, hint="Space toggle · Enter apply", locked=locked,
                                   locked_note=notes, **{**cols.kwargs(extras), "sort": NAME_SORT})
        chosen = [i for i, on in enumerate(state or []) if on and not locked[i]]
        twice = sorted({games[i][1] for i in chosen if sum(games[j] == games[i] for j in chosen) > 1})
        if not twice:
            return chosen or None
        text = f"Pick one stash per game: {', '.join(twice)}"
        if not picker.queue_note(text):
            print(ui.yellow(f"⚠️  {text}"))


def _ask_core(base, layout, system, retroarch_dir):
    """The core folder for stashes made without one: one on the card, a typed one, or "" for none; None skips them."""
    if ui.ASSUME_YES or not ui.has_terminal():
        return None
    found = core_folders(base, layout, retroarch_dir)
    # a "<tag>-<core>" folder always has a core, so there is no sort-by-core-off choice
    options = [TYPE_CORE] if "{tag}" in layout["retroarch"]["states"] else [TYPE_CORE, NO_CORE]
    i = picker.filter_list(f"📁 Core folder for the {system.get('name', system['bucket'])} saves", found + options,
                           hint="Enter pick · Esc skip")
    if i is None:
        return None
    if i == len(found) + 1:
        return ""
    if i == len(found):
        return ui.ask("📁 Core folder name: ").strip() or None
    return found[i]


def apply_command(args):
    """`saves apply [CARD]`: copy picked stashes from storage into the card's RetroArch folders for its layout (muOS:
    Pickles folders, at the paths they were stashed from; an Android card: also each set-up emulator's own folder,
    then pushed to the device)."""
    from . import save_store  # save_store imports modules that import this one
    user = save_store.user(args)
    base, card, layout_name, layout, device, catalog, session = _card(args, "apply")
    try:
        return _apply(args, user, base, card, layout_name, layout, device, catalog, session)
    finally:
        if session:
            session.close()


def _rel_ok(path):
    """Whether a `/`-separated path from storage stays inside the folder it is joined to."""
    return isinstance(path, str) and not path.startswith("/") and "\\" not in path \
        and not any(_unsafe(p) for p in path.split("/"))


def _sound(stash):
    """Whether every card path the stash's files name stays in its own folder (stash.json comes from storage)."""
    for f in stash["files"]:
        if not _rel_ok(f["rel"]) or not isinstance(f.get("kind"), str):
            return False
        core = f.get("core")
        if core is not None and (not isinstance(core, str) or _unsafe(core)):
            return False
        if f["emulator"] == "pickles" and (core is None or _unsafe(stash["game"])
                                           or f.get("pickles_rel", "") != "" and not _rel_ok(f.get("pickles_rel"))):
            return False
    return True


def _label(stash):
    """The core of each RetroArch or Pickles file, else its emulator's name: the Emulator column."""
    return ", ".join(sorted({f["core"] if f["emulator"] in NAMES and f.get("core") else emulator_name(f["emulator"])
                             for f in stash["files"]}, key=str.casefold))


def _pickles_rels(stash):
    return sorted({f["pickles_rel"] for f in stash["files"] if f.get("pickles_rel")})


def _apply(args, user, base, card, layout_name, layout, device, catalog, session):
    from . import save_store  # save_store imports modules that import this one
    shown = session.remote if session else (lambda path: path)  # a path as the user knows it
    pickles = "pickles" in layout  # Pickles and RetroArch states differ: a stash only goes back to its own kind
    own_kind = "pickles" if pickles else "retroarch"
    if pickles and args.retroarch:
        ui.warn("--retroarch is ignored on muOS cards")
    set_up = session.emulators if session else {}
    where = f"{save_store.ROOT}/{user}/"
    try:
        stashes = save_store.stashes(user)
    except s3.ERRORS as e:
        ui.fail(f"Couldn't read the stashes in {where}: {e}", 1)
    by_id = {s["bucket"]: s for s in catalog["systems"]}
    stems = rom_stems(base, layout_name, layout, catalog["systems"], skip_saves=beside_roms(layout))
    stashes.sort(key=lambda s: str(s.get("stashed", "")), reverse=True)
    stashes.sort(key=lambda s: (store.sort_key(s["game"]), s["system"]))  # by game, then newest
    rows = []
    for stash in stashes:
        if pickles != any(f["emulator"] == "pickles" for f in stash["files"]) or not _sound(stash):
            continue
        system = _target_system(stash, by_id, catalog["layouts"], stems)
        if system and store.system_applies(system, device, layout_name):
            rows.append((stash, system))
    if not rows:
        print(ui.yellow(f"↩️  No stashed saves for the systems {card} syncs (in {where})"))
        return 0
    missing = [sorted({emulator_name(f["emulator"]) for f in stash["files"]
                       if f["emulator"] != own_kind and f["emulator"] not in set_up}, key=str.casefold)
               for stash, _ in rows]
    locked = [not any(f["emulator"] == own_kind or f["emulator"] in set_up for f in stash["files"])
              for stash, _ in rows]
    notes = [f"{', '.join(names)} not set up on {card}" if names else "" for names in missing]
    extras = [_pad([(f"from {stash['card']}", ""),
               (str(stash.get("stashed", ""))[:16].replace("T", " "), "dim"),
               (_counts([f["kind"] for f in stash["files"]]), ""), (_label(stash), "cyan"),
               ("" if system["bucket"] in stems.get(stash["game"], ()) else "not on card", "red")])
              for stash, system in rows]
    rels = [_pickles_rels(stash) for stash, _ in rows]  # a game per ROM dir set on muOS
    labels = [stash["game"] + (f" · {', '.join(rel)}" if rel else "") for (stash, _), rel in zip(rows, rels)]
    games = [(system["bucket"], stash["game"], tuple(rel)) for (stash, system), rel in zip(rows, rels)]
    chosen = pick_apply(labels, extras, games, locked, notes)
    if not chosen:
        print(ui.yellow("↩️  Nothing applied"))
        return 0
    broken = [] if pickles else broken_links(base, layout, args.retroarch)
    if broken:
        ui.fail(_broken_hint(broken), 2)
    cores, plan, unread = {}, [], 0
    for i in chosen:
        stash, system = rows[i]
        try:
            local = save_store.fetch(stash)
        except (OSError, *s3.ERRORS) as e:
            ui.warn(f"Couldn't read the stash of {stash['game']} from {stash['card']}: {e}")
            unread += 1
            continue
        steps = _plan_own(args, stash, system, local, base, layout_name, layout, cores)
        for eid in sorted({f["emulator"] for f in stash["files"]} - {own_kind}):
            name = emulator_name(eid)
            if eid not in set_up:
                ui.warn(f"Skipped the {name} files of {stash['game']}: {name} not set up on {card}")
                continue
            for f in stash["files"]:
                if f["emulator"] != eid:
                    continue
                ids = f.get("ids") if isinstance(f.get("ids"), list) else []
                rel = EMULATORS[eid].place(f["rel"], tuple(str(x) for x in ids), set_up[eid])
                if not _rel_ok(rel):
                    ui.warn(f"Skipped {f['rel']} of {stash['game']}: {name} would put it outside its folder")
                    continue
                src = os.path.join(local, eid, *f["rel"].split("/"))
                dst = os.path.join(set_up[eid], *rel.split("/"))
                steps.append((f, src, dst, file_state(src, dst)))
        plan.append(steps)
    differs = [dst for steps in plan for *_, dst, state in steps if state == "differs"]
    same = sum(state == "same" for steps in plan for *_, state in steps)
    overwrite = args.dry_run
    if differs and not args.dry_run:
        print(ui.yellow(f"⚠️  {len(differs)} file(s) on {card} differ from the stash:"))
        for dst in differs:
            print(ui.dim(f"  {shown(dst)}"))
        overwrite = ui.confirm("Overwrite them?")
    copied, games, state_cores, written = 0, 0, set(), []
    for steps in plan:
        todo = [step for step in steps if step[-1] == "new" or step[-1] == "differs" and overwrite]
        for f, src, dst, _ in todo:
            if f["kind"] == "state" and f["emulator"] in NAMES:
                state_cores.add(f.get("core"))  # None: made with a core not recorded
            if args.dry_run:
                print(ui.dim(f"  {src} → {shown(dst)}"))
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            written.append(dst)
        copied += len(todo)
        games += bool(todo)
    failed = []
    if session and written:
        for pkg in sorted(session.packages(written)):  # each app may have been reopened during the pickers
            android.wait_closed(session.target.serial, pkg)
        failed = session.push(written)
    for path, error in failed:
        ui.warn(f"Couldn't copy {path} to the device: {error}")
    done = f"{copied} file(s) of {games} game(s) to {card}"
    if args.dry_run:
        print(ui.yellow(f"🧪 Would apply {done}" + (f" ({len(differs)} overwriting a different file, asked first)"
                                                    if differs else "")))
    else:
        print(ui.green(f"💾 Applied {done}"))
    if same:
        print(ui.dim(f"  {same} identical file(s) skipped"))
    if differs and not overwrite:
        print(ui.dim(f"  {len(differs)} different file(s) kept"))
    _states_note(state_cores)
    if failed:
        ui.fail(f"{len(failed)} file(s) not copied to {card}", 1)
    if unread:
        ui.fail(f"{unread} stash(es) not read from {where}", 1)
    return 0


def _plan_own(args, stash, system, local, base, layout_name, layout, cores):
    """[(file, src, dst, state)] of the stash's RetroArch (muOS: Pickles) files. A RetroArch file stashed
    without a core, where the layout needs one, goes to the core folder asked once per system, or is skipped."""
    if "pickles" in layout:
        part = dict(stash, dir=os.path.join(local, "pickles"),
                    files=[f for f in stash["files"] if f["emulator"] == "pickles"])
        return [(f, *step) for f, step in zip(part["files"], muos_saves.plan_apply(part, base, layout))]
    files = [f for f in stash["files"] if f["emulator"] == "retroarch"]
    coreless = [f for f in files if f.get("core") is None
                and "{core}" in layout["retroarch"]["saves" if f["kind"] == "save" else "states"]]
    core = None
    if coreless:
        if system["bucket"] not in cores:
            cores[system["bucket"]] = _ask_core(base, layout, system, args.retroarch)
        core = cores[system["bucket"]]
        if core is None:
            ui.warn(f"Skipped {_plural(len(coreless), 'file')} of {stash['game']}: no core folder for them")
            files = [f for f in files if f not in coreless]
    part = dict(stash, dir=os.path.join(local, "retroarch"), files=files)
    return [(f, *step) for f, step in zip(files, plan_apply(part, base, layout_name, layout, system, core,
                                                             args.retroarch))]
