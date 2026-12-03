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

## Task 3: The local CA and device certificates (`config ca`, `config cert`, `config push`)

Files: new `src/sync_roms/local_ca.py`, `src/sync_roms/commands.py` (the `config` subparser and its dispatch), `src/sync_roms/cli.py` (`TOPICS` `config` usage line and the `config` help text), `src/sync_roms/config_push.py`, `pyproject.toml`/`uv.lock` (`uv add cryptography`), new `tests/test_local_ca.py`, `tests/test_config_push.py` (extend), plus whatever test checks the `config` actions/help (find how `syncthing-login` is registered everywhere and mirror it exactly).

A private CA that may only sign `.local` names, kept in the data folder (`store.data_dir()`), never in storage. Its certificate is installed on the machines that browse to the devices (the Mac first). Both commands are no-ops when their work is already done.

1. `uv add cryptography` (a runtime dependency).
2. `local_ca.py`:
   - `CA_CERT = "local-ca.crt"`, `CA_KEY = "local-ca.key"` in `store.data_dir()`; device certs in `certs/` under it as `<host>.local.crt` and `<host>.local.key`. Keys are written mode 600, atomically (temp file in the same folder, `os.replace`); certificates mode 644.
   - `load()`: `(cert, key)` objects, or `None` when the CA files aren't there.
   - `ensure_ca()`: `(cert, key, made)`: loads the CA, or makes it (`made` True): an EC P-256 key and a self-signed certificate valid 3650 days, subject CN `sync-roms local CA`, extensions exactly: basicConstraints critical CA:TRUE pathlen 0; keyUsage critical keyCertSign + cRLSign; nameConstraints critical, permitted DNS `local`, excluded IP `0.0.0.0/0` and `::/0`; subjectKeyIdentifier. When only one of the two files exists, raise (never overwrite half a CA).
   - `card_host(card_name)`: the mDNS name a card's device answers to, without `.local`: for a `spruce` layout card (`store.saved_card(card_name).get("layout") == "spruce"`), spruceOS's own normalization (lowercase, spaces to `-`, keep only `[a-z0-9-]`, strip leading/trailing `-`, cut to 63 characters, strip trailing `-` again); otherwise `android_mdns.host(card_name)`.
   - `ensure_device_cert(host)`: `(cert_pem, key_pem, made)` for `<host>.local`, making the CA first when there is none (`ensure_ca`). Reuses `certs/<host>.local.crt|key` when the cert was issued by the current CA (its signature verifies with the CA's public key and its issuer equals the CA's subject) and expires more than 30 days from now; else (`made` True) a new EC P-256 key and certificate: subject CN `<host>.local`, SAN DNS `<host>.local`, extendedKeyUsage serverAuth, basicConstraints critical CA:FALSE, keyUsage critical digitalSignature, authorityKeyIdentifier from the CA, valid 825 days, saved to `certs/`.
   - `made_ca_hint()`: the line printed whenever a command made the CA implicitly: `ui.yellow("Made the local CA: run `sync-roms config ca` to trust it on this Mac")` (callers print it when `ensure_ca`/`ensure_device_cert` made the CA).
3. `sync-roms config ca` (new action of the `config` subparser, no arguments, else `ui.fail("`config ca` takes no arguments", 2)`):
   - `ensure_ca()`; print `✅ Made the local CA: <crt path>` when made, else `Local CA: <crt path>` and its SHA-256 fingerprint (colon-separated hex). Then `ui.dim` that the key never leaves this machine except through `config push`.
   - On macOS (`sys.platform == "darwin"`), with a terminal and without `--yes`: when `security verify-cert -c <crt> -p ssl` fails (not trusted yet), `ui.confirm("Trust it on this Mac (adds it to your login keychain; macOS asks for your password)?", default=True)`, and on yes `security add-trusted-cert -r trustRoot -p ssl -k ~/Library/Keychains/login.keychain-db <crt>`; a failure warns. Already trusted: say so. Elsewhere, without a terminal, or declined: print how to trust it by hand (that `security` command on macOS; on any other device, install `local-ca.crt` as a CA certificate). Firefox keeps its own list: one `ui.dim` line saying to import it there too.
