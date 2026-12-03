# Android config apply: Obtainium installs and the mDNS name

No separate spec: the user's requests in the session are the authority.

**Goal:** `sync-roms config apply` on an Android device (1) waits until every app of the user's Obtainium list that this
device imported is installed, and (2) sets the device's name to the lowercase card name and starts the android-mdns app,
so the device answers as `<name>.local`.

## Global Constraints

- Python 3.12+ (CI runs 3.12 to 3.15). Run everything with `uv run`; never bare `python`/`pip`.
- Tests: `uv run python tools/run_tests.py` (whole suite) or `uv run python -m unittest tests.test_<module>`. Test modules import `isolate` (directly or through `helpers`) before `sync_roms`.
- Match the existing style of `obtainium.py`, `android_access.py`, `android_handheld.py`: short functions, one-line docstrings, `ui.warn`/`ui.dim`, `applied.Entry`/`applied.show`, adb errors (`adb.AdbError`) warned about, never raised out of a step.
- Use Conventional Commits (`feat(android): ...`), ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Don't touch unrelated code. Never write to storage (`/Volumes/roms`) in tests or by hand.

## Task 1: Wait for the Obtainium list's apps to be installed

Files: `src/sync_roms/obtainium.py`, `src/sync_roms/android_settings.py` (`_obtainium_import`), `tests/test_obtainium.py` (and `tests/test_android_settings.py` if `_obtainium_import` is covered there).

1. `obtainium.apply` returns the ids of the fitting entries Obtainium received (`imported()`). Leave out the entries whose `additionalSettings` JSON has `"trackOnly": true` (Obtainium never installs those: driver packs, the emulation pack; their ids are numbers, not packages). A malformed `additionalSettings` string counts as not track-only. `cleanup` gets the same list, which is fine (track-only ids are never installed packages).
2. Add `obtainium.wait_installed(serial, ids, dry_run)`:
   - Missing = the ids not in `pm list packages` (`adb.shell(serial, "pm", "list", "packages").split()`, entries `package:<id>`), in list order.
   - None missing: print nothing.
   - Dry run: `print(ui.dim(f"🧪 Dry run: not installed yet: {', '.join(missing)}"))` and return.
   - Otherwise `android.wait_for(f"install {', '.join(missing)} from Obtainium", check)` where `check` re-lists packages and is true when none is missing. When it returns False (skipped, `--yes`, no terminal), list what is still missing with `ui.warn(f"Not installed from the Obtainium list: {', '.join(still)}")` (re-checked once).
   - `adb.AdbError`: `ui.warn(f"Couldn't check the Obtainium list's installs: {e}")`.
3. In `android_settings._obtainium_import`, after `obtainium.cleanup(serial, ids, dry_run)`, call `obtainium.wait_installed(serial, ids, dry_run)` (only when `ids` is not None, like cleanup).
4. Tests: track-only entries are left out of `apply`'s ids; `wait_installed` prints nothing when all are installed, lists them on a dry run, waits with `android.wait_for` (mock it) and warns with what's still missing when it returns False; an adb error warns.

## Task 2: Device name and android-mdns

Files: new `src/sync_roms/android_mdns.py`, `src/sync_roms/android_settings.py` (`apply`), new `tests/test_android_mdns.py`.

The app: https://github.com/kelsin/android-mdns, package `io.github.kelsin.mdns`. It publishes `<name>.local`, taking the name from the global setting `device_name`, lowercased with anything outside `[a-z0-9-]` turned into `-`.

