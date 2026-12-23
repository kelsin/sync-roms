"""Sets up Syncthing-Fork on an Android device over adb: its access, battery exemption, and the server and folders through its REST API."""
import base64
import io
import json
import os
import re
import ssl
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib
import xml.etree.ElementTree as ET

from . import adb, android, android_access, applied, local_ca, onepassword, report, spruce_syncthing, store, ui

PACKAGE = "com.github.catfriend1.syncthingfork"
EXPORT = "/storage/emulated/0/backups/syncthing/config.zip"
WHERE = "Syncthing-Fork"
NO_EXPORT = ("Syncthing-Fork has no export at /storage/emulated/0/backups/syncthing/config.zip: export its settings "
             "(Settings > Import and Export > Export, no backup password) so config apply can set {what}")
DOWN = "Syncthing-Fork isn't running (its run conditions may keep it stopped); {not_set}"
ENCRYPTED = "is encrypted (export it without a backup password)"
PATHS = {"saves": android.DEFAULT_SAVES, "states": android.DEFAULT_STATES}


def _names(srv, login, cert):
    return (["server", "folders"] if srv else []) + (["GUI login"] if login else []) + (["GUI certificate"] if cert else [])


def skipped(srv, login, cert=False):
    """What a REST step sets: the server and folders, the GUI login, the GUI certificate, or several."""
    names = _names(srv, login, cert)
    return "the " + (", ".join(names[:-1]) + " and " if len(names) > 1 else "") + names[-1]


def not_set(srv, login, cert=False):
    """`<what> isn't set` / `aren't set` for skipped(srv, login, cert)."""
    return f"{skipped(srv, login, cert)} {'isn' if len(_names(srv, login, cert)) == 1 else 'aren'}'t set"


def read_export(data):
    """(API key, GUI port) from a Syncthing-Fork config export, or why it can't be used."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = next((i for i in z.infolist() if i.filename == "config.xml"), None)
            if info is None:
                return "has no config.xml"
            if info.flag_bits & 0x1:
                return ENCRYPTED
            try:
                raw = z.read(info)
            except (RuntimeError, NotImplementedError):
                return ENCRYPTED
    except (zipfile.BadZipFile, zlib.error):
        return "isn't a zip"
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return "has a config.xml that can't be parsed"
    key = (root.findtext("gui/apikey") or "").strip()
    if not key:
        return "has no API key"
    match = re.search(r":(\d+)$", (root.findtext("gui/address") or "").strip())
    return key, int(match.group(1)) if match else 8384


def _unusable(data):
    """Why a config export can't be patched and imported, None when it can. A half-made one can be a valid zip lacking entries."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return "isn't a zip"
    with z:
        if any(i.flag_bits & 0x1 for i in z.infolist()):
            return ENCRYPTED
        try:
            if z.testzip() is not None:
                return "is damaged"
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError):
            return "is damaged"
        found = read_export(data)
        if isinstance(found, str):
            return found
        return next((f"has no {name}" for name in ("key.pem", "cert.pem", "sharedpreferences.dat") if name not in z.namelist()), None)


def _https_cert(data):
    """The export's https-cert.pem, None when it has none or it can't be read."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return z.read("https-cert.pem")
    except (KeyError, RuntimeError, NotImplementedError, EOFError, zipfile.BadZipFile, zlib.error):
        return None


def _holds(bundle, pem):
    """Whether `bundle`, under either label, has the certificate `pem`."""
    der = ssl.PEM_cert_to_DER_cert(pem.decode())
    return any(base64.b64decode(body) == der for body in re.findall(rb"-----BEGIN [^-]*CERTIFICATE-----(.*?)-----END", bundle, re.S))


def patch_export(data, cert, key):
    """The export `data` with `https-cert.pem` and `https-key.pem` replaced (added when missing), or why it can't be used."""
    why = _unusable(data)
    if why:
        return why
    pair = {"https-cert.pem": cert, "https-key.pem": key}
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
        for info in old.infolist():
            if info.filename not in pair:
                new.writestr(info, old.read(info))
        for name, content in pair.items():
            new.writestr(name, content)
    return out.getvalue()


