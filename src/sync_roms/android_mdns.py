"""android-mdns (https://github.com/kelsin/android-mdns): names the device after its card in `device_name` and starts the app, which publishes `<name>.local`."""
import re

from . import adb, android, applied, report, ui

PACKAGE = "io.github.kelsin.mdns"
ACTIVITY = f"{PACKAGE}/.MainActivity"
WHERE = "android-mdns"
SECURE = "android.permission.WRITE_SECURE_SETTINGS"


def host(card_name):
    """The name the app publishes (lowercase, anything outside a-z, 0-9 and - turned into -)."""
    return re.sub(r"[^a-z0-9-]", "-", card_name.lower())


def entries(serial, card_name):
    """[Entry]: the global `device_name` setting (missing when it reads `null` or empty) and the card's name."""
    old = adb.shell(serial, "settings", "get", "global", "device_name").strip()
    return [applied.Entry(WHERE, "device_name", None if old in ("", "null") else old, card_name.lower(), False)]


def secure_granted(serial):
    """Whether the app holds WRITE_SECURE_SETTINGS (`dumpsys package` shows it `granted=true`, maybe followed by `, flags=[...]`)."""
    return any(line.strip().startswith(f"{SECURE}: granted=true")
               for line in adb.shell(serial, "dumpsys", "package", PACKAGE).splitlines())


def apply(serial, card_name, dry_run, failed):
    """Name the device after the card and start the app once it is installed (a missing app only gets a hint); adb errors are warned about and appended to `failed`."""
    name = host(card_name)
    try:
        def installed():
            return adb.installed_version(serial, PACKAGE) is not None
        if dry_run:
            ok = installed()
        else:
            ok = android.wait_for("install android-mdns (from Obtainium)", installed)
        if not ok:
            message = f"android-mdns isn't installed: install it from Obtainium (https://github.com/kelsin/android-mdns) to publish {name}.local"
            print(ui.dim(message))
            report.skipped(message)
            return
        granted = secure_granted(serial)
        name_entries = entries(serial, card_name)
        found = [applied.Entry(WHERE, "WRITE_SECURE_SETTINGS", "granted" if granted else "not granted", "granted", False)] + name_entries
        if not dry_run:
            if not granted:
                adb.shell(serial, "pm", "grant", PACKAGE, SECURE)
            for entry in name_entries:
                if applied.changed(entry):
                    adb.shell(serial, "settings", "put", "global", "device_name", entry.new)
        applied.show(found, dry_run)
        if dry_run:
            print(ui.dim(f"🧪 Dry run: would start android-mdns ({name}.local)"))
            report.changed()
            return
        # Android delivers the boot broadcast only to an app opened once; opening it starts the responder
        adb.shell(serial, "am", "start", "-n", ACTIVITY)
        print(f"📡 Started android-mdns: {name}.local")
        report.changed()
    except adb.AdbError as e:
        ui.warn(f"android-mdns: {e}")
        failed.append("android-mdns")
