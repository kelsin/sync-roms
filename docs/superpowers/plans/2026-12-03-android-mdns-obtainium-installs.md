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
   - `apply(serial, card_name, dry_run, failed)`:
     - The entries are computed and, unless a dry run, `device_name` is written when changed (`adb.shell(serial, "settings", "put", "global", "device_name", new)`) whether or not the app is installed (it's also the name Android shows under Settings > About). Then `applied.show(entries, dry_run)`.
     - App not installed (`adb.installed_version(serial, PACKAGE) is None`): `print(ui.dim(f"android-mdns isn't installed: install it from Obtainium (https://github.com/kelsin/android-mdns) to publish {host}.local"))`.
     - Installed, dry run: `print(ui.dim(f"🧪 Dry run: would start android-mdns ({host}.local)"))`.
     - Installed, real run: every run `adb.shell(serial, "am", "start", "-n", ACTIVITY)` (Android only delivers the boot broadcast to an app that was opened once, and opening it starts the responder), then `print(f"📡 Started android-mdns: {host}.local")`.
     - `adb.AdbError`: `ui.warn(f"android-mdns: {e}")` and `failed.append("android-mdns")`.
2. In `android_settings.apply`, call `android_mdns.apply(serial, target.card, dry_run, failed)` right after `_obtainium_import(...)` in both the dry-run and the real path (so a just-installed app is started).
3. Tests (`tests/test_android_mdns.py`, mocking `adb`): host sanitizing (`"Odin SD"` → `odin-sd`); entries old/new and `null`; a real run writes `device_name` only when it differs and starts the activity when installed; not installed: writes the name, prints the hint, starts nothing; dry run writes and starts nothing; an adb error warns and appends to `failed`.

## Task 3: Docs

Files: `CLAUDE.md`, `wiki/Commands.md`.

- `CLAUDE.md`, the long `config apply [CARD]` bullet under "What sync puts on a card": after the Obtainium list sentence (the part ending with the `obtainium.cleanup` offer), add that `obtainium.wait_installed` then waits (`android.wait_for`) for the list's imported, non-track-only apps that aren't installed, listing them on a dry run and warning with those still missing when skipped; and that `android_mdns.py` sets the global `device_name` to the lowercase card name and, when android-mdns (`io.github.kelsin.mdns`) is installed, starts its `MainActivity` every run so the device answers as `<name>.local` (the app turns anything outside `[a-z0-9-]` into `-`).
- `wiki/Commands.md`, the `config apply` paragraph's Android part: say in plain words that it waits until the apps imported from the Obtainium list are installed (Enter checks again, `s` skips), and that it names the device after the card (lowercase) and starts the android-mdns app (https://github.com/kelsin/android-mdns, installed from Obtainium), so the device answers as `<card name>.local` on the network.
- Keep the wiki tests passing (`uv run python -m unittest tests.test_wiki`).
