# Keep Eden, Obtainium and the Obtainium emulation pack current in storage

## Why

Android devices get their apps from storage's `os/android/APKs/`: sync copies the folder to an `esde` card's `APKs/`, and `config apply` installs or upgrades the APKs over adb. Those files are refreshed by hand. This is the first step toward Obtainium managing most apps: sync-roms keeps Eden, Obtainium itself and the emulation pack's app list current, the way it already keeps the GPU drivers current (`drivers.refresh`).

## Goals

- Before Android APKs are used, storage holds the newest release of:
  - Eden: `https://stable.eden-emu.dev/latest/release.json` (one release in GitHub's API shape), asset `Eden-Android-v<version>-standard.apk`, stored under that name.
  - Obtainium: GitHub `ImranR98/Obtainium`, asset `app-arm64-v8a-release.apk` (package `dev.imranr.obtainium`, the build already in storage; not the `-fdroid-` one), stored as `obtainium-<tag>.apk`.
  - The emulation pack: GitHub `RJNY/Obtainium-Emulation-Pack`, asset `obtainium-emulation-pack-v<version>.json` (not `-dual-screen-`), stored under that name.
- Each refresh leaves one copy per app: the file it replaces (any stored file that source owns under another name, e.g. today's `obtainium.apk`) is deleted after the new one is stored, so sync never copies two versions and `config apply` never installs two.
- `dawn-zero40-1.04.apk` is deleted from storage and its `never` rule is removed from `android-apks.json` (the user approved this deletion).

## Non-goals

- Using the pack or Obtainium to install anything (later steps: `pm install -i`, `obtainium://` links).
- Pruning old APKs from a card's `APKs/` folder (sync never deletes there; a stale copy stays, a known limit).
- Refreshing any other APK.

## Approaches

1. **Refresh before use, like the drivers (picked).** A sync of a non-guest `esde` card, and `config apply` on an Android device, refresh the three sources first when storage is writable (`drivers.can_write()`), else print a dim note and use what storage has. Nothing to remember; a few web requests per Android sync.
2. A separate `sync-roms apks update` command, like `themes update`. Rejected: storage only stays current if it's run.

## Design

- **Data:** the three sources are repo data, in `android-apks.json` beside the install rules, as a `releases` list. Each has `id`, `name`, either `repo` (GitHub) or `feed` (a URL returning one release in GitHub's shape), `asset` (regex that must match exactly one asset), `file` (the stored name; `{asset}` or a template using `{tag}`) and `owns` (regex of the stored names that are this source's, old ones included). A test checks the shape.
- **Release choice:** `drivers.pick_release` (newest non-draft, full releases before prereleases, exactly one matching asset).
- **Up to date:** the stored name carries the version, so a source is current when its target name is already in storage (`inventory.files(runtime.APKS_PREFIX)`); no `.tag` file.
- **Store:** download to a temp file, check it (an APK is a zip with `AndroidManifest.xml`; the pack is JSON with an `apps` list), `s3.put_file`, then `s3.delete_keys` the other names `owns` matches; the local mirror gets the same changes, as `drivers._update` does. A dry run prints what it would store and writes nothing.
- **Failures:** a network, storage or bad-asset error warns naming the source and moves on; the run continues with what storage has.
- **Hooks:** in `cli.py` beside the driver refresh (before `apk_jobs` lists the folder), for non-guest `esde` cards; in `android_settings.apply` before `_apk_part`.
- **Code home:** a new module (e.g. `android_releases.py`) reusing `github`, `drivers.pick_release`/`can_write`, `inventory`, `s3`.
- **Docs:** CLAUDE.md (`android-apks.json` entry, the `os/` row's writers) and the README's APKs and `config apply` text.

## Left to the builder

Function names, how the `{tag}` template is expressed, where the feed vs repo branch lives, and the exact test cases (`tests/test_apk.py` or a new module, with GitHub responses faked).
