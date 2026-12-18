"""Quests for Android (https://github.com/kelsin/quests): the access its setup screen asks for and ES-DE's custom event scripts setting, once Obtainium installed it."""
import os
import re
import shutil
import tempfile

from . import adb, android, android_access, applied, report, ui

PACKAGE = "io.github.kelsin.quests"
WHERE = "Quests"
URL = "https://github.com/kelsin/quests"
NOTIFY = "android.permission.POST_NOTIFICATIONS"
ESDE = "org.es_de.frontend"
SCRIPTS = re.compile(r'<bool name="CustomEventScripts" value="(\w+)"\s*/>')
SCRIPTS_ON = '<bool name="CustomEventScripts" value="true" />'


def entries(serial):
    """[(Entry, [adb shell words, ...] that set it)]: All files access, usage access and, on Android 13+, notifications."""
    result = [android_access.storage(serial, PACKAGE, WHERE)]
    out = adb.shell(serial, "appops", "get", PACKAGE, "GET_USAGE_STATS")
    mode = re.search(r"GET_USAGE_STATS:\s*(\w+)", out)
    old = "allow" if "allow" in out else mode.group(1) if mode else "default"
    result.append((applied.Entry(WHERE, "usage access", old, "allow", False),
                   [["appops", "set", PACKAGE, "GET_USAGE_STATS", "allow"]]))
    if int(adb.shell(serial, "getprop", "ro.build.version.sdk").strip() or 0) >= 33:  # below it Android grants them at install
        granted = any(line.strip().startswith(f"{NOTIFY}: granted=true")
                      for line in adb.shell(serial, "dumpsys", "package", PACKAGE).splitlines())
        result.append((applied.Entry(WHERE, "notifications", "granted" if granted else "not granted", "granted", False),
                       [["pm", "grant", PACKAGE, NOTIFY]]))
    return result


def scripts_on(text):
    """Whether ES-DE's settings text has custom event scripts on."""
    m = SCRIPTS.search(text)
    return bool(m) and m.group(1) == "true"


def enable_scripts(text):
    """The settings text with custom event scripts on (the entry's value replaced, or the entry appended)."""
    if SCRIPTS.search(text):
        return SCRIPTS.sub(lambda m: SCRIPTS_ON, text, count=1)
    return text + ("" if text.endswith("\n") else "\n") + SCRIPTS_ON + "\n"


def _entry(text):
    return applied.Entry(WHERE, "ES-DE custom event scripts", "on" if scripts_on(text) else "off", "on", False)


def _pull(serial, remote, tmp):
    local = os.path.join(tmp, "es_settings.xml")
    adb.pull(serial, remote, local)
    with open(local, encoding="utf-8", newline="") as f:
        return f.read()


def apply(serial, volume, dry_run, failed):
    """Give an installed Quests its permissions and turn on ES-DE's custom event scripts; a missing app only gets a hint,
    adb errors are warned about and appended to `failed`."""
    tmp = None
    try:
        if adb.installed_version(serial, PACKAGE) is None:
            message = f"Quests isn't installed: add {URL} to Obtainium to install it"
            print(ui.dim(message))
            report.skipped(message)
            return
        perms = entries(serial)
        if not dry_run:
            android_access.apply(serial, perms)
        shown = [e for e, _ in perms]
        remote = f"/storage/{volume}/ES-DE/settings/es_settings.xml"
        if not adb.is_file(serial, remote):
            message = "ES-DE has no settings file yet: open ES-DE once, then run config apply again to turn on its custom event scripts for Quests"
            print(ui.dim(message))
            report.skipped(message)
        else:
            tmp = tempfile.mkdtemp()
            text = _pull(serial, remote, tmp)
            entry = _entry(text)
            if dry_run or not applied.changed(entry):
                shown.append(entry)
            elif _write(serial, remote, tmp, text):
                shown.append(entry)
        applied.show(shown, dry_run)
    except (adb.AdbError, OSError, UnicodeDecodeError) as e:
        ui.warn(f"Quests: {e}")
        failed.append("Quests")
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def _write(serial, remote, tmp, text):
    """Turn the setting on in the device's file, closing ES-DE first when it is open; False when the user left it as it is."""
    stopped = False
    if android.running(serial, ESDE):
        if not ui.confirm("ES-DE must close to turn on custom event scripts for Quests. Close it now?", default=True):
            print(ui.dim("↩️  Left ES-DE's custom event scripts off"))
            report.skipped("ES-DE wasn't closed")
            return False
        adb.shell(serial, "am", "force-stop", ESDE)
        stopped = True
    try:
        if stopped:
            text = _pull(serial, remote, tmp)  # ES-DE saved its settings as it stopped
        local = os.path.join(tmp, "new-es_settings.xml")
        with open(local, "w", encoding="utf-8", newline="") as f:
            f.write(enable_scripts(text))
        adb.push(serial, local, remote)
    finally:
        if stopped:
            adb.shell(serial, "am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME")
    return True
