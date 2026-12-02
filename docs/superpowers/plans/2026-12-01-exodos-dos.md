# eXoDOS in storage and on cards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `sync-roms exo import` copies eXoDOS's zips into storage's `dos/` unchanged and a converted DOSBox Pure `.conf` per game into `os/dosbox/conf/`; sync puts each `.conf` beside its zip (hidden from the game list) on Spruce, ES-DE, EmuDeck and Knulli cards, and sync / `config apply` set DOSBox Pure to read it and to quit back to the list.

**Architecture:** Three new modules: `exo_conf.py` (pure eXo `dosbox.conf` → DOSBox Pure text), `exo_import.py` (the `exo import` command: read the pack, plan, upload with the existing upload pool and progress bar), `dosbox_conf.py` (sync's `.conf` jobs, names to hide, and the DOSBox Pure core-option lines for every layout). Existing sync code gains small hooks: ROM jobs, `find_extras`, `card_only`, the mirror, Spruce's ignore list, ES-DE's hidden entries, `config apply` for Spruce, Android, EmuDeck and Knulli.

**Tech Stack:** Python 3.12+ stdlib (`zipfile`, `re`), sync-roms' `upload`, `inventory`, `s3`, `cardfs`, `adb`; `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-01-exodos-dos-design.md`

## Global Constraints

- Code runs on Python 3.12 to 3.15; run everything with `uv run` (`uv run python tools/run_tests.py` for the suite).
- Every test module that imports `sync_roms` imports `isolate` first (directly or through `helpers`).
- Never write to the eXo pack folder; never rename, repack or recompress a zip; never put a `.conf` under `dos/`.
- Storage keys: zips `dos/<zip file name>`; confs `os/dosbox/conf/<zip stem>.conf` (`dosbox_conf.PREFIX = "os/dosbox/conf/"`).
- `.conf` layouts: `dosbox_conf.LAYOUTS = ("spruce", "esde", "emudeck", "knulli")`; all others get zips only.
- Core options set together everywhere: `dosbox_conf.CORE_OPTIONS = {"dosbox_pure_conf": "outside", "dosbox_pure_menu_time": "0"}`; Knulli keys are `dos.retroarchcore.<option>`.
- Converted conf text: CRLF line ends, deterministic (same input → same bytes).
- Storage writes go through `upload.run_uploads` (it copies to a storage folder or uploads to a bucket, in parallel) after one confirmation, with its normal display (`quiet=False`): the progress bar, the files in flight beneath it, a line per finished file. `--dry-run` writes nothing anywhere.
- Commits: Conventional Commits, lowercase imperative, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Docs that tests check: README Commands table (`tests/test_readme.py`), `cli.TOPICS`, `cli.SUBCOMMANDS`, `commands.COMMANDS`, `commands.second_words`.

## Review Focus

1. **A zip with no `!dos` partner, or a `!dos` folder with no `dosbox.conf`** → the zip still uploads, the game is reported "no conf", nothing raises. Test in Task 3.
2. **A rerun after an interrupted import** → zips already in storage at the same size and confs with the same content are not uploaded again; only the rest goes. Test in Task 3.
3. **A card whose DOS game is deselected** → its `.conf` is removed with the zip by the extras sweep, and a `.conf` whose zip is still listed is never offered for deletion. Test in Task 4.
4. **`upload` or `diff` from a card's DOS folder** → a `.conf` beside its `.zip` is not uploaded as a ROM; a lone `.conf` (no zip beside it) still is. Test in Task 4.
5. **A `DOSBox-pure.opt` that has CRLF line ends, other options, or the option already set** → only the two lines change, line ends kept, an already-right file is not rewritten. Test in Task 2.

---

### Task 1: `exo_conf.convert`: eXo config → DOSBox Pure `.conf`

**Files:**
- Create: `src/sync_roms/exo_conf.py`
- Create: `tests/fixtures/exo-conf/` (real configs copied from `/Volumes/RetroRocket/eXoDOS/Content/!DOSmetadata.zip`, path `eXo/eXoDOS/!dos/<short>/dosbox.conf`, saved as `<short>.conf`: `brixII`, `11thHour`, `AirBucks`, `$takes` (C: = `.\eXoDOS`), `Arcticfo` (C: on a subfolder), `bardtal2` (another game's folder))
- Test: `tests/test_exo_conf.py`

**Interfaces:**
- Produces: `exo_conf.Result = NamedTuple("Result", text: str | None, kind: str, reason: str | None)` with `kind` one of `"clean"`, `"subst"`, `"approximate"`, `"skipped"` (`text` is `None` only for `"skipped"`); `exo_conf.convert(short: str, source: str) -> Result` (`short` the game's `!dos` folder and zip folder name, `source` the eXo config text, any line ends).

- [ ] **Step 1: Write the failing tests** (`tests/test_exo_conf.py`, fixtures read with `open(..., newline="")`)

```python
class ConvertTest(unittest.TestCase):
    def conv(self, short):
        return exo_conf.convert(short, fixture(short))

    def test_plain_game_drops_mount_and_cds_into_its_folder(self):
        r = self.conv("brixII")
        self.assertEqual(r.kind, "clean")
        auto = r.text.split("[autoexec]\r\n", 1)[1]
        self.assertNotIn("mount c", auto.lower())
        self.assertTrue(auto.startswith("@echo off\r\nc:\r\ncd \\brixII\r\n"))
        self.assertIn("@BRIX2\r\nexit\r\n", auto)

    def test_cd_images_become_paths_on_c(self):
        auto = self.conv("11thHour").text.split("[autoexec]\r\n", 1)[1]
        for n, d in zip("1234", "defg"):
            self.assertIn(f'imgmount {d} "C:\\11thHour\\discs\\{n}.cue" -t iso\r\n', auto)

    def test_settings_kept_and_host_lines_dropped(self):
        t = self.conv("11thHour").text
        for kept in ("machine=svga_s3\r\n", "memsize=32\r\n", "cycles=40000\r\n", "oplmode=opl3\r\n"):
            self.assertIn(kept, t)
        for dropped in ("[sdl]", "[render]", "mapperfile", "romdir", "soundfont", "windowresolution", "#"):
            self.assertNotIn(dropped, t)

    def test_folder_mount_on_another_drive_becomes_subst(self):
        r = self.conv("AirBucks")
        self.assertEqual(r.kind, "subst")
        self.assertIn("subst a: C:\\AirBucks\\floppy\r\n", r.text)

    def test_c_on_exodos_root_mounts_nothing_and_keeps_its_cd(self):
        r = self.conv("$takes")
        self.assertEqual(r.kind, "clean")
        self.assertNotIn("mount", r.text.lower().split("[autoexec]")[1])

    def test_c_on_a_subfolder_is_approximate(self):
        r = self.conv("Arcticfo")
        self.assertEqual(r.kind, "approximate")
        self.assertIn("cd \\Arcticfo\\tandy\r\n", r.text)

    def test_another_games_folder_is_skipped_with_the_line(self):
        r = self.conv("bardtal2")
        self.assertEqual((r.kind, r.text), ("skipped", None))
        self.assertIn("bardtal1", r.reason)

    def test_deterministic_and_crlf(self):
        a, b = self.conv("11thHour").text, self.conv("11thHour").text
        self.assertEqual(a, b)
        self.assertNotIn("\n", a.replace("\r\n", ""))
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_exo_conf -v`
Expected: FAIL, `No module named 'sync_roms.exo_conf'` (or AttributeError).

- [ ] **Step 3: Implement `convert(short, source) -> Result` in `src/sync_roms/exo_conf.py`**

Rules (spec, "Conversion rules"):
- Sections kept: `dosbox` (only `machine`, `memsize`), `cpu` (only `core`, `cputype`, `cycles`), `sblaster`, `gus`, `speaker`, `midi` (only `mididevice`), `joystick`, `dos`, `voodoo`, `composite`; all others dropped. Inside kept sections drop comments, blank lines and any line containing `.\`. A kept section left empty is dropped.
- `[autoexec]` per line (match case-insensitively, keep the original spelling of everything else; strip a leading `@` only to classify):
  - `mount c "?.\eXoDOS\<short>\?"? [opts]` → removed; insert `cd \<short>` right after the first line that is exactly `c:` (case-insensitive).
  - `mount c "?.\eXoDOS\?"? [opts]` → removed.
  - `mount <x> "?.\eXoDOS\<short>\<sub>\?"? [-t type]` with x ≠ c → `subst <x>: C:\<short>\<sub>` (kind at least `"subst"`).
  - `mount c "?.\eXoDOS\<short>\<sub>"?` → removed; insert `cd \<short>\<sub>` after the first `c:` (kind `"approximate"`).
  - `imgmount` lines: each path token `.\eXoDOS\<short>\<p>` or `.\<p>` (not `.\eXoDOS\...` of another game) → `"C:\<short>\<p>"` (quoted, existing quotes replaced).
  - Any other `mount`, an `imgmount` of another game's folder, or a line with `..\` or `.\util\` → `Result(None, "skipped", "<the line>")`.
  - Every other line unchanged.
- Folder names compare case-insensitively (`.\eXoDOS\brixii` matches `brixII`).
- Output: sections in source order, `[name]` header lines, joined with `\r\n`, ending with `\r\n`.

- [ ] **Step 4: Run the tests until they pass**

Run: `uv run python -m unittest tests.test_exo_conf -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/exo_conf.py tests/test_exo_conf.py tests/fixtures/exo-conf
git commit -m "feat(dos): convert exodos configs for dosbox pure"
```

---

### Task 2: `dosbox_conf`: core options, conf names and Spruce's option file

**Files:**
- Create: `src/sync_roms/dosbox_conf.py`
- Modify: `src/sync_roms/cli.py` (call `dosbox_conf.install` beside `spruce_retroarch.install`, ~line 1401)
- Modify: `src/sync_roms/settings_apply.py:23-29` (Spruce `config apply`: entries and install)
- Test: `tests/test_dosbox_conf.py`

**Interfaces:**
- Consumes: `spruce_hotkeys._edit(text, key, value) -> str`, `spruce_hotkeys._value(text, key) -> str | None`, `applied.Entry`.
- Produces:
  - `dosbox_conf.PREFIX = "os/dosbox/conf/"`, `LAYOUTS = ("spruce", "esde", "emudeck", "knulli")`, `CORE_OPTIONS = {"dosbox_pure_conf": "outside", "dosbox_pure_menu_time": "0"}`, `SPRUCE_OPT = "RetroArch/.retroarch/config/DOSBox-pure/DOSBox-pure.opt"`.
  - `conf_key(rom_key: str) -> str` (`"dos/A (1990).zip"` → `"os/dosbox/conf/A (1990).conf"`), `conf_rel(rom_rel: str) -> str` (`"A (1990).zip"` → `"A (1990).conf"`).
  - `edit_options(text: str) -> str`: `CORE_OPTIONS` set in an `.opt`/cfg text (other lines and line ends kept; empty text → the two lines with `\n`).
  - `entries(base: str) -> list[applied.Entry]` (Spruce card file, one per option) and `install(card, layout_name, base, dry_run) -> int` (failure count; only `layout_name == "spruce"`; creates the file and its folders when missing, skips with a warning when `base/RetroArch` is missing).

- [ ] **Step 1: Write the failing tests**

```python
class OptionsTest(unittest.TestCase):
    def test_empty_file_gets_both_lines(self):
        self.assertEqual(dosbox_conf.edit_options(""), 'dosbox_pure_conf = "outside"\ndosbox_pure_menu_time = "0"\n')

    def test_other_lines_and_crlf_kept(self):
        text = 'dosbox_pure_cycles = "auto"\r\ndosbox_pure_conf = "false"\r\n'
        self.assertEqual(dosbox_conf.edit_options(text),
                         'dosbox_pure_cycles = "auto"\r\ndosbox_pure_conf = "outside"\r\ndosbox_pure_menu_time = "0"\r\n')

    def test_already_right_is_unchanged(self):
        text = 'dosbox_pure_conf = "outside"\ndosbox_pure_menu_time = "0"\n'
        self.assertEqual(dosbox_conf.edit_options(text), text)

    def test_names(self):
        self.assertEqual(dosbox_conf.conf_key("dos/11th Hour, The (1995).zip"), "os/dosbox/conf/11th Hour, The (1995).conf")
        self.assertEqual(dosbox_conf.conf_rel("Brix II (1988).zip"), "Brix II (1988).conf")

class SpruceInstallTest(unittest.TestCase):
    # base = a temp card with RetroArch/ present
    def test_creates_the_opt_file(self): ...      # install(..., "spruce", base, False) == 0; file text == edit_options("")
    def test_dry_run_writes_nothing(self): ...    # file absent after install(..., True)
    def test_other_layouts_untouched(self): ...   # install(..., "onion", base, False) == 0, no file
    def test_no_retroarch_folder_warns_and_skips(self): ...  # returns 0, no file, a warning printed
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_dosbox_conf -v`
Expected: FAIL, module missing.

- [ ] **Step 3: Implement the Produces list in `src/sync_roms/dosbox_conf.py`**

`edit_options` folds `spruce_hotkeys._edit` over `CORE_OPTIONS`. `install` writes with `cardfs.write_text`, prints one line like `spruce_retroarch.install` ("DOSBox Pure set to read each game's .conf and quit to the list"; dry run: "Would set ..."). Wire `install` into `cli.py` beside `spruce_retroarch.install` and into `settings_apply.py`'s Spruce path (its `entries` into the entries list there, its `install` after `spruce_retroarch.install`).

- [ ] **Step 4: Run the tests and the Spruce `config apply` tests**

Run: `uv run python -m unittest tests.test_dosbox_conf tests.test_settings_apply -v`
Expected: all PASS (update `test_settings_apply` expectations if it pins the entries list).

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/dosbox_conf.py src/sync_roms/cli.py src/sync_roms/settings_apply.py tests/test_dosbox_conf.py tests/test_settings_apply.py
git commit -m "feat(spruce): set dosbox pure to read each game's conf"
```

---

### Task 3: `sync-roms exo import PATH`

**Files:**
- Create: `src/sync_roms/exo_import.py`
- Modify: `src/sync_roms/commands.py` (`COMMANDS` gains `"exo"`; subparser `exo` with sub-command `import`: `PATH`, `--dry-run`, `--yes`; dispatch; `second_words`)
- Modify: `src/sync_roms/cli.py` (`SUBCOMMANDS`, `TOPICS` entry for `exo`)
- Modify: `README.md` (Commands table row for `exo import`)
- Test: `tests/test_exo_import.py` (a fake pack in a temp folder: `eXo/eXoDOS/*.zip` and `Content/!DOSmetadata.zip` built with `zipfile`; storage is a temp folder via `helpers`)

**Interfaces:**
- Consumes: `exo_conf.convert`, `dosbox_conf.PREFIX`, `dosbox_conf.conf_key`, `upload.plan_rom_upload(root, bucket, existing)`, `upload.run_uploads(todo, quiet)`, `upload.scrape_uploaded(bucket)`, `inventory.files(prefix)`, `s3.fetch_texts(keys)`, `ui.confirm`, `ui.ProgressBar`.
- Produces:
  - `exo_import.Pack = NamedTuple("Pack", games: str, metadata: str)` and `find_pack(path: str) -> Pack` (raises `SystemExit` via `ui.fail` naming the missing `eXo/eXoDOS` or `Content/!DOSmetadata.zip`).
  - `pairs(pack: Pack) -> dict[str, str | None]`: `{zip file name: short or None}`, a `!dos/<short>/<zip stem>.bat` naming the pair.
  - `convert_all(pack: Pack, pairs) -> tuple[dict[str, str], dict[str, list[tuple[str, str]]]]`: (`{conf key: text}`, `{kind: [(zip name, reason or "")]}` for `"subst"`, `"approximate"`, `"skipped"`, `"no conf"`), with a `ui.ProgressBar(len(pairs), ..., glyph="⚙", unit="configs")`.
  - `plan(pack, confs) -> dict` with `"zips_new"`, `"zips_changed"`, `"zips_same"` (lists of `(key, path, size)`) and `"confs"` (keys whose storage text differs or is missing).
  - `import_command(args) -> int`.

- [ ] **Step 1: Write the failing tests**

```python
class ImportTest(unittest.TestCase):
    # pack: "A (1990).zip" (folder a/), "B (1991).zip" (folder b/, CD), "C (1992).zip" (no !dos partner);
    # metadata: !dos/a/{A (1990).bat,dosbox.conf}, !dos/b/{B (1991).bat,dosbox.conf}
    def test_pairs_by_bat_name(self):
        self.assertEqual(exo_import.pairs(pack), {"A (1990).zip": "a", "B (1991).zip": "b", "C (1992).zip": None})

    def test_missing_metadata_fails_naming_it(self): ...        # find_pack on a folder without Content/!DOSmetadata.zip -> SystemExit, message names it

    def test_dry_run_reports_and_writes_nothing(self): ...       # import_command(dry_run) == 0; storage has no dos/ or os/; output names "no conf: C (1992).zip"

    def test_import_uploads_zips_byte_for_byte_and_confs(self):
        # with --yes: storage dos/A (1990).zip bytes == pack bytes; os/dosbox/conf/A (1990).conf == exo_conf.convert("a", ...).text
        ...

    def test_rerun_uploads_nothing(self):
        # second import_command --yes: plan has zips_new == zips_changed == [] and confs == []
        ...

    def test_changed_conf_is_rewritten_only(self): ...           # edit one storage conf; rerun plan()["confs"] == [that key]

    def test_never_writes_the_pack(self): ...                    # pack folder's file list and mtimes unchanged after import
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_exo_import -v`
Expected: FAIL, module missing.

- [ ] **Step 3: Implement `exo_import.py` and register the command**

Flow of `import_command`: `find_pack` → `pairs` → `convert_all` → `plan` → report (counts and sizes per class, lists of approximate / skipped / no-conf names via `ui.print_head`) → stop on `--dry-run` → `s3.check_root()` and the writable-storage check `upload` uses → one `ui.confirm` (skipped with `--yes`) → write confs to a `tempfile.TemporaryDirectory` as bytes (`newline=""`) → `upload.run_uploads(zip jobs + conf jobs)` with the default `quiet=False`, exactly as `upload` shows it: parallel copies, the byte-progress bar with each file in flight listed beneath it, and a line for each file as it finishes (and each failure) → `ui.confirm("Scrape the new DOS games now? ...", default=True)` → `upload.scrape_uploaded("dos")`. Ignored ROMs: `plan_rom_upload` already leaves them out. Help text: TOPICS entry describing `exo import PATH [--dry-run] [--yes]`.

- [ ] **Step 4: Run the tests, the README test and the CLI tests**

Run: `uv run python -m unittest tests.test_exo_import tests.test_readme tests.test_commands tests.test_cli_errors -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/exo_import.py src/sync_roms/commands.py src/sync_roms/cli.py README.md tests/test_exo_import.py
git commit -m "feat(dos): add exo import for exodos packs"
```

---

### Task 4: Sync copies each `.conf` beside its zip

**Files:**
- Modify: `src/sync_roms/dosbox_conf.py` (`jobs`)
- Modify: `src/sync_roms/cli.py:1455-1470` (ROM job loop), `downloads.py:338-378` (`find_extras` keep rule), `downloads.py:274` (`card_only`), `mirroring.py:13-62` (`mirror_wanted`)
- Modify: `src/sync_roms/data/systems.json` (`dos.folders.rocknix` → `null`)
- Test: `tests/test_dosbox_conf.py`, `tests/test_downloads.py` (`find_extras`, `card_only`), `tests/test_commands.py` (`mirror_wanted` cases live there), `tests/test_cli_sync.py` (sync-level case)

**Interfaces:**
- Consumes: `dosbox_conf.LAYOUTS`, `conf_key`, `conf_rel`, `downloads.add_job`, `inventory.files`.
- Produces: `dosbox_conf.jobs(layout_name: str, system: dict, keys: list[str], confs: dict[str, int], dest: str) -> list[tuple[str, str, int]]` — `(conf key, card path, size)` for each ROM key whose conf key is in `confs`, only when `system["bucket"] == "dos"` and `layout_name in LAYOUTS`; card path is `<dest>/<conf_rel(rom rel)>`.

- [ ] **Step 1: Write the failing tests**

```python
def test_jobs_only_for_dos_on_conf_layouts(self):
    confs = {"os/dosbox/conf/A (1990).conf": 400}
    self.assertEqual(dosbox_conf.jobs("spruce", DOS, ["dos/A (1990).zip", "dos/B (1991).zip"], confs, "/c/Roms/DOS"),
                     [("os/dosbox/conf/A (1990).conf", "/c/Roms/DOS/A (1990).conf", 400)])
    self.assertEqual(dosbox_conf.jobs("muos", DOS, ["dos/A (1990).zip"], confs, "/c/x"), [])
    self.assertEqual(dosbox_conf.jobs("spruce", GBA, ["gba/A (1990).zip"], confs, "/c/x"), [])

def test_find_extras_keeps_a_conf_while_its_zip_is_listed(self):
    # dest has A (1990).zip, A (1990).conf, Z (1999).conf; wanted ["dos/A (1990).zip"]
    # -> extras == [dest/Z (1999).conf]

def test_card_only_conf_beside_zip(self):
    # folder has A.zip + A.conf + lone.conf: card_only(folder, "A.conf") True; card_only(folder, "lone.conf") False

def test_mirror_wants_the_confs_of_picked_dos_games(self):
    # storage: dos/A (1990).zip, dos/B (1991).zip, os/dosbox/conf/A (1990).conf, os/dosbox/conf/B (1991).conf; card picks A
    # -> "os/dosbox/conf/A (1990).conf" in mirror_wanted(...), "os/dosbox/conf/B (1991).conf" not in it
```

Plus a sync-level test in `tests/test_cli_sync.py` for a spruce card with folder storage: after sync, `Roms/DOS/A (1990).conf` equals storage's bytes; after deselecting A and syncing, both `A (1990).zip` and `A (1990).conf` are gone.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_dosbox_conf tests.test_downloads tests.test_commands tests.test_cli_sync -v`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement**

- `cli.py` ROM loop: list `inventory.files(dosbox_conf.PREFIX)` once when a chosen system is `dos` and the layout is in `LAYOUTS`; extend `rom_jobs` with `dosbox_conf.jobs(...)` for the keys in `have` (guest cards: the existing guest filter keeps only files the card lacks; confirm it applies to `rom_jobs`, else filter with `guests.new_files`).
- `find_extras`: beside the `.psvita` rule, `if rel.lower().endswith(".conf") and name_key(os.path.splitext(rel)[0] + ".zip") in spellings: continue`.
- `card_only`: `True` for a name ending `.conf` whose sibling `<stem>.zip` exists in `folder`.
- `mirror_wanted`: add `inventory.files(dosbox_conf.PREFIX)` to the parallel listings; for the `dos` system's picked keys add their `conf_key` entries that exist.
- `systems.json`: `"rocknix": null` for `dos`; run the data tests.

- [ ] **Step 4: Run the tests and the data tests**

Run: `uv run python -m unittest tests.test_dosbox_conf tests.test_downloads tests.test_commands tests.test_cli_sync tests.test_rocknix_data tests.test_firmware -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add -A src/sync_roms tests
git commit -m "feat(dos): copy each game's conf beside its zip on cards"
```

---

### Task 5: Hide the `.conf` files in Spruce and ES-DE game lists

**Files:**
- Modify: `src/sync_roms/cli.py` (`spruce_emu_step` ~1806: add conf names to the DOS folder's wanted names; `build_plan` ~1622: add conf rels to `hidden` for `dos` on ES-DE layouts)
- Modify: `src/sync_roms/dosbox_conf.py` (`names`)
- Test: `tests/test_dosbox_conf.py`, `tests/test_spruce_emu.py`, `tests/test_firmware_scrapes.py` (`build_scrape_plan` cases)

**Interfaces:**
- Consumes: Task 4's `jobs` output (the conf jobs of this sync), `spruce_emu.plan(base, wanted_by_folder, owned)`, `scrape_plan.build_scrape_plan(..., hidden=...)`.
- Produces: `dosbox_conf.names(conf_jobs: list[tuple[str, str, int]]) -> list[str]` — sorted card file names (`os.path.basename` of each path).

- [ ] **Step 1: Write the failing tests**

```python
def test_spruce_ignore_list_gets_the_conf_names(self):
    # Emu/DOS/config.json {"ignoreList": ["x.bin"]}; wanted {"DOS": ["A (1990).conf"]}, owned None
    # -> written ignoreList == ["x.bin", "A (1990).conf"]; plan["owned"] == {"DOS": ["A (1990).conf"]}
    # next sync with wanted {"DOS": []} and that owned -> ignoreList == ["x.bin"]

def test_esde_gamelist_hides_the_conf(self):
    # build_scrape_plan("esde", [DOS], data, {"dos": ["A (1990).zip"]}, ..., hidden={"dos": ["A (1990).conf"]}) with the
    # conf present on the card -> gamelist entry for "./A (1990).conf" has <hidden>true</hidden>
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_dosbox_conf tests.test_spruce_emu tests.test_firmware_scrapes -v`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement**

`spruce_emu_step`: merge `{"DOS": dosbox_conf.names(conf_jobs)}` (the folder is `dos.folders.spruce`) into `spruce_emu.wanted(...)` before `plan`, so the existing `owned` record adds and removes them. Update `spruce_emu.describe`'s wording to cover game configs ("ignored BIOS zips and game configs"). `build_plan`: for the `dos` system on `frontend.ESDE_LAYOUTS`, `hidden["dos"] += [dosbox_conf.conf_rel(r) for r in rels with a conf job]`.

- [ ] **Step 4: Run the tests**

Run: `uv run python -m unittest tests.test_dosbox_conf tests.test_spruce_emu tests.test_firmware_scrapes -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add -A src/sync_roms tests
git commit -m "feat(dos): hide game confs in spruce and es-de lists"
```

---

### Task 6: `config apply` on Android, EmuDeck and Knulli

**Files:**
- Modify: `src/sync_roms/android_settings.py` (`apply`: after the RetroArch part, read `rgui_config_directory` from the pulled `retroarch.cfg`, default `/storage/emulated/0/RetroArch/config`, pull `<dir>/DOSBox-pure/DOSBox-pure.opt` if present, `dosbox_conf.edit_options`, push when changed; dry run shows the entries)
- Modify: `src/sync_roms/steamos_settings.py` (`apply`: same for `~/.var/app/org.libretro.RetroArch/config/retroarch/config/DOSBox-pure/DOSBox-pure.opt` (`rgui_config_directory` from the cfg when set); print once that EmuDeck sets `dosbox_pure_conf` back to "inside" when it updates, so run `config apply` again after an EmuDeck update)
- Modify: `src/sync_roms/knulli_conf.py` (`wanted`: add `{f"dos.retroarchcore.{k}": v for k, v in dosbox_conf.CORE_OPTIONS.items()}`)
- Test: `tests/test_android_settings.py`, `tests/test_steamos_settings.py`, `tests/test_knulli_conf.py`

**Interfaces:**
- Consumes: `dosbox_conf.edit_options`, `dosbox_conf.CORE_OPTIONS`, `android_settings._pull_cfg`, `adb.is_file/pull/push`, `spruce_hotkeys._value`.
- Produces: `android_settings.core_options_path(cfg_text: str) -> str` (`<rgui_config_directory>/DOSBox-pure/DOSBox-pure.opt`; `~` and `:` prefixes as RetroArch writes them resolved to `/storage/emulated/0`), `steamos_settings.core_options_path(cfg_text: str, ra_dir: str) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
def test_android_core_options_path_default_and_custom(self):
    self.assertEqual(android_settings.core_options_path(""), "/storage/emulated/0/RetroArch/config/DOSBox-pure/DOSBox-pure.opt")
    self.assertEqual(android_settings.core_options_path('rgui_config_directory = "/storage/emulated/0/RA/cfg"\n'),
                     "/storage/emulated/0/RA/cfg/DOSBox-pure/DOSBox-pure.opt")

def test_android_apply_pushes_the_opt(self): ...   # fake adb (the module's existing fakes): pushed text == edit_options(old)
def test_android_dry_run_pushes_nothing(self): ...
def test_steamos_writes_the_opt_and_notes_emudeck(self): ...  # temp HOME; file text == edit_options(""); output mentions "inside"

def test_knulli_wanted_has_the_core_options(self):
    w = knulli_conf.wanted({})
    self.assertEqual((w["dos.retroarchcore.dosbox_pure_conf"], w["dos.retroarchcore.dosbox_pure_menu_time"]), ("outside", "0"))
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_android_settings tests.test_steamos_settings tests.test_knulli_conf -v`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement** as listed under Files; Android writes after `android.wait_closed(serial, pkg)` like `_write_retroarch` (RetroArch rewrites option files on quit).

- [ ] **Step 4: Run the tests**

Run: `uv run python -m unittest tests.test_android_settings tests.test_steamos_settings tests.test_knulli_conf -v`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add -A src/sync_roms tests
git commit -m "feat(dos): set dosbox pure options on android, emudeck and knulli"
```

---

### Task 7: Docs and full suite

**Files:**
- Modify: `CLAUDE.md` (storage table row `os/dosbox/conf/` — "`<zip stem>.conf`: each eXoDOS game's DOSBox Pure config, converted from eXo's" — written by `exo import`; "What sync puts on a card": the `.conf` beside each `dos` zip on spruce/esde/emudeck/knulli, hidden in lists, the two core options and where each layout gets them, zips only on muOS and Allium, DOS off on ROCKNIX; Card editing unchanged)
- Modify: `README.md` (a short DOS section if the README has per-system notes; the Commands row is Task 3's)

- [ ] **Step 1: Update the docs** as listed.
- [ ] **Step 2: Run the whole suite**

Run: `uv run python tools/run_tests.py`
Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add CLAUDE.md README.md
git commit -m "docs(dos): document exo import and game confs"
```

---

### Task 8: Checks on real data and devices (with the user)

- [ ] **Step 1:** `uv run sync-roms exo import /Volumes/RetroRocket/eXoDOS --dry-run` → counts close to 7,666 zips, ~7,333 clean / ~303 subst / ~13 approximate / ~17 skipped; nothing written. Show the user the report.
- [ ] **Step 2:** Convert three real games to a scratch folder and boot them in the Mac's RetroArch (DOSBox Pure core installed, `.opt` as `edit_options` makes it): Brix II (straight into the game), 11th Hour (four CDs, eXo's menu), Air Bucks (floppy on A: via `subst`). Quitting closes the content.
- [ ] **Step 3:** The real import needs the user's go-ahead (it writes ~523 GB to storage): run without `--dry-run` only when they say so.
- [ ] **Step 4:** Knulli: the user syncs a DOS game to a Knulli card and checks RetroArch's core options show `outside` after a launch. If not, remove `knulli` from `dosbox_conf.LAYOUTS` and the Knulli lines from `knulli_conf.wanted` (with their tests) and commit `fix(knulli): leave dos confs off knulli`.
