"""The user's Obtainium app list (`os/android/obtainium-apps.json`), sent to Obtainium on the device through an `obtainium://apps/` link when entries changed."""
import hashlib
import json
import os
import shlex
import tempfile
import urllib.parse

from . import adb, android, report, runtime, s3, store, ui

KEY = runtime.OBTAINIUM_LIST
PACKAGE = "dev.imranr.obtainium"
KEPT = ("id", "url", "author", "name", "preferredApkIndex", "additionalSettings", "categories", "allowIdChange", "overrideSource")
REMOTE = "/data/local/tmp/sync-roms-obtainium.sh"
ESDE = "org.es_de.frontend"
PLAY = "com.android.vending"
LINK_LIMIT = 100000  # Linux caps one argument at 128 KB


def load():
    """The list's `apps` from storage, or None (missing: a dim note; unreadable or malformed: a warning)."""
    try:
        text = s3.get_text(KEY)
    except UnicodeDecodeError:
        ui.warn(f"{KEY} isn't an Obtainium export (not UTF-8 text): skipping")
        report.skipped(f"{KEY} isn't an Obtainium export")
        return None
    except s3.ERRORS as e:
        if s3.missing(e):
            print(ui.dim(f"No Obtainium list in storage ({KEY}): skipping"))
            report.skipped("no Obtainium list in storage")
        else:
            ui.warn(f"Couldn't read the Obtainium list from storage: {e}")
            report.skipped(f"couldn't read the Obtainium list from storage: {e}")
        return None
    try:
        apps = json.loads(text).get("apps")
    except (ValueError, AttributeError):
        apps = None
    if not isinstance(apps, list) or not all(isinstance(a, dict) for a in apps):
        ui.warn(f"{KEY} isn't an Obtainium export (no `apps` list): skipping")
        report.skipped(f"{KEY} isn't an Obtainium export")
        return None
    def valid(a):
        return (all(isinstance(a.get(k), str) and a[k] for k in ("id", "url"))
                and all(isinstance(a.get(k, ""), str) for k in ("name", "author", "additionalSettings")))
    good = [a for a in apps if valid(a)]
    if len(good) != len(apps):
        ui.warn(f"{KEY}: skipped {len(apps) - len(good)} entries without a string id and url (or with a non-string name, author or settings)")
    seen, unique, dupes = set(), [], set()
    for a in good:
        if a["id"] in seen:
            dupes.add(a["id"])
            continue
        seen.add(a["id"])
        unique.append(a)
    if dupes:
        ui.warn(f"{KEY}: duplicate ids ({', '.join(sorted(dupes))}): keeping the first of each")
    return unique


def kept(entry):
    return {k: entry[k] for k in KEPT if k in entry}


