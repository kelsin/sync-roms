"""Sets RetroAchievements in the Android standalone emulators (PPSSPP, Flycast, Dolphin, ARMSX2), Dolphin's controller binds on Retroid devices, and reminds the user to pick the data folders of PPSSPP and ARMSX2."""
import json
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from . import __version__, adb, android, android_dolphin, android_ps2, applied, report, store, ui, usersettings

LOGIN_URL = "https://retroachievements.org/dorequest.php"
INTERNAL = "/storage/emulated/0"
MODES = {"Disabled": (False, None), "Casual": (True, False), "Softcore": (True, False), "Hardcore": (True, True)}  # ra_mode: (enabled, hardcore)
TRUTHY, FALSY = {"true", "yes", "1"}, {"false", "no", "0"}

# `file` and `token_file` use {volume}; ARMSX2's file is derived from the PS2 folder (see `path`). `token_key` None: the token has its own file.
EMULATORS = [
    {"name": "PPSSPP", "packages": ["org.ppsspp.ppssppgold", "org.ppsspp.ppsspp"],
     "file": "/storage/{volume}/PSP/SYSTEM/ppsspp.ini", "section": "Achievements",
     "enabled": "AchievementsEnable", "hardcore": "AchievementsChallengeMode", "user": "AchievementsUserName",
     "token_key": None, "token_file": "/storage/{volume}/PSP/SYSTEM/ppsspp_retroachievements.dat", "words": ("True", "False")},
    {"name": "Flycast", "packages": ["com.flycast.emulator"],
     "file": INTERNAL + "/Android/data/com.flycast.emulator/files/emu.cfg", "section": "achievements",
     "enabled": "Enabled", "hardcore": "HardcoreMode", "user": "UserName", "token_key": "Token", "words": ("yes", "no")},
    {"name": "Dolphin", "packages": ["org.dolphinemu.dolphinemu"],
     "file": INTERNAL + "/Android/data/org.dolphinemu.dolphinemu/files/Config/RetroAchievements.ini", "section": "Achievements",
     "enabled": "Enabled", "hardcore": "HardcoreEnabled", "user": "Username", "token_key": "ApiToken", "words": ("True", "False")},
    {"name": "ARMSX2", "packages": [android_ps2.PACKAGE], "file": None, "section": "Achievements",
     "enabled": None, "hardcore": None, "user": "Username", "token_key": "Token", "words": ("True", "False")},
]

HEADER = re.compile(r"^\s*\[(.*?)\]\s*$")


def path(emu, volume):
    """The emulator's config file on the device."""
    if emu["file"] is None:
        return android_ps2.ps2_root(volume) + "/achievements.ini"
    return emu["file"].format(volume=volume)


def _eol(text):
    return "\r\n" if "\r\n" in text else "\n"


def _split(line):
    body = line.rstrip("\r\n")
    return body, line[len(body):]


def _section(lines, section):
    """(start, end) of the section's lines after its header, or None."""
    start = None
    for i, line in enumerate(lines):
        m = HEADER.match(_split(line)[0])
        if start is None:
            if m and m.group(1) == section:
                start = i + 1
        elif m:
            return start, i
    return None if start is None else (start, len(lines))


def _key_line(lines, start, end, key):
    pattern = re.compile(r"^\s*" + re.escape(key) + r"\s*=")
    for i in range(start, end):
        if pattern.match(_split(lines[i])[0]):
            return i
    return None


def ini_get(text, section, key):
    """The stripped value of key in section, or None when either is missing."""
    lines = text.splitlines(keepends=True)
    span = _section(lines, section)
    if span:
        i = _key_line(lines, *span, key)
        if i is not None:
            return _split(lines[i])[0].partition("=")[2].strip()
    return None