def wanted_ignores(role):
    """The ignore patterns the Android folder `role` gets (`android.folders` `ignore`), [] for any other."""
    return list(spruce_syncthing.data()["android"]["folders"].get(role, {}).get("ignore", []))


def _wanted_folder():
    """The REST fields every shared folder gets (ignore permissions, no conflict files, simple versioning)."""
    ignore, conflicts, kind, keep = spruce_syncthing.folder_settings()
    return {"ignorePerms": ignore, "maxConflicts": conflicts,
            "versioning": {"type": kind, "params": {"keep": str(keep)}, "cleanupIntervalS": 3600, "fsPath": "", "fsType": "basic"}}


def _settings_entries(folder_id, found, where=WHERE):
    """Entries for the three folder settings, `found` being the folder's current config (None: not there yet)."""
    wanted = _wanted_folder()
    kind, keep = wanted["versioning"]["type"], wanted["versioning"]["params"]["keep"]
    old = (found or {}).get("versioning") or {}
    old_versioning = spruce_syncthing.versioning_text(old["type"], (old.get("params") or {}).get("keep")) if old.get("type") else None
    return [applied.Entry(where, f"folder {folder_id} ignorePerms", None if found is None else str(found.get("ignorePerms", False)).lower(),
                          str(wanted["ignorePerms"]).lower(), False),
            applied.Entry(where, f"folder {folder_id} maxConflicts", None if found is None else str(found.get("maxConflicts")),
                          str(wanted["maxConflicts"]), False),
            applied.Entry(where, f"folder {folder_id} versioning", old_versioning, spruce_syncthing.versioning_text(kind, keep), False)]


def _settings_differ(found):
    wanted = _wanted_folder()
    old = found.get("versioning") or {}
    return (found.get("ignorePerms") != wanted["ignorePerms"] or found.get("maxConflicts") != wanted["maxConflicts"]
            or old.get("type") != wanted["versioning"]["type"]
            or (old.get("params") or {}).get("keep") != wanted["versioning"]["params"]["keep"])


def _ignore_part(folder_id, role, current, where):
    """(entry, calls) putting the role's wanted ignore patterns, in their order, after the folder's other lines.

    The first matching pattern wins, so unless `current` already ends with the wanted block, the device's other lines
    come first and the wanted ones follow in order (a device `*` ahead of a wanted `!` pattern would swallow it)."""
    wanted = wanted_ignores(role)
    missing = [w for w in wanted if w not in current]
    ordered = current[-len(wanted):] == wanted if wanted else True
    entry = applied.Entry(where, f"folder {folder_id} ignores", ", ".join(w for w in wanted if w in current) or None,
                          ", ".join(wanted), False)
    calls = [("POST", f"/rest/db/ignores?folder={folder_id}", {"ignore": [c for c in current if c not in wanted] + wanted})] if missing or not ordered else []
    return entry, calls


