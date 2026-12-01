# Obtainium manages the Android apps: import the list and clear old installs from `config apply`

Status: agreed in outline, waiting on the user's own Obtainium export. Build it once that list exists; until then the emulation pack is the placeholder.

## Why

Obtainium installs and updates Android apps from their release pages (GitHub, Eden's feeds, ...). With an Obtainium app list per device, sync-roms no longer has to keep emulator APKs in storage: Obtainium owns them. sync-roms only gets Obtainium onto the device, hands it the list, and gets old copies out of the way so Obtainium can update them silently.

## Goals

- **Import the list.** `config apply` on an Android device sends the user's Obtainium app list to Obtainium through `adb shell am start -a android.intent.action.VIEW -d 'obtainium://apps/<URL-encoded JSON array>'`. Obtainium shows its import dialog; the user taps Import. There is no silent import (Obtainium always confirms; its app list is private app data).
- **No tap without changes.** The card records a hash of each app entry sent, keyed by package id. Only new or changed entries are sent; with none, nothing opens. Before recording, sync-roms asks in the terminal whether the import was done (default yes); "no" leaves the record as it was, so the next run sends them again. Without a terminal, nothing is sent.
- **Only what fits the device.** Entries are filtered by the existing `android-apks.json` rules, matched on package id (Eden where the device plays Switch, gba-ds on dual-screen devices, `no_play_store`, ...). Sending a few entries also keeps the link short (the whole pack is about 78 KB, which may be too long for `am start`).
- **Removed apps are listed.** Entries that were sent before but are gone from the list are printed so the user removes them in Obtainium (an import never removes apps).
- **Clear old installs.**
  - Apps in the list whose installer isn't Obtainium (`adb shell pm list packages -i`; installed by `config apply` or by hand) are uninstalled with `pm uninstall -k` (data kept) so Obtainium can reinstall them as itself and update them silently (Android 12+).
  - Apps the list replaces (a different package id, e.g. Eden stable for Eden nightly, `com.mixplorer` once `com.mixplorer.silver` is installed) are uninstalled from a small repo list of `{old package: new package}` pairs, only once the new one is installed.
  - Both are listed with the reason and asked about, default no; without a terminal nothing is uninstalled; `--dry-run` lists them. ES-DE and Obtainium are never touched.
- **Storage shrinks.** `releases` (android_releases.py) keeps only Obtainium and the user's list; Eden, gba-ds and slot leave it and storage, and their `apks` rules move to matching list entries by package id.

- **One run, with waits.** Each step that needs the user on the device waits through `android.wait_for` (already in `android.py`: says what to do, Enter checks again, `s` skips; never with `--yes`, without a terminal or on a dry run). Already used for RAOfflineProxy's and Syncthing-Fork's installs and Syncthing-Fork's export. This feature adds:
  - after the import link opens: wait for the Import tap (the "Imported in Obtainium?" question is that wait);
  - after the cleanup's uninstalls: wait until the apps it removed are installed again (`pm list packages -i` shows Obtainium as their installer), naming them;
  - the order of a run: APKs (Obtainium) → import → cleanup and reinstalls → RAOfflineProxy and Syncthing-Fork waits and setup → `obtainium://refresh`.

## Non-goals

- Silent import, or pressing Obtainium's button through `uiautomator`/`input tap` (breaks with Obtainium's UI).
- Reading Obtainium's app list (private data; no root).
- Installing apps for the first time without a tap (Obtainium always asks for a first install).

## Still to settle when building

- The list's storage name and format: the user's Obtainium export (same shape as the pack: `{"apps": [...]}`), its file name in `os/android/APKs/`, and whether `releases` still refreshes the pack or the export replaces it.
- Package ids of SeedlessDS and Eden nightly (read from their APKs), and whether Eden nightly shares stable Eden's id (then it replaces stable rather than installing beside it).
- Whether `pm uninstall -k` followed by Obtainium's install keeps app data on these devices (try on one device first).
- The `{old: new}` replacement pairs, from the user.
- Where in `config apply` it runs: after the APK step (Obtainium must be installed), before `obtainium://refresh`.
