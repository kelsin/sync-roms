# Obtainium List Import Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `config apply` sends the user's Obtainium list to Obtainium (one tap, only when entries changed), clears installs Obtainium can't update, and sync-roms stops storing the apps Obtainium now owns.

**Architecture:** `android-apks.json` rules gain `package` matching and a `replaces` map; `releases` shrinks to Obtainium. A new module `src/sync_roms/obtainium.py` reads `os/android/APKs/obtainium-apps.json`, filters and strips its entries, diffs them against the card's `obtainium_sent` hashes, sends the changed ones through an `obtainium://apps/` link from a pushed shell script, and handles the cleanup. `android_settings.apply` calls it between the APK step and RAOfflineProxy.

**Tech Stack:** Python 3.12+, stdlib `unittest`, adb through `adb.py`, storage through `s3.py`.

**Spec:** `docs/superpowers/specs/2026-12-01-obtainium-import-design.md`

## Global Constraints

- Always `uv run`; tests: `uv run python tools/run_tests.py` (whole suite) or `uv run python -m unittest discover -s tests -p "<module>.py" -v`.
- Test modules import `isolate` first (directly or through `helpers`); never touch real storage (/Volumes/roms) or a real device.
- Storage through `s3.py`/`inventory.py`, catching `s3.ERRORS`; the list is read from storage itself (`mirroring.storage_reads()`), never a mirror.
- Card writes only through `store.update_card`.
- Conventional Commits, lowercase imperative; commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Python 3.12 compatible.
- Nothing is sent or uninstalled with `--yes` (`ui.ASSUME_YES`), without a terminal (`ui.has_terminal()`), or on a dry run (a dry run lists instead).
- Uninstalls are always asked first, default no; never `org.es_de.frontend` or `dev.imranr.obtainium`.

## Review Focus

- A list entry sent from one device must never carry that device's state (`installedVersion`, `latestVersion`, `apkUrls`, dates): only the kept fields.
- An unchanged list on a second run opens nothing and asks nothing.
- Answering "no" to "Imported in Obtainium?" records nothing; the next run sends the same entries.
- A missing or unparsable `obtainium-apps.json` skips the import with a message and never fails `config apply`.
- `pm uninstall` runs only after an explicit yes, and only for the packages listed.

---

### Task 1: Package rules, `replaces`, and `releases` down to Obtainium

**Files:**
- Modify: `src/sync_roms/data/android-apks.json`, `src/sync_roms/android_settings.py` (`apk_rules`)
- Test: `tests/test_apk.py` (`ApksData`), `tests/test_android_settings.py` (`ApkRules`), `tests/test_android_releases.py` (only where it reads the shipped `releases`)

**Interfaces:**
- Produces: `android_settings.apk_rules(card_name, play_store=False)` returns `reason(name, package=None) -> str | None`. A rule has exactly one of `prefix` (matched case-insensitively against the start of `name`, as today) or `package` (equal to `package`). Every existing call `reason(name)` keeps working.
- Produces: `store.repo_json("android-apks")["replaces"]`: `{old package: new package}`.

Data, exact:
- `apks`: replace `{"prefix": "Eden", "systems": ["switch"]}` with `{"package": "dev.eden.eden_emulator.nightly", "systems": ["switch"]}` and `{"prefix": "gba-ds", "dualscreen": true}` with `{"package": "io.github.kyannon.gbads", "dualscreen": true}`; keep `{"prefix": "mixplorer", "no_play_store": true}`.
- Add `"replaces": {"dev.eden.eden_emulator": "dev.eden.eden_emulator.nightly", "com.mixplorer": "com.mixplorer.silver"}`.
- `releases`: keep only the `obtainium` entry.
- `note`: say Eden Nightly only where the device plays Switch and gba-ds only on dual-screen devices (as Obtainium list entries, by package id), MiXplorer only without Google Play, `replaces` maps an old app to the one that replaces it, and `releases` keeps Obtainium current.

