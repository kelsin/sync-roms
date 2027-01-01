"""The retroarch.cfg and ES-DE gamelist edits `config apply` makes on an Android device, as text in, text out, and `apply`, which reads and writes them over adb."""
import os
import posixpath
import re
import shutil
import tempfile
import zipfile
from xml.etree import ElementTree
from xml.sax.saxutils import escape, quoteattr, unescape

from . import adb, android, android_access, android_emulators, android_handheld, android_mdns, android_n64, android_ps2, android_quests, android_releases, android_save_folders, android_syncthing, apk, applied, dosbox_conf, inventory, obtainium, overlays, quests_history, raofflineproxy, report, runtime, s3, spruce_syncthing, store, ui, usersettings

CFG = "retroarch.cfg"
RA_CLEARED = {"cheevos_enable": "false", "cheevos_username": "", "cheevos_password": "", "cheevos_token": ""}
SECRETS = ("cheevos_password", "webdav_password", "cheevos_token")
CLOUD_SYNC = {"cloud_sync_enable": "false", "webdav_url": "", "webdav_username": "", "webdav_password": ""}
RA_MODES = {"Disabled": {"cheevos_enable": "false"},
            "Casual": {"cheevos_enable": "true", "cheevos_hardcore_mode_enable": "false"},
            "Softcore": {"cheevos_enable": "true", "cheevos_hardcore_mode_enable": "false"},
            "Hardcore": {"cheevos_enable": "true", "cheevos_hardcore_mode_enable": "true"}}
XML_DECLARATION = '<?xml version="1.0"?>\n'
INTERNAL = "/storage/emulated/0"
CONFIG_DIR = INTERNAL + "/RetroArch/config"  # RetroArch's default rgui_config_directory
OPT = "DOSBox-pure/DOSBox-pure.opt"
FIND_RULES = "ES-DE/custom_systems/es_find_rules.xml"
SYSTEMS = "ES-DE/custom_systems/es_systems.xml"
BLOCK = re.compile(r"<alternativeEmulator>\s*<label>(.*?)</label>\s*</alternativeEmulator>[ \t]*\r?\n?", re.S)


def hotkeys(device_id=None):
    """{key: value} binding the hotkey scheme by Android keycode, with the other hotkeys unbound; the hotkey button is
    the device's `hotkey`, else Select."""
    data = store.repo_json("hotkeys")
    device = next((d for d in store.repo_json("devices") if d["id"] == device_id), {})
    wanted = {}
    for entry in data["scheme"]:
        wanted[entry["retroarch"] + "_btn"] = data["android"][entry["button"]]
        wanted[entry["retroarch"] + "_axis"] = "nul"
    wanted["input_enable_hotkey_btn"] = data["android"][device.get("hotkey", "Select")]
    wanted["input_enable_hotkey_axis"] = "nul"
    for stem in data["android_clear"]:
        wanted[stem + "_btn"] = wanted[stem + "_axis"] = "nul"
    wanted["input_menu_toggle_gamepad_combo"] = wanted["input_quit_gamepad_combo"] = "0"
    return wanted


def cfg_wanted(overlay_dir=None, platform="android", device_id=None, card=None):
    """{key: value} for retroarch.cfg (platform "steamos": no save folders, overlay folder or hotkeys, which EmuDeck sets itself): the RetroArch preferences, the Syncthing save settings (when on for the card), RetroAchievements (cleared when the card has it off), the overlay folder (when given), the hotkeys, then Cloud Sync cleared."""
    wanted = dict(store.repo_json("retroarch")["settings"])
    entry = store.saved_card(card) if card else {}
    if spruce_syncthing.enabled(card):
        wanted.update(spruce_syncthing.data()["retroarch"])
        if platform == "android":
            wanted["savefile_directory"] = android.DEFAULT_SAVES
            wanted["savestate_directory"] = android.DEFAULT_STATES
        wanted["savestate_auto_save"] = "true"  # spruce's raAutoSave and raAutoLoad
        wanted["savestate_auto_load"] = "true"
    settings = usersettings.load_settings()
    if not store.ra_enabled(entry):
        wanted.update(RA_CLEARED)
    else:
        wanted.update(RA_MODES.get(settings.get("ra_mode"), {}))
        for setting, key in (("ra_username", "cheevos_username"), ("ra_password", "cheevos_password")):
            if settings.get(setting):
                wanted[key] = settings[setting]
    if platform == "android":
        if overlay_dir:
            wanted["overlay_directory"] = overlay_dir
        wanted.update(hotkeys(device_id))
    wanted.update(CLOUD_SYNC)
    return wanted


