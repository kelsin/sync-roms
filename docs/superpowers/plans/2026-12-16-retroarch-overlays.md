# RetroArch Overlays Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep RetroArch overlays in storage as `os/overlays/<W>x<H>/<pack>/<system>/`, fill the `germantacos` pack from GitHub with a script, and copy the overlays that fit each `spruce` and `esde` card's device and systems onto it.

**Architecture:** A new `src/sync_roms/overlays.py` answers what a card gets (resolution match, systems, card paths) and prunes its own pack folders; `cli.py` wires it in next to bezels; `android_settings` points RetroArch's overlay folder at it; `tools/overlays.py` fills storage from the upstream tarball.

**Tech Stack:** Python 3.12+ stdlib (`urllib`, `tarfile`, `json`), the project's `inventory`/`s3`/`downloads`/`ui` modules, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-16-retroarch-overlays-design.md`

## Global Constraints

- Run everything with `uv run`; tests with `uv run python tools/run_tests.py` (or `uv run python -m unittest tests.test_x`). Code must run on Python 3.12.
- Test modules import `helpers` (or `isolate`) first.
- Storage is read only through `inventory`/`s3`; `s3.check_root()` before treating a missing file as absent. Catch `s3.ERRORS`.
- Storage path: `os/overlays/<W>x<H>/<pack>/<system>/<file>`; `<W>x<H>` as `devices.json` writes `resolution`.
- Card paths: `spruce` `RetroArch/.retroarch/overlay/<W>x<H>/<pack>/<system>/<file>`; `esde` `Bezels/retroarch/<pack>/<system>/<file>`. Other layouts, guest cards and Full cards (no device): nothing.
- Resolution match: exact, else width and height each within 1%; never rotated; several within 1%: the closest.
- Sync writes and prunes only inside `<card root>/<pack>/` for packs storage has (at any resolution). Never spruceOS's own folders.
- `--no-delete` keeps pruned files (listed with `list_kept`); a storage listing error prunes nothing.
- Upstream system map: `gb`,`gbl`,`gbp`→`gb`; `gbc`→`gbc`; `gba`,`gbasp`,`gbm`→`gba`; `fc`,`nes`→`nes`; `sfc`,`snes`→`snes`; `md`→`genesis`; `n64`→`n64`; `ps1`→`psx`; `poke`→`pokemini`; `pico`→`pico8`; `ngp`→`ngp`; `gcn` skipped.
- Conventional Commits; end commit messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Never write to storage from tests or while implementing; the storage step is done by hand after review, with the user's OK.

## Review Focus

1. A device whose `resolution` is missing or malformed (`steam-machine`, `windows-pc`, a typo): no overlays, no crash. Test in Task 1.
2. A card whose pack folder holds a file the user added by hand to a system the card still syncs: pruned (the folder is ours). Spruce's `tobographic/` next to it: untouched. Test in Task 1.
3. Storage unreachable or unmounted during sync: no overlay jobs, no pruning, a warning, the rest of the sync goes on. Test in Task 2.
4. An upstream `.cfg` that names a picture in another case or path (`../x.png`): treated as a missing picture (reported, skipped), never a path outside the folder. Test in Task 4.
5. A system turned off on the card (`systems_off`) or dropped from the device: its overlays pruned (sync) and not counted for `config apply`. Test in Tasks 2 and 3.

---

### Task 1: `overlays.py`: what a card gets, and pruning

**Files:**
- Create: `src/sync_roms/overlays.py`
- Test: `tests/test_overlays.py`

