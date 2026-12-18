# Per-card RetroAchievements and Syncthing switches Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A card's `retroachievements: false` makes sync and `config apply` clear the RetroAchievements login on that device and turn achievements off; a card's `syncthing` field also gates Android and EmuDeck.

**Architecture:** Two helpers in `store.py` decide per card; every RetroAchievements writer (RetroArch cfg, standalone emulators, spruce, Knulli) takes the card and swaps its wanted values for "cleared" values when off; every Syncthing gate that calls `spruce_syncthing.enabled()` without a card gets the card name. The card editor's S menu and `cards list` show both.

**Tech Stack:** Python 3.12+, unittest, `uv`.

**Spec:** `docs/superpowers/specs/2026-12-18-card-ra-syncthing-switches-design.md`

## Global Constraints

- Run everything with `uv run` (`uv run python -m unittest tests.test_x`); never bare `python`.
- Every test module that imports `sync_roms` imports `isolate` first (directly or via `helpers`).
- Code must run on Python 3.12.
- `retroachievements` is on when absent and stored only as `false` (`store.set_card_flag`).
- Off writes cleared values whatever the `ra_*` settings say; only keys that differ produce changed entries.
- Syncthing off only skips; it never removes anything from a device.
- Global `syncthing: false` still wins (`spruce_syncthing.enabled` already does this).
- Passwords, tokens and API keys are never printed (existing `secret`/`HIDDEN` handling stays).
- Conventional Commits, lowercase, imperative. End commit messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- Card off but no `ra_*` settings at all: still clears (Task 2, 3, 4 tests cover "no settings").
- RetroArch cfg with a stored `cheevos_token` and an already-empty username: the token must still be cleared, and no entry may appear twice (Task 2).
- Device already clean: off produces no changed entries, so a real run writes nothing and stops no emulator (Task 3: `_one` returns before `_may_write`).
- PPSSPP with no token file: off must not create one (Task 3).
- A card name passed for Android whose `cards.json` entry has `syncthing: false` while the global setting is on: Syncthing-Fork, PS2 and N64 sharing and the Syncthing cfg keys all skipped (Task 5).

---

### Task 1: Card helpers, RAOfflineProxy gating, card editor and `cards list`

**Files:**
- Modify: `src/sync_roms/store.py` (next to `card_flag`, ~line 302)
- Modify: `src/sync_roms/raofflineproxy.py:65`, `src/sync_roms/android_settings.py:376` and `:595`
- Modify: `src/sync_roms/cardedit.py` (S menu ~470-515, add `toggle_flag` use; `toggle_syncthing` exists)
- Modify: `src/sync_roms/commands.py:470-510` (`cards list` rows/columns)
- Test: `tests/test_cardedit.py`, `tests/test_store.py` (or the module that already tests `card_flag`), `tests/test_commands.py` (cards list), existing RAOfflineProxy tests

**Interfaces:**
- Produces: `store.ra_enabled(entry) -> bool` (`card_flag(entry, "retroachievements")`); `store.proxy_enabled(entry) -> bool` (`card_flag(entry, "raofflineproxy") and ra_enabled(entry)`). Syncthing keeps `spruce_syncthing.enabled(name)`.

- [ ] **Step 1: Write failing tests**
  - `test_ra_enabled_default_on`: `store.ra_enabled({})` is True; `{"retroachievements": False}` False.
  - `test_proxy_enabled_needs_retroachievements`: `{"retroachievements": False}` → `proxy_enabled` False; `{}` True; `{"raofflineproxy": False}` False.
  - `raofflineproxy.install` on a card with `retroachievements: False` (and no `raofflineproxy` field) returns 0 and copies nothing (mirror the existing raofflineproxy-off test).
  - `android_settings` Obtainium/APK rule: with `retroachievements: False`, the RAOfflineProxy entry is left out exactly as with `raofflineproxy: False` (mirror the existing test for `proxy_on`).
  - S menu: a row starting `🎖️ RetroAchievements` exists on every card (esde and spruce); pressing it toggles `cards.json` `retroachievements` to `false` and back (field removed). Follow `test_settings_menu_toggles_raofflineproxy_and_shifts_the_systems_entries`.
  - S menu: a row starting `🔄 Syncthing` exists on an Android `esde` card (e.g. device `retroid-pocket-nova`) and on an `emudeck` card, and still not on a non-Android `esde` card (`windows-pc` or `full`); toggling it on the Android card stores `syncthing: false`.
  - `cards list`: an esde Android card with `syncthing: false` shows Syncthing off; one with `retroachievements: false` shows RAOfflineProxy off and RetroAchievements off.