def plan(config, srv, defaults_device, defaults_folder, paths=None, where=WHERE, mod_time_window=None, ignores=None):
    """(entries, REST calls (method, path, body), warnings) to add the server and its folders to `config`.

    `paths` is {role: path} (Android's saves and states by default); `mod_time_window` sets modTimeWindowS on the folders;
    `ignores` is {folder id: its current ignore lines} for existing folders, to which a role's wanted ignores are added."""
    server = srv["id"]
    entries, calls, warnings = [], [], []
    known = any(d["deviceID"].upper() == server for d in config.get("devices", []))
    entries.append(applied.Entry(where, "device server", server if known else None, server, False))
    if not known:
        calls.append(("PUT", f"/rest/config/devices/{server}",
                      {**defaults_device, "deviceID": server, "name": "server", "addresses": [srv["address"]]}))
    folders = config.get("folders", [])
    ignores = ignores or {}
    for role, folder_id, label, _ in srv["folders"]:
        path = (paths or PATHS)[role]
        want = f"{path}, shared with the server"
        found = next((f for f in folders if f["id"] == folder_id), None)
        if found is not None:
            if found["path"].rstrip("/") != path:
                warnings.append(f"{where} folder {folder_id} is at {found['path']}, not {path}; left as it is")
            else:
                shared = any(d["deviceID"].upper() == server for d in found.get("devices", []))
                entries.append(applied.Entry(where, f"folder {folder_id}", want if shared else f"{path}, not shared with the server", want, False))
                entries.append(applied.Entry(where, f"folder {folder_id} label", found.get("label"), label, False))
                entries += _settings_entries(folder_id, found, where)
                window = mod_time_window is not None and found.get("modTimeWindowS") != mod_time_window
                if mod_time_window is not None:
                    entries.append(applied.Entry(where, f"folder {folder_id} modTimeWindowS", None if found.get("modTimeWindowS") is None else str(found["modTimeWindowS"]),
                                                 str(mod_time_window), False))
                if not shared or window or found.get("label") != label or _settings_differ(found):
                    devices = found.get("devices", []) + ([] if shared else [{"deviceID": server}])
                    extra = {} if mod_time_window is None else {"modTimeWindowS": mod_time_window}
                    calls.append(("PUT", f"/rest/config/folders/{folder_id}",
                                  {**found, **_wanted_folder(), **extra, "label": label, "devices": devices}))
                if wanted_ignores(role) and folder_id in ignores:
                    entry, ignore_calls = _ignore_part(folder_id, role, ignores[folder_id], where)
                    entries.append(entry)
                    calls += ignore_calls
                    if found.get("paused"):  # left paused by a run that failed before unpausing it
                        entries.append(applied.Entry(where, f"folder {folder_id} paused", "true", "false", False))
                        calls.append(("PATCH", f"/rest/config/folders/{folder_id}", {"paused": False}))
            continue
        other = next((f for f in folders if f["path"].rstrip("/") == path), None)
        if other is not None:
            warnings.append(f"{where} folder {other['id']} is already at {path}, so {folder_id} isn't added there; left as it is")
            continue
        entries.append(applied.Entry(where, f"folder {folder_id}", None, want, False))
        entries.append(applied.Entry(where, f"folder {folder_id} label", None, label, False))
        entries += _settings_entries(folder_id, None, where)
        if mod_time_window is not None:
            entries.append(applied.Entry(where, f"folder {folder_id} modTimeWindowS", None, str(mod_time_window), False))
        hold = bool(wanted_ignores(role))  # created paused so no scan runs before its ignores are in place
        calls.append(("PUT", f"/rest/config/folders/{folder_id}",
                      {**defaults_folder, "id": folder_id, "label": label, "path": path, "type": "sendreceive",
                       **_wanted_folder(), **({} if mod_time_window is None else {"modTimeWindowS": mod_time_window}),
                       **({"paused": True} if hold else {}), "devices": [{"deviceID": server}]}))
        if hold:
            entry, ignore_calls = _ignore_part(folder_id, role, [], where)
            entries.append(entry)
            calls += ignore_calls + [("PATCH", f"/rest/config/folders/{folder_id}", {"paused": False})]
    return entries, calls, warnings


def _api(port, key, method, path, body=None, scheme="https"):
    """The JSON answer of a Syncthing REST API on 127.0.0.1:port, None when empty."""
    request = urllib.request.Request(f"{scheme}://127.0.0.1:{port}{path}", method=method, headers={"X-API-Key": key},
                                     data=None if body is None else json.dumps(body).encode())
    if body is not None:
        request.add_header("Content-Type", "application/json")
    kwargs = {"context": ssl._create_unverified_context()} if scheme == "https" else {}
    with urllib.request.urlopen(request, timeout=10, **kwargs) as response:
        raw = response.read()
    return json.loads(raw) if raw.strip() else None


def _up(port, key, scheme="https"):
    """Whether the health check answers within 15 seconds."""
    deadline = time.monotonic() + 15
    while True:
        try:
            _api(port, key, "GET", "/rest/noauth/health", scheme=scheme)
            return True
        except OSError:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(1)


