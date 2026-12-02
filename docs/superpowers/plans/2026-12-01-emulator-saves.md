# Emulator Saves in Storage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `saves stash`, `saves apply` and `saves manage` keep one stash per game per card in storage at
`saves/<user>/<system>/<game>/<card>/`, covering RetroArch, muOS Pickles and the standalone Android emulators
Dolphin, PPSSPP, ARMSX2, Azahar and WatermelonDS.

**Architecture:** A storage layer (`save_store.py`) reads and writes stashes through `s3.py`/`inventory.py` with a
local cache. One module per standalone emulator (`saves_emulators/`) scans a pulled copy of its folder and says where
a stashed file goes back. A matcher (`saves_match.py`) names each game after its storage ROM through ROM header ids
(`rom_ids.py`) and Redump serial lists (`serials.py`). `android.Session` pulls and pushes each set-up emulator's
folders beside RetroArch's; `saves.py` and `saves_manage.py` switch from `~/.sync-roms/saves/` to storage.

**Tech Stack:** Python 3.12+ stdlib (`zipfile`, `struct`, `xml.etree`), the repo's `s3`, `inventory`, `picker`,
`adb`, `android` modules; `uv`; `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-01-emulator-saves-design.md`

## Global Constraints

- Always `uv run`; tests: `uv run python tools/run_tests.py` (all) or `uv run python -m unittest tests.<module> -v`.
- Runs on Python 3.12 (`requires-python`); no new dependencies.
- Every test module importing `sync_roms` imports `isolate` first (directly or through `helpers`). Storage tests use
  `helpers.StorageDir` (a throwaway `runtime.ROOT`), never real storage.
- Storage code works for a bucket and a folder: go through `s3.py`/`inventory.py`, catch `s3.ERRORS`, call
  `s3.check_root()` before treating a missing file as absent. Only `inventory.py` lists storage.
- Storage path `saves/<user>/<system>/<game>/<card>/`; `<user>` = `args.user or getpass.getuser()`, checked with
  `pages_site.valid_user`, else exit 2 with `site publish`'s rule text.
- One stash per game per card; files under `<card>/<stamp>/<emulator>/`; `stash.json` written after the files and
  naming its `stamp`; older `<stamp>/` folders deleted only after `stash.json` is written.
- A stash's files go back only to their own emulator. File memory cards (`mcd002.ps2`, any `*.ps2` file, Dolphin
  `.raw`) and Dolphin states are never stashed.
- No `note` anywhere: `stash.json` stops writing it; `w` label, Note columns and `p` prune go.
- Conventional Commits, lowercase imperative. Never write test or scratch files to real storage.

## Review Focus

1. A stash upload that fails partway (one `s3.put_file` raises): the earlier stash stays readable and whole. Test in
   Task 1.
2. A game with saves in two emulators on one card (RetroArch melonDS and WatermelonDS): one stash holding both, and
   apply putting each back into its own emulator. Test in Task 7.
3. Storage unreachable (unmounted share): every `saves` command fails with `s3.check_root`'s error, never reads it as
   "no stashes". Test in Task 1.
4. A `<game>` name holding characters a folder can't (`/`, `:`, `?`): stored under a safe name, shown with its real
   name. Test in Task 1.
5. A stash whose emulator isn't on the target device: shown locked with "<emulator> not set up", never applied.
   Test in Task 8.

---

### Task 1: Storage layer for stashes

**Files:**
- Modify: `src/sync_roms/inventory.py` (add `relist`)
- Create: `src/sync_roms/save_store.py`
- Test: `tests/test_save_store.py`, `tests/test_inventory.py`