def cfg_entries(text, wanted):
    """[Entry] for each wanted key; a changed username also clears a stored cheevos_token. RetroArch clears the password once
    a token is stored, so cheevos_password is left out while there is a token and the username stays."""
    current = android.parse_config(text)
    result = [applied.Entry(CFG, key, current.get(key), value, key in SECRETS) for key, value in wanted.items()]
    renamed = any(e.key == "cheevos_username" and applied.changed(e) for e in result)
    if "cheevos_token" in wanted:  # RetroAchievements off: the token is cleared like the rest
        return result
    if current.get("cheevos_token") and not renamed:
        result = [e for e in result if e.key != "cheevos_password"]
    if current.get("cheevos_token") and renamed:
        result.append(applied.Entry(CFG, "cheevos_token", current["cheevos_token"], "", True))
    return result


def cfg_apply(text, entries):
    """text with each changed entry's line(s) set to KEY = "VALUE" and missing keys appended, line ends kept."""
    eol = "\r\n" if "\r\n" in text else "\n"
    for entry in entries:
        if not applied.changed(entry):
            continue
        line = f'{entry.key} = "{entry.new}"'
        pattern = spruce_syncthing._pattern(entry.key)
        if pattern.search(text):
            text = pattern.sub(lambda m: line, text)
        else:
            text += ("" if not text or text.endswith("\n") else eol) + line + eol
    return text


def gamelist_entry(system_folder, text, label):
    found = BLOCK.search(text) if text else None
    old = unescape(found.group(1).strip()) if found else None
    return applied.Entry(f"ES-DE/gamelists/{system_folder}/gamelist.xml", "alternativeEmulator", old, label, False)


def gamelist_apply(text, label):
    """The gamelist with its alternativeEmulator block set to label; a missing file is made."""
    if text is None or not text.strip():
        text = XML_DECLARATION + "<gameList />\n"
    eol = "\r\n" if "\r\n" in text else "\n"
    block = f"<alternativeEmulator>{eol}\t<label>{escape(label)}</label>{eol}</alternativeEmulator>{eol}"
    if BLOCK.search(text):
        return BLOCK.sub(lambda m: block, text, count=1)
    at = text.find("<gameList")
    if at < 0:
        declaration = re.match(r"<\?xml[^>]*\?>[ \t]*\r?\n?", text)
        at = declaration.end() if declaration else 0
    return text[:at] + block + text[at:]


def _rules_block(name):
    """The `<emulator name="NAME">...</emulator>` match in find-rules text, or a pattern to search with."""
    return re.compile(r"[ \t]*<emulator\s+name=([\"'])" + re.escape(name) + r"\1\s*>.*?</emulator>[ \t]*\r?\n?", re.S)


def find_rules_entries(text, wanted):
    """[Entry] for each wanted find-rules emulator ({name: [androidpackage entries]}) in ES-DE's custom find rules text (None
    or blank: no file yet); None when the text is there but isn't a find-rules file."""
    if text and text.strip() and "</ruleList>" not in text:
        return None
    result = []
    for name, entries in wanted.items():
        found = _rules_block(name).search(text) if text else None
        old = None
        if found:
            rules = re.findall(r"<rule\s+type=[\"']androidpackage[\"']\s*>(.*?)</rule>", found.group(0), re.S)
            old = ", ".join(unescape(e.strip()) for r in rules for e in re.findall(r"<entry>(.*?)</entry>", r, re.S))
        result.append(applied.Entry(FIND_RULES, name, old, ", ".join(entries), False))
    return result


def find_rules_apply(text, wanted):
    """The find-rules text with each wanted emulator's block replaced, or added before `</ruleList>`; a missing file is made, line ends kept."""
    if text is None or not text.strip():
        text = XML_DECLARATION + "<ruleList>\n</ruleList>\n"
    eol = "\r\n" if "\r\n" in text else "\n"
    for name, entries in wanted.items():
        lines = [f'    <emulator name="{escape(name)}">', '        <rule type="androidpackage">']
        lines += [f"            <entry>{escape(e)}</entry>" for e in entries]
        lines += ["        </rule>", "    </emulator>"]
        block = eol.join(lines) + eol
        pattern = _rules_block(name)
        if pattern.search(text):
            text = pattern.sub(lambda m: block, text, count=1)
        else:
            at = text.rfind("</ruleList>")
            lead = "" if text[:at].endswith("\n") or not text[:at] else eol
            text = text[:at] + lead + block + text[at:]
    return text


SYSTEM_LIST_END = re.compile(r"[ \t]*</systemList\s*>")
SYSTEM_LIST_EMPTY = re.compile(r"<systemList(?:\s[^>]*)?/>")


def _mask_comments(text):
    """text with its XML comments blanked out, at the same offsets."""
    return re.sub(r"<!--.*?-->", lambda m: "#" * len(m.group(0)), text, flags=re.S)


