"""Android settings on every handheld (screen timeout, Do Not Disturb, no lock screen) and the Retroid and AYN vendor ones, over adb."""
from . import adb, applied, store, ui

WHERE = "Handheld settings"
DND, LOCK = "do not disturb", "lock screen"
ZEN = {"0": "off", "1": "priority", "2": "total silence", "3": "alarms only"}


def wanted(device_id):
    """{key: value} of the `system` settings every device gets, then those of the vendor whose prefix the device id starts with."""
    data = store.repo_json("android-handheld")
    result = dict(data["system"])
    for vendor in data["vendors"]:
        if device_id and device_id.startswith(vendor["prefix"]):
            result.update(vendor["settings"])
            break
    return result


def entries(serial, device_id):
    """[Entry]: each wanted setting (a key that reads `null` or empty is missing, old None), then Do Not Disturb and the lock screen."""
    result = []
    for key, value in wanted(device_id).items():
        old = adb.shell(serial, "settings", "get", "system", key).strip()
        result.append(applied.Entry(WHERE, key, None if old in ("", "null") else old, value, False))
    zen = adb.shell(serial, "settings", "get", "global", "zen_mode").strip()
    result.append(applied.Entry(WHERE, DND, ZEN.get(zen), "priority", False))
    disabled = adb.shell(serial, "locksettings", "get-disabled").strip() == "true"
    result.append(applied.Entry(WHERE, LOCK, "off" if disabled else "on", "off", False))
    return result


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
        else:
            adb.shell(serial, "settings", "put", "system", entry.key, entry.new)