**Interfaces:**
- Produces:
  - `inventory.relist(prefix: str) -> None`: lists `prefix` in storage itself (`s3.list_sizes(prefix)`) and replaces
    the cache's keys under it (no-op without a cache).
  - `save_store.user(args) -> str` (exit 2 on an invalid name).
  - `save_store.safe_name(text: str) -> str`: `/ \ : * ? " < > |` and control characters → `_`, trailing dots and
    spaces stripped, `""` → `_`.
  - `save_store.card_dir(user, system, game, card) -> str`: `saves/<user>/<system>/<safe game>/<safe card>/`.
  - `save_store.Entry = dict` with keys `path` (local file), `emulator`, `rel` (path under `<emulator>/`), `kind`,
    optional `core` (RetroArch, Pickles) and `pickles_rel` (Pickles ROM dir).
  - `save_store.write(user, system, game, card, layout, entries: list[Entry], now: datetime, dry_run=False) -> str`
    (returns the card folder key).
  - `save_store.stashes(user) -> list[dict]`: every valid `stash.json` as `{**data, "key": card folder key}`, sorted
    by `store.sort_key(game)`, system, card. Calls `inventory.relist` first.
  - `save_store.fetch(stash) -> str`: local folder `cache/saves/<card folder key>/<stamp>/` holding every listed file,
    downloading those missing or whose `inventory.tag` changed (tags kept in `cache/saves/.tags.json`).
  - `save_store.delete(stash, dry_run=False) -> None`: deletes every key under its card folder.
  - `save_store.move(stash, system: str, dry_run=False) -> str`: copies its keys under the new system, then deletes the
    old ones; `ValueError` unless every file's `emulator` is `retroarch`.