def digest(entry):
    return hashlib.sha256(json.dumps(kept(entry), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def track_only(entry):
    """Whether Obtainium only tracks the entry's releases and never installs it (a malformed setting counts as not)."""
    try:
        settings = json.loads(entry.get("additionalSettings") or "{}")
    except (TypeError, ValueError):
        return False
    return isinstance(settings, dict) and settings.get("trackOnly") is True


def plan(apps, reason, sent):
    """(entries to send, [(name, reason)] skipped, sorted ids sent before that no longer fit)."""
    send, skipped, fitting = [], [], set()
    for entry in apps:
        why = reason("", package=entry.get("id"))
        if why:
            skipped.append((entry.get("name") or entry.get("id"), why))
            continue
        fitting.add(entry.get("id"))
        if digest(entry) != sent.get(entry.get("id")):
            send.append(kept(entry))
    return send, skipped, sorted(i for i in sent if i not in fitting)


def link(entries):
    return "obtainium://apps/" + urllib.parse.quote(json.dumps(entries, separators=(",", ":")), safe="")


def batches(entries):
    """The entries in groups whose link stays under LINK_LIMIT characters (one group in the usual case)."""
    groups, current = [], []
    for e in entries:
        if current and len(link(current + [e])) >= LINK_LIMIT:
            groups.append(current)
            current = []
        current.append(e)
    return groups + ([current] if current else [])


def send(serial, url):
    """Open the link on the device through a pushed script (the link is too long for adb's own command line quoting)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "sync-roms-obtainium.sh")
        with open(path, "w") as f:
            f.write(f"am start -a android.intent.action.VIEW -d {shlex.quote(url)}\n")
        adb.push(serial, path, REMOTE)
    try:
        adb.shell(serial, "sh", REMOTE)
    finally:
        adb.shell(serial, "rm", "-f", REMOTE, check=False)


def apply(serial, card_name, play_store, dry_run):
    """Send the list's new and changed entries that fit the device; an adb error warns and returns. Returns the ids of
    the entries that fit (track-only ones left out) and that Obtainium is recorded as having received (none when the list can't be read), or None when Obtainium isn't installed or adb failed."""
    from . import android_settings
    try:
        if adb.installed_version(serial, PACKAGE) is None:
            report.skipped("Obtainium isn't installed")
            return
        apps = load()
        if apps is None:
            return []
        reason = android_settings.apk_rules(card_name, play_store=play_store)
        sent = store.saved_card(card_name).get("obtainium_sent")
        sent = sent if isinstance(sent, dict) else {}
        entries, skipped, removed = plan(apps, reason, sent)
        fitting = [a["id"] for a in apps if not reason("", package=a["id"]) and not track_only(a)]
        imported = lambda: [i for i in fitting if i in sent]
        for name, why in skipped:
            print(ui.dim(f"Obtainium: skipped {name} ({why})"))
        if removed:
            names = {a["id"]: a.get("name") or a["id"] for a in apps}
            print(f"remove in Obtainium: {', '.join(names.get(i, i) for i in removed)}")
            if not dry_run:
                sent = {k: v for k, v in sent.items() if k not in removed}
                store.update_card(card_name, obtainium_sent=sent)
        if not entries:
            report.unchanged(len(apps) - len(skipped))  # every app that fits was sent before
            return imported()
        names = ", ".join(e.get("name") or e["id"] for e in entries)
        if dry_run:
            print(ui.dim(f"🧪 Dry run: would send to Obtainium: {names}"))
            report.changed(len(entries))
            return imported()
        if ui.ASSUME_YES or not ui.has_terminal():
            print(ui.dim("the Obtainium import needs a terminal: run config apply in one"))
            report.skipped("the Obtainium import needs a terminal")
            return imported()
        for batch in batches(entries):
            send(serial, link(batch))
            if ui.confirm("Imported in Obtainium?", default=True):
                sent = {**sent, **{e["id"]: digest(e) for e in batch}}
                store.update_card(card_name, obtainium_sent=sent)
                report.changed(len(batch))
            else:
                report.skipped("not imported in Obtainium")
        return imported()
    except adb.AdbError as e:
        ui.warn(f"Couldn't send the Obtainium list: {e}")
        report.skipped(f"couldn't send the Obtainium list: {e}")


def installers(serial):
    """{package: installer} for every installed package; the installer is "null" when none is recorded."""
    found = {}
    for line in adb.shell(serial, "pm", "list", "packages", "-i").splitlines():
        words = line.split()
        if words and words[0].startswith("package:"):
            found[words[0][len("package:"):]] = next((w[len("installer="):] for w in words if w.startswith("installer=")), "") or "null"
    return found


def cleanup(serial, ids, dry_run):
    """Offer to uninstall the listed apps something else installed (Obtainium can't update those silently, and reinstalls
    them) and the old apps a newer one replaces, once the new one is installed. Nothing is uninstalled on a dry run, with
    --yes or without a terminal."""
    try:
        have = installers(serial)
        stale = [i for i in ids if i in have and have[i] not in (PACKAGE, PLAY) and i not in (ESDE, PACKAGE)]
        replaces = store.repo_json("android-apks").get("replaces", {})
        pairs = [(old, new) for old, new in replaces.items() if old in have and new in have]
        if not stale and not pairs:
            return
        live = not dry_run and not ui.ASSUME_YES and ui.has_terminal()
        for i in stale:
            print(f"{i}: installed by {have[i]}, so Obtainium can't update it silently")
        if stale and live and ui.confirm(f"Uninstall {', '.join(stale)} so Obtainium can install them? (an app from another source may be signed differently: Obtainium then can't install it, and it needs a full uninstall by hand)", default=False):
            for i in stale:
                adb.shell(serial, "pm", "uninstall", "-k", i)
            report.changed(len(stale))
            if not android.wait_for(f"install {', '.join(stale)} from Obtainium",
                                    lambda: all(installers(serial).get(i) == PACKAGE for i in stale)):
                report.skipped(f"not reinstalled from Obtainium yet: {', '.join(stale)}")
            have = installers(serial)
            pairs = [(old, new) for old, new in pairs if old in have and new in have]
        for old, new in pairs:
            print(f"{old}: replaced by {new}")
        if not live:
            print(ui.dim("🧪 Dry run: would offer to uninstall these" if dry_run else "uninstalling these needs a terminal: run config apply in one"))
        elif pairs and ui.confirm(f"Uninstall {', '.join(o for o, _ in pairs)}, replaced by a newer app? Its data is deleted.", default=False):
            for old, _ in pairs:
                adb.shell(serial, "pm", "uninstall", old)
            report.changed(len(pairs))
    except adb.AdbError as e:
        ui.warn(f"Couldn't clear old installs: {e}")
        report.skipped(f"couldn't clear old installs: {e}")


def wait_installed(serial, ids, dry_run):
    """Wait for the ids still missing from the device to be installed from Obtainium; a skipped wait warns with what is missing."""
    def missing():
        have = {w[len("package:"):] for w in adb.shell(serial, "pm", "list", "packages").split()}
        return [i for i in ids if i not in have]
    try:
        todo = missing()
        if not todo:
            return
        if dry_run:
            print(ui.dim(f"🧪 Dry run: not installed yet: {', '.join(todo)}"))
        elif not android.wait_for(f"install {', '.join(todo)} from Obtainium", lambda: not missing()):
            still = ", ".join(missing())
            ui.warn(f"Not installed from the Obtainium list: {still}")
            report.skipped(f"not installed from the Obtainium list: {still}")
    except adb.AdbError as e:
        ui.warn(f"Couldn't check the Obtainium list's installs: {e}")
        report.skipped(f"couldn't check the Obtainium list's installs: {e}")
