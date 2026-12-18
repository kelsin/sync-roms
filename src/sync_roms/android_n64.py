"""Prepares M64Plus FZ (Android N64 emulator) on a device over adb for synced game data: the folder it copies each game's saves to."""
from . import adb, android_ps2, applied, report, spruce_syncthing, ui

PACKAGE = "org.mupen64plusae.v3.fzurita.pro"
WHERE = "M64Plus FZ"


def gamedata(volume):
    """M64Plus FZ's game data folder on the volume (`syncthing.json`'s n64 path)."""
    return f"/storage/{volume}/{spruce_syncthing.data()['android']['folders']['n64']['path']}"


def plays_n64(card_name):
    """Whether the card's device plays N64 (a `full` card does)."""
    return android_ps2.plays(card_name, "n64")


def apply(serial, target, dry_run, failed):
    """Make M64Plus FZ's game data folder; the folder to share over Syncthing, or None to share nothing.

    Trouble is warned about, adb errors counted in `failed`."""
    srv = spruce_syncthing.enabled(target.card) and spruce_syncthing.server()
    if not (srv and srv.get("n64") and plays_n64(target.card)):
        return None
    try:
        if f"package:{PACKAGE}" not in adb.shell(serial, "pm", "list", "packages").split():
            print(ui.dim("M64Plus FZ isn't installed: N64 saves aren't shared"))
            report.skipped("M64Plus FZ isn't installed: N64 saves aren't shared")
            return None
        path = gamedata(target.volume)
        if adb.is_dir(serial, path):
            entry = applied.Entry(WHERE, "game data folder", path, path, False)
            empty = not adb.shell(serial, "ls", "-1", path).strip()
        else:
            entry, empty = applied.Entry(WHERE, "game data folder", None, path, False), True
            if not dry_run:
                adb.shell(serial, "mkdir", "-p", path)
        applied.show([entry], dry_run)
        if empty:
            print(f"\U0001F4F1 In M64Plus FZ's settings, set Game data storage location to External and External game data "
                  f"location to the SD card's N64 folder ({path.rpartition('/')[0]}), then play a game and exit it")
        return path
    except (adb.AdbError, OSError, ValueError) as e:
        ui.warn(f"{WHERE}: {e}")
        failed.append(WHERE)
        return None