4. `sync-roms config cert CARD` (new action, exactly one argument, a card name from `cards.json`, else `ui.fail` with exit 2 naming the usage): `host = card_host(CARD)`, `ensure_device_cert(host)`, print `✅ Made a certificate for <host>.local: <crt path>` or `Certificate for <host>.local: <crt path> (valid until <YYYY-MM-DD>)`; print `made_ca_hint()` when the CA was made.
5. Add `ca` and `cert` to the action choices, to `cli.TOPICS["config"]`'s usage string (`ca|cert CARD`), to the `config` help text in `cli.py` (one line each, like `syncthing-login`'s), and wherever `syncthing-login` is listed for completion/second words.
6. `config_push.py`: when this machine has the CA (both files), `push` also sends `local-ca.crt` (mode 644) and `local-ca.key` (mode 600) into the device's data folder in the same tar and `send` (a device's own differing CA is replaced; a device CA is never removed when this machine has none). The change lines say `added local CA` / `changed local CA` (comparing the device's `local-ca.crt`, fetched in `fetch` like `settings.json`); never key contents. `certs/` is not sent.
7. Tests: `ensure_ca` makes a CA whose name constraints are exactly the above, writes the key mode 600, is a no-op the second time, refuses half a CA; `ensure_device_cert` makes the CA when missing, signs a cert that verifies against the CA, reuses a valid saved one (`made` False), renews one expiring within 30 days or signed by another CA; a `www.google.com` cert signed with the CA's key fails verification with `cryptography.x509.verification.PolicyBuilder` (CA as the store, `DNSName` subject) while `pocketnova.local` passes (skip just that test, saying why, if the API isn't there); `card_host` for spruce and Android cards (`"Odin SD"` → `odin-sd` both ways; `"RG35XX+"` → spruce `rg35xx`, Android `rg35xx-`); `config ca` / `config cert` create once and are no-ops after (no real `security` calls: patch `sys.platform` or `subprocess.run`); `config push` sends and reports the CA, and doesn't when this machine has none.

## Task 4: Syncthing-Fork's web UI certificate on Android (`config apply`)

Files: `src/sync_roms/android_syncthing.py`, `src/sync_roms/android_settings.py` (call site), `tests/test_android_syncthing.py` (extend).

Syncthing-Fork has a Custom certificate screen in its settings that takes a certificate file and a key file (PEM) and replaces its self-signed web UI certificate. config apply can't install it itself (Fork's files are app-private), so it hands the files over and waits. Whether it must is known each run by comparing what Fork serves with the device's certificate.

