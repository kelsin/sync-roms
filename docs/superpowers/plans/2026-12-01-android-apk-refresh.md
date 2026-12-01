# Android APK Refresh Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Before Android APKs are used, storage's `os/android/APKs/` holds the newest Eden, Obtainium, Obtainium emulation pack, gba-ds and slot. for Android, one file each.

(Extends the spec: the user asked mid-planning to also track gba-ds and slot-for-android. MiXplorer stays hand-managed: its only GitHub source is a third-party mirror.)

**Architecture:** A new module `android_releases.py` reads a `releases` list from `data/android-apks.json`, picks each source's newest release with `drivers.pick_release`, stores the asset under a versioned name and deletes the older names that source owns. Sync (non-guest `esde` cards) and `config apply` (Android) call it before they list the APKs, like the GPU driver refresh.

**Tech Stack:** Python 3.12+, stdlib `unittest`, `urllib` through `github.py`, storage through `s3.py`/`inventory.py`.

**Spec:** `docs/superpowers/specs/2026-12-01-android-apk-refresh-design.md`

## Global Constraints

- Run everything with `uv run`; tests: `uv run python tools/run_tests.py` (whole suite) or `uv run python -m unittest tests.<module> -v`.
- Every test module imports `isolate` first (directly or through `helpers`).
- Storage goes through `s3.py` and `inventory.py` only; catch `s3.ERRORS`. Never call `s3.list_*` directly.
- Never put test files in real storage: tests use a temp folder as `runtime.ROOT`, as `tests/test_drivers.py` `Refresh` does.
- Conventional Commits, lowercase imperative; end each commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Code must run on Python 3.12.

## Review Focus

- A release whose stored name is already in storage: no download, no GitHub/feed call beyond the release lookup, no delete.
- A download that isn't a valid APK (no `AndroidManifest.xml`) or a pack JSON without an `apps` list: warns, storage untouched (old file kept).
- Old-file deletion touches only names the source's `owns` matches: `obtainium-emulation-pack-v8.0.1.json` must not be deleted by the Obtainium APK source, and other APKs (`gba-ds-…`, `es-de-…`) never.
- No write access (`drivers.can_write()` false): no network call, a dim note, sync and apply continue with what storage has.
- A failure in one source (HTTP error, `drivers.NoAsset`, garbled JSON) warns naming the source and the others still refresh.

---

### Task 1: Release sources data and `android_releases.refresh`

**Files:**
- Modify: `src/sync_roms/data/android-apks.json`
- Create: `src/sync_roms/android_releases.py`
- Test: `tests/test_android_releases.py` (new), `tests/test_apk.py` (`ApksData.test_shape`)

**Interfaces:**
- Consumes: `drivers.pick_release(source, releases) -> (tag, asset)` (uses `source["repo"]` only in messages: give feed sources a `repo`-free path by passing `{**source, "repo": source.get("repo") or source["feed"]}`), `drivers.NoAsset`, `github.json(url)`, `github.get(url)`, `inventory.files(prefix, sizes=False)`, `s3.put_file(key, path)`, `s3.delete_keys(keys) -> errors`, `runtime.APKS_PREFIX`, `runtime._mirror_root`, `s3.safe_join`.
- Produces: `android_releases.load() -> list[dict]` (the `releases` list); `android_releases.stored_name(source: dict, tag: str, asset_name: str) -> str`; `android_releases.refresh(dry_run: bool) -> None`.

Data to add to `android-apks.json` (exact values):

```json
"releases": [
  {"id": "eden", "name": "Eden", "feed": "https://stable.eden-emu.dev/latest/release.json",
   "asset": "^Eden-Android-v[\\d.]+-standard\\.apk$", "file": "{asset}", "owns": "^Eden-Android-.*\\.apk$"},
  {"id": "obtainium", "name": "Obtainium", "repo": "ImranR98/Obtainium",
   "asset": "^app-arm64-v8a-release\\.apk$", "file": "obtainium-{tag}.apk", "owns": "^obtainium(-v[\\d.]+)?\\.apk$"},
  {"id": "obtainium-emulation-pack", "name": "Obtainium Emulation Pack", "repo": "RJNY/Obtainium-Emulation-Pack",
   "asset": "^obtainium-emulation-pack-v[\\d.]+\\.json$", "file": "{asset}", "owns": "^obtainium-emulation-pack-v[\\d.]+\\.json$"},
  {"id": "gba-ds", "name": "gba-ds", "repo": "kyannon/gba-ds",
   "asset": "^gba-ds-v[\\d.]+-android\\.apk$", "file": "{asset}", "owns": "^gba-ds-v.*-android\\.apk$"},
  {"id": "slot", "name": "slot. for Android", "repo": "Baggio94/slot-for-android",
   "asset": "^slot-for-android-[\\d.]+-arm64\\.apk$", "file": "{asset}", "owns": "^slot-for-android-.*\\.apk$"}
]
```