def gui_plan(gui, login, where=WHERE):
    """(entries, REST calls) to set the GUI login, `gui` being GET /rest/config/gui's answer. The password is never in an entry."""
    user, stored = gui.get("user"), gui.get("password")
    differs = spruce_syncthing.login_differs(login, user, stored)
    new = stored if not spruce_syncthing.login_differs(login, login[0], stored) else "(new)"  # the stored hash when it matches the login, else "(new)"
    entries = [applied.Entry(where, "gui user", user, login[0], False),
               applied.Entry(where, "gui password", stored, new, True)]
    return entries, [("PATCH", "/rest/config/gui", {"user": login[0], "password": login[1]})] if differs else []


def configure(port, key, srv, paths, dry_run, scheme="https", where=WHERE, mod_time_window=None, wait=True, login=None):
    """entries for the server and folders and the GUI `login` (their REST calls sent unless a dry run), or None with a warning
    when the API can't be used. `srv` None plans no server or folders.

    `wait` False skips the wait for the health check (the caller already did it)."""
    if wait and not _up(port, key, scheme):
        down = DOWN.format(not_set=not_set(srv, login))
        if dry_run:
            print(ui.dim(down))
        else:
            ui.warn(down)
        return None
    try:
        if srv:
            config = _api(port, key, "GET", "/rest/config", scheme=scheme)
            device = _api(port, key, "GET", "/rest/config/defaults/device", scheme=scheme)
            default = _api(port, key, "GET", "/rest/config/defaults/folder", scheme=scheme)
        gui = _api(port, key, "GET", "/rest/config/gui", scheme=scheme) if login else None
    except urllib.error.HTTPError as e:
        if e.code != 403:
            raise
        message = (f"{where} refused the export's API key: export its settings again" if where == WHERE
                   else f"{where} refused the API key")
        ui.warn(message)
        report.skipped(message)
        return None
    ignores = {}
    if srv:
        for role, folder_id, _, _ in srv["folders"]:
            found = next((f for f in config.get("folders", []) if f["id"] == folder_id), None)
            if wanted_ignores(role) and found is not None and found["path"].rstrip("/") == (paths or PATHS)[role]:
                try:
                    ignores[folder_id] = (_api(port, key, "GET", f"/rest/db/ignores?folder={folder_id}", scheme=scheme) or {}).get("ignore") or []
                except urllib.error.HTTPError as e:
                    ui.warn(f"{where} folder {folder_id}'s ignore patterns can't be read ({e}); left as they are")
    entries, calls, warnings = (plan(config, srv, device, default, paths, where, mod_time_window, ignores)
                                if srv else ([], [], []))
    if login:
        gui_entries, gui_calls = gui_plan(gui, login, where)
        entries, calls = entries + gui_entries, calls + gui_calls
    for warning in warnings:
        ui.warn(warning)
    if not dry_run:
        for method, path, body in calls:
            _api(port, key, method, path, body, scheme=scheme)
    return entries


def _export(serial, dry_run, skipped_what, not_set_text):
    """(API key, GUI port, its https-cert.pem or None) of Syncthing-Fork's config export, or None with a warning. A missing
    export is waited for (android.wait_for) unless a dry run."""
    def exported():
        return adb.is_file(serial, EXPORT)
    if not (exported() if dry_run else android.wait_for(
            "export Syncthing-Fork's settings (Settings > Import and Export > Export, no backup password)", exported)):
        ui.warn(NO_EXPORT.format(what=skipped_what))
        report.skipped(f"no export: {not_set_text}")
        return None
    data = adb.exec_out(serial, "cat", EXPORT)
    found = read_export(data)
    if isinstance(found, str):
        ui.warn(f"Syncthing-Fork's export {found}; {not_set_text}")
        report.skipped(f"its export {found}; {not_set_text}")
        return None
    return (*found, _https_cert(data))


def _reachable(serial, port, key, dry_run, not_set_text):
    """Whether Fork's web UI answers on the forwarded port, launching Fork once unless a dry run; warns when it doesn't."""
    if _up(port, key):
        return True
    if not dry_run:
        adb.shell(serial, "monkey", "-p", PACKAGE, "-c", "android.intent.category.LAUNCHER", "1")
    if dry_run or not _up(port, key):
        down = DOWN.format(not_set=not_set_text)
        if dry_run:
            print(ui.dim(down))
        else:
            ui.warn(down)
        report.skipped(down)
        return False
    return True