- [ ] **Step 2: Run them, expect FAIL** — `uv run python -m unittest tests.test_cardedit tests.test_store` (and the other touched modules).
- [ ] **Step 3: Implement**
  - The two helpers in `store.py` (docstrings in the file's style).
  - Replace `store.card_flag(..., "raofflineproxy")` with `store.proxy_enabled(...)` at the three sites and in `commands.py`'s cards list.
  - S menu rows, exact labels: `f"🎖️ RetroAchievements (your login on this device; off clears it): {state(store.ra_enabled(entry))}"` placed right before the RAOfflineProxy row; `f"🔄 Syncthing (saves and states sync between devices): {state(spruce_syncthing.enabled(name))}"` moved out of the spruce-only block, shown when the layout is `spruce` or `emudeck` or `android.is_android(entry)`, placed after the Kids mode row. Re-map the index dispatch (prefer computing the dispatch from a list of (label, action) pairs over hardcoded index numbers, if that keeps the change small). Toggle RA with the existing `toggle_flag(name, "retroachievements")`.
  - `cards list`: add a `🎖️` column for `store.ra_enabled`; the `syncthing` value is `spruce_syncthing.enabled(name)` for spruce, emudeck and Android cards (False otherwise).
- [ ] **Step 4: Run them, expect PASS**, then `uv run python tools/run_tests.py`.
- [ ] **Step 5: Commit** `feat(cards): add a per-card retroachievements switch to the s menu`

### Task 2: RetroArch cfg (Android and EmuDeck)

**Files:**
- Modify: `src/sync_roms/android_settings.py:44-77` (`cfg_wanted`, `cfg_entries`), callers at `:210` and `:319`
- Modify: `src/sync_roms/steamos_settings.py:188-226` (`apply` gains `card=None`), `src/sync_roms/settings_apply.py` (passes `name` to `steamos_settings.apply`)
- Test: `tests/test_android_settings.py`, `tests/test_steamos_settings.py` (or wherever `steamos_settings` is tested)

**Interfaces:**
- Consumes: `store.ra_enabled(entry)`.
- Produces: `android_settings.cfg_wanted(overlay_dir=None, platform="android", device_id=None, card=None)` where `card` is a card name (or None: behaves as today, on). `RA_CLEARED = {"cheevos_enable": "false", "cheevos_username": "", "cheevos_password": "", "cheevos_token": ""}`. `steamos_settings.apply(base, layout, systems, dry_run, card=None)`.

- [ ] **Step 1: Write failing tests**
  - `test_cfg_wanted_ra_off_clears`: card saved with `retroachievements: False`, settings `ra_mode: "Hardcore"`, `ra_username`, `ra_password` set → `cfg_wanted(card=name)` contains exactly `RA_CLEARED`'s four keys with those values and no `cheevos_hardcore_mode_enable`.
  - `test_cfg_wanted_ra_off_without_settings`: no `ra_*` settings → still the four cleared keys.
  - `test_cfg_entries_ra_off_clears_token`: text with `cheevos_username = ""`, `cheevos_token = "abc"`, `cheevos_password = ""` and wanted = `RA_CLEARED` → exactly one `cheevos_token` entry, changed, new `""`, secret; no duplicate keys in the result.
  - `test_cfg_entries_ra_off_already_clean`: text already cleared and `cheevos_enable = "false"` → no changed entry.
  - `test_cfg_wanted_syncthing_off_for_card`: global `syncthing` unset, card `syncthing: False` → none of `syncthing.json`'s `retroarch` keys, no `savefile_directory`/`savestate_directory`, no `savestate_auto_save`.
  - `steamos_settings.apply` called with a card whose `retroachievements` is false writes the cleared keys (follow the existing steamos apply test's fake files).
- [ ] **Step 2: Run, expect FAIL** — `uv run python -m unittest tests.test_android_settings`.
- [ ] **Step 3: Implement**
  - `cfg_wanted`: read the card entry once (`store.saved_card(card)` when card is given); `spruce_syncthing.enabled(card)` for the Syncthing block; when `not store.ra_enabled(entry)`, `wanted.update(RA_CLEARED)` instead of the `RA_MODES`/login lines.
  - `cfg_entries`: when `wanted` has `cheevos_token`, skip the password filter and the appended token entry (the wanted entry already clears it).
  - Pass `card=target.card` at both Android callers, and `card` through `steamos_settings.apply` (from `settings_apply.run`'s `name`).
- [ ] **Step 4: Run, expect PASS**, then the full suite.
- [ ] **Step 5: Commit** `feat(config): clear retroarch's retroachievements login on cards with it off`

### Task 3: Standalone emulators

**Files:**
- Modify: `src/sync_roms/android_emulators.py` (`plan`, `_one`, `apply`), `src/sync_roms/android_settings.py:~657,677` (callers pass the card)
- Test: `tests/test_android_emulators.py`

**Interfaces:**
- Consumes: `store.ra_enabled(entry)`.
- Produces: `android_emulators.plan(emu, text, token_text, settings, off=False) -> (entries, values, login)`; with `off=True`, `values` holds the cleared keys and `login` is always False; `_one` gets `off` and, when off, also returns a `clear_token: bool` path for PPSSPP's token file. `apply(serial, target, dry_run, failed, device_id=None)` reads `store.ra_enabled(store.saved_card(target.card))` itself.

- [ ] **Step 1: Write failing tests**
  - `test_plan_off_clears_dolphin`: Dolphin text `[Achievements]\nEnabled = True\nUsername = kelsin\nApiToken = t\n` → values `{"Enabled": "False", "Username": "", "ApiToken": ""}`, login False, the login entry secret.
  - `test_plan_off_armsx2_only_login`: ARMSX2 text with `Username`/`Token` set → values `{"Username": "", "Token": ""}` (no enabled key).
  - `test_plan_off_flycast_words`: Flycast → `Enabled = no`.
  - `test_plan_off_already_clean`: Dolphin text with `Enabled = False`, empty user and token → values `{}`.
  - `test_one_off_ppsspp_empties_token_file`: with a token file holding `t`, a real run pushes an empty token file and `AchievementsUserName =` ; with no token file, nothing is pushed for it.
  - `test_apply_off_never_fetches_token`: `ra_token` patched to fail the test if called; card `retroachievements: False`, settings with user and password.
  - `test_one_off_clean_device_does_not_stop_emulator`: running emulator, already-clean file → `_may_write` not called.
- [ ] **Step 2: Run, expect FAIL** — `uv run python -m unittest tests.test_android_emulators`.
- [ ] **Step 3: Implement** — in `plan`, when `off`: an `enabled` entry with flag False (via `_bool_entry`) where `emu["enabled"]`; a `login` entry (secret) whose old is the current user (or token presence) and new `""`, adding `emu["user"]: ""` and `emu["token_key"]: ""` to `values` only when either is non-empty. In `_one`, PPSSPP's token file is written empty when off and the file exists with content. Dolphin's control binds are unaffected.
- [ ] **Step 4: Run, expect PASS**, then the full suite.
- [ ] **Step 5: Commit** `feat(config): clear the standalone emulators' retroachievements login on cards with it off`

### Task 4: spruce and Knulli

**Files:**
- Modify: `src/sync_roms/spruce_settings.py` (`wanted`, `_api_key`/`_key_entries`/`_install_key`, `entries`, `install`), `src/sync_roms/knulli_conf.py` (`ra_values`, `wanted_settings`, `wanted`, `entries`, `install`)
- Test: `tests/test_spruce_settings.py`, `tests/test_knulli_conf.py`

**Interfaces:**
- Consumes: `store.ra_enabled(entry)`.
- Produces: `spruce_settings.wanted(card=None)`; `spruce_settings.CLEARED = {"modeToggle": "Disabled", "username": "", "password": "", "webApiKey": "", "enableOfflineProxy": "False"}`; `knulli_conf.ra_values(card=None)`; `knulli_conf.CLEARED = {"global.retroachievements": "0", "global.retroachievements.username": "", "global.retroachievements.password": "", "global.retroachievements.webapikey": ""}`. Every function on the path from `install`/`entries` to these takes the card name.

- [ ] **Step 1: Write failing tests**
  - spruce: card `retroachievements: False` with `ra_*` set → the RetroAchievements block's `selected` values become `CLEARED`'s; `raproxyUsageStats` untouched; password and key not printed.
  - spruce: `Saves/cheevos/apikey.txt` holding a key is removed on a real run, listed (secret) on a dry run, and a card without the file gets no entry.
  - spruce: card off, block already cleared → file unchanged (byte for byte).
  - Knulli: card off → `knulli.conf` gets `CLEARED`'s four lines (existing lines edited in place; missing ones appended per `merge`), `global.retroachievements.hardcore` untouched; no `ra_api_key` warning.
  - Both: card on → unchanged behaviour (existing tests keep passing).
- [ ] **Step 2: Run, expect FAIL** — `uv run python -m unittest tests.test_spruce_settings tests.test_knulli_conf`.
- [ ] **Step 3: Implement** — when off, return `CLEARED` from `wanted`/`ra_values` (no settings read); `_api_key` returns None when off and a separate removal path handles the file (real run: delete it with `os.remove` and print `🏆 RetroAchievements Web API key removed from Saves/cheevos/apikey.txt`; dry run: a dim "would remove" line).
- [ ] **Step 4: Run, expect PASS**, then the full suite.
- [ ] **Step 5: Commit** `feat(config): clear spruce and knulli retroachievements logins on cards with it off`

### Task 5: Syncthing card field on Android and EmuDeck

**Files:**
- Modify: `src/sync_roms/android_syncthing.py:375`, `src/sync_roms/android_ps2.py:35`, `src/sync_roms/android_n64.py:22`, `src/sync_roms/steamos_syncthing.py:216-218` (`apply(paths, dry_run, failed, card=None)`), `src/sync_roms/steamos_settings.py:226` (passes card from Task 2)
- Test: `tests/test_android_syncthing.py`, the ps2/n64 tests, `tests/test_steamos_syncthing.py`

**Interfaces:**
- Consumes: `steamos_settings.apply(..., card=None)` from Task 2.
- Produces: `steamos_syncthing.apply(paths, dry_run, failed, card=None)`.

- [ ] **Step 1: Write failing tests** — for each of the four: global `syncthing` unset, card entry `syncthing: False` → returns before any adb/REST/subprocess call (patch `adb.shell` / `find` to fail the test); card without the field on a device with no `"syncthing": false` → runs as today.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** — `spruce_syncthing.enabled(card_name)` / `enabled(target.card)` / `enabled(card)` at each gate.
- [ ] **Step 4: Run, expect PASS**, then the full suite.
- [ ] **Step 5: Commit** `feat(config): honour a card's syncthing switch on android and emudeck`

### Task 6: Docs

**Files:**
- Modify: `CLAUDE.md` (Card fields table: new `retroachievements` row after `theme`/`raofflineproxy`; `syncthing` row drops "Android and SteamOS follow only the setting" and says spruce, Android and EmuDeck), `wiki/Cards.md`, `wiki/Syncing-a-card.md` (S menu rows and card fields), any wiki page `tests/test_wiki.py` checks for card fields.
- Test: `tests/test_wiki.py`

- [ ] **Step 1:** Write the docs: what off does on each layout (one line each, as in the spec), that it clears a login typed on the device too, and that RAOfflineProxy is off with it.
- [ ] **Step 2:** `uv run python tools/run_tests.py` — all pass.
- [ ] **Step 3: Commit** `docs: describe the per-card retroachievements and syncthing switches`
