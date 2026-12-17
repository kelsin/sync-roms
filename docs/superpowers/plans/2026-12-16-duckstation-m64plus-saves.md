# DuckStation and M64Plus FZ saves Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `saves stash`/`apply` handle DuckStation (PS1) and M64Plus FZ (N64) on Android. `config apply` shares M64Plus FZ's `N64/GameData` folder with the Syncthing server.

**Architecture:** Two new `saves_emulators/` modules, following the pattern of the existing five. PS1 joins the Redump serial lists, so DuckStation's serial-named files are named after storage ROMs. A new `android_n64.py`, modeled on `android_ps2.py`, prepares the N64 folder and hands its path to `android_syncthing`, as `ps2` already does.

**Tech Stack:** Python 3.12+, unittest, adb (mocked in tests).

**Spec:** `docs/superpowers/specs/2026-12-16-duckstation-saves-design.md`

## Global Constraints

- Always `uv run`; tests: `uv run python tools/run_tests.py` (whole suite) or `uv run python -m unittest tests.test_x -v`. Close stdin when running them (`< /dev/null`).
- Test modules import `helpers` or `isolate` before `sync_roms`.
- Code must run on Python 3.12.
- Conventional Commits, lowercase, imperative. End every commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- DuckStation: package `com.github.stenzek.duckstation`, root `/storage/emulated/0/Android/data/com.github.stenzek.duckstation/files` (internal storage whatever the volume, like Dolphin).
- M64Plus FZ: package `org.mupen64plusae.v3.fzurita.pro`, root `/storage/<volume>/N64`.
- Never write inside `N64/GameData` apart from making the folder.
- Surgical changes only. Match the style of neighboring code (docstrings, `ui.dim`/`ui.warn`, `applied.Entry`).

## Review Focus

