"""The spruce settings saved in settings.json (the ra_* RetroAchievements ones and the allowlisted spruce_settings), written into a spruce card's Saves/spruce/spruce-config.json, and the import of the latter from a card.
ra_api_key also goes in Saves/cheevos/apikey.txt, where spruceOS's Cheevos app reads it (spruceOS itself writes that file only
when the key is typed in its menu)."""
import json
import os
import re

from . import applied, cardfs, report, store, ui, usersettings

FILE = os.path.join("Saves", "spruce", "spruce-config.json")
BLOCK = "RetroAchievements Settings"
MODES = ("Manual", "Disabled", "Casual", "Softcore", "Hardcore")
# settings.json key -> (key in the block, bool setting)
KEYS = {"ra_mode": ("modeToggle", False), "ra_username": ("username", False),
        "ra_password": ("password", False), "ra_api_key": ("webApiKey", False),
        "ra_offline_proxy": ("enableOfflineProxy", True), "ra_proxy_stats": ("raproxyUsageStats", True)}


CLEARED = {"modeToggle": "Disabled", "username": "", "password": "", "webApiKey": "", "enableOfflineProxy": "False"}


def _off(card):
    """Whether the card has RetroAchievements off: its login is cleared from the device."""
    return card is not None and not store.ra_enabled(store.saved_card(card))


def wanted(card=None):
    """{key in the block: string} of the settings that are set; CLEARED when the card has RetroAchievements off."""
    if _off(card):
        return dict(CLEARED)
    settings = usersettings.load_settings()
    result = {}
    for name, (key, is_bool) in KEYS.items():
        value = settings.get(name)
        if is_bool and isinstance(value, bool):
            result[key] = "True" if value else "False"
        elif not is_bool and isinstance(value, str) and value:
            result[key] = value
    return result


HIDDEN = ("password", "webApiKey")  # block keys whose values are never shown
KEY_FILE = os.path.join("Saves", "cheevos", "apikey.txt")
API_KEY = re.compile(r"[A-Za-z0-9]{32}")  # the shape Cheevos and spruceOS accept


def _api_key(base, card=None):
    """(key file's current first line or None, key to write) when ra_api_key should be in the card's Saves/cheevos/apikey.txt,
    else None: not set, not a Web API key's shape (warned about), no Saves/ on the card (spruceOS not installed) or the card has
    RetroAchievements off."""
    if _off(card):
        return None
    key = usersettings.load_settings().get("ra_api_key")
    if not isinstance(key, str) or not key.strip():
        return None
    key = key.strip()
    if not API_KEY.fullmatch(key):
        ui.warn("ra_api_key isn't a RetroAchievements Web API key (32 letters and digits); not written to "
                + KEY_FILE.replace(os.sep, "/"))
        return None
    if not os.path.isdir(os.path.join(base, "Saves")):
        return None
    lines = [line.strip() for line in cardfs.text(os.path.join(base, KEY_FILE)).splitlines() if line.strip()]
    return (lines[0] if lines else None), key


def _stale_key(base, card):
    """The key file's first line when the card has RetroAchievements off and the file holds one, else None."""
    if not _off(card):
        return None
    lines = [line.strip() for line in cardfs.text(os.path.join(base, KEY_FILE)).splitlines() if line.strip()]
    return lines[0] if lines else None


def _key_entries(base, card):
    stale = _stale_key(base, card)
    if stale:
        return [applied.Entry(KEY_FILE.replace(os.sep, "/"), "key", stale, "", True)]
    found = _api_key(base, card)
    return [applied.Entry(KEY_FILE.replace(os.sep, "/"), "key", found[0], found[1], True)] if found else []


