"""Retroid and AYN handhelds' vendor Android system settings over adb: what's set, and setting it."""
from . import adb, applied, store

WHERE = "Handheld settings"


def wanted(device_id):
    """{key: value} of the vendor whose prefix the device id starts with, else {}."""
    for vendor in store.repo_json("android-handheld")["vendors"]:
        if device_id and device_id.startswith(vendor["prefix"]):
            return dict(vendor["settings"])
    return {}


def entries(serial, device_id):
    """[Entry] for each wanted setting, in order; a key that reads `null` or empty is missing (old None)."""
    result = []
    for key, value in wanted(device_id).items():
        old = adb.shell(serial, "settings", "get", "system", key).strip()
        result.append(applied.Entry(WHERE, key, None if old in ("", "null") else old, value, False))
    return result


def apply(serial, entries):
    """Write the changed entries, in order (the vendor service reacts only to a changed value)."""
    for entry in entries:
        if applied.changed(entry):
            adb.shell(serial, "settings", "put", "system", entry.key, entry.new)
