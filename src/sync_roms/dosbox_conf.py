"""DOSBox Pure's core options (read each game's .conf, quit to the list) and the names of the per-game .conf files in storage."""
import os

from . import applied, cardfs, downloads, report, spruce_hotkeys, ui

PREFIXES = {"dos": "os/dosbox/conf/", "windows3x": "os/dosbox/conf/windows3x/"}  # by system folder
PREFIX = PREFIXES["dos"]  # a flat listing of it holds the windows3x/ keys too
LAYOUTS = ("spruce", "esde", "emudeck", "knulli")
CORE_OPTIONS = {"dosbox_pure_conf": "outside", "dosbox_pure_menu_time": "0"}
SPRUCE_OPT = "RetroArch/.retroarch/config/DOSBox-pure/DOSBox-pure.opt"


def conf_rel(rom_rel):
    """The .conf file name of a ROM path inside the system's folder."""
    return os.path.splitext(rom_rel)[0] + ".conf"


def conf_key(rom_key):
    """The storage key of the .conf of ROM_KEY (`<system>/<file>`)."""
    system, rel = rom_key.split("/", 1)
    return PREFIXES[system] + conf_rel(rel)


def jobs(layout_name, system, keys, confs, dest):
    """(conf key, card path, size) of the stored .conf of each of a dos or windows3x system's ROM KEYS, beside its zip in DEST, on
    the layouts whose DOSBox Pure reads it; CONFS: {conf key: size} of storage's .conf files."""
    out = []
    if system["bucket"] not in PREFIXES or layout_name not in LAYOUTS:
        return out
    for key in keys:
        conf = conf_key(key)
        if conf in confs:
            downloads.add_job(out, conf, dest, conf_rel(key.split("/", 1)[1]), confs[conf])
    return out


def names(conf_jobs):
    """The sorted card file names of CONF_JOBS (jobs' output)."""
    return sorted({os.path.basename(path) for _, path, _ in conf_jobs})


def hidden_confs(conf_jobs, dests):
    """{system: [card paths relative to its folder, '/'-separated like the ROM rels]} of CONF_JOBS' files, each only
    for the system whose conf key it is (the longest PREFIXES match); DESTS: {system: its ROM folder on the card}."""
    out = {}
    for key, path, _ in conf_jobs:
        system = max((b for b, p in PREFIXES.items() if key.startswith(p)), key=lambda b: len(PREFIXES[b]), default=None)
        if system in dests:
            out.setdefault(system, []).append(os.path.relpath(path, dests[system]).replace(os.sep, "/"))
    return out


def edit_options(text):
    for key, value in CORE_OPTIONS.items():
        text = spruce_hotkeys._edit(text, key, value)
    return text


def _text(path):
    try:
        return cardfs.raw_text(path)  # raw: cardfs.text would turn CRLF into LF
    except FileNotFoundError:
        return ""


def option_entries(shown, text):
    """[Entry] at SHOWN for each core option in an option file's TEXT, changed or not."""
    return [applied.Entry(shown, key, spruce_hotkeys._value(text, key), value, False) for key, value in CORE_OPTIONS.items()]


def entries(base):
    """[Entry] for each core option in a spruce card's DOSBox Pure option file, changed or not."""
    if not os.path.isdir(os.path.join(base, "RetroArch")):
        report.skipped("RetroArch/ isn't on the card")
        return []
    try:
        text = _text(os.path.join(base, SPRUCE_OPT))
    except (OSError, ValueError):
        report.skipped(f"{SPRUCE_OPT} can't be read")
        return []
    return option_entries(SPRUCE_OPT, text)


def install(card, layout_name, base, dry_run):
    """Set DOSBox Pure's core options in a spruce card's option file, other lines kept. The failure count."""
    if layout_name != "spruce":
        return 0
    if not os.path.isdir(os.path.join(base, "RetroArch")):
        ui.warn("RetroArch/ isn't on the card; DOSBox Pure's options left as they are")
        report.skipped("RetroArch/ isn't on the card")
        return 0
    path = os.path.join(base, SPRUCE_OPT)
    try:
        text = _text(path)
    except (OSError, ValueError):
        ui.warn(f"{SPRUCE_OPT} can't be read; its DOSBox Pure options left as they are")
        report.skipped(f"{SPRUCE_OPT} can't be read")
        return 0
    new = edit_options(text)
    differ = sum(applied.changed(e) for e in option_entries(SPRUCE_OPT, text))
    report.unchanged(len(CORE_OPTIONS) - differ)
    if new == text:
        return 0
    report.changed(differ)
    if dry_run:
        print(ui.dim("🧪 Would set DOSBox Pure to read each game's .conf and quit to the list"))
        return 0
    try:
        cardfs.write_text(path, new)
    except OSError as e:
        ui.warn(f"{SPRUCE_OPT} can't be written: {e}")
        return 1
    print("🕹️  DOSBox Pure set to read each game's .conf and quit to the list")
    return 0
