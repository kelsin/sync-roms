"""DOSBox Pure's core options (read each game's .conf, quit to the list) and the names of the per-game .conf files in storage."""
import os

from . import applied, cardfs, spruce_hotkeys, ui

PREFIX = "os/dosbox/conf/"
LAYOUTS = ("spruce", "esde", "emudeck", "knulli")
CORE_OPTIONS = {"dosbox_pure_conf": "outside", "dosbox_pure_menu_time": "0"}
SPRUCE_OPT = "RetroArch/.retroarch/config/DOSBox-pure/DOSBox-pure.opt"


def conf_rel(rom_rel):
    """The .conf file name of a ROM path inside the system's folder."""
    return os.path.splitext(rom_rel)[0] + ".conf"


def conf_key(rom_key):
    """The storage key of the .conf of ROM_KEY (`<system>/<file>`)."""
    return PREFIX + conf_rel(rom_key.split("/", 1)[1])


def edit_options(text):
    for key, value in CORE_OPTIONS.items():
        text = spruce_hotkeys._edit(text, key, value)
    return text


def _text(path):
    try:
        return cardfs.raw_text(path)  # raw: cardfs.text would turn CRLF into LF
    except FileNotFoundError:
        return ""


def entries(base):
    """[Entry] for each core option in a spruce card's DOSBox Pure option file, changed or not."""
    if not os.path.isdir(os.path.join(base, "RetroArch")):
        return []
    try:
        text = _text(os.path.join(base, SPRUCE_OPT))
    except (OSError, ValueError):
        return []
    return [applied.Entry(SPRUCE_OPT, key, spruce_hotkeys._value(text, key), value, False) for key, value in CORE_OPTIONS.items()]


def install(card, layout_name, base, dry_run):
    """Set DOSBox Pure's core options in a spruce card's option file, other lines kept. The failure count."""
    if layout_name != "spruce":
        return 0
    if not os.path.isdir(os.path.join(base, "RetroArch")):
        ui.warn("RetroArch/ isn't on the card; DOSBox Pure's options left as they are")
        return 0
    path = os.path.join(base, SPRUCE_OPT)
    try:
        text = _text(path)
    except (OSError, ValueError):
        ui.warn(f"{SPRUCE_OPT} can't be read; its DOSBox Pure options left as they are")
        return 0
    new = edit_options(text)
    if new == text:
        return 0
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