1. `android_mdns.py`:
   - `PACKAGE = "io.github.kelsin.mdns"`, `ACTIVITY = f"{PACKAGE}/.MainActivity"`, `WHERE = "android-mdns"`.
   - `host(card_name)`: the name the app publishes: `re.sub(r"[^a-z0-9-]", "-", card_name.lower())`.
   - `entries(serial, card_name)`: `[applied.Entry(WHERE, "device_name", old, card_name.lower(), False)]`, `old` from `adb.shell(serial, "settings", "get", "global", "device_name").strip()`, `None` when it reads `""` or `"null"`.
   - `apply(serial, card_name, dry_run, failed)`, in this order:
     - Installed check: `installed()` is `adb.installed_version(serial, PACKAGE) is not None`. Dry run: just `installed()`. Real run: `android.wait_for("install android-mdns (from Obtainium)", installed)`. When not installed (or the wait was skipped): `print(ui.dim(f"android-mdns isn't installed: install it from Obtainium (https://github.com/kelsin/android-mdns) to publish {host}.local"))` and return; nothing else is done (the name is set only once the app is confirmed installed).
     - Then the entries; unless a dry run, `device_name` is written when changed (`adb.shell(serial, "settings", "put", "global", "device_name", new)`); `applied.show(entries, dry_run)`.
     - Dry run: `print(ui.dim(f"🧪 Dry run: would start android-mdns ({host}.local)"))`. Real run: every run `adb.shell(serial, "am", "start", "-n", ACTIVITY)` (Android only delivers the boot broadcast to an app that was opened once, and opening it starts the responder), then `print(f"📡 Started android-mdns: {host}.local")`.
     - `adb.AdbError`: `ui.warn(f"android-mdns: {e}")` and `failed.append("android-mdns")`.
2. In `android_settings.apply`, call `android_mdns.apply(serial, target.card, dry_run, failed)` right after `_obtainium_import(...)` in both the dry-run and the real path.
3. Tests (`tests/test_android_mdns.py`, mocking `adb` and `android.wait_for`): host sanitizing (`"Odin SD"` → `odin-sd`); entries old/new and `null`; a real run waits for the app, writes `device_name` only when it differs and starts the activity; not installed (wait returns False): hint printed, no `settings put`, no `am start`; dry run: no wait, no writes, no start; an adb error warns and appends to `failed`; `android_settings.apply` calls it (one test, in the style of the existing ones in `tests/test_android_settings.py`).

## Task 3: The local CA (`config ca`) and `config push`

Files: new `src/sync_roms/local_ca.py`, `src/sync_roms/commands.py` (the `config` subparser and its dispatch), `src/sync_roms/cli.py` (`TOPICS` `config` usage line and the help text near `config syncthing-login`), `src/sync_roms/config_push.py`, `pyproject.toml`/`uv.lock` (`uv add cryptography`), new `tests/test_local_ca.py`, `tests/test_config_push.py` (extend).

A private CA that may only sign `.local` names, kept in the data folder (`store.data_dir()`), never in storage. Its certificate is installed on the machines that browse to the devices (the Mac first).