def _install_key(base, card, dry_run):
    """Write ra_api_key into the card's Saves/cheevos/apikey.txt when it differs; remove the file's key when the card has RetroAchievements off."""
    shown = KEY_FILE.replace(os.sep, "/")
    if _stale_key(base, card):
        report.changed()
        if dry_run:
            print(ui.dim(f"🧪 Dry run: would remove the RetroAchievements Web API key from {shown}"))
        else:
            os.remove(os.path.join(base, KEY_FILE))
            cardfs.clear()
            print(f"🏆 RetroAchievements Web API key removed from {shown}")
        return
    found = _api_key(base, card)
    if not found:
        return
    if found[0] == found[1]:
        report.unchanged()
        return
    report.changed()
    if dry_run:
        print(ui.dim(f"🧪 Dry run: would write the RetroAchievements Web API key to {shown}"))
        return
    cardfs.write_text(os.path.join(base, KEY_FILE), found[1] + "\n")
    print(f"🏆 RetroAchievements Web API key → {shown}")


def _lines(values):
    return [f"   {key} = {'(hidden)' if key in HIDDEN else value}" for key, value in values.items()]


def _indent(text):
    found = re.search(r"\n([ \t]+)\S", text)
    return found.group(1) if found else 4


MISSING = object()

HOTKEY_KEY = ("Emulator Settings", "raHotkeyMiyoo")


def hotkey_settings(card):
    """[(section, key, value)]: spruce's RetroArch hotkey button for a device whose devices.json entry has a `spruce_hotkey` (Menu on
    the H700 handhelds, where Menu + B quits and so on); [] for any other device."""
    device = store.saved_card(card).get("device")
    hotkey = next((d.get("spruce_hotkey") for d in store.repo_json("devices") if d.get("id") == device), None)
    return [(*HOTKEY_KEY, hotkey)] if hotkey else []


def _forced_keys(card):
    """The (section, key)s sync sets itself: the device name's always, the device's hotkey button, Syncthing's while it is on (for the card)."""
    from . import spruce_syncthing
    return (set(spruce_syncthing.HOSTNAME_KEYS) | {item[:2] for item in hotkey_settings(card)}
            | (spruce_syncthing.forced_keys() if spruce_syncthing.enabled(card) else set()))


def allowed(card=None):
    """{section: [keys]} that spruce_settings may hold (data/spruce-settings.json), without the keys sync sets itself (`_forced_keys`)."""
    forced = _forced_keys(card)
    return {section: [k for k in keys if (section, k) not in forced]
            for section, keys in store.repo_json("spruce-settings")["sections"].items()}


def wanted_settings(card=None):
    """[(section, key, value)] of the allowlisted spruce_settings entries; others, and a malformed value, are warned about once.
    The keys sync sets itself (`_forced_keys`) are dropped without a warning."""
    saved = usersettings.load_settings().get("spruce_settings")
    if saved is None:
        return []
    if not isinstance(saved, dict) or not all(isinstance(v, dict) for v in saved.values()):
        ui.warn("spruce_settings in settings.json must be {section: {key: value}}; ignored")
        return []
    allow = allowed(card)
    forced = _forced_keys(card)
    result, unknown = [], []
    for section, keys in saved.items():
        for key, value in keys.items():
            if (section, key) in forced:
                continue
            if key in allow.get(section, ()):
                result.append((section, key, value))
            else:
                unknown.append(f"{section} / {key}")
    if unknown:
        ui.warn(f"spruce_settings in settings.json has settings that aren't shared, ignored: {', '.join(unknown)}")
    return result


def _options(base, shown):
    """(file text, parsed data, its menuOptions dict) of the card's spruce-config.json, or None with a warning when it's missing or can't be read."""
    path = os.path.join(base, FILE)
    if not os.path.isfile(path):
        ui.warn(f"{shown} is missing; spruce settings skipped (start the card in the device once first)")
        report.skipped(f"{shown} is missing (start the card in the device once first)")
        return None
    old = cardfs.text(path)
    try:
        data = json.loads(old)
    except ValueError:
        data = None
    options = data.get("menuOptions") if isinstance(data, dict) else None
    if not isinstance(options, dict):
        ui.warn(f"{shown} can't be read as Spruce settings; spruce settings skipped")
        report.skipped(f"{shown} can't be read as Spruce settings")
        return None
    return old, data, options