- [ ] **Step 1: Tests.** `ApksData.test_shape`: each rule has exactly one of `prefix`/`package`, other keys within `{"never","tier","systems","dualscreen","no_play_store"}`; `replaces` is a `{str: str}` dict whose keys and values differ. `test_releases_shape`: only `obtainium` (its sample name `app-arm64-v8a-release.apk`); keep the check that `owns` doesn't match `es-de-3.5.0-65.apk` or `mixplorer-6.70.0-26022410.apk`. `ApkRules`: `test_package_rules` — `reason("", package="dev.eden.eden_emulator.nightly")` is `None` on `retroid-pocket-nova` and `"device doesn't play Switch"` on `retroid-pocket-mini`; `package="io.github.kyannon.gbads"` is `"not a dual-screen device"` on `retroid-pocket-nova` and `None` on `retroid-pocket-duo`; a file name `Eden-1.apk` with no package is no longer limited (`None` on `retroid-pocket-mini`). Update `test_systems` and `test_dual_screen` (they use file names) to patched-in prefix rules, the way `tier_rule` does, or fold them into the package test. `test_android_releases.py` tests use their own fixture sources; fix only those that read the shipped data.
- [ ] **Step 2: Run** `uv run python -m unittest discover -s tests -p "test_apk.py"` and `-p "test_android_settings.py"`: new tests fail.
- [ ] **Step 3: Implement** the data and `reason(name, package=None)`.
- [ ] **Step 4: Run** the three modules, then `uv run python tools/run_tests.py`: all pass.
- [ ] **Step 5: Commit** `feat(android): match apk rules by package and keep only obtainium in releases`.

### Task 2: `obtainium.py` — read, filter, diff and send the list