1. A step run by `android_syncthing.apply` (so only while `spruce_syncthing.enabled()` and Fork is installed), after the access part and independent of `syncthing_server`/`syncthing_gui`, given the card name (add a `card_name` parameter to `apply`; pass `target.card` from `android_settings.apply`):
   - `host = local_ca.card_host(card_name)`; `cert_pem, key_pem, made = local_ca.ensure_device_cert(host)` — not on a dry run, which only says `🧪 Dry run: would make a certificate for <host>.local` when none is saved yet; print `local_ca.made_ca_hint()` when the CA was made.
   - What Fork serves: read the GUI port from the export (factor the "wait for/read the export → (key, port)" part of `_folder_part` so both use it; don't duplicate it), `adb.forward` it, read `ssl.get_server_certificate(("127.0.0.1", port))` and compare with ours by DER bytes. Fork not answering (after the existing launch attempt): warn like `DOWN` and skip.
   - Entry: `applied.Entry(WHERE, "gui certificate", f"{host}.local" if same else "another certificate", f"{host}.local", False)`.
   - Same: nothing else. Dry run: show the entry only.
   - Different, real run: `adb.push` the pair to `/storage/emulated/0/Download/<host>.local.crt` and `/storage/emulated/0/Download/<host>.local.key`, then `android.wait_for(f"in Syncthing-Fork's settings, open Custom certificate, pick Download/{host}.local.crt and Download/{host}.local.key, and apply", check)`, `check` re-reading the served certificate (connection or SSL errors count as not yet: Fork restarts while applying). Matched or skipped, remove both files afterwards (`adb.shell(serial, "rm", "-f", ...)`, `check=False`), so the key doesn't stay in shared storage. Skipped: `ui.warn` that Fork's web UI keeps its old certificate.
   - Errors: `adb.AdbError` and `OSError` warn and count in `failed` like the rest of `apply`; an `ssl.SSLError` reading the served cert counts as "not ours".
2. Tests: served cert equals ours → no push; differs → push both, wait, files removed after; wait skipped → warning and files removed; dry run → nothing made or pushed; no CA yet → it is made and the hint printed. Mock adb, `ssl.get_server_certificate` and `android.wait_for`; use the isolated data folder for the CA.

## Task 5: spruce cards: device name and Syncthing certificate (sync and `config apply`)

Files: `src/sync_roms/spruce_syncthing.py` (config.xml and its writes), wherever spruce's forced settings are written (`spruce_syncthing.forced_settings` / `spruce_settings.py`), tests for both (extend the existing ones).

spruceOS's development branch (not 4.6.0) names the device over mDNS from `menuOptions."Network Settings"` in `Saves/spruce/spruce-config.json`: `hostnameSource` (`device`, `firmware`, `spruce`, `custom`) and `hostname` (the custom name). sync-roms already applies forced settings there only where the file has the section and key, so older cards are untouched.

1. While `syncthing` is on for the card (`spruce_syncthing.enabled(card)`) and the device has WiFi, add to `forced_settings(card)`: `("Network Settings", "hostnameSource", "custom")` and `("Network Settings", "hostname", local_ca.card_host(card))`. Keep both keys out of `spruce_settings` import/apply like the other forced keys (follow how the existing forced keys leave `allowed()`). A missing key is warned about like the other forced settings — check how that warning reads and make sure a 4.6.0 card gets one short line, not one per key; if it would be per key, collapse these two into one line.
2. With the same conditions, the Syncthing config step (`_config_plan` and its callers, used by sync and `config apply`) also writes `Saves/syncthing/config/https-cert.pem` and `https-key.pem` from `local_ca.ensure_device_cert(card_host(card))` when the card's files differ from them (a missing file counts as different), and sets `tls="true"` on `<gui>` (a new config gets `tls="true"`; an existing one is changed only when it isn't already true). Syncthing picks the files up at its next start. A dry run lists `config.xml: GUI certificate <host>.local` and makes nothing (no CA, no cert). Print `local_ca.made_ca_hint()` when the CA was made. Guest cards get none of this (they skip the Syncthing step already: check).
3. Tests: forced settings include the two network keys (and not when Syncthing is off or the device has no WiFi); the cert files are written when missing or different and left alone when equal; `tls` becomes true; a dry run writes nothing; a 4.6.0-style spruce-config.json without the network keys warns once.

## Task 6: Directions to trust the CA on this computer

Files: `src/sync_roms/local_ca.py`, `tests/test_local_ca.py`.

Whenever the CA is made (`config ca`, `config cert`, and implicitly by `config apply` or a spruce sync through `ensure_device_cert`), the user gets directions to trust it on the computer running sync-roms, for that computer's OS.