def _selected(options, section, key):
    """The entry dict of section / key, or None."""
    found = options.get(section)
    entry = found.get(key) if isinstance(found, dict) else None
    return entry if isinstance(entry, dict) else None


def _warn_missing(shown, options, section, key):
    """Warn that a forced key is missing; the device name's two keys make one line (a card without hostnameSource has neither)."""
    from . import spruce_syncthing
    if (section, key) == spruce_syncthing.HOSTNAME_KEYS[1] and not _selected(options, *spruce_syncthing.HOSTNAME_KEYS[0]):
        return
    if (section, key) == HOTKEY_KEY:
        why = "the RetroArch hotkey button"
    else:
        why = "the device name it answers to over mDNS (<name>.local)" if (section, key) in spruce_syncthing.HOSTNAME_KEYS else "Syncthing saves to work"
    ui.warn(f"{shown} has no {section} / {key}; update spruceOS for {why}")


def _forced(card):
    """[(section, key, value, why)] sync sets itself on the card: Syncthing's, then the device name, then the hotkey button."""
    from . import spruce_syncthing
    return ([(*item, "Syncthing") for item in spruce_syncthing.forced_settings(card)]
            + [(*item, "device name") for item in spruce_syncthing.device_name_settings(card)]
            + [(*item, "hotkey") for item in hotkey_settings(card)])


def entries(card, base):
    """[Entry] for every saved spruce setting that applies to the card's spruce-config.json, changed or not; [] when it can't be used."""
    values = wanted(card)
    extra = wanted_settings(card)
    forced = _forced(card)
    keys = _key_entries(base, card)
    if not values and not extra and not forced:
        return keys
    shown = FILE.replace(os.sep, "/")
    found = _options(base, shown)
    if not found:
        return keys
    options = found[2]
    if _off(card):  # a key the block lacks counts as cleared
        values = {k: v for k, v in values.items() if _selected(options, BLOCK, k)}
    result = []
    for key, value in values.items():
        entry = _selected(options, BLOCK, key)
        result.append(applied.Entry(shown, f"{BLOCK} / {key}", entry.get("selected") if entry else None, value, key in HIDDEN))
    for section, key, value in extra:
        entry = _selected(options, section, key)
        if entry:
            result.append(applied.Entry(shown, f"{section} / {key}", entry.get("selected"), value, False))
    for section, key, value, why in forced:
        entry = _selected(options, section, key)
        if entry:
            result.append(applied.Entry(shown, f"{section} / {key} ({why})", entry.get("selected"), value, False))
        else:
            _warn_missing(shown, options, section, key)
    return result + keys


def _count(same):
    if same:
        report.unchanged()
    else:
        report.changed()