1. `uv add cryptography` (a runtime dependency).
2. `local_ca.py`:
   - `CA_CERT = "local-ca.crt"`, `CA_KEY = "local-ca.key"` in `store.data_dir()`; `DEVICE_DIR = "certs"` under it (device certs: `<host>.local.crt`, `<host>.local.key`). Keys are written mode 600, atomically (write a temp file in the same folder, `os.replace`); certificates mode 644.
   - `create()`: an EC P-256 key and a self-signed CA certificate, valid 3650 days, subject CN `sync-roms local CA`, extensions exactly: basicConstraints critical CA:TRUE pathlen 0; keyUsage critical keyCertSign + cRLSign; nameConstraints critical, permitted DNS `local`, excluded IP `0.0.0.0/0` and `::/0`; subjectKeyIdentifier. Refuses (raises) when either file already exists.
   - `load()`: `(cert, key)` objects, or `None` when the CA files aren't there.
   - `device_cert(host)`: `(cert_pem, key_pem)` bytes for `<host>.local`, from `certs/` when that cert exists, was issued by the current CA (its issuer and authority key identifier match the CA, and its signature verifies with the CA's public key) and expires more than 30 days from now; else a new EC P-256 key and certificate: subject CN `<host>.local`, SAN DNS `<host>.local`, extendedKeyUsage serverAuth, basicConstraints critical CA:FALSE, keyUsage critical digitalSignature, authorityKeyIdentifier from the CA, valid 825 days, saved to `certs/`. Raises when there is no CA.
3. `sync-roms config ca` (new action of the `config` subparser, like `syncthing-login`, no arguments: `ui.fail("`config ca` takes no arguments", 2)` otherwise):
   - No CA yet: create it and print where the two files are (`✅ Made the local CA: <path to local-ca.crt>`), plus `ui.dim` that the key never leaves this machine except through `config push`.
   - CA already there: print its path and SHA-256 fingerprint, create nothing.
   - Then, on macOS (`sys.platform == "darwin"`) with a terminal and without `--yes`: if the CA isn't trusted yet (`security verify-cert -c <crt> -p ssl` fails), ask `ui.confirm("Trust it on this Mac (adds it to your login keychain; macOS asks for your password)?", default=True)` and on yes run `security add-trusted-cert -r trustRoot -p ssl -k ~/Library/Keychains/login.keychain-db <crt>`; a failure warns. Elsewhere, or declined: print how to trust it by hand (macOS: that `security` command; any other device: install `local-ca.crt` as a CA certificate).
   - Add `ca` to the action choices, `cli.TOPICS["config"]`'s usage string, the `config` help text in `cli.py` (one line like `syncthing-login`'s), and anything `commands.second_words` / completion derives from the choices (check how `syncthing-login` is listed and mirror it exactly).
4. `config_push.py`: when this machine has the CA (both files), `push` also sends `local-ca.crt` (mode 644) and `local-ca.key` (mode 600) into the device's data folder, in the same tar and the same `send` (a device's own differing CA is replaced; a device CA is never removed when this machine has none). The change lines say `added local CA` / `changed local CA` (by comparing the device's `local-ca.crt` bytes, fetched in `fetch` like `settings.json`), never key contents. Device certs (`certs/`) are not sent.
5. Tests: `create` makes a CA whose name constraints are exactly the above, refuses to overwrite, writes the key mode 600; `device_cert` signs a cert that verifies against the CA, reuses a valid saved one, renews one near expiry or from another CA; a cert for `www.google.com` signed with the CA's key fails a name-constraint check (use `cryptography.x509.verification.PolicyBuilder` with the CA as the store and a `DNSName` subject, or skip this one test if that API isn't available on the installed cryptography version, saying so); `config ca` creates once and reports the fingerprint the second time (no `security` calls in tests: patch `sys.platform` or `subprocess.run`); `config push` sends and reports the CA, and doesn't when this machine has none. Tests must not touch the real data folder (`isolate` handles that).

## Task 4: Syncthing-Fork's GUI certificate

Files: `src/sync_roms/android_syncthing.py`, `src/sync_roms/android_settings.py` (only if the call site changes), `tests/test_android_syncthing.py` (extend).

Syncthing-Fork (recent versions) has a Custom certificate screen in its settings that takes a certificate file and a key file (PEM) and replaces its self-signed GUI certificate; config apply can't install it itself (app-private storage), so it hands the files over and waits.