1. `local_ca.trust_directions()`: the lines (list of str) saying how to trust `<data dir>/local-ca.crt` here, by `sys.platform`:
   - `darwin`: `sync-roms config ca` offers to add it to your login keychain; by hand: `security add-trusted-cert -r trustRoot -p ssl -k ~/Library/Keychains/login.keychain-db <crt>`. Safari and Chrome use the keychain.
   - `linux`: the system store: `sudo trust anchor --store <crt>` (Arch, SteamOS, Fedora: p11-kit), or on Debian/Ubuntu `sudo cp <crt> /usr/local/share/ca-certificates/sync-roms-local-ca.crt && sudo update-ca-certificates`; Chrome/Chromium read their own store: `certutil -d sql:$HOME/.pki/nssdb -A -t C,, -n "sync-roms local CA" -i <crt>` (from libnss3-tools / nss).
   - `win32`: `certutil -user -addstore Root <crt>`.
   - Every platform also: Firefox keeps its own list (Settings > Privacy & Security > Certificates > View Certificates > Authorities > Import, trust for websites); other devices you browse from: install `local-ca.crt` as a CA certificate.
   Paths are printed in full; `<crt>` is quoted with `shlex.quote` in the commands.
2. `made_ca_hint()` becomes the made-CA message: a yellow `Made the local CA: <crt path>` line followed by the `trust_directions()` lines (indented), so every place that already prints it (config cert, the Android and spruce certificate steps) gives the directions. Keep its name and that callers print its return value (check the callers: if it returns one string today, return one multi-line string).
3. `config ca`: when the CA isn't trusted on macOS and the user declines (or on any other platform, or without a terminal), print `trust_directions()` instead of the current by-hand line(s) and Firefox hint (one place, no duplicated strings).
4. Tests: `trust_directions()` per platform (patch `sys.platform`) names the right commands with the quoted path and the Firefox line; `made_ca_hint()` includes them; `config ca` prints them on decline and on Linux. No real `security` or `certutil` calls.

## Task 7: Docs

Files: `CLAUDE.md`, `wiki/Commands.md` (and any wiki table `tests/test_wiki.py` requires for new `config` actions).

- `CLAUDE.md`:
  - "Personal data": add `local-ca.crt` / `local-ca.key` (mode 600), the local CA (`local_ca.py`; name constraints: DNS `.local` only, no IPs), made by `config ca`, `config cert`, or the first `config apply`/sync that needs a device certificate; never in storage; copied by `config push`. And `certs/<host>.local.crt|key`, the device certificates (`local_ca.card_host`: spruce's normalization on spruce cards, `android_mdns.host` otherwise), renewed within 30 days of expiry or when the CA changes.
  - The `config push` sentence: it also copies the local CA.
  - That whenever the CA is made, `local_ca.made_ca_hint()` prints `trust_directions()` for the computer's OS.
  - The long `config apply [CARD]` bullet: after the Obtainium list sentence (ending with the `obtainium.cleanup` offer): `obtainium.wait_installed` waits for the list's imported, non-track-only apps that aren't installed (listing them on a dry run, warning with those still missing when skipped); `android_mdns.py` waits for android-mdns (`io.github.kelsin.mdns`), then sets the global `device_name` to the lowercase card name and starts its `MainActivity` every run so the device answers as `<host>.local`; in the Syncthing-Fork part, it compares the web UI's served certificate with the device's and, when it differs, pushes the pair to `Download/`, waits for it to be picked in Fork's Custom certificate screen, and removes the files.
  - The `spruce_syncthing.py` bullet: the GUI certificate files and `tls="true"`; `forced_settings` adds `Network Settings` `hostnameSource` `custom` and `hostname` (`card_host`).
- `wiki/Commands.md`: `config ca` and `config cert CARD` (what they make, no-ops when done, the key stays on this machine and goes only through `config push`, trusting it on the Mac, Firefox's own list); in `config apply`'s Android part, in plain words: it waits until the apps imported from the Obtainium list are installed (Enter checks again, `s` skips); it names the device after the card (lowercase) and starts android-mdns (https://github.com/kelsin/android-mdns, from Obtainium) so the device answers as `<card name>.local`; it gives Syncthing-Fork's web UI a certificate for that name (pick the two files in Fork's Custom certificate screen when asked); on spruce cards, sync and `config apply` set the device name and the Syncthing certificate themselves (the device name needs a spruceOS newer than 4.6.0). Once the CA is trusted on the Mac, `https://<card name>.local:8384` opens without a warning. `config push` also copies the local CA.
- Keep `uv run python -m unittest tests.test_wiki` passing.