1. A DuckStation title that itself contains `_<digit>` (`Game_2_1.mcd`) must group as `Game_2`, slot 1 (Task 2 test).
2. DuckStation's global save states `savestate_<n>.sav` and shared cards `shared_card_<n>.mcd` must never be stashed (Task 2 test).
3. An M64Plus game folder named only `<md5>` (the app's FAT32 fallback) must still scan, with no header title (Task 3 test).
4. An M64Plus folder with only states (no SRAM or UserSaves file) must take its title from the header name (Task 3 test).
5. A malformed `folders.n64` in `syncthing_server` must warn and share nothing, like `ps2` (Task 4 test).

---

### Task 1: PS1 serial lists

**Files:**
- Modify: `src/sync_roms/serials.py` (`SYSTEMS`, module docstring)
- Modify: `src/sync_roms/saves_match.py` (`SERIAL_SYSTEMS`, `_hint` text)
- Modify: `src/sync_roms/cli.py:528` (the `saves serials` help line)
- Modify: `wiki/Saves.md:37`, `wiki/Commands.md:41`, `wiki/Emulator-saves.md:45`, `CLAUDE.md` (`serials.json (psp, ps2: …)` in the Storage table)
- Test: `tests/test_serials.py`, `tests/test_saves_match.py`

**Interfaces:**
- Produces: `serials.SYSTEMS == ("psx", "psp", "ps2")`, `saves_match.SERIAL_SYSTEMS == ("psx", "psp", "ps2")`. Task 2 relies on `saves_match.name` trying serial lists for `psx`.

- [ ] **Step 1: Write the failing tests**
  - `test_serials.py`: `test_psx_is_a_serial_system`: `assertIn("psx", serials.SYSTEMS)`; `test_lookup_psx`: write `scrapes/psx/serials.json` as `{"SCUS94163": ["Final Fantasy VII (USA) (Disc 1)"]}` with the module's existing `put` helper, then `serials.lookup("psx", "SCUS94163", {"Final Fantasy VII (USA) (Disc 1)"}) == "Final Fantasy VII (USA) (Disc 1)"`.
  - `test_saves_match.py`: a `Found("duckstation", ("psx",), ("SCUS94163",))` with that list and a storage ROM `psx/Final Fantasy VII (USA) (Disc 1).chd` names `("psx", "Final Fantasy VII (USA) (Disc 1)", "psx/Final Fantasy VII (USA) (Disc 1).chd")`. Mock storage listings and serials the way the file's existing PSP and PS2 tests do.
- [ ] **Step 2: Run them and see them fail:** `uv run python -m unittest tests.test_serials tests.test_saves_match -v < /dev/null`
- [ ] **Step 3: Implement:** add `"psx"` first in both tuples. The hint says `so PS1, PSP and PS2 saves are named after their ROMs`. The serials docstring, the cli help, the wiki lines and CLAUDE.md say "PS1, PSP and PS2" (CLAUDE.md: `serials.json (psx, psp, ps2: …)`).
- [ ] **Step 4: Run the two modules again; PASS.** Also `uv run python -m unittest tests.test_wiki -v < /dev/null`; PASS.
- [ ] **Step 5: Commit** `feat(saves): fetch the ps1 serial list for standalone emulator saves`

### Task 2: DuckStation saves module

**Files:**
- Create: `src/sync_roms/saves_emulators/duckstation.py`
- Modify: `src/sync_roms/saves_emulators/__init__.py` (import, `EMULATORS`)
- Modify: `wiki/Emulator-saves.md` (a `### DuckStation (…, system psx)` section after WatermelonDS, in the same style; drop the "Not looked at yet: DuckStation" line)
- Test: `tests/test_saves_emulators.py` (new `DuckStationTests(Base)`)

**Interfaces:**
- Consumes: `saves_emulators.Found`, `serials.normalize(serial) -> str` (strips spaces and dashes, uppercases).
- Produces: module with `ID = "duckstation"`, `NAME = "DuckStation"`, `PACKAGE = "com.github.stenzek.duckstation"`, `SYSTEMS = ("psx",)`, `PULL = ("memcards", "savestates")`, `root(volume) -> str`, `scan(local_root) -> list[Found]`, `place(rel, found_ids, local_root) -> rel`.

Scan rules (from the spec, verified against DuckStation's source):
- `memcards/<name>_<slot>.mcd` (extension case-insensitive, `<name>` greedy, `<slot>` one digit): grouped by `<name>`, kind `save`. Skip `shared_card_<n>.mcd`.
- If `<name>` fully matches `[A-Z]{4}-\d{5}` (case-insensitive), it's a serial: `ids=(serials.normalize(name),)`, no title, no stem. Otherwise `stem=name`, `title=name`.
- `savestates/<serial>_<slot>.sav` with `<slot>` digits or `resume`: grouped by `serials.normalize(serial)` as the only id, kind `state`. Skip `savestate_<n>.sav` (global slots).
- Order: Founds in sorted file name order, memcards before states, files sorted within a Found.

- [ ] **Step 1: Write the failing tests** in `DuckStationTests`:
  - `test_title_card_two_slots`: put `memcards/Final Fantasy VII_1.mcd` and `_2.mcd` → one Found, `systems ("psx",)`, `ids ()`, `title` and `stem` `"Final Fantasy VII"`, files both as `save`.
  - `test_serial_card`: `memcards/SCUS-94163_1.mcd` → `ids ("SCUS94163",)`, `title None`, `stem None`.
  - `test_name_with_underscore_digit`: `memcards/Game_2_1.mcd` → stem `"Game_2"`.
  - `test_shared_and_global_skipped`: `memcards/shared_card_1.mcd`, `savestates/savestate_3.sav` → `[]`.
  - `test_states_grouped_by_serial`: `savestates/SCUS-94163_1.sav`, `SCUS-94163_resume.sav` → one Found, `ids ("SCUS94163",)`, both `state`.
  - `test_root_and_registry`: `duckstation.root("V") == "/storage/emulated/0/Android/data/com.github.stenzek.duckstation/files"` and `saves_emulators.EMULATORS["duckstation"] is duckstation`.
  - `test_place_keeps_rel`.
- [ ] **Step 2: Run, see them fail:** `uv run python -m unittest tests.test_saves_emulators -v < /dev/null`
- [ ] **Step 3: Implement** the module (docstring like the others: `"""DuckStation (PS1 memory cards per game, save states by serial)."""`) and register it in `EMULATORS` after `watermelonds`.
- [ ] **Step 4: Run** `tests.test_saves_emulators`, `tests.test_saves`, `tests.test_save_store` and `tests.test_wiki`; PASS.
- [ ] **Step 5: Commit** `feat(saves): stash and apply duckstation saves on android`

### Task 3: M64Plus FZ saves module

**Files:**
- Create: `src/sync_roms/saves_emulators/m64plus.py`
- Modify: `src/sync_roms/saves_emulators/__init__.py`
- Modify: `wiki/Emulator-saves.md` (a `### M64Plus FZ (…, system n64)` section; remove the M64Plus FZ Pro row from "Later emulators")
- Test: `tests/test_saves_emulators.py` (new `M64PlusTests(Base)`)

**Interfaces:**
- Produces: `ID = "m64plus"`, `NAME = "M64Plus FZ"`, `PACKAGE = "org.mupen64plusae.v3.fzurita.pro"`, `SYSTEMS = ("n64",)`, `PULL = ("GameData",)`, `root(volume) -> f"/storage/{volume}/N64"`, `scan`, `place` (returns rel).

Scan rules (from the spec and the files on the Nova):
- One Found per folder `GameData/<dir>/`. `<dir>` is `<header> <country> <md5>` (md5 32 hex digits, last word) or just `<md5>`. ids `(md5.upper(),)`.
- saves: every file under `SramData/` and `UserSaves/`. states: every file under `SlotSaves/`, plus the newest `AutoSaves/*.v2.sav` by name (stamps sort as text) and its `<name>.complete` when present. `CoreConfig/` and other autosaves are left out. A folder with no stashed file gives no Found.
- title: the stem (name without its last extension) of the first file, sorted, in `SramData/` then `UserSaves/`. Otherwise `<header>` (the folder name without the last two words), or `None` for an md5-only folder. `stem` is `None`.

- [ ] **Step 1: Write the failing tests:**
  - `test_scan_nova_layout`: the exact layout from the spec (`THE LEGEND OF ZELDA (U) 57A9719AD547C516342E1A15D5C28C3D/` with the `.sra`, two autosave pairs `2026-12-16-16-17-24.v2.sav(.complete)` and `2026-12-16-16-24-33.v2.sav(.complete)`, `CoreConfig/mupen64plus.cfg`). Expect title `"Legend of Zelda, The - Ocarina of Time (U) (V1.2) [!]"`, ids `("57A9719AD547C516342E1A15D5C28C3D",)`, and files: the `.sra` as `save`, then the newer autosave and its `.complete` as `state`. No CoreConfig, no older autosave.
  - `test_states_only_title_from_header`: only `SlotSaves/x.st0` → title `"THE LEGEND OF ZELDA"`.
  - `test_md5_only_folder`: `GameData/57A9…3D/SramData/a.sra` → title `"a"`, ids the md5. With only `SlotSaves/x.st0` instead → title `None`.
  - `test_nothing_to_stash`: only `CoreConfig/` → `[]`.
  - `test_root_and_registry`.
- [ ] **Step 2: Run, see them fail.**
- [ ] **Step 3: Implement** and register after `duckstation`.
- [ ] **Step 4: Run** `tests.test_saves_emulators`, `tests.test_saves`, `tests.test_wiki`; PASS.
- [ ] **Step 5: Commit** `feat(saves): stash and apply m64plus fz saves on android`

### Task 4: Share M64Plus FZ's game data over Syncthing

**Files:**
- Modify: `src/sync_roms/data/syncthing.json`: `android.folders.n64 = {"path": "N64/GameData", "label": "n64-gamedata"}`.
- Modify: `src/sync_roms/spruce_syncthing.py` `server()`: parse an optional `folders.n64` exactly like `ps2` (same warning with `"folders.n64"` and `N64 saves aren't shared`). Return `"n64"` in the dict (docstring too).
- Modify: `src/sync_roms/android_ps2.py`: add `plays(card_name, system) -> bool` (the current `plays_ps2` body with the system as a parameter). `plays_ps2(card_name)` returns `plays(card_name, "ps2")`.
- Create: `src/sync_roms/android_n64.py`.
- Modify: `src/sync_roms/android_syncthing.py`: `apply(serial, dry_run, failed, ps2=None, card_name=None, n64=None)`, threaded through `_rest_part(..., ps2=None, n64=None)` and `_folder_part(..., ps2=None, login=None, n64=None)`. `_folder_part` adds the n64 folder the same way it adds ps2 (`("n64", srv["n64"], label, None)` and `paths["n64"] = n64`) when `srv and n64 and srv.get("n64")`.
- Modify: `src/sync_roms/android_settings.py:656-658` and `:675-677`: `n64 = android_n64.apply(serial, target, dry_run, failed)` right after the ps2 line. Pass `n64=n64` to `android_syncthing.apply`.
- Modify: docs. In `wiki/` (the page that documents `syncthing_server` and `ps2`: grep for `ps2-memcards`/`"ps2"`) and in CLAUDE.md (`syncthing_server`, the `syncthing.json` `android.folders` bullet, the `config apply` paragraph next to `android_ps2.py`), describe the optional `n64` id, the `N64/GameData` folder and the M64Plus FZ reminder. Use the same wording style as ps2.
- Test: `tests/test_spruce_syncthing.py`, new `tests/test_android_n64.py` (modeled on `tests/test_android_ps2.py`), `tests/test_android_syncthing.py`, `tests/test_android_settings.py` (the two mocked `android_syncthing.apply` lambdas at lines ~414 and ~543 take `n64=None`; also mock `android_n64.apply`).

**Interfaces:**
- Produces: `android_n64.PACKAGE = "org.mupen64plusae.v3.fzurita.pro"`, `WHERE = "M64Plus FZ"`, `gamedata(volume) -> f"/storage/{volume}/" + data()["android"]["folders"]["n64"]["path"]`, `plays_n64(card_name) -> android_ps2.plays(card_name, "n64")`, `apply(serial, target, dry_run, failed) -> str | None`.

`android_n64.apply` behavior:
- Returns None, with nothing done or printed, unless `spruce_syncthing.enabled()`, the server has an `n64` id and `plays_n64(target.card)`.
- Not installed (`pm list packages`, no wait: it's a Google Play app): `ui.dim("M64Plus FZ isn't installed: N64 saves aren't shared")`, None.
- Folder: if `adb.is_dir(serial, path)` is false, add an entry `applied.Entry(WHERE, "game data folder", None, path, False)` and `adb.shell(serial, "mkdir", "-p", path)` unless a dry run. If it exists, add the entry with `path` as both values. `applied.show(entries, dry_run)`.
- When the folder holds no game folder (`adb.shell(serial, "ls", "-1", path)` gives no line, or the folder was just made), print `📱 In M64Plus FZ's settings, set Game data storage location to External and External game data location to the SD card's N64 folder (/storage/<volume>/N64), then play a game and exit it`.
- Returns `path`. `adb.AdbError`, `OSError` and `ValueError` warn `M64Plus FZ: <e>`, add `WHERE` to `failed` and return None.

- [ ] **Step 1: Write the failing tests:**
  - spruce_syncthing: `folders.n64` a string → `server()["n64"]` is that id. Absent or `""` → None. A number → None, plus a warning containing `folders.n64`.
  - `test_android_n64.py`: no n64 id → None and no shell calls. Not installed → None, plus the dim note. Missing folder → `mkdir -p /storage/V/N64/GameData`, the reminder printed, returns the path. Dry run → no mkdir, returns the path. Existing folder with a game folder in it → no mkdir, no reminder. A device that doesn't play n64 → None. An adb error → `failed == ["M64Plus FZ"]`.
  - android_syncthing: `apply("S", False, failed, n64="/storage/V/N64/GameData")` with `SRV` plus `"n64": "n64-gamedata"` PUTs `/rest/config/folders/n64-gamedata` with that path and label `n64-gamedata`. Without the path or without the id, no n64 folder is written. ps2 and n64 together add both.
  - android_settings: the order test also records n64 and checks `android_syncthing.apply` receives it.
- [ ] **Step 2: Run, see them fail:** `uv run python -m unittest tests.test_spruce_syncthing tests.test_android_n64 tests.test_android_syncthing tests.test_android_settings tests.test_android_ps2 -v < /dev/null`
- [ ] **Step 3: Implement** the files above.
- [ ] **Step 4: Run** those modules plus `tests.test_wiki`; PASS. Then the whole suite: `uv run python tools/run_tests.py < /dev/null`; PASS.
- [ ] **Step 5: Commit** `feat(android): share m64plus fz's n64 saves over syncthing`
