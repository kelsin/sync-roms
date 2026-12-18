"""`config apply [CARD]`: apply the saved settings to a mounted spruce or Knulli card, to this computer for an EmuDeck card,
or over adb to an Android device."""
import os

from . import adb, android, android_settings, applied, dosbox_conf, guest, knulli_conf, picker, quests_history, report, spruce_hotkeys, spruce_retroarch, spruce_settings, spruce_syncthing, spruce_wifi, steamos_settings, store, ui


def _mounted(card):
    """The mounted folder and card name for CARD (a folder, or a saved card's name found by its name), else the current folder."""
    if store.is_card_name(card):
        return store.card_folder(card), card  # a drive root has no basename
    base = os.path.abspath(os.path.expanduser(card or os.getcwd()))
    return base, store.card_name(base)


SPRUCE_STEPS = ("Spruce settings", "WiFi networks", "Syncthing", "Quit hotkey", "RetroArch settings", "DOSBox Pure options", "Quests history")


def _spruce(base, name, card, dry_run):
    if dry_run:
        listings = (lambda: spruce_settings.entries(card, base), lambda: spruce_wifi.entries(base, card),
                    lambda: spruce_syncthing.entries(card, base), lambda: spruce_hotkeys.entries(base),
                    lambda: spruce_retroarch.entries(base, name), lambda: dosbox_conf.entries(base))
        for title, listing in zip(SPRUCE_STEPS, listings):
            with report.step(title):
                applied.show(listing(), True)
        with report.step(SPRUCE_STEPS[-1]):
            failed = quests_history.import_card(name, "spruce", base, True)
            report.check(failed)
        return failed
    failed = 0
    for title, install in zip(SPRUCE_STEPS, (spruce_settings.install, spruce_wifi.install, spruce_syncthing.run, spruce_hotkeys.install,
                                             spruce_retroarch.install, dosbox_conf.install, quests_history.import_card)):
        with report.step(title):
            count = install(name, "spruce", base, False)
            report.check(count)
        failed += count
    return failed


def _knulli(base, name, dry_run):
    with report.step("Knulli settings"):
        if dry_run:
            applied.show(knulli_conf.entries(name, base), True)
            return 0
        failed = knulli_conf.install(name, "knulli", base, False)
        report.check(failed)
        return failed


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
            report.start(dry_run)
            try:
                return 1 if steamos_settings.apply(base, catalog["layouts"]["emudeck"], catalog["systems"], dry_run, name) else 0
            finally:
                report.summary()
        if not os.path.isdir(base):
            ui.fail(store.no_folder_message(base, name, "`sync-roms config apply ") + "`", 2)
        report.start(dry_run)
        try:
            return 1 if (_spruce(base, name, name, dry_run) if layout == "spruce" else _knulli(base, name, dry_run)) else 0
        finally:
            report.summary()
    if not ui.has_terminal():
        ui.fail("`config apply` needs a terminal to pick the device from", 2)
    catalog = store.load_catalog()
    if not card_arg:
        adb.require(mounted=True)
    report.start(dry_run)
    try:
        target = android.resolve(card_arg, cards, catalog["layouts"]["esde"]["roms_dir"], dry_run)
        if guest.is_guest(cards[target.card]):
            ui.fail(f"{target.card!r} is a guest card: config apply never writes a friend's card", 2)
        setup = picker.saved_setup(cards[target.card], catalog["devices"], catalog["layouts"], target.card)
        if not setup:
            ui.fail(f"{target.card!r} has no usable layout. Set it with `sync-roms cards set {target.card} --layout NAME`", 2)
        try:
            return android_settings.apply(target, catalog["layouts"][setup[1]], catalog["systems"], dry_run, setup[0]["id"] if setup[0] else None, cards[target.card], setup[0])
        finally:
            report.summary()  # before the lost-connection failure below
    except adb.AdbError as e:
        ui.fail(f"Lost the connection to the device: {e}", 1)