def ini_set(text, section, values):
    """text with `Key = value` set for each of values in section: only those lines change, a missing key is appended at the end of its section, a missing section at the end of the file; line ends are kept."""
    lines = text.splitlines(keepends=True)
    eol = _eol(text)
    span = _section(lines, section)
    if span is None:
        if lines and not _split(lines[-1])[1]:
            lines[-1] += eol
        if lines:
            lines.append(eol)
        lines.append(f"[{section}]{eol}")
        lines.extend(f"{k} = {v}{eol}" for k, v in values.items())
        return "".join(lines)
    start, end = span
    missing = []
    for key, value in values.items():
        i = _key_line(lines, start, end, key)
        if i is None:
            missing.append(f"{key} = {value}")
        else:
            lines[i] = f"{key} = {value}{_split(lines[i])[1]}"
    if missing:
        at = end
        while at > start and not _split(lines[at - 1])[0].strip():
            at -= 1
        if at > 0 and not _split(lines[at - 1])[1]:
            lines[at - 1] += eol
        lines[at:at] = [m + eol for m in missing]
    return "".join(lines)


def _word(emu, flag):
    return emu["words"][0 if flag else 1]


def _bool_entry(emu, text, key, label, flag):
    old = ini_get(text, emu["section"], key)
    new = _word(emu, flag)
    if old is not None and old.lower() in TRUTHY | FALSY and (old.lower() in TRUTHY) == flag:
        old = new
    return applied.Entry(emu["name"], label, old, new, False)


def _clear_token(off, token_text):
    """True when the card has RetroAchievements off and PPSSPP's token file holds a token to empty."""
    return off and bool((token_text or "").strip())


def _plan_off(emu, text, token_text):
    """(entries, values, False) that turn achievements off and clear the login: only the keys that differ are in values."""
    entries, values = [], {}
    if emu["enabled"] and ini_get(text, emu["section"], emu["enabled"]) is not None:  # an absent key already means off
        entry = _bool_entry(emu, text, emu["enabled"], "enabled", False)
        entries.append(entry)
        if applied.changed(entry):
            values[emu["enabled"]] = entry.new
    user = ini_get(text, emu["section"], emu["user"])
    token = token_text if emu["token_key"] is None else ini_get(text, emu["section"], emu["token_key"])
    has_token = bool((token or "").strip())
    entries.append(applied.Entry(emu["name"], "login", user or ("token" if has_token else ""), "", True))
    if user or has_token:
        if ini_get(text, emu["section"], emu["user"]) is not None:
            values[emu["user"]] = ""
        if emu["token_key"] and ini_get(text, emu["section"], emu["token_key"]) is not None:
            values[emu["token_key"]] = ""
    return entries, values, False


def plan(emu, text, token_text, settings, off=False):
    """(entries, values, login) for one emulator from its file's text (token_text: PPSSPP's token file text, or None), where values are the {key: word} the ini needs and login is True when the user and token have to be written. off (the card has RetroAchievements off): values clear the login and turn achievements off, and login is always False."""
    if off:
        return _plan_off(emu, text, token_text)
    entries, values = [], {}
    mode = MODES.get(settings.get("ra_mode"))
    if mode and emu["enabled"]:
        for key, label, flag in ((emu["enabled"], "enabled", mode[0]), (emu["hardcore"], "hardcore", mode[1])):
            if flag is None:
                continue
            entry = _bool_entry(emu, text, key, label, flag)
            entries.append(entry)
            if applied.changed(entry):
                values[key] = entry.new
    login = False
    user = settings.get("ra_username")
    if user and settings.get("ra_password"):
        old = ini_get(text, emu["section"], emu["user"])
        token = token_text if emu["token_key"] is None else ini_get(text, emu["section"], emu["token_key"])
        if old is not None and old.lower() == user.lower():
            old = user if (token or "").strip() else None  # a user with no token is still a login to make
        entries.append(applied.Entry(emu["name"], "login", old, user, True))
        login = old != user
    return entries, values, login