def _rest_part(serial, srv, login, cert, dry_run, folders=None):
    """entries for the server and folders, the GUI `login` (their REST calls sent unless a dry run) and the GUI certificate
    (`cert`: (host, DER, Fork's bundle) or None), over one read of Fork's export and one forwarded port; [] with a warning when Fork can't
    be reached. A missing export is waited for (android.wait_for) unless a dry run."""
    found = _export(serial, dry_run, skipped(srv, login, cert), not_set(srv, login, cert))
    if not found:
        return []
    key, remote, https_cert = found
    port = adb.forward(serial, remote)
    try:
        if not _reachable(serial, port, key, dry_run, not_set(srv, login, cert)):
            return []
        entries = _folder_part(port, key, srv, dry_run, folders, login) if srv or login else []
        return entries + (_cert_part(serial, port, key, https_cert, *cert, dry_run) if cert else [])
    finally:
        adb.forward_remove(serial, port)


def _folder_part(port, key, srv, dry_run, folders=None, login=None):
    """entries for the server and folders and the GUI `login` (their REST calls sent unless a dry run).

    `folders` is {Android folder key: device path or None}: each with a path and a folder id in `srv` is shared too."""
    paths = None
    if srv:
        android_folders = spruce_syncthing.data()["android"]["folders"]
        extra = [(role, srv[role], android_folders[role]["label"], None) for role, path in (folders or {}).items()
                 if path and srv.get(role)]
        if extra:
            srv = {**srv, "folders": srv["folders"] + extra}
            paths = {**PATHS, **{role: folders[role] for role, *_ in extra}}
    return configure(port, key, srv, paths, dry_run, wait=False, login=login) or []


def _served(port):
    """DER of the certificate Fork's web UI serves, None when it can't be read as TLS."""
    try:
        return ssl.PEM_cert_to_DER_cert(ssl.get_server_certificate(("127.0.0.1", port), timeout=10))
    except ssl.SSLError:
        return None


def _serves(port, ours):
    """Whether Fork serves `ours` now (it restarts while applying, so an error counts as not yet)."""
    try:
        return _served(port) == ours
    except OSError:
        return False


def _stat(serial):
    """The export's modification time and size; AdbError when it can't be read (Fork deletes it before writing a new one)."""
    return adb.shell(serial, "stat", "-c", "%Y %s", EXPORT).strip()


def _hand_over(serial, host, port, api_key):
    """Wait for a new export, put the certificate and key of `<host>.local` in it (a new pair when it already holds the saved
    certificate in another layout, so the import shows in what Fork serves), push it over the export and wait until Fork serves
    the certificate after the user imports it. An export from before this run's REST calls would undo them, so only a newer one
    is patched, once it is whole: Fork restarts Syncthing only after writing it. False when a wait is skipped."""
    before = _stat(serial)
    export = {}
    with tempfile.TemporaryDirectory() as tmp:
        local = os.path.join(tmp, "config.zip")

        def fresh():
            try:
                now = _stat(serial)
                if now == before or not _up(port, api_key):
                    return False
                adb.pull(serial, EXPORT, local)
                if _stat(serial) != now:
                    return False
                with open(local, "rb") as f:
                    export["data"] = f.read()
            except (adb.AdbError, OSError):
                return False
            why = _unusable(export["data"])
            if why:
                ui.warn(f"Syncthing-Fork's new export {why}")
            return not why
        if not android.wait_for("export Syncthing-Fork's settings again (Settings > Import and Export > Export Configuration, no "
                                "backup password): importing an older export would undo newer settings", fresh):
            return False
        pem, cert_key, _, _ = local_ca.ensure_device_cert(host)
        old = _https_cert(export["data"])
        if old and old != local_ca.fork_bundle(pem) and _holds(old, pem):
            pem, cert_key, _, _ = local_ca.ensure_device_cert(host, renew=True)
        with open(local, "wb") as f:
            f.write(patch_export(export["data"], local_ca.fork_bundle(pem), cert_key))
        adb.push(serial, local, EXPORT)
    ours = ssl.PEM_cert_to_DER_cert(pem.decode())
    return android.wait_for("import them back right away (Settings > Import and Export > Import Configuration): this sets the "
                            "web UI's certificate", lambda: _serves(port, ours))


