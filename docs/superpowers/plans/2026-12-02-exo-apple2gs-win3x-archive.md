# eXo Apple IIGS, Win3x, archive and gaps Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `exo import` puts eXoAppleIIGS in `apple2gs/` and eXoWin3x (with converted DOSBox Pure configs) in `windows3x/`; `exo archive` keeps every pack's non-game files, and DREAMM and IF whole, under `os/exo/<pack>/`; `exo gaps` reports what storage lacks against the drive and the original torrents.

**Architecture:** `exo_import.Pack` grows from two kinds to four, driven by one `PACKS` table; `exo_conf` and `dosbox_conf` take the system/pack as a parameter instead of assuming eXoDOS and `dos`. Two new modules, `exo_archive.py` and `exo_gaps.py`, add the other two commands. Nothing repacks a zip.

**Tech Stack:** Python 3.12+ stdlib (`zipfile`, `xml.etree`, `hashlib`), existing `upload`, `inventory`, `s3`, `shared`, `scummvm_exo_meta`; `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-02-exo-apple2gs-archives-design.md`

## Global Constraints

- Python 3.12 to 3.15, everything through `uv run` (`uv run python tools/run_tests.py`); test modules import `isolate` first (through `helpers`).
- Never write to the eXo pack folder; never rename, repack or recompress a zip. Never put a backup or test file in storage; tests use temp folders.
- Storage keys: `apple2gs/<zip>`, `windows3x/<zip>`, `os/dosbox/conf/windows3x/<stem>.conf` (DOS stays `os/dosbox/conf/<stem>.conf`, no migration), `os/exo/<pack>/<path relative to the pack root>`, `os/exo/<pack>/manifest.json`.
- ScreenScraper ids: `apple2gs` 217, `windows3x` 136. ES-DE folder name equals the bucket on `esde` and `emudeck`; every other layout `null` (spruce has no Apple IIGS or Win3x emulator folder).
- Storage writes go through `upload.run_uploads` after one confirmation; `--dry-run` writes nothing. Storage code works for a bucket and a folder (CLAUDE.md "Reading and writing storage").
- Commits: Conventional Commits, lowercase imperative, ending with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Docs the tests check: `wiki/Commands.md`, `cli.TOPICS`, `cli.SUBCOMMANDS`, `commands.second_words`, CLAUDE.md storage rows, `data/setup-guide.html` (`uv run python tools/update_setup_guide.py`).

## Review Focus

1. **Same title in eXoDOS and eXoWin3x** (`Clue (1996)`): the two `.conf` files must not overwrite each other. Test in Task 3.
2. **A zip with no `!<pack>` folder or no `dosbox.conf`** (Apple IIGS has none): uploaded, never fails the run. Test in Task 4.
3. **`exo archive` rerun after an interrupted one**: uploads only what is missing or a different size. Test in Task 6.
4. **`exo archive` on a pack whose games went to a system**: those zips are never planned. Test in Task 6.
5. **A `.torrent` listing a file the drive lacks, or a shorter one**: reported, exit status 1, nothing written. Test in Task 8.

---

### Task 1: `apple2gs` and `windows3x` systems

**Files:**
- Modify: `src/sync_roms/data/systems.json`, `src/sync_roms/data/device-systems.json`, `src/sync_roms/data/setup-guide.html` (through the tool)
- Test: `tests/test_exo_systems.py` (create)

**Interfaces:**
- Produces: system rows with `bucket` `apple2gs` and `windows3x`, used by every later task.