Extend the `note` with one sentence: `releases` are kept at their newest version in storage before Android APKs are used.

- [ ] **Step 1: Write the failing tests** in `tests/test_android_releases.py`, with a `Refresh` fixture modelled on `tests/test_drivers.py` `Refresh` (temp `runtime.ROOT`, `runtime._mirror_root` None, `ui.warn` collected, `github.json` and `github.get` faked; `github.json` answers by URL: `https://api.github.com/repos/<repo>/releases?per_page=100` → list, a feed URL → one release dict). Bodies: a valid APK is a zip holding an `AndroidManifest.xml` entry; a valid pack is `{"apps": []}`. Tests, each refreshing a `sources` list patched in for `load()`:
  - `test_stored_name`: `stored_name(obtainium, "v1.7.5", "app-arm64-v8a-release.apk") == "obtainium-v1.7.5.apk"`; `stored_name(eden, "v0.2.1", "Eden-Android-v0.2.1-standard.apk") == "Eden-Android-v0.2.1-standard.apk"`; a tag `"v1/2 b"` gives `"obtainium-v1_2_b.apk"`.
  - `test_new_release_stored_and_old_deleted`: storage has `os/android/APKs/obtainium.apk`, `obtainium-emulation-pack-v8.0.1.json`, `gba-ds-v1.apk`; Obtainium release `v1.7.5` → `obtainium-v1.7.5.apk` holds the body, `obtainium.apk` is gone, the pack JSON and `gba-ds-v1.apk` remain.
  - `test_current_downloads_nothing`: `obtainium-v1.7.5.apk` already stored, release `v1.7.5` → `github.get` never called, storage listing unchanged.
  - `test_feed_source`: Eden feed returns one release dict with assets `Eden-Android-v0.2.2-chromeos.apk` and `Eden-Android-v0.2.2-standard.apk`; storage had `Eden-Android-v0.2.1-standard.apk` → only `Eden-Android-v0.2.2-standard.apk` remains.
  - `test_bad_apk_keeps_storage`: body not a zip (and a zip without `AndroidManifest.xml`) → one warning naming `Obtainium`, old `obtainium.apk` still there, no new file.
  - `test_pack_without_apps_keeps_storage`: pack body `{"x": 1}` → warning naming `Obtainium Emulation Pack`, old pack kept.
  - `test_one_failure_others_refresh`: the Obtainium lookup raises `http_error(403)` (from `helpers`) → warning naming `Obtainium`; Eden still stored.
  - `test_dry_run_writes_nothing`: new release available, `dry_run=True` → storage unchanged, stdout contains `would store Obtainium v1.7.5`.
  - `test_mirror_follows`: with `runtime._mirror_root` set to a temp folder holding `os/android/APKs/obtainium.apk`, the mirror gets `obtainium-v1.7.5.apk` and loses `obtainium.apk`.
  - In `tests/test_apk.py` `ApksData.test_shape`: every `releases` entry has keys exactly `{"id","name","asset","file","owns"}` plus exactly one of `repo`/`feed`; ids unique; `asset` and `owns` compile; `file` is `"{asset}"` or contains `{tag}`; `re.fullmatch`-style check that `stored_name(source, "v1.0", <a name the asset regex accepts>)` matches `owns` (use the sample names `Eden-Android-v1.0-standard.apk`, `app-arm64-v8a-release.apk`, `obtainium-emulation-pack-v1.0.json`, `gba-ds-v1.0-android.apk`, `slot-for-android-1.0-arm64.apk`); no source's `owns` matches another source's sample name, `es-de-3.5.0-65.apk` or `mixplorer-6.70.0-26022410.apk`.

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_android_releases tests.test_apk -v` — expect failures (`ModuleNotFoundError: sync_roms.android_releases`, missing `releases` key).

- [ ] **Step 3: Add the data and implement** `load`, `stored_name`, `refresh` in `src/sync_roms/android_releases.py`. `refresh` lists `runtime.APKS_PREFIX` once; per source: fetch releases (feed → `[github.json(feed)]`, repo → `github.json(".../releases?per_page=100")`), pick, compute the stored name (tag sanitised with `re.sub(r'[^A-Za-z0-9._-]', '_', tag)`), skip when that key is listed; dry run prints `🧪 Dry run: would store <name> <tag>` (dim, as drivers do); else download to a temp dir, validate (`.apk`: `zipfile` with `AndroidManifest.xml`; `.json`: dict with a list `apps`; else `ValueError`), `s3.put_file`, then `s3.delete_keys` the other listed names `owns` fullmatches (report delete errors with `ui.warn`), mirror the same put and deletes when `runtime._mirror_root`, print `📦 <name>: <old names or 'none in storage'> → <stored name>`. Catch `(OSError, http.client.HTTPException, drivers.NoAsset, ValueError, KeyError, TypeError, zipfile.BadZipFile, *s3.ERRORS)` per source and `ui.warn(f"Couldn't update {name}: {e}")`.

- [ ] **Step 4: Run** `uv run python -m unittest tests.test_android_releases tests.test_apk -v` — all PASS.

- [ ] **Step 5: Commit** `feat(android): keep eden, obtainium and the emulation pack current in storage`.

### Task 2: Run the refresh before sync and `config apply` use the APKs

**Files:**
- Modify: `src/sync_roms/android_releases.py` (add `update`), `src/sync_roms/cli.py` (before `apk_jobs`, ~line 1503), `src/sync_roms/android_settings.py` (`apply`, before the `if dry_run:` branch)
- Test: `tests/test_android_releases.py`, `tests/test_android_settings.py`, `tests/test_cli_sync.py`, `tests/test_guest_sync.py`

**Interfaces:**
- Consumes: Task 1's `refresh(dry_run)`; `drivers.can_write()`.
- Produces: `android_releases.update(dry_run: bool) -> None`: `refresh(dry_run)` when `drivers.can_write()`, else prints dim `📦 no write access to storage: using the APKs it has` and makes no network call.

- [ ] **Step 1: Write the failing tests**
  - `test_android_releases.py`: `test_update_without_write_access_calls_nothing` (`can_write` → False: `github.json` patched to raise `AssertionError`, nothing raised, the note printed); `test_update_with_write_access_refreshes` (`refresh` called once with the same `dry_run`).
  - `test_android_settings.py` `Apply`: patch `android_settings.android_releases.update` in the class's setup so no existing test reaches the network; `test_apply_refreshes_apks_before_listing_them`: order list shows `"refresh"` before `"apks"` for both `dry_run=False` and `True`, and `update` gets the same `dry_run`.
  - `test_cli_sync.py`: next to the driver test (~line 615), a test that an `esde` non-guest sync calls `cli.android_releases.update(args.dry_run)` before `inventory.files(runtime.APKS_PREFIX, …)` is read; and that a non-`esde` layout and a guest card don't call it. Patch `cli.android_releases.update` wherever `cli.drivers` is patched for an `esde` card in these modules and in `test_guest_sync.py` (~line 339).

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_android_releases tests.test_android_settings tests.test_cli_sync tests.test_guest_sync -v` — the new tests FAIL.