def _cert_wanted(card_name, dry_run, failed):
    """(host, DER of `<host>.local`'s certificate from the local CA, Fork's https-cert.pem for it), or None: a card name that leaves no host (warned), a dry
    run with no saved certificate (said), or a local CA that can't be used (warned and counted in `failed`)."""
    host = local_ca.usable_host(card_name)
    if host is None:
        return None
    try:
        if dry_run:
            pem = local_ca.saved_device_cert(host)
            if pem is None or not os.path.exists(local_ca.ca_cert_path()):
                print(ui.dim(f"🧪 Dry run: would make a certificate for {host}.local"))
                return None
        else:
            pem, _, _, ca_made = local_ca.ensure_device_cert(host)
            onepassword.add_websites([host])
            if ca_made:
                print(local_ca.made_ca_hint())
        return host, ssl.PEM_cert_to_DER_cert(pem.decode()), local_ca.fork_bundle(pem)
    except (RuntimeError, ValueError, OSError) as e:
        ui.warn(f"Syncthing-Fork's GUI certificate isn't set: the local CA or certificate in {store.data_dir()} can't be used ({e})")
        failed.append("Syncthing-Fork")
        return None


def _cert_part(serial, port, key, https_cert, host, ours, bundle, dry_run):
    """entries for Fork's web UI certificate: `<host>.local` from the local CA, imported by hand when Fork serves another or its
    export's `https_cert` isn't `bundle`."""
    fqdn = f"{host}.local"
    if not _up(port, key):  # back up after a GUI change the REST step made
        ui.warn(DOWN.format(not_set="the GUI certificate isn't set"))
        report.skipped(DOWN.format(not_set="the GUI certificate isn't set"))
        return []
    serves = _serves(port, ours)
    right = serves and https_cert == bundle
    old = fqdn if right else f"{fqdn}, old layout" if serves else "another certificate"
    if not (right or dry_run or _hand_over(serial, host, port, key)):
        message = f"Syncthing-Fork's web UI certificate for {fqdn} isn't set"
        ui.warn(message)
        report.skipped(message)
        return []
    return [applied.Entry(WHERE, "gui certificate", old, fqdn, False)]


def apply(serial, dry_run, failed, folders=None, card_name=None):
    """Give Syncthing-Fork its access and, from its config export, the server and folders; trouble is warned about, adb and REST errors counted in `failed`.

    `folders` is {Android folder key: device path or None} (`ps2`, `n64`, the PSP, 3DS and NDS keys); a key is shared when it has a path
    and `syncthing_server` gives it an id. With `card_name`, also the web UI's certificate from the local CA."""
    if not spruce_syncthing.enabled(card_name):
        report.skipped("Syncthing is off")
        return
    try:
        def installed():
            return f"package:{PACKAGE}" in adb.shell(serial, "pm", "list", "packages").split()
        if not (installed() if dry_run else android.wait_for("install Syncthing-Fork (from Obtainium)", installed)):
            message = ("Syncthing-Fork isn't installed: install it from Obtainium, or put its APK in os/android/APKs/ "
                       "(config apply installs it)")
            print(ui.dim(message))
            report.skipped(message)
            return
        access = android_access.entries(serial, PACKAGE, WHERE)
        if not dry_run:
            android_access.apply(serial, access)
            applied.show([e for e, _ in access], False)
        srv, login = spruce_syncthing.server(), spruce_syncthing.gui_login()
        cert = _cert_wanted(card_name, dry_run, failed) if card_name else None
        entries = _rest_part(serial, srv, login, cert, dry_run, folders) if srv or login or cert else []
        applied.show(([e for e, _ in access] if dry_run else []) + entries, dry_run)
        if not dry_run and any(e.key in ("gui user", "gui password") and applied.changed(e) for e in entries):
            print(ui.yellow("Syncthing-Fork's Web GUI screen now asks for your syncthing_gui login"))
    except (adb.AdbError, OSError, ValueError) as e:
        ui.warn(f"Syncthing-Fork: {e}")
        failed.append("Syncthing-Fork")