1. A step, run by `android_syncthing.apply` (so only while `spruce_syncthing.enabled()` and Syncthing-Fork is installed), after the access part and independent of `syncthing_server`/`syncthing_gui`, given the card name (add a `card_name` parameter to `apply` and pass `target.card` from `android_settings.apply`):
   - No CA (`local_ca.load()` is None): `print(ui.dim("No local CA: run `sync-roms config ca` to give Syncthing-Fork's web UI a trusted certificate"))` and skip.
   - Host: `android_mdns.host(card_name)`; cert: `local_ca.device_cert(host)`.
   - What Fork serves: read the GUI port from the export (`read_export`; reuse the export wait/reading already in `_folder_part`, don't duplicate it: factor the "export → (key, port)" part so both use it) and `adb.forward` it; the served certificate is `ssl.get_server_certificate(("127.0.0.1", port))` (PEM), compared with ours by DER bytes. Fork not answering (`_up` false after the existing launch attempt): warn like `DOWN` and skip.
   - Entry: `applied.Entry(WHERE, "gui certificate", "<host>.local" if same else "self-signed or other", "<host>.local", False)`.
   - Same: nothing to do. Dry run: show the entry only.
   - Different, real run: `adb.push` the two files to `/storage/emulated/0/Download/<host>.local.crt` and `/storage/emulated/0/Download/<host>.local.key`, then `android.wait_for(f"in Syncthing-Fork's settings, open Custom certificate, pick Download/{host}.local.crt and Download/{host}.local.key, and apply", check)` where `check` re-reads the served certificate (connection errors count as not yet: Fork restarts while applying). Whether it matched or the wait was skipped, remove both files from Download afterwards (`adb.shell(serial, "rm", "-f", ...)`, `check=False`) so the key doesn't stay in shared storage. Skipped: `ui.warn` that the web UI keeps its old certificate.
   - Errors: `adb.AdbError` and `OSError` warn and count in `failed` like the rest of `apply`; `ssl.SSLError` reading the served cert counts as "not ours".
2. Tests: no CA → hint and nothing pushed; served cert equals ours → no push; differs → push both, wait, files removed after; wait skipped → warning and files removed; dry run → nothing pushed. Mock adb, `ssl.get_server_certificate` and `android.wait_for`; use a CA made with `local_ca` in the isolated data folder.

## Task 5: Docs

Files: `CLAUDE.md`, `wiki/Commands.md` (and any wiki page/table `tests/test_wiki.py` requires for a new `config` action).

- `CLAUDE.md`:
  - "Personal data": add `local-ca.crt` / `local-ca.key` (mode 600) — the local CA `config ca` makes (name constraints: DNS `.local` only, no IPs), never in storage, copied by `config push` — and `certs/<host>.local.crt|key`, the device certificates `config apply` signs with it (renewed within 30 days of expiry or when the CA changes).
  - The `config push` sentence in `settings.json`'s bullet: it also copies the local CA.
  - The long `config apply [CARD]` bullet: after the Obtainium list sentence (ending with the `obtainium.cleanup` offer), add that `obtainium.wait_installed` then waits (`android.wait_for`) for the list's imported, non-track-only apps that aren't installed, listing them on a dry run and warning with those still missing when skipped; that `android_mdns.py` waits for android-mdns (`io.github.kelsin.mdns`), then sets the global `device_name` to the lowercase card name and starts its `MainActivity` every run so the device answers as `<host>.local` (`android_mdns.host`: anything outside `[a-z0-9-]` becomes `-`); and, in the Syncthing-Fork part, that with a local CA it compares the GUI's served certificate with the device's (`local_ca.device_cert(host)`) and, when it differs, pushes the pair to `Download/`, waits for it to be picked in Fork's Custom certificate screen and removes the files.
- `wiki/Commands.md`: `config ca` (what it makes, that the key stays on this machine and goes only to devices through `config push`, trusting it on the Mac); in the `config apply` Android part, in plain words: it waits until the apps imported from the Obtainium list are installed (Enter checks again, `s` skips); it names the device after the card (lowercase) and starts android-mdns (https://github.com/kelsin/android-mdns, from Obtainium) so the device answers as `<card name>.local`; and with the local CA it gives Syncthing-Fork's web UI a certificate for that name (pick the two files in Fork's Custom certificate screen when asked), so the Mac opens `https://<card name>.local:8384` without a warning once the CA is trusted there. `config push`: it also copies the local CA.
- Keep `uv run python -m unittest tests.test_wiki` passing.