- [ ] **Step 1: Write the failing test** in `tests/test_exo_systems.py`: `test_apple2gs_row` loads the rows (`store.repo_json("systems")`) and asserts `screenscraper == 217`, `folders["esde"] == folders["emudeck"] == "apple2gs"`, `folders["spruce"] is None`, `bios["libretro_cores"] == ["mame"]`; `test_windows3x_row` asserts `screenscraper == 136`, `folders["esde"] == "windows3x"`, `folders["spruce"] is None`, `bios["libretro_cores"] == ["dosbox_pure"]`; `test_every_layout_has_a_key` asserts both rows have a `folders` key for every layout in `layouts.json`.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_exo_systems -v`. Expected: FAIL (no such systems).
- [ ] **Step 3: Add the two rows** to `systems.json` after `dos` with `name`/`short`/`company` ("Apple IIGS"/"Apple IIGS"/"Apple"; "Microsoft Windows 3.x"/"Windows 3.x"/"Microsoft"), `ratio` "4:3", `folders` as in Global Constraints (`knulli` and `muos`, `rocknix`, `onion`, `allium`, `nextui` all `null`), `muos_catalogue` omitted if the loader allows, else the nearest existing value; `bios`: `{"files": [], "libretro_cores": [...]}`. The MAME ROM file list stays empty until Task 9.
- [ ] **Step 4: Add `apple2gs` and `windows3x`** to the tiers in `device-systems.json` from the `gc-ps2` tier up (one `add` entry on that tier; later tiers inherit).
- [ ] **Step 5: Setup guide**: in the cores array of `setup-guide.html` (next to the `dosbox_pure` row) add `{ core: "mame", name: "Apple IIGS (MAME)", systems: ["apple2gs"], notPlatform: "android" }` and add `"windows3x"` to the `dosbox_pure` row's `systems`; add MAME4droid Current to Android's standalone emulators with `systems: ["apple2gs"]` in the same style as its neighbours. Run `uv run python tools/update_setup_guide.py`.
- [ ] **Step 6: Run** `uv run python -m unittest tests.test_exo_systems tests.test_setup_guide tests.test_wiki -v` then the full suite `uv run python tools/run_tests.py`. Expected: PASS. If a theme or Zelda-art test fails only for a missing `windows3x` icon or card, stop and report it (art is out of scope).
- [ ] **Step 7: Commit** `feat(systems): add apple2gs and windows3x`.

---

### Task 2: `exo_conf.convert` for another pack's prefix

**Files:**
- Modify: `src/sync_roms/exo_conf.py` (lines 30-100: `EXODOS`, `_is_exodos`, `_split`, `_convert_autoexec`, `convert`)
- Test: `tests/test_exo_conf.py`; Create fixture `tests/fixtures/exowin3x/101Dalma.conf` (the real `eXo/eXoWin3x/!win3x/101Dalma/dosbox.conf` from `/Volumes/RetroRocket/eXoWin3x/Content/!Win3Xmetadata.zip`, copied byte for byte)

**Interfaces:**
- Produces: `convert(short: str, source: str, pack: str = "eXoDOS") -> Result` where mount paths are recognised as `.\<pack>\...` (case-insensitive). Existing callers keep working.

- [ ] **Step 1: Write the failing tests**: `test_win3x_mount_and_imgmount` converts the fixture with `short="101Dalma"`, `pack="eXoWin3x"` and asserts the text has no `eXoWin3x` and contains `c:`, `cd \101Dalma`, and `imgmount d "C:\101Dalma\cd\101_ESCAPE.img" -t iso`, `result.kind == "clean"`; `test_default_pack_is_exodos` re-runs one existing DOS fixture through `convert(short, source)` unchanged.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_exo_conf -v`. Expected: FAIL (`unexpected keyword`).
- [ ] **Step 3: Implement**: thread a `pack` argument through the module's helpers, replacing the constant `EXODOS` by `".\\" + pack.lower() + "\\"` computed in `convert`.
- [ ] **Step 4: Run** the same module. Expected: PASS (DOS tests unchanged).
- [ ] **Step 5: Commit** `feat(exo): convert eXoWin3x configs`.

---

### Task 3: `dosbox_conf` for `windows3x`

**Files:**
- Modify: `src/sync_roms/dosbox_conf.py` (`PREFIX`, `conf_key`, `jobs`), `src/sync_roms/cli.py:1557-1560` (the `confs` listing), `src/sync_roms/downloads.py` (only if its test fails)
- Test: `tests/test_dosbox_conf.py`

**Interfaces:**
- Produces: `PREFIXES = {"dos": "os/dosbox/conf/", "windows3x": "os/dosbox/conf/windows3x/"}`; `conf_key(rom_key)` picks the prefix from the key's system folder (`dos/…` or `windows3x/…`); `jobs(layout_name, system, keys, confs, dest)` serves any system in `PREFIXES`. `PREFIX` stays (= the DOS one).

