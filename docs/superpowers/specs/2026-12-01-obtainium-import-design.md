# Obtainium manages the Android apps: import the list and clear old installs from `config apply`

## Why

Obtainium installs and updates Android apps from their release pages (GitHub, Eden's feeds, ...). With the user's Obtainium app list on every device, sync-roms no longer keeps emulator APKs in storage: Obtainium owns them. sync-roms gets Obtainium onto the device, hands it the list, gets old copies out of the way so Obtainium can update them silently, and waits for the user where a tap is needed so one `config apply` run finishes.

## Decisions (the user's)

- **The list** is the user's Obtainium export, stored at the fixed key `os/android/APKs/obtainium-apps.json` (format `{"schemaVersion", "exportedAt", "appVersion", "apps": [...], "settings": {...}}`). A new export replaces that file. Sync already copies `os/android/APKs/` to Android cards.
- **The emulation pack is dropped**: it leaves `releases` (no longer refreshed or sent).
- **Obtainium owns Eden, gba-ds and slot**: they leave `releases`; storage keeps ES-DE, MiXplorer (for devices without Google Play) and Obtainium (refreshed). Their install rules move to the list's entries by package id.
- **Replacements** (old package uninstalled once the new one is installed): `dev.eden.eden_emulator` → `dev.eden.eden_emulator.nightly`, `com.mixplorer` → `com.mixplorer.silver`.

## Goals

### Import the list (`config apply`, Android)

- Read `obtainium-apps.json` from storage itself (`s3`, not a mirror). Missing: say so (dim) and skip the import.
- **Only what fits the device.** `android-apks.json` `apks` rules gain a `package` alternative to `prefix` (a rule has exactly one): a list entry is skipped when a rule for its `id` gives a reason, the same reasons as APKs (`systems`, `dualscreen`, `tier`, `no_play_store`, `never`). Rules: `{"package": "dev.eden.eden_emulator.nightly", "systems": ["switch"]}`, `{"package": "io.github.kyannon.gbads", "dualscreen": true}`. Entries with no rule are sent.
- **Send only config, never device state.** Each entry sent keeps only `id`, `url`, `author`, `name`, `preferredApkIndex`, `additionalSettings`, `categories`, `allowIdChange`, `overrideSource` (no `installedVersion`, `latestVersion`, `apkUrls`, dates, ...: those belong to the exporting device). The list's `settings` are never sent.
- **No tap without changes.** The card records `obtainium_sent: {package id: sha256 of that entry's kept fields, canonical JSON}`. Only entries whose hash differs (or are new) are sent; with none, nothing opens and nothing is asked.
- **Sending.** The entries go as `obtainium://apps/<URL-encoded JSON array>`, started with `am start -a android.intent.action.VIEW -d <link>` from a shell script pushed to `/data/local/tmp/` and run with `sh` (adb's own shell command line can be too short for the link; the script avoids that), then removed. Obtainium shows its import dialog.
- **The wait.** Then `ui.confirm("Imported in Obtainium?", default=True)`: yes records the hashes (`store.update_card`); no records nothing, so the next run sends them again. With `--yes`, without a terminal, or on a dry run nothing is sent: a dry run lists the entries it would send; the others print a dim note that the import needs a terminal.
- **Removed entries.** Packages in `obtainium_sent` that are no longer sent (gone from the list, or now skipped by a rule) are listed as "remove in Obtainium: <name or id>" once, and dropped from the record (on a real run).

### Clear old installs

- **Not installed by Obtainium.** For each list entry that fits the device and is installed (`adb shell pm list packages -i`, `installer=` per package) with an installer other than `dev.imranr.obtainium`: listed with the reason, one question for all (default no); yes runs `pm uninstall -k <id>` for each (data kept), then `android.wait_for` "install <names> from Obtainium" until each is installed again with Obtainium as installer (`s` skips). Never ES-DE (`org.es_de.frontend`) or Obtainium.
- **Replaced apps.** `android-apks.json` gains `"replaces": {"dev.eden.eden_emulator": "dev.eden.eden_emulator.nightly", "com.mixplorer": "com.mixplorer.silver"}` (old → new). When both are installed, the old one is listed and asked about (default no); yes runs `pm uninstall <old>` (its data goes: it is another app).
- Without a terminal or with `--yes`, nothing is uninstalled; a dry run lists what it would ask.

### Order of a run

APKs (Obtainium among them) → import (and its wait) → clear old installs (and reinstall waits) → RAOfflineProxy and Syncthing-Fork (their waits, already built) → `obtainium://refresh` (already built).

### Storage shrinks

`releases` keeps only Obtainium. The Eden, gba-ds and slot entries, the pack entry and their tests go; the `apks` prefix rules for Eden and gba-ds become the package rules above (MiXplorer's `no_play_store` prefix rule stays). The old files in storage are deleted by hand, with the user's approval (the refresh no longer owns them).

### Docs

CLAUDE.md (android-apks.json: `package` rules and `replaces`; the card field `obtainium_sent`; `config apply`'s order and the import), README (`config apply`'s Android part), the setup guide's "Install emulators with Obtainium" (import `obtainium-apps.json`, or let `config apply` send it).

## Non-goals

- Silent import, or pressing Obtainium's button through `uiautomator`/`input tap`.
- Reading Obtainium's app list (private data; no root).
- Installing an app for the first time without a tap (Obtainium always asks).
- Removing apps from Obtainium (an import only adds or replaces).

## To check on a device after building

- The link's size through the pushed script (about 1-2 KB per entry; the list is about 26 entries).
- That `pm uninstall -k` followed by Obtainium's install keeps the app's data.
- That `pm list packages -i` shows `installer=dev.imranr.obtainium` for apps Obtainium installed.