- [ ] **Step 3: Implement** `update`, call `android_releases.update(args.dry_run)` in `cli.py` just before the `apk_jobs` listing when `layout_name == "esde" and not guest`, and `android_releases.update(dry_run)` in `android_settings.apply` before `if dry_run:` (inside the `try`).

- [ ] **Step 4: Run** the same command — PASS; then `uv run python tools/run_tests.py` — whole suite PASS.

- [ ] **Step 5: Commit** `feat(android): refresh the tracked apks before sync and config apply`.

### Task 3: Drop dawn-zero's rule and document the refresh

**Files:**
- Modify: `src/sync_roms/data/android-apks.json` (remove `{"prefix": "dawn-zero", "never": true}`; drop "dawn-zero isn't needed;" from `note`), `CLAUDE.md`, `README.md`
- Test: `tests/test_apk.py`, `tests/test_readme.py`, `tests/test_android_settings.py`

**Interfaces:** none new.

- [ ] **Step 1:** `grep -rn "dawn" src tests README.md CLAUDE.md docs` and fix every test or text that names the rule (an `apk_rules` test expecting `not needed` for dawn-zero switches to any remaining rule or to a fake `never` rule patched in).
- [ ] **Step 2: Docs.** CLAUDE.md: `android-apks.json` entry gains the `releases` list (Eden, Obtainium, the emulation pack, gba-ds, slot. for Android; newest kept in storage, older owned names deleted, by sync of non-guest `esde` cards and Android `config apply` when storage is writable) and loses "never `dawn-zero`" in the `config apply` bullet; the `os/` row of the storage table names `android_releases` (sync, `config apply`) as a writer of `os/android/APKs/`. README: the **APKs** bullet (~line 474) and the Android part of `config apply` (~line 281) each get one sentence saying Eden, Obtainium, the Obtainium Emulation Pack, gba-ds and slot. for Android are refreshed to their newest release first when storage is writable.
- [ ] **Step 3: Run** `uv run python tools/run_tests.py` — PASS.
- [ ] **Step 4: Commit** `chore(android): drop the dawn-zero rule and document the apk refresh`.

Not in any task (the controller does it after Task 3, with the user's approval already given): delete `/Volumes/roms/os/android/APKs/dawn-zero40-1.04.apk` from storage.
