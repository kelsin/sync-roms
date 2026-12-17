"""`config apply [CARD]`: apply the saved settings to a mounted spruce or Knulli card, to this computer for an EmuDeck card,
or over adb to an Android device."""
import os

from . import adb, android, android_settings, applied, dosbox_conf, guest, knulli_conf, picker, quests_history, spruce_hotkeys, spruce_retroarch, spruce_settings, spruce_syncthing, spruce_wifi, steamos_settings, store, ui


def _mounted(card):
    """The mounted folder and card name for CARD (a folder, or a saved card's name found by its name), else the current folder."""
    if store.is_card_name(card):
        return store.card_folder(card), card  # a drive root has no basename
    base = os.path.abspath(os.path.expanduser(card or os.getcwd()))
    return base, store.card_name(base)


def _spruce(base, name, card, dry_run):
    if dry_run:
        applied.show(spruce_settings.entries(card, base) + spruce_wifi.entries(base, card) + spruce_syncthing.entries(card, base)
                     + spruce_hotkeys.entries(base) + spruce_retroarch.entries(base) + dosbox_conf.entries(base), True)
        return quests_history.import_card(name, "spruce", base, True)
    failed = spruce_settings.install(name, "spruce", base, False)
    failed += spruce_wifi.install(name, "spruce", base, False)
    failed += spruce_syncthing.run(name, "spruce", base, False)
    failed += spruce_hotkeys.install(name, "spruce", base, False)
    failed += spruce_retroarch.install(name, "spruce", base, False)
    failed += dosbox_conf.install(name, "spruce", base, False)
    failed += quests_history.import_card(name, "spruce", base, False)
    return failed


def _knulli(base, name, dry_run):
    if dry_run:
        applied.show(knulli_conf.entries(base), True)
        return 0
    return knulli_conf.install(name, "knulli", base, False)


def run(card_arg, dry_run):
    cards = store.load_cards()
    if card_arg and (os.path.isdir(os.path.expanduser(card_arg)) or not android.is_android(store.saved_card(card_arg, cards))) or \
            not card_arg and os.path.basename(os.getcwd()) in cards:
        base, name = _mounted(card_arg)
        saved = store.saved_card(name, cards)
        if not saved:
            ui.fail(f"No card named {name!r}. Set it up with `sync-roms cards new {name} --device ID|full --layout NAME`", 2)
        if guest.is_guest(saved):
            ui.fail(f"{name!r} is a guest card: config apply never writes a friend's card", 2)
        if android.is_android(saved):
            ui.fail(f"Android cards are applied over adb: run `sync-roms config apply {name}` without a folder", 2)
        layout = saved.get("layout")
        if not layout:
            ui.fail(f"{name!r} has no layout. Set it with `sync-roms cards set {name} --layout NAME`, or sync the card once", 2)
        if layout not in ("spruce", "knulli", "emudeck"):
            ui.fail(f"config apply supports spruce, Knulli and EmuDeck cards and Android devices, not {layout}", 2)
        if layout == "emudeck":
            if not os.path.isdir(os.path.join(base, "Emulation")):
                ui.fail(f"No Emulation/ folder in {base}: give the folder that holds Emulation/, or run from it", 2)
            catalog = store.load_catalog()
            return 1 if steamos_settings.apply(base, catalog["layouts"]["emudeck"], catalog["systems"], dry_run) else 0
        if not os.path.isdir(base):
            ui.fail(store.no_folder_message(base, name, "`sync-roms config apply ") + "`", 2)
        return 1 if (_spruce(base, name, name, dry_run) if layout == "spruce" else _knulli(base, name, dry_run)) else 0
    if not ui.has_terminal():
        ui.fail("`config apply` needs a terminal to pick the device from", 2)
    catalog = store.load_catalog()
    if not card_arg:
        adb.require(mounted=True)
    try:
        target = android.resolve(card_arg, cards, catalog["layouts"]["esde"]["roms_dir"], dry_run)
        if guest.is_guest(cards[target.card]):
            ui.fail(f"{target.card!r} is a guest card: config apply never writes a friend's card", 2)
        setup = picker.saved_setup(cards[target.card], catalog["devices"], catalog["layouts"], target.card)
        if not setup:
            ui.fail(f"{target.card!r} has no usable layout. Set it with `sync-roms cards set {target.card} --layout NAME`", 2)
        return android_settings.apply(target, catalog["layouts"][setup[1]], catalog["systems"], dry_run, setup[0]["id"] if setup[0] else None, cards[target.card], setup[0])
    except adb.AdbError as e:
        ui.fail(f"Lost the connection to the device: {e}", 1)
