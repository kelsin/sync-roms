# Spruce Quests App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every non-guest `spruce` card gets the Quests app (https://github.com/kelsin/spruce-quests) at `App/Quests/`, kept at its newest GitHub release.

**Architecture:** New module `src/sync_roms/spruce_quests.py`. `refresh` keeps the newest release's `quests.zip` in storage as `os/spruceos/apps/Quests-<tag>.zip` (like `android_releases.py`); `install` puts the newest stored zip on the card as `App/Quests/`, once per zip name (like `onion_surprise.install`). Called from `install_apps` in `cli.py`, which already skips guest cards and runs in dry runs too.

**Tech Stack:** Python 3.12+, stdlib `zipfile`, `unittest`, `uv`.

**Spec:** this file (design agreed in chat).

## Global Constraints

- Release facts (verified on v0.1.0): repo `kelsin/spruce-quests`; latest release from `https://api.github.com/repos/kelsin/spruce-quests/releases/latest`; exactly one asset, named exactly `quests.zip`; tags `vX.Y.Z`; zip members are plain files under `App/Quests/` (e.g. `App/Quests/config.json`, `App/Quests/quests.png`, `App/Quests/quests/core/board.py`); no prereleases.
- Before the first release that URL returns HTTP 404: treat it as nothing to do, no warning.
- `App/Quests/` is fully owned by the release: replace it whole. Never read or write `Saves/spruce-quests.json` or `Saves/spruce-quests-history.jsonl`.
- Storage writes only through `s3.py`; storage reads only through `inventory.py` (listings) and `s3.download`; catch `s3.ERRORS`.
- Refresh only when `drivers.can_write()`; without write access, install what storage has.
- Code must run on Python 3.12. Tests import `isolate` first (via `helpers`). Run tests with `uv run`.
- Conventional Commits; end commit messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- Refresh stores a new zip and `install` runs right after in the same sync: the install must see the new key (check `inventory.files` after `s3.put_file` — it is patched by `s3.py`'s writes; pin with a test).
- No network / GitHub error / 404 during a sync: one warning (none for 404), and the card still gets what storage already has.
- A bad zip (path outside `App/Quests/`, `..`, absolute path, symlink, no `config.json`, `config.json` without a string `pyuiEntry`): refused at refresh (never stored) and at install (card untouched, old `App/Quests/` kept, failure counted).
- A card whose `App/Quests/config.json` was deleted by hand while `quests_app` still names the current zip: reinstalled.
- Dry run: prints what it would store/install, writes nothing to storage, card or `cards.json`.

---

### Task 1: storage refresh and zip check

**Files:**
- Create: `src/sync_roms/spruce_quests.py`
- Modify: `src/sync_roms/runtime.py` (add `SPRUCE_APPS_PREFIX = "os/spruceos/apps/"` next to `SPRUCE_PREFIX`, with a short comment)
- Test: `tests/test_spruce_quests.py` (model the storage/GitHub mocking on `tests/test_android_releases.py`, the zip helper on `tests/test_onion_surprise.py`)

**Interfaces:**
- Produces:
  - constants `REPO = "kelsin/spruce-quests"`, `ASSET = "quests.zip"`, `ROOT = "App/Quests"`, `PATTERN = r"Quests-v\d+(\.\d+)*\.zip"`
  - `stored_name(tag: str) -> str` — `"Quests-" + tag + ".zip"`; `ValueError` unless `tag` fullmatches `v\d+(\.\d+)*`
  - `check(z: zipfile.ZipFile) -> None` — raises `ValueError` naming the problem: absolute path, `..`, a member (file or directory entry) not under `App/Quests/`, a symlink, `App/Quests/config.json` missing, or its JSON not a dict with a string `pyuiEntry`
  - `refresh(dry_run: bool) -> None` — never raises for network/storage/zip errors

- [ ] **Step 1: Write failing tests** in `tests/test_spruce_quests.py`:
  - `test_stored_name`: `stored_name("v0.1.0") == "Quests-v0.1.0.zip"`; `stored_name("nightly")` raises `ValueError`.
  - `test_check_accepts_release`: a zip with the v0.1.0 member list above (and one variant with directory entries `App/Quests/`, `App/Quests/quests/`) passes.
  - `test_check_refuses`: one subtest each for `../x`, `/abs`, `Other/x`, a symlink under `App/Quests/`, no `config.json`, `config.json` = `[]`, `config.json` without `pyuiEntry` → `ValueError`.
  - `test_refresh_stores_new_release`: GitHub mocked to return `{"tag_name": "v0.2.0", "assets": [{"name": "quests.zip", "browser_download_url": ...}]}` and the good zip; storage holds `os/spruceos/apps/Quests-v0.1.0.zip` → after `refresh(False)` storage has `Quests-v0.2.0.zip` and not `Quests-v0.1.0.zip`; output names both.
  - `test_refresh_already_stored`: storage already has `Quests-v0.2.0.zip` → no download, no write.
  - `test_refresh_404_is_quiet`: `github.json` raises `urllib.error.HTTPError(url, 404, ...)` → nothing printed to stderr/warned, nothing written.
  - `test_refresh_other_error_warns`: `OSError`/HTTP 500 → one warning containing `Quests`, nothing written.
  - `test_refresh_bad_zip_not_stored`: asset zip fails `check` → warning, storage unchanged.
  - `test_refresh_no_asset`: release without `quests.zip` → warning, nothing written.
  - `test_refresh_dry_run`: prints `would store` and the tag, writes nothing.

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_spruce_quests -v` — expect failures (module missing).

- [ ] **Step 3: Implement** `stored_name`, `check`, `refresh` in `src/sync_roms/spruce_quests.py` (module docstring one line). `refresh`: list `inventory.files(runtime.SPRUCE_APPS_PREFIX, sizes=False)`; `github.json(f"https://api.github.com/repos/{REPO}/releases/latest")` (404 `urllib.error.HTTPError` → return); pick the asset named exactly `ASSET`; skip when stored; dry run prints `🧪 Dry run: would store the Quests app <tag>`; else download with `github.get` to a temp dir, `check` it, `s3.put_file` the new key first, then `s3.delete_keys` the older keys whose name fullmatches `PATTERN` (warn per delete error, as `android_releases._update` does), and print `🧭 Quests app: <old names or "none in storage"> → <new name>`. Catch `(OSError, http.client.HTTPException, ValueError, KeyError, TypeError, zipfile.BadZipFile, *s3.ERRORS)` → `ui.warn(f"Couldn't update the Quests app in storage: {e}")`.

- [ ] **Step 4: Run** the same command — expect all pass.

- [ ] **Step 5: Commit** `feat(sync): keep the quests app's newest release in storage`.

### Task 2: install on spruce cards, wiring, docs

**Files:**
- Modify: `src/sync_roms/spruce_quests.py` (add `install`)
- Modify: `src/sync_roms/cli.py` — `install_apps` (around line 1612): add `+ spruce_quests.install(card, layout_name, base, dry_run)`; add `spruce_quests` to the `from . import ...` line (line 13, alphabetical among the `spruce_*` names); update the `install_apps` docstring to mention Quests
- Modify: `CLAUDE.md` — `os/` row of the Storage table (`os/spruceos/apps/Quests-v<version>.zip`, the newest Quests release, by sync), Card fields table (`quests_app` | sync | the Quests zip sync last put in `App/Quests/` on a `spruce` card), and one bullet under "What sync puts on a card" describing refresh + install as built
- Modify: `wiki/Layouts.md` — a bullet next to the spruceOS bullet (~line 69); `wiki/Syncing-a-card.md` line 34 — mention the Quests app among the layout's own files
- Test: `tests/test_spruce_quests.py`

**Interfaces:**
- Consumes: `refresh`, `check`, `PATTERN`, `ROOT`, `runtime.SPRUCE_APPS_PREFIX` from Task 1.
- Produces: `install(card: str, layout_name: str, base: str, dry_run: bool) -> int` (failure count).

- [ ] **Step 1: Write failing tests** (a `helpers.CardDir` class like `tests/test_onion_surprise.py`'s `Install`; mock `drivers.can_write` and `spruce_quests.refresh` where the test isn't about them):
  - `test_installs_newest_on_spruce`: storage has `Quests-v0.1.0.zip`, `Quests-v0.10.0.zip`, `Quests-v0.9.0.zip` → card's `App/Quests/config.json` is v0.10.0's; `quests_app == "Quests-v0.10.0.zip"`; returns 0.
  - `test_replaces_old_folder`: card has `App/Quests/stale.py` and `quests_app` of an older zip → `stale.py` gone, new files there; `Saves/spruce-quests.json` on the card untouched.
  - `test_same_zip_skipped`: `quests_app` equals newest and `config.json` present → no download (`s3.download` not called).
  - `test_reinstalls_when_missing`: same `quests_app`, but `App/Quests/config.json` absent → installed.
  - `test_other_layouts_untouched`: `layout_name="onion"` → returns 0, no `App/Quests`, `refresh` not called.
  - `test_nothing_in_storage`: no zip → returns 0, no folder, no field.
  - `test_bad_zip_keeps_old`: bad zip → returns 1, warning, old `App/Quests/` content intact, no `App/.Quests.new` left, field unchanged.
  - `test_dry_run`: prints `would install`, card and `cards.json` unchanged.
  - `test_refresh_only_with_write_access`: `drivers.can_write` False → `refresh` not called; True → called with `dry_run`.
  - `test_refresh_then_install_same_run`: real `refresh` with GitHub mocked, storage empty → after one `install` the card has the release (pins Review Focus item 1).

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_spruce_quests -v` — expect the new tests to fail.

- [ ] **Step 3: Implement** `install`: return 0 unless `layout_name == "spruce"`; `refresh(dry_run)` when `drivers.can_write()`; newest key via `inventory.newest(inventory.files(runtime.SPRUCE_APPS_PREFIX, sizes=False), runtime.SPRUCE_APPS_PREFIX, PATTERN)`; skip when `store.saved_card(card).get("quests_app") == name` and `App/Quests/config.json` is a file; dry run prints `🧪 Dry run: would install the Quests app <name> at App/Quests`; else `s3.download` to a temp dir, `check`, extract the files (not directory entries) into `App/.Quests.new`, `shutil.rmtree` `App/Quests`, `os.replace` the new one in, `store.update_card(card, quests_app=name)`, print `🧭 Quests app <green name> → App/Quests`. On `(OSError, zipfile.BadZipFile, ValueError, *s3.ERRORS)`: `ui.warn(f"Couldn't install the Quests app {name} on the card: {e}")`, remove `App/.Quests.new`, return 1. Then wire `cli.py` and write the docs.

- [ ] **Step 4: Run** `uv run python -m unittest tests.test_spruce_quests tests.test_wiki -v` then `uv run python tools/run_tests.py` — expect all pass.

- [ ] **Step 5: Commit** `feat(sync): install the quests app on spruce cards`.