def _find_system(text, name):
    """(match, element) of the first `<system>` named name in parsable systems text, commented-out ones left out; else None."""
    for found in re.finditer(r"(?:^[ \t]*)?<system(?:\s[^>]*)?(?<!/)>.*?</system\s*>([ \t]*\r?\n)?", _mask_comments(text), re.S | re.M):
        element = ElementTree.fromstring(text[found.start():found.end()].strip())
        if element.findtext("name") == name:
            return found, element
    return None


def _system_fields(element):
    tags = ("fullname", "path", "extension", "platform", "theme")
    return ([(element.findtext(tag) or "").strip() for tag in tags],
            [(c.get("label"), (c.text or "").strip()) for c in element.findall("command")])


def systems_entries(text, wanted):
    """[Entry] for each wanted system ({name: fields}) in ES-DE's custom systems text (None or blank: no file yet); None when
    the text is there but doesn't parse, has no `<systemList>` or can't be edited as text (CDATA holding tags, namespaces)."""
    if text and text.strip():
        # ES-DE allows `<loadExclusive/>` beside `<systemList>`: parse under a root of our own
        try:
            root = ElementTree.fromstring("<root>" + re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", "", text) + "</root>")
        except ElementTree.ParseError:
            return None
        if root.find("systemList") is None:
            return None
        masked = _mask_comments(text)
        if not SYSTEM_LIST_END.search(masked) and not SYSTEM_LIST_EMPTY.search(masked):
            return None
    result = []
    for name, system in wanted.items():
        try:
            found = _find_system(text, name) if text and text.strip() else None
        except ElementTree.ParseError:
            return None
        old = None
        if found:
            fields = _system_fields(found[1])
            want = ([system["fullname"], f"%ROMPATH%/{name}", system["extension"], system["platform"], system["theme"]],
                    list(system["commands"].items()))
            old = fields[0][2]
            if fields != want and old == system["extension"]:
                old += " (other settings differ)"
        result.append(applied.Entry(SYSTEMS, name, old, system["extension"], False))
    return result


def systems_apply(text, wanted):
    """The systems text with each wanted system replaced, or added before `</systemList>`; a missing file is made, line ends
    and everything else kept."""
    if text is None or not text.strip():
        text = XML_DECLARATION + "<systemList>\n</systemList>\n"
    eol = "\r\n" if "\r\n" in text else "\n"
    for name, system in wanted.items():
        lines = ["    <system>", f"        <name>{escape(name)}</name>", f"        <fullname>{escape(system['fullname'])}</fullname>",
                 f"        <path>%ROMPATH%/{escape(name)}</path>", f"        <extension>{escape(system['extension'])}</extension>"]
        lines += [f"        <command label={quoteattr(label)}>{escape(command)}</command>" for label, command in system["commands"].items()]
        lines += [f"        <platform>{escape(system['platform'])}</platform>", f"        <theme>{escape(system['theme'])}</theme>",
                  "    </system>"]
        block = eol.join(lines)
        found = _find_system(text, name)
        if found:
            match = found[0]
            if text[:match.start()] and not text[:match.start()].endswith("\n"):  # on a line with something else
                block = block.lstrip()
            text = text[:match.start()] + block + (eol if match.group(1) else "") + text[match.end():]
            continue
        masked = _mask_comments(text)
        ends = list(SYSTEM_LIST_END.finditer(masked))
        if not ends:  # `<systemList/>`
            empty = SYSTEM_LIST_EMPTY.search(masked)
            text = text[:empty.start()] + f"<systemList>{eol}{block}{eol}</systemList>" + text[empty.end():]
            continue
        at = ends[-1].start()
        lead = "" if not text[:at] or text[:at].endswith("\n") else eol
        text = text[:at] + lead + block + eol + text[at:]
    return text


# ES-DE's custom files: (path on the card, key in esde-emulators.json, entries, apply, what it should be)
CUSTOM = ((FIND_RULES, "find_rules", find_rules_entries, find_rules_apply, "ES-DE find rules"),
          (SYSTEMS, "systems", systems_entries, systems_apply, "an ES-DE systems file"))


def esde_wanted(folders, platform="android"):
    """[(ES-DE ROM folder, emulator label)] in systems.json order for the folders the card has: the Syncthing cores' labels and, on Android, esde-emulators.json's (which win)."""
    have = set(folders)
    data = spruce_syncthing.data()
    labels = {system: data["esde_labels"][core] for system, core in data["cores"].items()}
    if platform == "android":
        labels.update(store.repo_json("esde-emulators")["android"])
    result = []
    for s in store.repo_json("systems"):
        folder = s.get("folders", {}).get("esde")
        if s["bucket"] in labels and folder in have:
            result.append((folder, labels[s["bucket"]]))
    return result


ESDE_PACKAGE = "org.es_de.frontend"


def _read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _push(serial, local, remote, failed):
    """True when the file was written."""
    try:
        adb.push(serial, local, remote)
    except adb.AdbError as e:
        failed.append(remote)
        ui.warn(f"Couldn't write {remote}: {e}")
        return False
    return True


def _pull_cfg(serial, remote, tmp):
    local = os.path.join(tmp, CFG)
    adb.pull(serial, remote, local)
    return _read(local)


def _retroarch_part(serial, pkg, tmp, overlay=None, device_id=None, card=None):
    """(entries, remote path, text) for retroarch.cfg; ([], path, None) with a warning when it can't be read."""
    remote = f"/storage/emulated/0/Android/data/{pkg}/files/{CFG}"
    if not adb.is_file(serial, remote):
        ui.warn(f"Can't read RetroArch's settings at {remote}: skipping them")
        return [], remote, None
    text = _pull_cfg(serial, remote, tmp)
    return cfg_entries(text, cfg_wanted(overlay, device_id=device_id, card=card)), remote, text


def core_options_path(cfg_text):
    """DOSBox Pure's core options file under retroarch.cfg's rgui_config_directory, `~` and `:` (as RetroArch writes them)
    read as internal storage."""
    folder = android.parse_config(cfg_text).get("rgui_config_directory", "")
    if not folder or folder == "default":
        folder = CONFIG_DIR
    elif folder[0] in "~:":
        folder = posixpath.join(INTERNAL, folder[1:].lstrip("/"))
    return posixpath.join(folder, OPT)


def _pull_opt(serial, remote, tmp):
    """The option file's text, "" when it is missing (it is made); None, with a warning, when it can't be read."""
    try:
        if not adb.is_file(serial, remote):
            return ""
        local = os.path.join(tmp, posixpath.basename(remote))
        adb.pull(serial, remote, local)
        return _read(local)
    except (adb.AdbError, OSError, UnicodeDecodeError) as e:
        ui.warn(f"Can't read {remote}: {e}; DOSBox Pure's options left as they are")
        return None


def _write_dosbox(serial, pkg, remote, tmp, failed):
    """Wait for RetroArch to close (it rewrites its option files on quit), then set DOSBox Pure's core options, other lines kept."""
    android.wait_closed(serial, pkg)
    text = _pull_opt(serial, remote, tmp)
    if text is None:
        return
    entries = dosbox_conf.option_entries(remote, text)
    if not any(applied.changed(e) for e in entries):
        report.unchanged(len(entries))
        return
    local = os.path.join(tmp, "new-" + posixpath.basename(remote))
    _write(local, dosbox_conf.edit_options(text))
    if not adb.shell_ok(serial, "mkdir", "-p", posixpath.dirname(remote)):
        failed.append(remote)
        ui.warn(f"Couldn't make {posixpath.dirname(remote)}; DOSBox Pure's options left as they are")
        return
    if _push(serial, local, remote, failed):
        applied.show(entries, False)


def is_gamelist(text):
    """False for text that is there but isn't a gamelist; None, empty or blank text is an empty gamelist."""
    return not (text and text.strip() and "<gameList" not in text)


def _pull_gamelist(serial, volume, folder, tmp):
    """(remote path, gamelist text or None, ok) for an ES-DE folder's gamelist on the device; not ok, with a warning,
    when it isn't a gamelist."""
    remote = f"/storage/{volume}/ES-DE/gamelists/{folder}/gamelist.xml"
    text = None
    if adb.is_file(serial, remote):
        local = os.path.join(tmp, "gamelists", folder, "gamelist.xml")
        os.makedirs(os.path.dirname(local), exist_ok=True)
        adb.pull(serial, remote, local)
        text = _read(local)
    if not is_gamelist(text):
        ui.warn(f"Can't read {remote} as a gamelist: skipping it")
        return remote, text, False
    return remote, text, True


def _esde_part(serial, volume, roms_dir, systems, tmp):
    """[(Entry, folder, gamelist text or None, label)] for the wanted ES-DE folders the device has."""
    folders = {s["folders"]["esde"] for s in systems if s.get("folders", {}).get("esde")}
    result = []
    for folder, label in esde_wanted(folders):
        if not adb.is_dir(serial, f"/storage/{volume}/{roms_dir}/{folder}"):
            continue
        _, text, ok = _pull_gamelist(serial, volume, folder, tmp)
        if not ok:
            continue
        result.append((gamelist_entry(folder, text, label), folder, text, label))
    return result


def _pull_custom(serial, volume, custom, tmp, warn=True):
    """(remote path, text or None, [Entry]) for one of ES-DE's custom files on the device; no entries, with a warning (when
    warn), when the file can't be used."""
    path, key, entries_of, _, what = custom
    remote = f"/storage/{volume}/{path}"
    text = None
    try:
        if adb.is_file(serial, remote):
            local = os.path.join(tmp, posixpath.basename(path))
            adb.pull(serial, remote, local)
            text = _read(local)
        entries = entries_of(text, store.repo_json("esde-emulators")[key])
    except UnicodeDecodeError:
        entries = None
    if entries is None and warn:
        ui.warn(f"Can't read {remote} as {what}: skipping it")
    return remote, text, entries or []


def _custom_part(serial, volume, tmp):
    """[Entry] for ES-DE's custom files; [] when ES-DE isn't set up on the device."""
    if not adb.is_dir(serial, f"/storage/{volume}/ES-DE"):
        return []
    return [e for custom in CUSTOM for e in _pull_custom(serial, volume, custom, tmp)[2]]


def _write_retroarch(serial, pkg, remote, tmp, failed, overlay=None, device_id=None, card=None):
    """Wait for RetroArch to close (it rewrites its cfg on quit), then set what is still wrong in the fresh cfg."""
    android.wait_closed(serial, pkg)
    text = _pull_cfg(serial, remote, tmp)
    entries = cfg_entries(text, cfg_wanted(overlay, device_id=device_id, card=card))
    if not any(applied.changed(e) for e in entries):
        report.unchanged(len(entries))
        return
    local = os.path.join(tmp, "new-" + CFG)
    _write(local, cfg_apply(text, entries))
    if _push(serial, local, remote, failed):
        applied.show(entries, False)


def _write_esde(serial, volume, gamelists, tmp, failed, custom=False):
    if not ui.confirm("ES-DE must restart to see the new emulators. Close it now?", default=True):
        print(ui.dim("↩️  Left ES-DE's gamelists as they are"))
        report.skipped("ES-DE wasn't closed")
        return
    adb.shell(serial, "am", "force-stop", ESDE_PACKAGE)
    try:
        for _, folder, _, label in gamelists:
            # ES-DE saved its gamelist as it stopped: write into what is there now
            remote, text, ok = _pull_gamelist(serial, volume, folder, tmp)
            if not ok:
                continue
            entry = gamelist_entry(folder, text, label)
            if not applied.changed(entry):
                report.unchanged()
                continue
            local = os.path.join(tmp, "new-gamelists", folder, "gamelist.xml")
            _write(local, gamelist_apply(text, label))
            adb.shell(serial, "mkdir", "-p", posixpath.dirname(remote))
            if _push(serial, local, remote, failed):
                applied.show([entry], False)
        for item in CUSTOM if custom else ():
            _, key, _, apply_to, _ = item
            remote, text, entries = _pull_custom(serial, volume, item, tmp, warn=False)
            if any(applied.changed(e) for e in entries):
                local = os.path.join(tmp, "new-" + posixpath.basename(remote))
                _write(local, apply_to(text, store.repo_json("esde-emulators")[key]))
                adb.shell(serial, "mkdir", "-p", posixpath.dirname(remote))
                if _push(serial, local, remote, failed):
                    applied.show(entries, False)
            else:
                report.unchanged(len(entries))
    finally:
        adb.shell(serial, "am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME")


NO_RETROARCH = "RetroArch isn't installed"
PLAY_STORE = "com.android.vending"  # the Google Play Store's package
OBTAINIUM = obtainium.PACKAGE


def apk_rules(card_name, play_store=False):
    """A function of an APK's file name and optionally its package id: None to install it, else why this card's device skips
    it. A rule has a `prefix` (the start of the file name) or a `package` (equal to the package id). play_store: whether the
    device has Google Play (`no_play_store` rules skip it then)."""
    card = store.saved_card(card_name)
    device_id = card.get("device", "full")
    data = store.repo_json("device-systems")
    tiers = [t["id"] for t in data["tiers"]]
    device = next((d for d in store.load_catalog()["devices"] if d["id"] == device_id), None)  # None: `full`, which has everything
    tier = data["devices"].get(device_id, {}).get("tier") if device else None
    rules = store.repo_json("android-apks")["apks"]
    proxy_on = store.proxy_enabled(card)

    def reason(name, package=None):
        if raofflineproxy.APK_NAME.fullmatch(name) or package == raofflineproxy.ANDROID_PACKAGE:
            if not proxy_on:
                return "RAOfflineProxy is off for this card"
        for rule in rules:
            if "package" in rule:
                if rule["package"] != package:
                    continue
            elif not name.lower().startswith(rule["prefix"].lower()):
                continue
            if rule.get("never"):
                return "not needed"
            if rule.get("no_play_store") and play_store:
                return "device has Google Play"
            if device is None:
                continue
            if "tier" in rule and (tier not in tiers or tiers.index(tier) < tiers.index(rule["tier"])):
                return "device is below the Nova's tier"
            if "systems" in rule and not set(rule["systems"]) & set(device["systems"]):
                return "device doesn't play Switch"
            if rule.get("dualscreen") and not device.get("screen2"):
                return "not a dual-screen device"
        return None
    return reason


def _obtainium_only(name, package=None):
    """Why adb never installs this APK (Obtainium installs it), else None."""
    if raofflineproxy.APK_NAME.fullmatch(name) or package == raofflineproxy.ANDROID_PACKAGE:
        return "installed by Obtainium"
    return None


def _card_copy(serial, volume, name, size):
    """The card's copy of the APK when it is there at storage's size, else None."""
    path = f"/storage/{volume}/APKs/{name}"
    if not adb.is_file(serial, path):
        return None
    try:
        return path if int(adb.shell(serial, "stat", "-c", "%s", path).strip()) == size else None
    except ValueError:
        return None


def _fetch(key, size, tmp):
    """The storage APK as a local file: in place for folder storage, else downloaded once into tmp (see _forget)."""
    if runtime.ROOT:
        return s3.safe_join(runtime.ROOT, key)
    local = os.path.join(tmp, "apks", posixpath.basename(key))
    s3.download((key, local, size))
    return local


def _read_manifest(serial, card_path, key, size, tmp):
    """(package, versionCode, local copy or None): from the card's copy when it has one, else from storage's, fetched."""
    if card_path:
        try:
            return (*apk.manifest(adb.exec_out(serial, "/system/bin/unzip", "-p", card_path, "AndroidManifest.xml")), None)
        except (adb.AdbError, ValueError):
            pass
    local = _fetch(key, size, tmp)
    with zipfile.ZipFile(local) as z:
        return (*apk.manifest(z.read("AndroidManifest.xml")), local)


def _forget(tmp, name):
    """Remove the downloaded copy of the APK, when there is one."""
    try:
        os.remove(os.path.join(tmp, "apks", name))
    except OSError:
        pass


def apk_entries(serial, volume, card_name, listing, tmp):
    """Generator of (file name, key, size, state, package, new version, old version, card path, local copy) for each APK in the
    listing {key: size}. state: install, upgrade, current, newer, or the skip reason in parentheses; unreadable ones are
    warned about and left out. A downloaded copy stays in tmp until the caller is done with the entry (_forget)."""
    if not any(not k.endswith("/") and k.lower().endswith(".apk") for k in listing):
        return
    installed = {line[8:].strip() for line in adb.shell(serial, "pm", "list", "packages").splitlines() if line.startswith("package:")}
    reason = apk_rules(card_name, play_store=PLAY_STORE in installed)
    replaces = store.repo_json("android-apks")["replaces"]
    for key, size in sorted(listing.items()):
        name = posixpath.basename(key)
        if key.endswith("/") or not name.lower().endswith(".apk"):
            continue
        skip = reason(name) or _obtainium_only(name)
        if skip:
            yield (name, key, size, f"skipped ({skip})", None, None, None, None, None)
            continue
        card_path = _card_copy(serial, volume, name, size)
        try:
            pkg, new, local = _read_manifest(serial, card_path, key, size, tmp)
        except (ValueError, KeyError, zipfile.BadZipFile, *s3.ERRORS) as e:
            ui.warn(f"Can't read {name}: {e}; skipping it")
            _forget(tmp, name)
            continue
        skip = reason(name, pkg) or _obtainium_only(name, pkg)
        new_pkg = replaces.get(pkg)
        if not skip and new_pkg in installed:
            skip = f"replaced by {new_pkg}"
        if skip:
            _forget(tmp, name)
            yield (name, key, size, f"skipped ({skip})", pkg, None, None, None, None)
            continue
        old = adb.installed_version(serial, pkg) if pkg in installed else None
        if pkg not in installed:
            state = "install"
        elif old is None:
            ui.warn(f"Can't read the installed version of {pkg}: skipping {name}")
            _forget(tmp, name)
            continue
        else:
            state = "upgrade" if new > old else "current" if new == old else "newer"
        yield (name, key, size, state, pkg, new, old, card_path, local)


def _show_apks(entries):
    print(ui.dim("🧪 Dry run: APKs"))
    for name, _, _, state, _, new, old, _, _ in entries:
        what = {"install": "would install", "upgrade": f"would upgrade {old} → {new}", "current": "up to date",
                "newer": f"left alone (installed {old} is newer than {new})"}.get(state, state)
        print(f"   {name}: {what}")


def _install(serial, entry, tmp):
    """Install or upgrade one APK, from the card's copy when it has one, else from storage's; an error message, or None."""
    name, key, size, state, pkg, new, old, card_path, local = entry
    replace = state == "upgrade"
    if card_path:
        out = adb.shell(serial, "pm", "install", *(["-r"] if replace else []), card_path, check=False)
        if "Success" in out:
            return None
        if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in out:
            return out.strip()
    try:
        adb.install(serial, local or _fetch(key, size, tmp), replace)
    except (adb.AdbError, *s3.ERRORS) as e:
        return str(e)
    return None


def _install_apks(serial, entries, tmp, failed):
    """Install each entry as it is read, removing its download when done."""
    for entry in entries:
        name, _, _, state, pkg, new, old, _, _ = entry
        if state not in ("install", "upgrade"):
            _forget(tmp, name)
            if state in ("current", "newer"):
                report.unchanged()
            continue
        print(f"📦 Installing {name}" if state == "install" else f"⬆️ Upgrading {name} ({old} → {new})")
        error = _install(serial, entry, tmp)
        _forget(tmp, name)
        if error is None:
            report.changed()
            continue
        failed.append(name)
        if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in error:
            ui.warn(f"Couldn't upgrade {name}: it is signed differently from the installed {pkg}; uninstall that app by hand first")
        else:
            ui.warn(f"Couldn't install {name}: {error}")


def _apk_part(serial, target, tmp, dry_run, failed):
    """List (dry run) or install the APKs; a storage error warns and counts as a failure, an adb one propagates."""
    try:
        listing = inventory.files(runtime.APKS_PREFIX, sizes=True)
        entries = apk_entries(serial, target.volume, target.card, listing, tmp)
        if dry_run:
            tree = inventory.current()
            if tree and tree.updated:
                print(ui.dim(f"📇 APK list from the storage cache, updated {inventory._ago(max(0, inventory._clock() - tree.updated))}"
                             f"; refresh it with: {inventory.UPDATE_HINT}"))
            shown = []
            for entry in entries:
                shown.append(entry)
                _forget(tmp, entry[0])
                if entry[3] in ("install", "upgrade"):
                    report.changed()
                elif entry[3] in ("current", "newer"):
                    report.unchanged()
            if shown:
                _show_apks(shown)
        else:
            _install_apks(serial, entries, tmp, failed)
    except s3.ERRORS as e:
        ui.warn(f"Couldn't read the APKs from storage: {e}")
        failed.append("APKs")


def _obtainium_part(serial, dry_run):
    """Ask Obtainium, when installed, to check its apps for updates (it opens; updates install on its own schedule). An adb
    error only warns: nothing was changed."""
    if adb.installed_version(serial, OBTAINIUM) is None:
        report.skipped("Obtainium isn't installed")
        return
    if dry_run:
        print(ui.dim("🧪 Dry run: would ask Obtainium to check for updates"))
        report.changed()
        return
    try:
        adb.shell(serial, "am", "start", "-a", "android.intent.action.VIEW", "-d", "obtainium://refresh")
        print("🔄 Asked Obtainium to check for updates")
        report.changed()
    except adb.AdbError as e:
        ui.warn(f"Couldn't ask Obtainium to check for updates: {e}")
        report.skipped(f"couldn't ask Obtainium: {e}")


def _obtainium_import(serial, target, dry_run):
    """Send the Obtainium list when it changed (adb errors warn inside)."""
    try:
        if adb.installed_version(serial, obtainium.PACKAGE) is None:
            report.skipped("Obtainium isn't installed")
            return
        installed = adb.shell(serial, "pm", "list", "packages").split()
    except adb.AdbError as e:
        ui.warn(f"Couldn't list the packages for the Obtainium list: {e}")
        report.skipped(f"couldn't list the packages: {e}")
        return
    ids = obtainium.apply(serial, target.card, f"package:{PLAY_STORE}" in installed, dry_run)
    if ids is not None:
        obtainium.cleanup(serial, ids, dry_run)
        obtainium.wait_installed(serial, ids, dry_run)


def _proxy_part(serial, target, dry_run, failed):
    """RAOfflineProxy's All files access and battery exemption, when it's on for the card and installed; an adb error warns and counts as a failure."""
    try:
        if not store.proxy_enabled(store.saved_card(target.card)):
            report.skipped("off for this card")
            return
        def installed():
            return f"package:{raofflineproxy.ANDROID_PACKAGE}" in adb.shell(serial, "pm", "list", "packages").split()
        if not (installed() if dry_run else android.wait_for("install RAOfflineProxy (from Obtainium)", installed)):
            print(ui.dim("RAOfflineProxy is on for this card but isn't installed: install it from Obtainium"))
            report.skipped("RAOfflineProxy is on for this card but isn't installed: install it from Obtainium")
            return
        access = android_access.entries(serial, raofflineproxy.ANDROID_PACKAGE, "RAOfflineProxy")
        if not dry_run:
            android_access.apply(serial, access)
        applied.show([e for e, _ in access], dry_run)
    except adb.AdbError as e:
        ui.warn(f"RAOfflineProxy: {e}")
        failed.append("RAOfflineProxy")


def _handheld_part(serial, device_id, dry_run, failed):
    """System settings, Do Not Disturb, lock screen, dark mode and no adb authorization timeout for the device (plus Retroid and AYN vendor ones), then a warning when the Wireless debugging tile is off; an adb error warns and counts as a failure."""
    try:
        handheld = android_handheld.entries(serial, device_id)
        if not dry_run:
            android_handheld.apply(serial, handheld)
        applied.show(handheld, dry_run)
        android_handheld.check_tile(serial)
    except adb.AdbError as e:
        ui.warn(f"Handheld settings: {e}")
        failed.append("Handheld settings")


def apply(target, layout, systems, dry_run, device_id=None, card=None, device=None):
    """Set the wanted RetroArch (DOSBox Pure's core options among them) and ES-DE settings on the device; 0, or 1 when a write failed. adb errors propagate."""
    serial = target.serial
    pkg = android.retroarch_package(serial, required=False)
    if pkg is None:
        ui.warn("No RetroArch installed: skipping its settings")
    tmp = tempfile.mkdtemp(prefix="sync-roms-apply-")
    failed = []
    overlay = None
    try:
        if overlays.files(device, overlays.card_systems(card or {}, systems)):
            overlay = f"/storage/{target.volume}/Bezels/retroarch"
    except s3.ERRORS as e:
        ui.warn(f"Can't list the overlays in storage: {e}")
    try:
        with report.step("APK releases", failed=failed):
            android_releases.update(dry_run)
        with report.step("RetroArch settings", failed=failed):
            ra_entries, cfg_remote, cfg_text = _retroarch_part(serial, pkg, tmp, overlay, device_id, target.card) if pkg else ([], None, None)
            if pkg is None:
                report.skipped(NO_RETROARCH)
            elif cfg_text is None:
                report.skipped("can't read retroarch.cfg")
            elif dry_run:
                applied.show(ra_entries, True)
            elif any(applied.changed(e) for e in ra_entries):
                _write_retroarch(serial, pkg, cfg_remote, tmp, failed, overlay, device_id, target.card)
            else:
                report.unchanged(len(ra_entries))
        with report.step("DOSBox Pure options", failed=failed):
            opt_remote = core_options_path(cfg_text) if cfg_text is not None else None
            opt_text = _pull_opt(serial, opt_remote, tmp) if opt_remote else None
            opt_entries = dosbox_conf.option_entries(opt_remote, opt_text) if opt_text is not None else []
            if pkg is None:
                report.skipped(NO_RETROARCH)
            elif cfg_text is None:
                report.skipped("can't read retroarch.cfg")
            elif opt_text is None:
                report.skipped(f"can't read {opt_remote}")
            elif dry_run:
                applied.show(opt_entries, True)
            elif any(applied.changed(e) for e in opt_entries):
                _write_dosbox(serial, pkg, opt_remote, tmp, failed)
            else:
                report.unchanged(len(opt_entries))
        with report.step("ES-DE emulators", failed=failed):
            gamelists = _esde_part(serial, target.volume, layout["roms_dir"], systems, tmp)
            esde_entries = [g[0] for g in gamelists]
            custom_entries = _custom_part(serial, target.volume, tmp)
            if dry_run:
                applied.show(esde_entries + custom_entries, True)
            elif any(applied.changed(e) for e in esde_entries + custom_entries):
                _write_esde(serial, target.volume, gamelists, tmp, failed, bool(custom_entries))
            else:
                report.unchanged(len(esde_entries + custom_entries))
        with report.step("Handheld settings", failed=failed):
            _handheld_part(serial, device_id, dry_run, failed)
        with report.step("APKs", failed=failed):
            _apk_part(serial, target, tmp, dry_run, failed)
        with report.step("Obtainium list", failed=failed):
            _obtainium_import(serial, target, dry_run)
        with report.step("android-mdns", failed=failed):
            android_mdns.apply(serial, target.card, dry_run, failed)
        with report.step("Quests", failed=failed):
            android_quests.apply(serial, target.volume, dry_run, failed)
        with report.step("RAOfflineProxy", failed=failed):
            _proxy_part(serial, target, dry_run, failed)
        with report.step("PS2 memory cards", failed=failed):
            ps2 = android_ps2.apply(serial, target, dry_run, failed)
        with report.step("N64 saves", failed=failed):
            n64 = android_n64.apply(serial, target, dry_run, failed)
        with report.step("PSP, 3DS and NDS saves", failed=failed):
            shared = android_save_folders.apply(serial, target, dry_run, failed)
        with report.step("Standalone emulators", failed=failed):
            android_emulators.apply(serial, target, dry_run, failed, device_id)
        with report.step("Syncthing-Fork", failed=failed):
            android_syncthing.apply(serial, dry_run, failed, {"ps2": ps2, "n64": n64, **shared}, target.card)
        with report.step("Obtainium updates", failed=failed):
            _obtainium_part(serial, dry_run)
        with report.step("Quests history", failed=failed):
            if quests_history.import_android(serial, tmp, dry_run):
                failed.append("Quests history")
        return 1 if failed else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