**Files:**
- Create: `src/sync_roms/obtainium.py`
- Modify: `src/sync_roms/android_settings.py` (`apply`: call between `_apk_part` and `_proxy_part`, both paths)
- Test: `tests/test_obtainium.py` (new), `tests/test_android_settings.py` (`Apply`: patch `obtainium.apply` in setUp so existing tests don't reach it; one order test)

**Interfaces:**
- Consumes: Task 1's `apk_rules(card_name, play_store)` → `reason(name, package=None)`; `android_settings.PLAY_STORE`; `android.wait_for` (not needed here); `adb.shell`, `adb.push`; `store.saved_card`, `store.update_card`; `ui.confirm`, `ui.has_terminal`, `ui.ASSUME_YES`.
- Produces (in `obtainium.py`):
  - `KEY = "os/android/APKs/obtainium-apps.json"`, `PACKAGE = "dev.imranr.obtainium"`, `KEPT = ("id", "url", "author", "name", "preferredApkIndex", "additionalSettings", "categories", "allowIdChange", "overrideSource")`
  - `load() -> list[dict] | None`: the list's `apps`, or None (missing: dim note; storage error or bad JSON or no `apps` list: `ui.warn`).
  - `kept(entry) -> dict` (only `KEPT` keys present in the entry); `digest(entry) -> str` (sha256 hex of `json.dumps(kept(entry), sort_keys=True, separators=(",", ":"))`).
  - `plan(apps, reason, sent) -> (send, skipped, removed)`: `send` = kept entries that fit (reason None) and whose digest differs from `sent.get(id)`; `skipped` = `[(name, reason)]`; `removed` = sorted ids in `sent` that aren't among the fitting entries.
  - `link(entries) -> str`: `"obtainium://apps/" + urllib.parse.quote(json.dumps(entries, separators=(",", ":")), safe="")`.
  - `send(serial, url) -> None`: writes a temp script `am start -a android.intent.action.VIEW -d '<url>'` (shell-quoted with `shlex.quote`), `adb.push` to `/data/local/tmp/sync-roms-obtainium.sh`, `adb.shell(serial, "sh", that path)`, then `adb.shell(serial, "rm", "-f", that path)`.
  - `apply(serial, card_name, play_store, dry_run) -> None`: does nothing when Obtainium isn't installed (`adb.installed_version(serial, PACKAGE) is None`) or `load()` is None. Removed: print `remove in Obtainium: <ids>` and, on a real run, drop them from the record. Nothing to send: return silently. Dry run: list the names it would send. `--yes` or no terminal: dim note `the Obtainium import needs a terminal: run config apply in one`. Otherwise `send`, then `ui.confirm("Imported in Obtainium?", default=True)`: yes → `store.update_card(card_name, obtainium_sent={**kept record, **new digests}})`. adb errors (`adb.AdbError`) warn and return.
- Card field: `obtainium_sent` (`{package id: digest}`), absent until the first import.

- [ ] **Step 1: Tests** in `tests/test_obtainium.py` (adb, storage and ui faked): `kept` drops `installedVersion`, `latestVersion`, `apkUrls`, `lastUpdateCheck`; `digest` ignores those fields and key order; `plan` sends new and changed, not unchanged, skips by `reason` (with the reason), and reports removed ids; `link` round-trips (`json.loads(unquote(url[len("obtainium://apps/"):]))`); `send` pushes a script containing the quoted link and runs then removes it; `apply`: unchanged list → no push and no confirm; changed → push, confirm yes → record updated with all fitting digests; confirm no → record unchanged; `--yes` / no terminal / dry run → no push; missing list → no push, no failure; Obtainium not installed → nothing.
- [ ] **Step 2: Run** `uv run python -m unittest discover -s tests -p "test_obtainium.py"`: fails (no module).
- [ ] **Step 3: Implement** `obtainium.py` and the `apply` call in `android_settings.apply` (after `_apk_part`, before `_proxy_part`, in both the dry-run and real branches; `play_store` from `PLAY_STORE` among `pm list packages`).
- [ ] **Step 4: Run** `test_obtainium.py`, `test_android_settings.py`, then the full suite.
- [ ] **Step 5: Commit** `feat(android): send the obtainium list from config apply when it changed`.

### Task 3: Clear old installs

**Files:**
- Modify: `src/sync_roms/obtainium.py`, `src/sync_roms/android_settings.py` (call after the import)
- Test: `tests/test_obtainium.py`

**Interfaces:**
- Consumes: Task 2's module; `android.wait_for(what, check)`; `store.repo_json("android-apks")["replaces"]`.
- Produces: `installers(serial) -> dict[str, str]` from `adb.shell(serial, "pm", "list", "packages", "-i")` lines `package:<id>  installer=<installer or null>`; `cleanup(serial, ids, dry_run) -> None` where `ids` are the fitting list entries' ids:
  - stale = ids installed with installer ≠ `PACKAGE`, minus `org.es_de.frontend` and `PACKAGE`; listed as "<id>: installed by <installer>, so Obtainium can't update it silently"; one `ui.confirm(..., default=False)`; yes → `pm uninstall -k <id>` each, then `android.wait_for("install <names> from Obtainium", check)` where check is every one installed with installer `PACKAGE`.
  - replaced = `replaces` pairs with both old and new installed; listed "<old>: replaced by <new>"; one `ui.confirm(..., default=False)`; yes → `pm uninstall <old>`.
  - Dry run lists both; `--yes` or no terminal: nothing uninstalled (dim note when there is something).
- [ ] **Step 1: Tests:** parse `pm list packages -i` (with `installer=null`); stale excludes ES-DE and Obtainium and Obtainium-installed apps; no → nothing uninstalled; yes → `uninstall -k` for each then a wait; replaced only when both installed; dry run and `--yes` uninstall nothing.
- [ ] **Step 2: Run** the module: fails.
- [ ] **Step 3: Implement**, and call `cleanup` from `obtainium.apply`'s caller in `android_settings.apply` right after the import, for the fitting ids (also when nothing was sent).
- [ ] **Step 4: Run** the module, `test_android_settings.py`, full suite.
- [ ] **Step 5: Commit** `feat(android): offer to clear installs obtainium can't update`.

### Task 4: Docs and the setup guide

**Files:** `CLAUDE.md`, `README.md`, `src/sync_roms/data/setup-guide.html`; tests `tests/test_readme.py`, `tests/test_setup_guide.py`.

- [ ] **Step 1:** CLAUDE.md: `android-apks.json` (package rules, `replaces`, `releases` only Obtainium), the Card fields table row `obtainium_sent` (written by `config apply`: package id → digest of the Obtainium list entry last imported), the `config apply` bullet (order: APKs → Obtainium import → old-install cleanup → RAOfflineProxy → Syncthing-Fork → refresh), the `os/android/APKs/` row (`obtainium-apps.json` by hand: the user's Obtainium export). README: one or two sentences in `config apply`'s Android part. Setup guide "Install emulators with Obtainium": import `obtainium-apps.json` from the card's `APKs/` (or let `config apply` send it), not the emulation pack.
- [ ] **Step 2: Run** `uv run python tools/run_tests.py`: all pass.
- [ ] **Step 3: Commit** `docs: document the obtainium list import`.

Controller, after Task 4 (user approved): copy `/Volumes/POCKETNOVA/APKs/obtainium-export-2026-12-01T09-10-16.941617.json` to storage as `os/android/APKs/obtainium-apps.json`; ask before deleting the pack, Eden, gba-ds and slot files from storage.