def install(card, layout_name, base, dry_run):
    """Set the saved spruce settings in a spruce card's spruce-config.json, keeping everything else in it: the RetroAchievements
    ones, and the allowlisted spruce_settings whose section and key the file already has.
    The failure count (always 0: a file that can't be used is warned about and skipped)."""
    if layout_name != "spruce":
        return 0
    _install_key(base, card, dry_run)
    values = wanted(card)
    extra = wanted_settings(card)
    forced = _forced(card)
    if not values and not extra and not forced:
        return 0
    shown = FILE.replace(os.sep, "/")
    found = _options(base, shown)
    if not found:
        return 0
    old, data, options = found
    if _off(card):  # a key the block lacks counts as cleared
        values = {k: v for k, v in values.items() if _selected(options, BLOCK, k)}
    lines = []
    if values:
        block = options.get(BLOCK)
        if not isinstance(block, dict):
            block = options[BLOCK] = {}
        for key, value in values.items():
            entry = block.get(key)
            _count(isinstance(entry, dict) and entry.get("selected") == value)
            if isinstance(entry, dict):
                entry["selected"] = value
            else:
                block[key] = {"selected": value}
        lines += _lines(values)
    for section, key, value in extra:
        entry = _selected(options, section, key)
        if not isinstance(entry, dict):
            continue
        _count(entry.get("selected") == value)
        if entry.get("selected") != value:
            entry["selected"] = value
            lines.append(f"   {section} / {key} = {value}")
    for section, key, value, why in forced:
        entry = _selected(options, section, key)
        if not isinstance(entry, dict):
            _warn_missing(shown, options, section, key)
            continue
        _count(entry.get("selected") == value)
        if entry.get("selected") != value:
            entry["selected"] = value
            lines.append(f"   {section} / {key} = {value} ({why})")
    if json.loads(old) == data:
        return 0
    new = json.dumps(data, indent=_indent(old), ensure_ascii=False) + ("\n" if old.endswith("\n") else "")
    if dry_run:
        print(ui.dim(f"🧪 Dry run: would set {len(lines)} spruce setting(s) in {shown}"))
        print(ui.dim("\n".join(lines)))
        return 0
    cardfs.write_text(os.path.join(base, FILE), new)
    print(f"🏆 Spruce settings → {shown} ({len(lines)} set)")
    print("\n".join(lines))
    return 0


def import_settings(path):
    """Copy the allowlisted settings' current values from the spruce card at path into settings.json's spruce_settings."""
    file = os.path.join(path, FILE)
    shown = FILE.replace(os.sep, "/")
    try:
        data = json.loads(cardfs.text(file))
    except (OSError, ValueError):
        data = None
    options = data.get("menuOptions") if isinstance(data, dict) else None
    if not isinstance(options, dict):
        ui.fail(f"{file} isn't a readable Spruce settings file; is {path} a spruce card that has been started once?", 2)
    settings = usersettings.load_settings()
    saved = settings.get("spruce_settings")
    saved = {s: dict(k) for s, k in saved.items()} if isinstance(saved, dict) and all(isinstance(k, dict) for k in saved.values()) else {}
    same, changed = [], []  # (section, key, card value, saved value or MISSING)
    for section, keys in allowed().items():
        found = options.get(section)
        for key in keys:
            entry = found.get(key) if isinstance(found, dict) else None
            if isinstance(entry, dict) and "selected" in entry:
                have = saved.get(section, {}).get(key, MISSING)
                (same if have == entry["selected"] and type(have) is type(entry["selected"]) else changed).append((section, key, entry["selected"], have))
    if not same and not changed:
        ui.fail(f"{shown} has none of the settings that can be saved", 2)
    if same:
        print(ui.bold(f"Identical ({len(same)}):"))
        print(ui.dim("\n".join(f"   {s} / {k} = {v}" for s, k, v, _ in same)))
    if not changed:
        print(ui.green("Nothing differs from what settings.json has; nothing to import."))
        return 0
    print(ui.bold(f"Different or new ({len(changed)}):"))
    print("\n".join(f"   {s} / {k} = {v}" if old is MISSING else f"   {s} / {k} = {old} -> {v}" for s, k, v, old in changed))
    answer = ui.choose_required(f"Import these {len(changed)} setting(s)? Yes, No, or Pick one by one", "ynp")
    if answer == "n":
        print("Nothing imported.")
        return 0
    if answer == "p":
        accepted = [c for c in changed
                    if ui.choose_required(f"   {c[0]} / {c[1]} = {c[2]}: import?", "yn") == "y"]
    else:
        accepted = changed
    if not accepted:
        print("Nothing imported.")
        return 0
    for section, key, value, _ in accepted:
        saved.setdefault(section, {})[key] = value
    settings["spruce_settings"] = saved
    usersettings.save_settings(settings)
    print(ui.green(f"💾 Saved {len(accepted)} spruce setting(s) from {shown} in settings.json"))
    return 0
