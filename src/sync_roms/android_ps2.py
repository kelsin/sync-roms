"""Prepares ARMSX2 (Android PS2 emulator) on a device over adb for synced memory cards: its access and a folder memory card."""
from . import adb, android, android_access, applied, spruce_syncthing, store, ui

PACKAGE = "com.armsx2"
WHERE = "ARMSX2"


def memcards(volume):
    """ARMSX2's memory card folder when its data folder is set to /storage/<volume>/PS2."""
    return f"/storage/{volume}/PS2/memcards"


def plays_ps2(card_name):
    """Whether the card's device plays PS2 (a `full` card does)."""
    device = store.load_cards().get(card_name, {}).get("device")
    if device == "full":
        return True
    return any("ps2" in d["systems"] for d in store.load_catalog()["devices"] if d["id"] == device)


def apply(serial, target, dry_run, failed):
    """Give ARMSX2 its access and a folder memory card; the memory card folder to share over Syncthing, or None to share nothing.

    Trouble is warned about, adb errors counted in `failed`."""
    srv = spruce_syncthing.enabled() and spruce_syncthing.server()
    if not (srv and srv.get("ps2") and plays_ps2(target.card)):
        return None
    try:
        def installed():
            return f"package:{PACKAGE}" in adb.shell(serial, "pm", "list", "packages").split()
        if not (installed() if dry_run else android.wait_for("install ARMSX2 (from Obtainium)", installed)):
            print(ui.dim("ARMSX2 isn't installed: PS2 memory cards aren't shared"))
            return None
        access = [pair for pair in android_access.entries(serial, PACKAGE, WHERE) if pair[0].key != "battery optimization"]
        if not dry_run:
            android_access.apply(serial, access)
        entries = [e for e, _ in access]
        path = memcards(target.volume)
        card = f"{path}/mcd001.ps2"
        if adb.is_dir(serial, card):
            entries.append(applied.Entry(WHERE, "memory card 1", "folder card", "folder card", False))
        elif adb.is_file(serial, card):
            ui.warn(f"ARMSX2's {card} is a file card: make a folder card named mcd001.ps2 in ARMSX2's Memory Cards screen "
                    "to sync PS2 saves per save")
        else:
            entries.append(applied.Entry(WHERE, "memory card 1", None, "folder card", False))
            if not dry_run:
                adb.shell(serial, "mkdir", "-p", card)
        applied.show(entries, dry_run)
        root = f"/storage/{target.volume}/PS2"
        if adb.shell(serial, "ls", "-A", root, check=False).split() == ["memcards"]:
            print(f"📱 In ARMSX2's setup, set the data folder to Custom → {root} (copy an existing memcards/ there first)")
        return path
    except (adb.AdbError, OSError, ValueError) as e:
        ui.warn(f"{WHERE}: {e}")
        failed.append(WHERE)
        return None