def ra_token(user, password):
    """RetroAchievements' login token for the user, or None after a warning."""
    body = urllib.parse.urlencode({"r": "login2", "u": user, "p": password}).encode()
    request = urllib.request.Request(LOGIN_URL, data=body, headers={"User-Agent": f"sync-roms/{__version__}"})
    try:
        with urllib.request.urlopen(request, timeout=30) as r:
            reply = json.load(r)
        token = reply.get("Token")
        if reply.get("Success") and isinstance(token, str) and token:
            return token
        error = reply.get("Error") or "no token returned"
    except urllib.error.HTTPError as e:
        try:
            error = json.load(e).get("Error") or e
        except (OSError, ValueError, AttributeError):
            error = e
    except (OSError, ValueError, AttributeError) as e:
        error = e
    ui.warn(f"RetroAchievements login failed: {error}")
    return None


def _write(local, text):
    with open(local, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _pull_text(serial, remote, local):
    adb.pull(serial, remote, local)
    with open(local, encoding="utf-8", newline="") as f:
        return f.read()


def _may_write(serial, emu, package):
    """(whether the emulator can be written now, whether it was stopped for that): a running one is stopped when the user agrees."""
    name = emu["name"]
    if not android.running(serial, package):
        return True, False
    if ui.ASSUME_YES or not ui.has_terminal():
        ui.warn(f"{name} is open on the device: its settings weren't written")
        report.skipped(f"{name} is open on the device")
        return False, False
    if ui.confirm(f"{name} is open: save in-game first. Stop it now?", default=False):
        adb.shell(serial, "am", "force-stop", package)
        return True, True
    print(ui.dim(f"{name}: left open, its settings weren't written"))
    report.skipped(f"{name}: left open, its settings weren't written")
    return False, False


def _read(serial, emu, ini, token_remote, tmp):
    """(text, token_text) of the emulator's files, or None when PPSSPP's or Flycast's file isn't there yet."""
    name = emu["name"]
    local = os.path.join(tmp, name + ".ini")
    if name in ("PPSSPP", "Flycast") and not adb.is_file(serial, ini):
        return None
    token_text = None
    if name == "PPSSPP" and adb.is_file(serial, token_remote):
        token_text = _pull_text(serial, token_remote, os.path.join(tmp, name + ".dat"))
    return (_pull_text(serial, ini, local) if adb.is_file(serial, ini) else ""), token_text


def _controls(serial, device_id, tmp):
    """Dolphin's control files {remote path: text or None}, for a Retroid device."""
    texts = {}
    for i, remote in enumerate(android_dolphin.remotes(device_id)):
        texts[remote] = _pull_text(serial, remote, os.path.join(tmp, f"dolphin-{i}.ini")) if adb.is_file(serial, remote) else None
    return texts


def _one(serial, target, dry_run, emu, package, tmp, settings, fetch, device_id=None, off=False):
    """Handle one installed emulator; True on success. `fetch()` gives the shared login token or None. off: clear its login instead."""
    name, volume = emu["name"], target.volume
    ini = path(emu, volume)
    token_remote = emu.get("token_file") and emu["token_file"].format(volume=volume)
    local = os.path.join(tmp, name + ".ini")
    if name == "ARMSX2":
        root = android_ps2.ps2_root(volume)
        if not adb.is_file(serial, root + "/PCSX2-Android.ini"):
            print(f"📱 In ARMSX2's setup, set the data folder to Custom → {root} (copy an existing memcards/ there first; "
                  "copy other memory cards into it, but not a file card named mcd001.ps2: slot 1 stays the folder card "
                  "sync-roms made. Slot 2, mcd002.ps2, is a normal file card and syncs whole, the newest copy winning)")
    elif name == "Dolphin" and not adb.is_dir(serial, ini.rpartition("/")[0]):
        print(ui.dim("Dolphin: open it once, then run config apply again"))
        report.skipped("Dolphin: open it once, then run config apply again")
        return True
    read = _read(serial, emu, ini, token_remote, tmp)
    if read is None:
        if name == "PPSSPP":
            print(f"📱 In PPSSPP, set Settings > System > Memory Stick folder to the SD card's root (/storage/{volume}), "
                  "then run config apply again for its RetroAchievements settings")
            report.skipped("PPSSPP: set its Memory Stick folder to the SD card's root")
        else:
            print(ui.dim("Flycast: open it once, keeping its default folder, then run config apply again"))
            report.skipped("Flycast: open it once, keeping its default folder, then run config apply again")
        return True
    text, token_text = read
    entries, values, login = plan(emu, text, token_text, settings, off)
    clear_token = _clear_token(off, token_text)  # PPSSPP's token file, emptied only while it holds a token
    c_entries, c_writes = android_dolphin.plan(device_id, _controls(serial, device_id, tmp)) if name == "Dolphin" else ([], {})
    entries += c_entries
    if dry_run:
        applied.show(entries, dry_run)
        return True
    if not (values or login or c_writes or clear_token):
        report.unchanged(len(entries))
        return True
    ok, stopped = _may_write(serial, emu, package)
    if not ok:
        return True
    if stopped:  # it may have saved while stopping: edit what it left
        text, token_text = _read(serial, emu, ini, token_remote, tmp)
        entries, values, login = plan(emu, text, token_text, settings, off)
        clear_token = _clear_token(off, token_text)
        c_entries, c_writes = android_dolphin.plan(device_id, _controls(serial, device_id, tmp)) if name == "Dolphin" else ([], {})
        entries += c_entries
        if not (values or login or c_writes or clear_token):
            report.unchanged(len(entries))
            return True
    token = fetch() if login else None
    if login and token is None:
        login = False
        report.skipped(f"{name}: RetroAchievements login failed")
        entries = [e for e in entries if not e.secret]
        if not (values or c_writes):
            report.unchanged(len(entries))
            return True
    applied.show(entries, dry_run)
    if login:
        values[emu["user"]] = settings["ra_username"]
        if emu["token_key"]:
            values[emu["token_key"]] = token
    if values:
        new = ini_set(text, emu["section"], values)
        if name == "ARMSX2":
            adb.shell(serial, "mkdir", "-p", ini.rpartition("/")[0])
        _write(local, new)
        adb.push(serial, local, ini)
    for i, (remote, new) in enumerate(c_writes.items()):
        if remote.startswith(android_dolphin.PROFILES + "/"):
            adb.shell(serial, "mkdir", "-p", android_dolphin.PROFILES)
        control = os.path.join(tmp, f"dolphin-push-{i}.ini")
        _write(control, new)
        adb.push(serial, control, remote)
    if (login or clear_token) and token_remote:
        dat = os.path.join(tmp, name + ".dat")
        _write(dat, token if login else "")
        adb.push(serial, dat, token_remote)
    return True


def apply(serial, target, dry_run, failed, device_id=None):
    """Set RetroAchievements in each installed standalone emulator and print the data folder reminders; trouble is warned about, adb errors counted in `failed` by emulator name."""
    try:
        packages = {w[8:] for w in adb.shell(serial, "pm", "list", "packages").split() if w.startswith("package:")}
    except adb.AdbError as e:
        ui.warn(f"Standalone emulators: {e}")
        failed.append("Standalone emulators")
        return
    settings = usersettings.load_settings()
    off = not store.ra_enabled(store.saved_card(target.card))
    cache = []

    def fetch():
        if not cache:
            cache.append(ra_token(settings["ra_username"], settings["ra_password"]))
        return cache[0]

    tmp = tempfile.mkdtemp(prefix="sync-roms-emulators-")
    try:
        for emu in EMULATORS:
            package = next((p for p in emu["packages"] if p in packages), None)
            if package is None:
                continue
            try:
                _one(serial, target, dry_run, emu, package, tmp, settings, fetch, device_id, off)
            except (adb.AdbError, OSError, ValueError) as e:
                ui.warn(f"{emu['name']}: {e}")
                failed.append(emu["name"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