- [ ] **Step 1: Write the failing tests**: `conf_key("windows3x/Clue (1996).zip") == "os/dosbox/conf/windows3x/Clue (1996).conf"` while `conf_key("dos/Clue (1996).zip") == "os/dosbox/conf/Clue (1996).conf"` (Review Focus 1); `jobs("esde", {"bucket": "windows3x"}, ["windows3x/Clue (1996).zip"], {"os/dosbox/conf/windows3x/Clue (1996).conf": 10}, dest)` returns one job to `Clue (1996).conf` in dest; the same call with layout `"onion"` returns `[]`; a `downloads.card_only(folder, "Clue (1996).conf")` test with the zip beside it returns True.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_dosbox_conf -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `PREFIXES`, `conf_key` and `jobs` as above; in `cli.py` make the `confs` listing `inventory.files` both prefixes (a folder listing of `os/dosbox/conf/` already includes the subfolder: merge, don't list twice) when any chosen system's bucket is in `PREFIXES`.
- [ ] **Step 4: Run** `uv run python tools/run_tests.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(dosbox): place windows3x configs beside their zips`.

---

### Task 4: `exo import` for apple2gs and windows3x packs

**Files:**
- Modify: `src/sync_roms/exo_import.py` (`Pack`, `find_pack`, `_dos_files`, `pairs`, `convert_all`, `plan`, `import_command`)
- Test: `tests/test_exo_import_packs.py` (create; copy `make_pack`/`snapshot` helpers' style from `tests/test_exo_import.py`)

**Interfaces:**
- Produces:
  - `PACKS: dict[str, PackKind]` keyed by pack folder name, `PackKind(kind, bucket, games_dir, metadata, meta_dir, conf_prefix)`: `eXoDOS` → (`"dos"`, `"dos"`, `eXo/eXoDOS`, `Content/!DOSmetadata.zip`, `eXo/eXoDOS/!dos/`, `os/dosbox/conf/`); `eXoWin3x` → (`"windows3x"`, `"windows3x"`, `eXo/eXoWin3x`, `Content/!Win3Xmetadata.zip`, `eXo/eXoWin3x/!win3x/`, `os/dosbox/conf/windows3x/`); `eXoAppleIIGS` → (`"apple2gs"`, `"apple2gs"`, `eXo/eXoAppleIIGS`, `Content/!AppleIIGSmetadata.zip`, `""`, `None`: no configs). eXoScummVM keeps its own path.
  - `Pack` gains `bucket: str = "dos"`, `meta_dir: str = DOS`, `conf_prefix: str | None = dosbox_conf.PREFIX`, with `kind` in `"dos" | "scummvm" | "windows3x" | "apple2gs"`.
  - `find_pack(path) -> Pack` recognises all four by which `eXo/<name>/` plus metadata zip exists, failing (exit 2) naming what is missing, as today.

- [ ] **Step 1: Write the failing tests** on small fake packs built in a temp dir: `test_find_pack_kinds` (each root → its `kind` and `bucket`); `test_win3x_zip_and_conf_planned` (pairs a zip with its `!win3x/<short>/<stem>.bat`, plans one new zip under `windows3x/` and one conf at `os/dosbox/conf/windows3x/<stem>.conf`); `test_apple2gs_zip_without_conf` (pack with no `!appleiigs` folders, plans zips only, `confs == []`, no error: Review Focus 2); `test_dry_run_writes_nothing` for each kind with the `snapshot` helper.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_exo_import_packs -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the `PACKS` table and the parameterised `pairs`/`convert_all`/`plan` (they read `pack.bucket`, `pack.meta_dir`, `pack.conf_prefix`; `convert_all` calls `exo_conf.convert(short, text, pack=<pack folder name>)`; for `conf_prefix is None` skip conversion, `confs == {}`); `import_command` prints the kind's name instead of "eXoDOS" and asks "Scrape the new <system name> games now?". The conf key is `dosbox_conf.conf_key(f"{pack.bucket}/{name}")`.
- [ ] **Step 4: Run** `uv run python -m unittest tests.test_exo_import tests.test_exo_import_packs tests.test_exo_import_scummvm -v`. Expected: PASS (DOS and ScummVM unchanged).
- [ ] **Step 5: Commit** `feat(exo): import eXoAppleIIGS and eXoWin3x packs`.

---

### Task 5: eXo metadata for games ScreenScraper misses (apple2gs, windows3x)

**Files:**
- Modify: `src/sync_roms/scummvm_exo_meta.py` (`XMLS`, `FOLDERS`, `fill`), `src/sync_roms/exo_import.py` (`_exo_fill` call for the new kinds)
- Test: `tests/test_scummvm_exo_meta.py`, `tests/test_exo_import_packs.py`

**Interfaces:**
- Consumes: `scummvm_exo_meta.fill(pack, zips, dry_run) -> int`.
- Produces: `fill(pack, zips, dry_run, xmls=XMLS, folders=FOLDERS, images=None)`: same behaviour with the LaunchBox XML member names and cover folders as parameters (`images` the zip holding them, defaulting to `pack.images`). Apple IIGS: images zip `Content/XOAppleIIGSMetadata.zip`, xml `xml/all/Apple IIGS.xml`, covers `Images/Apple IIGS/Box - Front/`. Win3x: `Content/XOWin3xMetadata.zip`, xml and covers named after the platform the same way (`xml/all/*.xml` and `Images/<platform>/Box - Front/`; read the zip's listing to get the exact names and put them in the table).

- [ ] **Step 1: Write the failing test** `test_fill_apple2gs` with a tiny images zip holding an `xml/all/Apple IIGS.xml` of one `<Game>` (Title, Notes, Developer, Publisher, ReleaseDate) and a cover PNG: after `fill` the game's `scrapes/apple2gs/metadata.json` entry has name and description and a `*` cover; an existing ScreenScraper entry is not overwritten.
- [ ] **Step 2: Run** the module. Expected: FAIL.
- [ ] **Step 3: Parameterise `fill`** by reading it first and moving each pack-specific constant into the arguments (default = the ScummVM values); the new kinds pass their own from a table in `exo_import.py` beside `PACKS`; `Pack` gets `images` for them like ScummVM (`Content/XO…Metadata.zip` when it exists).
- [ ] **Step 4: Run** `uv run python -m unittest tests.test_scummvm_exo_meta tests.test_exo_import_packs -v`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(exo): fill apple2gs and windows3x metadata from eXo`.

---

### Task 6: `exo archive`

**Files:**
- Create: `src/sync_roms/exo_archive.py`, `tests/test_exo_archive.py`
- Modify: `src/sync_roms/commands.py` (`exo` subparser, new `exo_archive_cmd`, `second_words`), `src/sync_roms/cli.py` (`TOPICS["exo"]`, `SUBCOMMANDS["exo"]`)

**Interfaces:**
- Produces:
  - `PACK_NAMES = ("eXoDOS", "eXoScummVM", "eXoAppleIIGS", "eXoWin3x", "eXoDREAMM", "eXoIF")`; `GAME_SYSTEMS = {"eXoDOS", "eXoScummVM", "eXoAppleIIGS", "eXoWin3x"}` (their game zips live in a system bucket).
  - `pack_name(root: str) -> str` (the one `eXo/<name>/` folder of PACK_NAMES under root; `ui.fail(..., 2)` naming what is missing).
  - `skipped(pack: str, rel: str) -> bool` (rel is `/`-separated, relative to the pack root): True for `.DS_Store`, `s3.junk` names, `Content/LaunchBox.zip`, anything under `Content/Dependencies/`, any `.bat`, and, when `pack in GAME_SYSTEMS`, a `.zip` directly in `eXo/<pack>/`.
  - `plan(root: str, pack: str, existing: dict[str, int]) -> dict` with `new`, `changed`, `same`: lists of `(key, path, size)`, key `os/exo/<pack>/<rel>`, `existing` = `inventory.files(f"os/exo/{pack}/")`.
  - `archive_command(args) -> int`.

- [ ] **Step 1: Write the failing tests** on a temp pack tree: `test_skipped_rules` (each skipped kind True, `Content/IFBooks.zip` and `eXo/eXoIF/Pawn.zip` False, `eXo/eXoDOS/X.zip` True but `eXo/eXoDREAMM/X.zip` False: Review Focus 4); `test_plan_resumes` (`existing` holding one file at the same size and one at a different size → one `same`, one `changed`, the rest `new`: Review Focus 3); `test_dry_run_writes_nothing` with the `snapshot` helper from `tests/test_exo_import.py`; `test_manifest_written_after_uploads` (storage temp root: after a run `os/exo/<pack>/manifest.json` exists and lists every archived file's size).
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_exo_archive -v`. Expected: FAIL (no module).
- [ ] **Step 3: Implement** `exo_archive.py` with `os.scandir` recursion (never `os.walk` on the pack's `eXo/<pack>/` games when they're skipped: stop descending, the dir has thousands of entries), `plan`, and `archive_command`: print counts and GB per category, one confirmation (`--yes`, `--dry-run`, same terminal rules as `exo_import.import_command`), `upload.run_uploads(jobs, quiet=False)`, then write `manifest.json` `{"files": {rel: size}, "games": {rel: size}}` (`games` = the skipped game zips, for `exo gaps`) with `shared.update` the way `scummvm_games.update` does (read it and mirror), and only for files storage now holds. Check how `s3`'s upload handles a big file (a `.part` name): reuse it, add nothing.
- [ ] **Step 4: Wire the command**: `esub.add_parser("archive", allow_abbrev=False)` with `common(p, card=False)` and `path`, `fn=exo_archive_cmd`; add `archive` to `commands.second_words` for `exo`, to `cli.SUBCOMMANDS["exo"]` ("import PATH|archive PATH") and a `TOPICS["exo"]` paragraph (what it skips, `os/exo/<pack>/`, resumable).
- [ ] **Step 5: Run** `uv run python -m unittest tests.test_exo_archive tests.test_wiki -v` (the wiki test will fail until Task 7 adds the Commands row; expected there: only that failure).
- [ ] **Step 6: Commit** `feat(exo): archive eXo packs into os/exo`.

---

### Task 7: `exo gaps`

**Files:**
- Create: `src/sync_roms/exo_gaps.py`, `tests/test_exo_gaps.py`
- Modify: `src/sync_roms/commands.py`, `src/sync_roms/cli.py` (same places as Task 6)

**Interfaces:**
- Produces:
  - `bdecode(data: bytes) -> object` (bencode: ints, bytes, lists, dicts; raises `ValueError` on bad input).
  - `torrent_files(data: bytes) -> dict[str, int]`: `{path relative to the torrent's top folder, '/'-separated: size}` from `info.files` (or the single `info.length`).
  - `drive_gaps(expected: dict[str, int], root: str) -> dict[str, list[str]]`: keys `missing`, `short` (smaller or different size), `extra`; paths relative to the pack root, `root` being the pack root.
  - `storage_gaps(pack: str, root: str, listing: dict[str, int]) -> list[str]`: relative paths of the pack's non-skipped files (`exo_archive.skipped`) that `listing` (`inventory.files("os/exo/<pack>/")` with that prefix removed) lacks at the same size, plus game zips missing from the pack's system bucket (`exo_import.PACKS[pack].bucket`).
  - `gaps_command(args) -> int`: prints the sections; exit 0 when nothing is reported, 1 otherwise.

- [ ] **Step 1: Write the failing tests**: `test_bdecode_and_torrent_files` (a hand-built two-file torrent bytes → exact dict); `test_drive_gaps` (one file missing, one smaller, one extra → exactly those: Review Focus 5); `test_storage_gaps_skips_rules` (a skipped `LaunchBox.zip` is never reported); `test_command_exit_codes` (clean → 0, a gap → 1, nothing written to storage in either).
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_exo_gaps -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the four functions (stdlib only, no new dependency) and the command: `exo gaps PATH [--torrent FILE]` (`--torrent` optional; without it only the storage section runs).
- [ ] **Step 4: Wire the command** like Task 6 (`second_words`, `SUBCOMMANDS`, `TOPICS`).
- [ ] **Step 5: Run** `uv run python -m unittest tests.test_exo_gaps -v`. Expected: PASS.
- [ ] **Step 6: Commit** `feat(exo): report what storage lacks against the packs`.

---

### Task 8: Docs and full suite

**Files:**
- Modify: `CLAUDE.md` (storage table: `<system>/` row adds `exo import` for `apple2gs/`, `windows3x/`; a `os/exo/` row written by `exo archive`; the `os/dosbox/conf/` row adds `windows3x/`), `wiki/Commands.md` (exo rows: import, archive, gaps), the wiki page that lists systems or uploads if `tests/test_wiki.py` names it, `src/sync_roms/cli.py` `TOPICS["exo"]`.

- [ ] **Step 1: Make the doc edits** above; every command and flag appears in `wiki/Commands.md` exactly as the parsers define them.
- [ ] **Step 2: Run** `uv run python tools/run_tests.py`. Expected: all PASS.
- [ ] **Step 3: Commit** `docs(exo): document apple2gs, windows3x, archive and gaps`.

---

### Task 9: Checks on the real packs and devices (with the user; no code unless a check fails)

- [ ] **Step 1:** `uv run sync-roms exo import /Volumes/RetroRocket/eXoAppleIIGS --dry-run`, then the same for `eXoWin3x`: counts match 460 and 1138 zips, report lists no unexpected "skipped" confs.
- [ ] **Step 2:** `uv run sync-roms exo archive /Volumes/RetroRocket/eXoDREAMM --dry-run` and for each other pack: totals match the spec's sizes, no `LaunchBox.zip`, `.bat` or game zip of a system pack listed.
- [ ] **Step 3 (spike, with the user):** `brew install mame`, `mame -listroms apple2gs`: put the ROM file names in `systems.json` `apple2gs.bios.rom_files` and the list in the guide; then run one single-floppy zip and one multi-image zip (e.g. `Adventures of Sinbad, The (1988).zip`) in `mame_libretro` with ES-DE's command. Record the result in the spec (works / only single-image works), and if only single-image works, open a follow-up for per-game launch hints.
- [ ] **Step 4:** the real imports and archives, only after the user says to write to the NAS.