- `stash.json`: `{"system", "game", "card", "layout", "stashed" (ISO), "stamp" ("YYYYmmdd-HHMMSS"), "files":
  [{"emulator", "rel", "kind", "core"?, "pickles_rel"?}]}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_save_store.py` (`helpers.StorageDir`):
  - `test_write_layout`: `write("kelsin", "gc", "F-Zero GX (USA)", "POCKETNOVA", "esde", [entry rel
    "GC/USA/Card A/8P-GFZE-f_zero.dat.gci", emulator "dolphin", kind "save"], now=2026-12-01 15:18)` leaves
    `saves/kelsin/gc/F-Zero GX (USA)/POCKETNOVA/stash.json` and
    `.../POCKETNOVA/20261201-151800/dolphin/GC/USA/Card A/8P-GFZE-f_zero.dat.gci`.
  - `test_restash_replaces_only_own_card`: a second `write` from POCKETNOVA a day later leaves one `<stamp>/` (the new
    one) under POCKETNOVA; a stash under `.../RGCUBE/` is untouched.
  - `test_failed_upload_keeps_old_stash`: patch `s3.put_file` to raise `OSError` on the second file; `stashes()` still
    returns the old stash and `fetch` yields its files byte for byte.
  - `test_stash_json_written_last`: record the order of `s3.put_file`/`s3.put_text` keys; `stash.json` is last.
  - `test_safe_name`: `safe_name("Who? What: A/B")` == `"Who_ What_ A_B"`; the stash's `game` in `stash.json` keeps
    the real name.
  - `test_stashes_lists_other_machines`: put a `stash.json` straight into the storage folder after the cache is built
    (`helpers.StorageFolder.build`); `stashes()` returns it.
  - `test_unmounted_storage_fails`: `runtime.ROOT` set to a missing folder; `stashes()` raises `FileNotFoundError`.
  - `test_invalid_stash_json_skipped`, `test_move_refuses_emulator_stash`, `test_delete_removes_card_folder`.
  - `test_user_invalid_exits_2`: `user(Namespace(user="Bad Name"))` exits 2.
  In `tests/test_inventory.py`: `test_relist_replaces_prefix` (a key deleted behind the cache disappears, one added
  appears, keys outside the prefix untouched).

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_save_store tests.test_inventory -v` → FAIL
  (`ModuleNotFoundError: sync_roms.save_store`, `AttributeError: relist`).

- [ ] **Step 3: Implement** `inventory.relist` through `_patch` (like `wrote`/`removed`), and `save_store.py` with
  the interfaces above. Uploads with `s3.put_file`, `stash.json` with `s3.put_text` (`store.PRETTY` JSON), deletes
  with `s3.delete_keys`, listing with `inventory.files`, reads with `s3.download(..., storage=True)`.

- [ ] **Step 4: Run** the same command → PASS.

- [ ] **Step 5: Commit** `feat(saves): store stashes in storage, one per game per card`

### Task 2: Emulator registry, Dolphin and WatermelonDS

**Files:**
- Create: `src/sync_roms/saves_emulators/__init__.py`, `dolphin.py`, `watermelonds.py`
- Create: `tests/fixtures/emulator-saves/dolphin/8P-GFZE-f_zero.dat.gci` (the real GCI pulled from the Nova, in the
  scratchpad at `.../scratchpad/saves/gc/`)
- Test: `tests/test_saves_emulators.py`

**Interfaces:**
- Produces, in `saves_emulators/__init__.py`:
  - `@dataclass Found`: `emulator: str`, `systems: tuple[str, ...]` (candidates, first is the fallback),
    `ids: tuple[str, ...]` (normalized: upper case, no spaces or dashes), `title: str | None`, `stem: str | None`
    (a ROM stem the files are named after), `files: list[tuple[str, str]]` (`(rel, kind)`, rel `/`-separated under
    the emulator root, kind `save`|`state`).
  - `EMULATORS: dict[str, module]` keyed by each module's `ID`, in the order Dolphin, PPSSPP, ARMSX2, Azahar,
    WatermelonDS (PPSSPP, ARMSX2, Azahar added in Task 3).
- Each module defines: `ID`, `NAME`, `PACKAGE`, `SYSTEMS`, `root(volume: str) -> str` (remote root),
  `PULL: tuple[str, ...]` (sub-paths of the root to pull; `""` = all), `scan(local_root: str) -> list[Found]`,
  `place(rel: str, found_ids: tuple[str, ...], local_root: str) -> str` (rel on the target).
- Dolphin: `ID "dolphin"`, `NAME "Dolphin"`, `PACKAGE "org.dolphinemu.dolphinemu"`, `SYSTEMS ("gc",)`,
  `root` = `/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files`, `PULL ("GC",)`. One `Found` per
  `GC/<region>/Card A|Card B/*.gci`; ids `(game code,)` (4 chars at 0), title the first comment string (offset
  `0x40 + big-endian u32 at 0x3C`, 32 bytes, NUL-trimmed, Shift-JIS when not ASCII). `place`: region from the game
  code's last letter (`E` USA, `P` EUR, `J` JAP, else keep the stashed region folder), keeping the card letter and file
  name.
- WatermelonDS: `ID "watermelonds"`, `NAME "WatermelonDS"`, `PACKAGE "me.magnum.melondualds"`, `SYSTEMS ("nds",)`,
  `root(v)` = `/storage/<v>/NDS`, `PULL ("",)`. One `Found` per stem: `<stem>.sav` (save), `<stem>.ml<N>` (state);
  `stem` set, ids empty. `place` returns rel unchanged.

- [ ] **Step 1: Write the failing tests:**
  - `test_dolphin_scan_fixture`: a temp root with `GC/USA/Card A/` holding the fixture → one `Found` with
    `ids == ("GFZE",)`, `title == "F-ZERO GX"`, `files == [("GC/USA/Card A/8P-GFZE-f_zero.dat.gci", "save")]`.
  - `test_dolphin_ignores_sram_and_states`: `GC/SRAM.raw`, `StateSaves/GFZE01.s01` give no `Found`.
  - `test_dolphin_place_region`: `place("GC/EUR/Card A/8P-GFZE-f_zero.dat.gci", ("GFZE",), root)` ==
    `"GC/USA/Card A/8P-GFZE-f_zero.dat.gci"`.
  - `test_watermelonds_scan`: `NDS/Puyo.sav`, `NDS/Puyo.ml0`, `NDS/Puyo.ml3` → one `Found`, `stem "Puyo"`, kinds
    save, state, state.
  - `test_registry_ids_unique` and `test_every_module_has_interface`.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_saves_emulators -v` → FAIL (no module).
- [ ] **Step 3: Implement** the registry and the two modules.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(saves): read dolphin and watermelonds saves`

### Task 3: PPSSPP, ARMSX2 and Azahar

**Files:**
- Create: `src/sync_roms/saves_emulators/ppsspp.py`, `armsx2.py`, `azahar.py`
- Create fixtures: `tests/fixtures/emulator-saves/ppsspp/PARAM.SFO`, `armsx2/icon.sys` (real files from the scratchpad
  `.../scratchpad/saves/psp/`, `.../ps2/`)
- Test: `tests/test_saves_emulators.py`

**Interfaces:**
- Consumes: `Found`, the module contract from Task 2.
- PPSSPP: `ID "ppsspp"`, `NAME "PPSSPP"`, `PACKAGE "org.ppsspp.ppssppgold"`, `SYSTEMS ("psp",)`,
  `root(v)` = `/storage/<v>/PSP`, `PULL ("SAVEDATA", "PPSSPP_STATE")`. A `Found` per `SAVEDATA/<dir>/` (every file in
  it, kind save; ids `(dir[:9],)`, title `PARAM.SFO` `TITLE`) and per state id (`PPSSPP_STATE/<id>_<ver>_<slot>.ppst`
  and its `.jpg`, kind state; ids `(id,)`). `parse_sfo(data: bytes) -> dict[str, str | int]` is public (tests use it).
- ARMSX2: `ID "armsx2"`, `NAME "ARMSX2"`, `PACKAGE "com.armsx2"`, `SYSTEMS ("ps2",)`, `root(v)` = `/storage/<v>/PS2`,
  `PULL ("memcards/mcd001.ps2", "sstates")`. A `Found` per game folder of `memcards/mcd001.ps2/` (not
  `_pcsx2_superblock`, not files at the card root): ids `(serial,)` where folder `BASCUS-97258freqs` →
  `SCUS97258` (drop `B` + region letter, take 4 letters, `-`, 5 digits, normalize), title from `icon.sys`
  (0xC0, Shift-JIS, full width folded to ASCII with `unicodedata.normalize("NFKC")`, NULs and trailing spaces
  stripped). A `Found` per state serial: `sstates/<serial> (<CRC>).<slot>.p2s`. Only `mcd001.ps2` when it is a folder;
  card files never.
- Azahar: `ID "azahar"`, `NAME "Azahar"`, `PACKAGE "org.azahar_emu.azahar"`, `SYSTEMS ("n3ds", "3ds")`,
  `root(v)` = `/storage/<v>/3DS`, `PULL ("sdmc/Nintendo 3DS", "states")`. A `Found` per
  `sdmc/Nintendo 3DS/<id0>/<id1>/title/<high>/<low>/data/` (every file under `data/`, `00000001.metadata`
  included, kind save; ids `((high + low).upper(),)`) and per `states/<title id>.<slot>.cst` (kind state).
  `place` rewrites `<id0>/<id1>` to the target root's only `sdmc/Nintendo 3DS/<id0>/<id1>/` (the first in sorted order
  when several; the stashed ones when none).

- [ ] **Step 1: Write the failing tests:**
  - `test_parse_sfo_fixture`: `TITLE == "WipEout® Pulse"`, `SAVEDATA_DIRECTORY == "UCES00465P0000"`.
  - `test_ppsspp_scan`: `SAVEDATA/UCES00465P0000/` (fixture SFO + `PROFILE.BIN`) and
    `PPSSPP_STATE/UCUS98712_1.00_0.ppst` + `.jpg` → two `Found`s: ids `("UCES00465",)` title "WipEout® Pulse" with
    2 save files; ids `("UCUS98712",)` with 2 state files.
  - `test_armsx2_scan`: `memcards/mcd001.ps2/_pcsx2_superblock`, `.../BASCUS-97258freqs/icon.sys` (fixture),
    `sstates/SCUS-97258 (2F7B4DB8).00.p2s` → ids `("SCUS97258",)` twice; title "Amplitude Data"; superblock not in
    any `Found`.
  - `test_armsx2_skips_file_cards`: `memcards/mcd001.ps2` as a file and `memcards/mcd002.ps2` → no `Found`.
  - `test_azahar_scan_and_place`: save under ids `0*32/0*32`, state `states/000400000F700100.01.cst` → ids
    `("000400000F700100",)`; `place` onto a root whose `sdmc/Nintendo 3DS/AAAA.../BBBB.../` exists rewrites the ids.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_saves_emulators -v` → FAIL.
- [ ] **Step 3: Implement** the three modules and add them to `EMULATORS`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(saves): read ppsspp, armsx2 and azahar saves`

### Task 4: ROM header ids from storage

**Files:**
- Create: `src/sync_roms/rom_ids.py`
- Test: `tests/test_rom_ids.py`

**Interfaces:**
- Produces: `rom_ids.index(system: str) -> dict[str, list[str]]` (`{id: [storage keys]}`) for `gc`, `wii`, `3ds`,
  `n3ds`; `{}` for other systems. Cached in `cache/rom-ids.json` as `{key: [size, id or null]}`, reread for a key only
  when `inventory.files` reports another size (my call: sizes come free with the listing; `inventory.tag` would be a
  round trip per ROM).
- Header reads with `s3.read_range`:
  - `.iso`/`.gcm`: id = bytes 0..6 (ASCII).
  - `.rvz`/`.wia`: magic `RVZ\x01` or `WIA\x01` at 0; id = bytes `0x58..0x5E` (header 2's disc header copy).
  - `.3ds`/`.cci`: magic `NCSD` at 0x100; id = little-endian u64 at 0x108 as 16 upper hex digits.
  - `.zip` (3DS): its first `.3ds`/`.cci` member, read through `zipfile.ZipFile` over a seekable range-reading file
    object (`s3.read_range`), first 0x110 bytes of that member.
  - GameCube ids compare on their first 4 characters (GCI codes are 4).
- A disc of a playlist maps to the `.m3u` key (use `m3u.disc_groups` on the system's keys).

- [ ] **Step 1: Write the failing tests** (`helpers.StorageDir`, synthetic headers):
  - `test_iso_and_rvz_ids`: `gc/A (USA).iso` starting `GFZE01`, `gc/B (USA).rvz` with `RVZ\x01` and `GALE01` at
    0x58 → `index("gc") == {"GFZE01": ["gc/A (USA).iso"], "GALE01": ["gc/B (USA).rvz"]}`.
  - `test_3ds_and_zip_ids`: `n3ds/X.3ds` with `NCSD` and `0x000400000F700100` → key under `"000400000F700100"`;
    `3ds/Y.zip` holding such a `.3ds` → indexed too.
  - `test_cache_rereads_only_changed`: second `index` call reads no headers (patch `s3.read_range` and count) until a
    file's size changes.
  - `test_unreadable_header_is_none`: a 3-byte file → not in the index, cached as `null`.
  - `test_playlist_disc_maps_to_m3u`: `gc/RE Zero (USA) (Disc 1).rvz`, `(Disc 2)` and `gc/RE Zero (USA).m3u` → the
    id maps to the `.m3u` key.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_rom_ids -v` → FAIL.
- [ ] **Step 3: Implement** `rom_ids.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(saves): index rom header ids from storage`

### Task 5: Redump serial lists and `saves serials`

**Files:**
- Create: `src/sync_roms/serials.py`
- Modify: `src/sync_roms/commands.py` (parser, `saves_serials`), `src/sync_roms/cli.py` (`TOPICS["saves"]`,
  `SUBCOMMANDS`), `commands.second_words`, `README.md` (Commands table row)
- Test: `tests/test_serials.py`, `tests/test_readme.py` (must keep passing)

**Interfaces:**
- Produces:
  - `serials.URL = "http://redump.org/datfile/{system}/serial"` for `system in ("psp", "ps2")` (checked 2026-12-01:
    returns a zip with one `.dat`).
  - `serials.parse(dat_xml: str) -> dict[str, list[str]]`: each `<game name>`'s `<serial>` split on `,`, each part cut
    at `/`, normalized (upper, spaces and dashes removed) → `{serial: [game names]}`; `"UCES-00465, UCES-00465/ANZ"`
    → `UCES00465`; `"SCUS 97258"` → `SCUS97258`.
  - `serials.refresh(system: str, dry_run=False) -> int` (count): downloads, parses, writes
    `scrapes/<system>/serials.json` with `s3.put_text`; refuses unless `drivers.can_write()`.
  - `serials.lookup(system: str, serial: str, stems: set[str]) -> str | None`: the stem in `stems` (storage ROM stems
    of that system) of a name the serial maps to; else a stem in `stems` whose title (text before the first ` (`)
    equals one of those names' titles, preferring USA, then Europe, then the rest in sorted order; else None.
  - `saves serials [--dry-run]` command: refreshes `psp` and `ps2`, prints counts.
- `scrapes/<system>/serials.json` is read like other storage JSON: `s3.download(..., storage=True)` into
  `cache/serials/<system>.json` with its `inventory.tag`.

- [ ] **Step 1: Write the failing tests:**
  - `test_parse_splits_and_normalizes`: the Wipeout Pulse entries from the spec's Redump excerpt (Asia `UCAS 40179,
    UCKS 45078`; Europe `UCES-00465, UCES-00465/ANZ, UCES-00465/P`; USA `UCUS-98712`; USA Beta `UCUS-98712`) →
    `UCES00465 → ["Wipeout Pulse (Europe, Australia) (En,Fr,De,Es,It)"]`, `UCUS98712` → both USA names.
  - `test_lookup_exact`: `lookup("psp", "UCUS98712", {"Wipeout Pulse (USA) (En,Fr,De,Es,It)"})` returns it.
  - `test_lookup_other_region`: `lookup("psp", "UCES00465", {"Wipeout Pulse (USA) (En,Fr,De,Es,It)"})` returns it.
  - `test_lookup_none`: unknown serial → None.
  - `test_refresh_writes_storage` (patched download returning a zip built in the test) and
    `test_refresh_refuses_read_only`.
  - CLI: `test_saves_serials_parses` in `tests/test_saves.py::SavesCliTest`.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_serials tests.test_saves tests.test_readme -v` → FAIL.
- [ ] **Step 3: Implement** `serials.py`, the command, help text and README row.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(saves): fetch redump serial lists for psp and ps2`

### Task 6: Naming a game

**Files:**
- Create: `src/sync_roms/saves_match.py`
- Test: `tests/test_saves_match.py`

**Interfaces:**
- Consumes: `Found` (Task 2), `rom_ids.index` (Task 4), `serials.lookup` (Task 5), `inventory.files`.
- Produces: `saves_match.name(found: Found) -> tuple[str, str, str | None]` = `(system, game, key)`:
  1. `found.stem` and a storage ROM of that stem in one of `found.systems` → that system, the stem, its key.
  2. Any id in `rom_ids.index(system)` (GameCube on the first 4 characters) → the ROM's stem and key.
  3. `psp`/`ps2`: `serials.lookup(system, id, stems)` → that stem and key.
  4. Else `(found.systems[0], found.title or found.ids[0], None)`.
  `saves_match.group(founds) -> dict[tuple[str, str], list[Found]]`: Founds merged by `name` (so the WipEout save
  `UCES00465` and state `UCUS98712` land on one game).

- [ ] **Step 1: Write the failing tests** (patch `inventory.files`, `rom_ids.index`, `serials.lookup`):
  - `test_stem_match`, `test_header_id_match_gc_four_chars`, `test_azahar_picks_n3ds`,
    `test_serial_match_joins_save_and_state` (both PSP Founds → one group `("psp", "Wipeout Pulse (USA)
    (En,Fr,De,Es,It)")`), `test_title_fallback`, `test_id_fallback` (no title).
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_saves_match -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(saves): name emulator saves after their storage roms`

### Task 7: Android session for emulators, and `saves stash` to storage

**Files:**
- Modify: `src/sync_roms/android.py` (`Session`, `open_session`), `src/sync_roms/saves.py` (`pick_stash`, `_stash`,
  `stash_command`), `src/sync_roms/commands.py` (`--user` on `stash`, `apply`, `manage`)
- Test: `tests/test_saves.py`, `tests/test_android.py`

**Interfaces:**
- Consumes: `save_store.write`, `save_store.user` (Task 1), `EMULATORS` (Tasks 2–3), `saves_match.group` (Task 6).
- Produces:
  - `android.Session.emulators: dict[str, str]` (emulator id → local root under `base/emulators/<id>/`), filled by
    `open_session` for each `EMULATORS` module whose `PACKAGE` is installed (one `pm list packages`) and whose
    `root(volume)` is a folder, pulling each `PULL` sub-path. `Session.remote(local)` also maps those roots back;
    `Session.packages(paths) -> set[str]` gives the packages owning written paths.
  - `saves.NAME_SORT = picker.Sort(("name", "system", "year"))` used by the stash, apply and manage lists.
  - `saves.pick_stash(games, names) -> list[tuple[str, str]] | None`: the picked `(system, game)` keys; one screen,
    no file screen.
- Stash flow: RetroArch/Pickles files as today (`scan`/`muos_saves.scan`) become `Entry`s with emulator `retroarch`
  or `pickles`; each set-up emulator's `scan` Founds go through `saves_match.group`; both merge by `(system, game)`
  (a RetroArch stem keyed like `names` keys); every file of each picked game goes to `save_store.write` with one `now`.
  Mounted card folders stay RetroArch and Pickles only.

- [ ] **Step 1: Write the failing tests:**
  - `test_stash_one_screen_all_files` (one `lists([True])` call, every file of the game uploaded).
  - `test_stash_sorted_by_name` (labels in name order though years differ).
  - `test_stash_to_storage_layout` (keys under `saves/<user>/gba/Game/POCKETNOVA/<stamp>/retroarch/`).
  - `test_stash_emulators_over_adb`: session with `emulators={"dolphin": root with the GCI fixture,
    "watermelonds": root with NDS files}`; patched `saves_match.name` → stashed under `gc/F-Zero GX (USA)` and
    `nds/<stem>`.
  - `test_two_emulators_one_game_one_stash`: RetroArch melonDS `Puyo.srm` and WatermelonDS `NDS/Puyo.sav` → one
    `stash.json` with files of both emulators.
  - `test_stash_user_flag` (`--user bob` → `saves/bob/`), `test_stash_dry_run_writes_nothing`.
  - In `tests/test_android.py`: `test_open_session_pulls_installed_emulators` (fake `adb.shell`/`adb.pull`: Dolphin
    installed, PPSSPP not → only `emulators["dolphin"]`) and `test_remote_maps_emulator_paths`.
  - Update existing `StashCommandTest`/`AndroidCommandTest` tests that read `saves.load_stashes()` to read
    `save_store.stashes(user)`.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_saves tests.test_android -v` → FAIL.
- [ ] **Step 3: Implement.** `write_stash`, `stash_root`, `load_stashes`, `_file`, `FILES_SORT` and the file screen
  go once nothing uses them.
- [ ] **Step 4: Run** → PASS, then `uv run python tools/run_tests.py` → all pass.
- [ ] **Step 5: Commit** `feat(saves): stash every emulator's saves to storage`

### Task 8: `saves apply` from storage

**Files:**
- Modify: `src/sync_roms/saves.py` (`pick_apply`, `_apply`, `apply_command`), `src/sync_roms/muos_saves.py` (read
  stashes through `save_store`)
- Test: `tests/test_saves.py`, `tests/test_muos_saves.py`

**Interfaces:**
- Consumes: `save_store.stashes`, `save_store.fetch` (Task 1), `EMULATORS` `place` (Tasks 2–3), `Session.emulators`,
  `Session.packages` (Task 7).
- Rows: one per stash (game per card), `NAME_SORT`; columns From, Stashed, Saves, Emulator (RetroArch cores, else the
  emulator `NAME`s, comma-joined), On card. No Note. A row whose standalone emulators are none set up on the target is
  `locked` with `locked_note` "<NAME> not set up on <card>". Two rows of one game stay refused.
- Each stash's files apply per emulator: `retroarch`/`pickles` through today's `plan_apply`/`muos_saves.plan_apply`
  with `fetch(stash)/<stamp>/<emulator>` as the stash dir; emulator files to
  `session.emulators[id] / module.place(rel, ids, root)`, skipped (warned, named) when that emulator isn't set up.
  Differing files asked about once, as today. Before pushing, `android.wait_closed(serial, pkg)` for each package of
  `Session.packages(written)`.

- [ ] **Step 1: Write the failing tests:**
  - `test_apply_rows_from_storage_per_card` (MM2 from POCKETNOVA and RGCUBE → two rows, picking both refused).
  - `test_apply_columns_no_note`, `test_apply_sorted_by_name`.
  - `test_apply_emulator_to_own_folder` (Dolphin stash with EUR region on a USA code lands in
    `emulators/dolphin/GC/USA/Card A/`), `test_apply_never_crosses_emulators` (WatermelonDS file never in
    `RetroArch/saves`).
  - `test_apply_locked_when_emulator_missing` (row locked, note text exact).
  - `test_apply_waits_for_each_emulator` (`wait_closed` called with `"org.dolphinemu.dolphinemu"` before push).
  - `test_apply_differs_asks` (existing behaviour kept for an emulator file).
  - `tests/test_muos_saves.py`: Pickles stash applied from storage to its paths.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_saves tests.test_muos_saves -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS, then `uv run python tools/run_tests.py` → all pass.
- [ ] **Step 5: Commit** `feat(saves): apply stashes from storage to each emulator`

### Task 9: `saves manage` on storage

**Files:**
- Modify: `src/sync_roms/saves_manage.py`, `src/sync_roms/commands.py` (`--user`)
- Test: `tests/test_saves_manage.py`

**Interfaces:**
- Consumes: `save_store.stashes`, `fetch`, `delete`, `move` (Task 1), `saves.NAME_SORT` (Task 7).
- Rows from `save_store.stashes(user)`, apply's columns. `KEY_HELP` and `HINT` become
  `"Enter files · m move · d delete · Esc done"`. `m` on a stash with any non-`retroarch` file shows the note
  "Only RetroArch stashes can move to another system". `d` lists the stashes (game, system, card) and asks
  `ui.confirm` (default no; `--yes` answers yes), then `save_store.delete`. `set_label`, `prune_picks`, `_label`,
  `on_note`, the Note column and `unreadable` rows go (an invalid `stash.json` is skipped by `stashes`).

- [ ] **Step 1: Write the failing tests:** `test_manage_rows_from_storage`, `test_manage_hint_text` (exact string),
  `test_move_refused_for_emulator_stash` (note text exact), `test_move_retroarch_stash`,
  `test_delete_asks_and_deletes`, `test_delete_declined_keeps`, `test_no_label_or_prune_keys` (`w`, `p` do nothing).
  Delete tests for removed features.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_saves_manage -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(saves): manage stashes in storage`

### Task 10: Docs

**Files:**
- Modify: `CLAUDE.md` (Storage table rows `saves/` and `scrapes/<system>/serials.json`; the "personal data is never
  read from or written to storage" line gains "except saves (`saves/<user>/`)"; Personal data: drop `saves/`, add
  `cache/saves/`, `cache/rom-ids.json`, `cache/serials/`), `README.md` (`saves` section: storage layout, emulators,
  one stash per game per card, `--user`; data folder paragraph; Commands table text), `src/sync_roms/cli.py`
  (`TOPICS["saves"]` summary "copy saves and states of RetroArch and standalone emulators to and from storage")
- Create: `docs/emulator-saves.md`: per supported emulator its folders and file names (from the spec), then the
  "Later emulators" table and the steps to add one (set its data folder on the SD card, make a save and a state, read
  them over adb, add a module and a test with real files).
- Test: `tests/test_readme.py`

- [ ] **Step 1: Edit the docs.**
- [ ] **Step 2: Run** `uv run python tools/run_tests.py` → all pass.
- [ ] **Step 3: Commit** `docs(saves): document emulator saves in storage`

### Task 11: Old local stashes (by hand, with the user)

- [ ] **Step 1:** Stash nothing new; copy `~/.sync-roms/saves/snes/Chrono Trigger (USA)/<stash>/` files to
  `saves/kelsin/snes/Chrono Trigger (USA)/<card from its stash.json>/<stamp>/retroarch/` with a `stash.json` in the
  new shape (via a one-off `uv run python -I` snippet using `save_store.write`, not committed).
- [ ] **Step 2:** Run `uv run sync-roms saves manage` and check the Chrono Trigger row and its files.
- [ ] **Step 3:** Ask the user, then delete `~/.sync-roms/saves/snes/Super Mario All-Stars + Super Mario World (USA)/`
  and the rest of `~/.sync-roms/saves/`.