**Interfaces:**
- Produces:
  - `PREFIX = "os/overlays/"`
  - `match(device_res: str | None, available: Iterable[str]) -> str | None`: the storage resolution folder for a device resolution.
  - `listing() -> dict[str, int | None]`: `inventory.files(PREFIX)` without folder keys and `s3.junk` files.
  - `resolution(device: dict | None) -> str | None`: `match(device.get("resolution"), <resolutions in listing()>)`; None without a device.
  - `files(device: dict | None, systems: Iterable[str]) -> dict[str, int | None]`: keys of `os/overlays/<res>/<pack>/<system>/` for those system buckets.
  - `packs() -> set[str]`: every `<pack>` in storage, any resolution.
  - `card_root(layout_name: str, base: str, res: str) -> str | None`
  - `jobs(device, systems, layout_name, base) -> list[tuple[str, str, int | None]]` via `downloads.add_job`.
  - `prune(root: str, wanted: set[str], packs: set[str], dry_run: bool, keep: bool) -> list[str]`: card paths under `root/<pack>/` (pack in packs) not in `wanted`; removes them unless `dry_run` or `keep`, then removes the empty folders under `root/<pack>/` (and `root/<pack>` itself when empty).
  - `card_systems(card: dict, systems: list[dict]) -> set[str]`: the buckets the card has games in (direct picks, `full_system`, or its collections' locked games via `store.card_locked_games`), minus `store.systems_off(card)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_overlays.py` (patch `inventory.files` with a fake listing, as `tests/test_bezels.py` does):

```python
LISTING = {
    "os/overlays/640x480/germantacos/gb/640-480-gb-1.cfg": 80, "os/overlays/640x480/germantacos/gb/640-480-gb-1.png": 900,
    "os/overlays/640x480/germantacos/gba/640-480-gba-1.cfg": 80, "os/overlays/752x560/germantacos/gbc/a.cfg": 1,
    "os/overlays/480x800/custom/gb/gb.cfg": 86, "os/overlays/640x480/germantacos/gb/.DS_Store": 6,
    "os/overlays/640x480/": 0,
}
def test_match_exact(self): self.assertEqual(overlays.match("640x480", ["640x480", "752x560"]), "640x480")
def test_match_within_one_percent(self): self.assertEqual(overlays.match("750x560", ["640x480", "752x560"]), "752x560")
def test_match_none_outside_one_percent(self): self.assertIsNone(overlays.match("960x720", ["1024x768"]))
def test_match_never_rotated(self): self.assertIsNone(overlays.match("480x640", ["640x480"]))
def test_match_closest_of_several(self): self.assertEqual(overlays.match("1000x1000", ["1009x1000", "1003x1000"]), "1003x1000")
def test_match_bad_resolution(self):
    for bad in (None, "", "640", "axb", "0x0"): self.assertIsNone(overlays.match(bad, ["640x480"]))
def test_files_by_resolution_and_system(self):
    self.assertEqual(set(overlays.files({"resolution": "640x480"}, {"gb"})),
                     {"os/overlays/640x480/germantacos/gb/640-480-gb-1.cfg", "os/overlays/640x480/germantacos/gb/640-480-gb-1.png"})
def test_files_no_device(self): self.assertEqual(overlays.files(None, {"gb"}), {})
def test_packs_any_resolution(self): self.assertEqual(overlays.packs(), {"germantacos", "custom"})
def test_card_root(self):
    self.assertEqual(overlays.card_root("spruce", "/c", "640x480"), os.path.join("/c", "RetroArch", ".retroarch", "overlay", "640x480"))
    self.assertEqual(overlays.card_root("esde", "/c", "640x480"), os.path.join("/c", "Bezels", "retroarch"))
    self.assertIsNone(overlays.card_root("onion", "/c", "640x480"))
def test_jobs_spruce_and_esde(self):
    spruce = overlays.jobs({"resolution": "750x560"}, {"gbc"}, "spruce", "/c")
    self.assertEqual(spruce, [("os/overlays/752x560/germantacos/gbc/a.cfg",
                               os.path.join("/c", "RetroArch", ".retroarch", "overlay", "752x560", "germantacos", "gbc", "a.cfg"), 1)])
    esde = overlays.jobs({"resolution": "480x800"}, {"gb"}, "esde", "/c")
    self.assertEqual(esde, [("os/overlays/480x800/custom/gb/gb.cfg", os.path.join("/c", "Bezels", "retroarch", "custom", "gb", "gb.cfg"), 86)])
    self.assertEqual(overlays.jobs({"resolution": "640x480"}, {"gb"}, "knulli", "/c"), [])
```

Prune tests (a temp folder as `root`): `test_prune_removes_unwanted_in_packs_only` (files in `germantacos/gb/` not wanted are removed and returned; `tobographic/x.cfg` and a file at `root` stay; an emptied `germantacos/gba/` folder is gone), `test_prune_keep_and_dry_run_remove_nothing` (both return the same list, nothing removed), `test_prune_hand_added_file_in_synced_system_is_removed`. `card_systems` tests: picks in `gb`, `full_system` in `snes`, a collection game in `gba`, `systems_off: ["gb"]` → `{"snes", "gba"}`.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_overlays -v`
Expected: FAIL, `ImportError: cannot import name 'overlays'`.

- [ ] **Step 3: Implement `src/sync_roms/overlays.py`** with the signatures above. `match` parses `^(\d+)x(\d+)$` (anything else, or a 0 dimension: None), keeps candidates with `abs(w-W) <= W/100` and `abs(h-H) <= H/100`, exact first, else the smallest `abs(w-W)/W + abs(h-H)/H`. `card_systems` reuses `store.merge_lists` as `budget._merged` does and `store.card_locked_games(card, {c["id"]: c for c in collections.load_collections()}, card.get("excluded") or {})`. Module docstring states the storage and card layout.

- [ ] **Step 4: Run the tests to see them pass**

Run: `uv run python -m unittest tests.test_overlays -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/overlays.py tests/test_overlays.py
git commit -m "feat(overlays): pick a card's RetroArch overlays by resolution and system"
```

### Task 2: Sync copies and prunes overlays

**Files:**
- Modify: `src/sync_roms/cli.py` (next to `bezel_jobs` ~1835; every place `bezel_todo`/`bezel_jobs` appears: the summary lines ~2002, `todo_all` ~2020 and ~2391, the dry-run `plan_json` kinds ~2258; `prune_drivers` neighbours ~2189, their dry-run ~2287 and real ~2428 calls)
- Test: `tests/test_cli_sync.py` (next to `test_bezels_are_copied_to_bezels_for_the_cards_device_on_esde_cards`)

**Interfaces:**
- Consumes: `overlays.jobs`, `overlays.resolution`, `overlays.card_root`, `overlays.packs`, `overlays.prune` (Task 1).
- Produces: dry-run `plan_json["downloads"]` entries of kind `"overlay"`; a `🖼️ Overlays` line in the download summary.

- [ ] **Step 1: Write the failing tests** in `tests/test_cli_sync.py`, built like the bezels test (fake `s3.list_sizes` for `os/overlays/`):
  - `test_overlays_go_to_retroarch_overlay_on_spruce`: a spruce card on a 640x480 device syncing `gb` gets `RetroArch/.retroarch/overlay/640x480/germantacos/gb/<file>`; nothing for `gba` (not synced).
  - `test_overlays_go_to_bezels_retroarch_on_esde`: an esde card gets `Bezels/retroarch/<pack>/<system>/<file>`.
  - `test_no_overlays_on_guest_or_full_or_other_layouts`: guest esde card, Full card, knulli card: no `overlay` downloads in the `--dry-run --json` plan.
  - `test_overlays_pruned_inside_pack_only`: card has `.../640x480/germantacos/gba/x.cfg` (system not synced, or in `systems_off`) and `.../640x480/tobographic/y.cfg`; after sync the first is gone, the second stays; with `--no-delete` both stay.
  - `test_overlays_skipped_when_storage_listing_fails`: `os/overlays/` listing raises an `s3.ERRORS` error: warning printed, no overlay jobs, nothing pruned, exit as without overlays.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_cli_sync -k overlays -v`
Expected: FAIL (no overlay files on the card).

- [ ] **Step 3: Wire it into `cli.py`**: after `bezel_jobs`, for a non-guest card with a device, `overlay_jobs = downloads.with_sizes(overlays.jobs(device, {s["bucket"] for s in chosen}, layout_name, base))` inside `try/except s3.ERRORS` (warn `Can't list the overlays in storage: {e}`, set a flag that skips pruning). `overlay_todo = downloads.plan_downloads(overlay_jobs)`, carried everywhere `bezel_todo` is. Add `prune_overlays(dry_run)` beside `prune_drivers`, same output style (`would delete` / `🧹 Removed old overlay`; `--no-delete` → `list_kept(..., "old overlay(s)")`), using root `overlays.card_root(layout_name, base, overlays.resolution(device))`, `wanted = {p for _, p, _ in overlay_jobs}`, `packs = overlays.packs()`; called where `prune_drivers` is.

- [ ] **Step 4: Run the tests**

Run: `uv run python -m unittest tests.test_cli_sync -v`
Expected: all PASS (old bezel tests included).

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/cli.py tests/test_cli_sync.py
git commit -m "feat(sync): copy RetroArch overlays to spruce and esde cards"
```

### Task 3: `config apply` points Android's overlay folder at the card's overlays

**Files:**
- Modify: `src/sync_roms/android_settings.py:624-638` (`apply`), `src/sync_roms/settings_apply.py:75`
- Test: `tests/test_android_settings.py` (replace `test_apply_dry_run_lists_overlay_only_with_bezels` and `test_apply_no_overlay_for_seedlessds_only_bezels`)

**Interfaces:**
- Consumes: `overlays.files`, `overlays.card_systems` (Task 1).
- Changes: `android_settings.apply(target, layout, systems, dry_run, device_id=None, card=None)`; `settings_apply` passes `card=cards[target.card]`.

- [ ] **Step 1: Write the failing tests**
  - `test_apply_overlay_folder_when_card_gets_overlays`: `overlays.files` patched non-empty for the card's systems → dry run lists `overlay_directory` = `/storage/<vol>/Bezels/retroarch`.
  - `test_apply_no_overlay_folder_without_overlays`: `overlays.files` empty → no `overlay_directory`.
  - `test_apply_overlay_uses_card_systems`: assert `overlays.files` is called with the card's systems (`systems_off` left out), not the whole catalogue.
  - `test_apply_no_overlay_for_seedlessds_only_bezels`: kept, now with `os/bezels/d/seedlessds/a.png` in bezels and no overlays → none.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_android_settings -k overlay -v`
Expected: FAIL.

- [ ] **Step 3: Implement**: in `apply`, replace the `bezels.PREFIX + ... "/retroarch/"` check with `overlays.files(device, overlays.card_systems(card or {}, systems))` non-empty, where `device` is the catalogue device for `device_id` (`store.load_catalog()["devices"]` lookup, or pass it in); keep the `except s3.ERRORS` warning, now `Can't list the overlays in storage`. Drop the `bezels` import if unused.

- [ ] **Step 4: Run the tests**

Run: `uv run python -m unittest tests.test_android_settings tests.test_settings_apply -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/android_settings.py src/sync_roms/settings_apply.py tests/test_android_settings.py
git commit -m "feat(config): point Android RetroArch at the card's overlays"
```

### Task 4: `tools/overlays.py plan|apply`

**Files:**
- Create: `tools/overlays.py`
- Test: `tests/test_overlays_tool.py` (load with `helpers.load_script`, as `tests/test_dat_names.py`)

**Interfaces:**
- Produces:
  - `URL = "https://codeload.github.com/germantacos/overlays/tar.gz/refs/heads/main"`, `PACK = "germantacos"`, `SYSTEMS` (the map in Global Constraints), `SKIPPED = {"gcn"}`.
  - `download(dest: str) -> str`: fetch and extract the tarball into `dest` (`tarfile` `filter="data"`), return the single top folder.
  - `collect(src: str) -> tuple[dict[str, str], list[str]]`: `{storage key: local file}` and problem lines.
  - `plan(wanted: dict[str, str]) -> dict`: `{"upload": [keys], "delete": [keys], "same": int}` against storage's `os/overlays/*/germantacos/` files.
  - `main(argv=None) -> int`: `plan|apply`, `--yes`; apply asks once; exit 1 when an upload or delete failed.

- [ ] **Step 1: Write the failing tests** with a fake upstream tree in a temp folder:
  - `test_collect_maps_systems_and_folders`: `640-480/640-480-gbasp-1.{cfg,png,json}` with `sys: gbasp` → `os/overlays/640x480/germantacos/gba/640-480-gbasp-1.cfg` and `.png`; no `.json` key.
  - `test_collect_pairs_by_stem_not_json_cfg_field`: a `.json` whose `cfg` names another file still pairs with its own stem's `.cfg`.
  - `test_collect_keeps_pictures_a_cfg_names`: a `.cfg` with `overlays = 2` naming `a.png` and `shadow.png` → both kept under its system.
  - `test_collect_drops_unused_pictures`: a lone `x.png` → no key.
  - `test_collect_reports_missing_picture`: `.cfg` naming an absent `.png` → skipped, one problem line naming the `.cfg`.
  - `test_collect_reports_unknown_sys_and_skips_gcn`: `sys: zzz` → problem line, skipped; `sys: gcn` → skipped, no problem line.
  - `test_collect_picture_path_outside_folder_is_missing`: `overlay0_overlay = ../x.png` → reported, skipped.
  - `test_plan_new_changed_removed`: storage (patched `inventory.files`, `s3.get_bytes`) has one same file, one same-size different-content file, one stale germantacos file, one `custom` file → upload the changed and new ones, delete only the stale germantacos one, `same == 1`.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_overlays_tool -v`
Expected: FAIL (no `tools/overlays.py`).

- [ ] **Step 3: Implement `tools/overlays.py`** in `tools/dat_names.py`'s style (path setup, `usersettings`/`runtime` storage setup, `ui.confirm`, `--yes` needed without a terminal). `.cfg` pictures are the values of `overlayN_overlay = "<name>"` lines (quotes optional); a name with a path separator or not present in the folder counts as missing. Change detection: size, then sha256 of `s3.get_bytes`. `apply` calls `s3.check_root()`, uploads with `s3.put_file`, deletes with `s3.delete_keys`, prints counts. Module docstring says what it does and where it writes.

- [ ] **Step 4: Run the tests**

Run: `uv run python -m unittest tests.test_overlays_tool -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/overlays.py tests/test_overlays_tool.py
git commit -m "feat(tools): fetch the germantacos RetroArch overlays into storage"
```

### Task 5: Setup guide, wiki and CLAUDE.md

**Files:**
- Modify: `src/sync_roms/commands.py:1297-1301` (`bezels-data`), `src/sync_roms/data/setup-guide.html` (`bezels` section ~1090 and its comment ~316, ~537), `wiki/Layouts.md` (esde row line 7, spruce row, Bezels bullet line 38), `wiki/Commands.md` (`config apply` overlay sentence), `CLAUDE.md` (storage table row, Downloads `tools/overlays.py` line, What sync puts on a card bullet, `android_settings` overlay sentence)
- Test: `tests/test_setup_guide.py`

**Interfaces:**
- Consumes: `overlays.listing`, `overlays.match` (Task 1).

- [ ] **Step 1: Write the failing test** `test_guide_command_lists_devices_with_overlays` in `tests/test_setup_guide.py`: `bezels.devices` → `[]`, `overlays.listing` patched to hold `os/overlays/640x480/germantacos/gb/a.cfg` → `bezels-data` contains every `devices.json` id whose `resolution` matches 640x480 (e.g. `miyoo-a30`), sorted, no duplicates with bezel devices.

- [ ] **Step 2: Run it to see it fail**

Run: `uv run python -m unittest tests.test_setup_guide -v`
Expected: FAIL.

- [ ] **Step 3: Implement**: `guide` adds the devices `overlays.match` maps to a resolution with files (same `except (*s3.ERRORS, SystemExit)`). In the guide, the `bezels` section's `when` becomes `layout: ["esde", "spruce"]` and its lede `Bezels and overlays sync puts on the card for this device.`. Its items, in this order (menu paths through the page's `path()` helper, as the existing item does):
  1. **RetroArch overlays** (both layouts). Copy, in the page's style:
     - Where: sync copies the overlays made for this device's screen, only for the systems the card syncs: on spruce to `RetroArch/.retroarch/overlay/<W>x<H>/<pack>/<system>/` (the folder RetroArch already opens for overlays); on Android to `Bezels/retroarch/<pack>/<system>/`, where `config apply` points RetroArch's overlay folder. `germantacos` holds the [germantacos/overlays](https://github.com/germantacos/overlays) set, `custom` your own.
     - Steps (an `<ol>`): (a) start a game of the system; open `Quick Menu > On-Screen Display > On-Screen Overlay`: turn **Display Overlay** on, set **Overlay Preset** to one of the system's `.cfg` files (spruce: in `<W>x<H>/<pack>/<system>/`; Android: in `<pack>/<system>/`) and **Overlay Opacity** to 1.00. (b) open `Settings > Video > Scaling` and set it by the part of the file name after the resolution: `int-` → **Integer Scale** on, **Aspect Ratio** Core Provided; no marker → Integer Scale off, Aspect Ratio Core Provided; `off-` → Integer Scale off, Aspect Ratio Custom, then **Custom Aspect Ratio** X 0, Y 0 and the width and height from the table below. (c) save with `Quick Menu > Overrides > Save Core Overrides`, so every game of that core gets it (Save Game Overrides for one game).
     - A small table of the `off-` overlays (the only ones that need numbers, measured from each picture's transparent area): `1280x960`, `off-gba-*`, width 1280, height 852; `720x720`, `off-fc-*`, width 720, height 667.
     - One line: to turn an overlay off for a core, turn Display Overlay off and save the core override again.
  2. **Hand-made bezels** (`when: layout esde`): the existing RetroArch item's steps (Integer Scale off, custom aspect ratio, overrides), retitled, saying they are for the `custom` pack's bezels in `Bezels/retroarch/custom/<system>/`.
  3. **SeedlessDS**: unchanged (`when: layout esde`).
  Keep `tests/test_setup_guide.py` passing; add a test that the page's `bezels` section names `Save Core Overrides`, `int-` and `off-`. Update the comments that describe `bezels-data`. Wiki and CLAUDE.md: describe the storage folder, the script, what sync copies where, pruning, and the overlay folder rule, in the files' existing style.

- [ ] **Step 4: Run the tests**

Run: `uv run python tools/run_tests.py`
Expected: all PASS (`test_wiki`, `test_setup_guide` included).

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/commands.py src/sync_roms/data/setup-guide.html wiki CLAUDE.md tests/test_setup_guide.py
git commit -m "docs(overlays): document RetroArch overlays in the guide, wiki and CLAUDE.md"
```

## After the tasks (by hand, with the user's OK)

1. `uv run python tools/overlays.py plan`, then `apply` once the user approves the list.
2. Move the Zero40's bezels: `os/bezels/magicx-zero40/retroarch/gb.*` → `os/overlays/480x800/custom/gb/`, `mame-tate.*` → `os/overlays/480x800/custom/mame/`, then delete `os/bezels/magicx-zero40/retroarch/` (confirm first).
3. `uv run sync-roms sync <a spruce card> --dry-run` and an esde card's: overlay downloads listed at the right paths.
