"""Android settings on every handheld (screen timeout, Do Not Disturb, no lock screen, dark mode off, no adb authorization timeout), the Retroid and AYN vendor ones and one device's own (120 Hz on devices with a 120 Hz panel), over adb, and a check that the Wireless debugging Quick Settings tile is on (adb can't enable it)."""
from . import adb, applied, store, ui

WHERE = "Handheld settings"
DND, LOCK, DARK = "do not disturb", "lock screen", "dark mode"
ADB_TIMEOUT = "adb authorization timeout"
TILE_CLASS = "com.android.settings.development.qstile.DevelopmentTiles$WirelessDebugging"
ZEN = {"0": "off", "1": "priority", "2": "total silence", "3": "alarms only"}
NIGHT = {"0": "auto", "1": "off", "2": "on", "3": "custom"}


def wanted(device_id):
    """{key: value} of the `system` settings every device gets, then those of the vendor whose prefix the device id starts with, then the device's own."""
    data = store.repo_json("android-handheld")
    result = dict(data["system"])
    for vendor in data["vendors"]:
        if device_id and device_id.startswith(vendor["prefix"]):
            result.update(vendor["settings"])
            break
    result.update(data.get("devices", {}).get(device_id, {}))
    return result


def entries(serial, device_id):
    """[Entry]: each wanted setting (a key that reads `null` or empty is missing, old None), then Do Not Disturb, the lock screen, dark mode (off) and the adb authorization timeout."""
    result = []
    for key, value in wanted(device_id).items():
        old = adb.shell(serial, "settings", "get", "system", key).strip()
        result.append(applied.Entry(WHERE, key, None if old in ("", "null") else old, value, False))
    zen = adb.shell(serial, "settings", "get", "global", "zen_mode").strip()
    result.append(applied.Entry(WHERE, DND, ZEN.get(zen), "priority", False))
    disabled = adb.shell(serial, "locksettings", "get-disabled").strip() == "true"
    result.append(applied.Entry(WHERE, LOCK, "off" if disabled else "on", "off", False))
    night = adb.shell(serial, "settings", "get", "secure", "ui_night_mode").strip()
    result.append(applied.Entry(WHERE, DARK, NIGHT.get(night), "off", False))
    # Android's default (null) is 7 days, after which a paired computer must be authorized again
    timeout = adb.shell(serial, "settings", "get", "global", "adb_allowed_connection_time").strip()
    result.append(applied.Entry(WHERE, ADB_TIMEOUT, "off" if timeout == "0" else "on", "off", False))
    return result


def tile_enabled(serial):
    """Whether Settings' Wireless debugging tile service is in an `enabledComponents:` block of `dumpsys package com.android.settings` (any user)."""
    indent = None
    for line in adb.shell(serial, "dumpsys", "package", "com.android.settings").splitlines():
        depth = len(line) - len(line.lstrip())
        if line.strip() == "enabledComponents:":
            indent = depth
        elif indent is not None and line.strip() and depth > indent:
            if line.strip() == TILE_CLASS:
                return True
        elif line.strip():
            indent = None
    return False


def check_tile(serial):
    """Warn when the Wireless debugging tile is off: shell can't change Settings' component state, and turning it on in Developer options also adds it to the panel."""
    if not tile_enabled(serial):
        ui.warn("Turn on the Wireless debugging Quick Settings tile: Developer options → Quick settings developer tiles → Wireless debugging (adb can't).")


def apply(serial, entries):
    """Write the changed entries, in order (the vendor service reacts only to a changed value)."""
    for entry in entries:
        if not applied.changed(entry):
            continue
        if entry.key == DND:
            # priority, not "on" (total silence), so game audio still plays
            adb.shell(serial, "cmd", "notification", "set_dnd", "priority")
        elif entry.key == LOCK:
            adb.shell(serial, "locksettings", "set-disabled", "true", check=False)
            if adb.shell(serial, "locksettings", "get-disabled", check=False).strip() != "true":
                ui.warn("The lock screen was left on: the device has a PIN, pattern or password (remove it in Android's Settings).")
        elif entry.key == DARK:
            # a bare `settings put secure ui_night_mode 1` only applies after a reboot
            adb.shell(serial, "cmd", "uimode", "night", "no")
        elif entry.key == ADB_TIMEOUT:
            adb.shell(serial, "settings", "put", "global", "adb_allowed_connection_time", "0")
        else:
            adb.shell(serial, "settings", "put", "system", entry.key, entry.new)
