# eXoScummVM in storage and on cards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `sync-roms exo import` copies eXoScummVM's zips into storage's `scummvm/` unchanged, records each game's picked version folder and ScummVM-detected id in `os/scummvm/games.json`, and fills scrapes ScreenScraper misses from eXo's metadata; the card editor hides games the card's ScummVM release can't run; sync unpacks each picked game's version straight from its zip onto Spruce, ES-DE, EmuDeck, Knulli and muOS cards with a `.scummvm` file.

**Architecture:** New modules: `scummvm_pick.py` (pure: version choice, eXo index), `scummvm_detect.py` (the Mac's ScummVM `--detect`), `scummvm_games.py` (`games.json` read/write and the shared constants), `scummvm_exo_meta.py` (eXo LaunchBox metadata and images into `scrapes/scummvm/`), `scummvm_compat.py` + `data/scummvm-compat.json` + `tools/update_scummvm_compat.py` (which ids a release runs), `scummvm_unpack.py` (card shapes, per-file plan, unpacking, the per-folder file list). `exo_import.py` learns the second pack kind. Sync, the card editor, `find_extras`, `card_only` and the budget get small hooks.

**Tech Stack:** Python 3.12+ stdlib (`zipfile`, `subprocess`, `xml.etree.ElementTree`, `html.parser`), sync-roms' `upload`, `inventory`, `s3`, `shared`, `cardfs`, `scrape_online`; `unittest`. ScummVM on the Mac (Homebrew cask `scummvm-app`) for `exo import` only.

**Spec:** `docs/superpowers/specs/2026-12-01-exoscummvm-design.md`

## Global Constraints

- Code runs on Python 3.12 to 3.15; run everything with `uv run` (`uv run python tools/run_tests.py` for the suite). Test modules import `isolate` first (directly or through `helpers`).
- Never write to the eXo pack folder; never rename, repack or recompress a zip; never put an unpacked file or a side file under `scummvm/`.
- Storage keys: zips `scummvm/<zip file name>`; `scummvm_games.KEY = "os/scummvm/games.json"`, written only by `exo import`, through `shared.update`.
- `games.json` entry: `{"<zip file name>": {"version": "<path under the zip's top folder, '/'-separated>", "id": "<engine:gameid>", "size": <unpacked bytes of that version>}}`. (`size` is added to the spec's two fields so the card editor's budget needs no zip reads.)
- Unpack layouts: `scummvm_unpack.LAYOUTS = ("spruce", "esde", "emudeck", "knulli", "muos")`. `systems.json` `scummvm.folders.onion` and `.allium` become `null` (raw zips can't run there; spec: not until checked on a device).
- eXo's launcher side files never go on a card: `scummvm_pick.SIDE_FILES = {"platform.txt", "sound.txt", "audio.txt", "video.txt", "menu.txt", "note.txt", "subtitle.txt"}`.
- Per-folder file list on the card: `scummvm_unpack.LIST = ".sync-roms-files"`, one '/'-separated relative path per line, written after the folder's files.
- Hidden on a card: id not in the layout's release list, or listed `"Broken"`. Bugged and Untested stay.
- Never delete or overwrite a card file that the `scummvm` card field and the game's `.sync-roms-files` don't name.
- Storage writes go through `upload.run_uploads(todo, quiet=False)` after one confirmation; `--dry-run` writes nothing anywhere.
- Commits: Conventional Commits, lowercase imperative, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Docs that tests check: README Commands table (`tests/test_readme.py`), `cli.TOPICS`, `cli.SUBCOMMANDS`.

## Review Focus

1. **A game re-picked to another version (games.json edited, or an eXo update)** → the next sync writes the new version's files and deletes only files listed in the old `.sync-roms-files` that the new version lacks; a save or ini ScummVM wrote in the folder survives. Test in Task 7.
2. **A sync stopped mid-unpack** → no `.sync-roms-files` was written for that game, so the next sync re-checks every file and finishes it; nothing on the card is deleted for it. Test in Task 7.
3. **A card file in the ScummVM folder that sync didn't write (a user's own game folder, muOS's rewritten `.scummvm`)** → never offered as an extra, never overwritten. Test in Task 8.
4. **`exo import` rerun after some games were detected** → zips unchanged in size with a `games.json` entry are not detected or uploaded again. Test in Task 3.
5. **A picked game that the card's release now hides** → still synced, with a warning naming it; it still shows ticked in the editor so it can be removed. Test in Task 6.

---

### Task 1: `scummvm_pick`: eXo's index and the version choice

**Files:**
- Create: `src/sync_roms/scummvm_pick.py`, `tests/test_scummvm_pick.py`
- Create: `tests/fixtures/exoscummvm/scummvm.txt` (the real first 40 lines of `scummvm.txt` from `/Volumes/RetroRocket/eXoScummVM/eXo/util/utilSVM.zip`, plus the `Indiana Jones and the Fate of Atlantis*` and `Beneath a Steel Sky*` lines) and `tests/fixtures/exoscummvm/folders.json` (`{zip stem: [every '/'-separated folder path in the zip, top folder stripped, with whether it holds menu.txt]}` for `Indiana Jones and the Fate of Atlantis (Multi-Platform)`, `Beneath a Steel Sky (Multi-Platform)`, one `menu.txt` game and one single-folder game, read from the real zips)

**Interfaces:**
- Produces:
  - `parse_index(text: str) -> list[tuple[str, str]]` — `(name, id)` per `name;id;exe` line, in file order, blank/short lines skipped.
  - `exo_id(index, folder_name: str, stem: str) -> str | None` — first line whose name starts with `folder_name`, else with `stem` (eXo's `findstr /b`).
  - `pick_version(folders: dict[str, set[str]]) -> str | None` — `folders` maps each folder path under the top folder (e.g. `"X (DOS CD)"`, `"X (Mac)/X (Mac CD)"`) to its file names; returns the chosen path, following `menu.txt` folders into their sub-folders; `None` when the zip has no folder holding game files.
  - `version_entries(names: list[str], version: str) -> list[str]` — the zip member names under `<top>/<version>/` that are files, side files (`SIDE_FILES`) left out.

- [ ] **Step 1: Write the failing tests**

```python
def test_atlantis_picks_dos_cd(self):
    self.assertEqual(scummvm_pick.pick_version(folders("Indiana Jones and the Fate of Atlantis (Multi-Platform)")),
                     "Indiana Jones and the Fate of Atlantis (DOS CD)")

def test_single_folder_is_picked(self): ...           # the single-folder fixture -> its one folder
def test_menu_folder_is_followed(self): ...           # the menu.txt fixture -> a path with "/" whose last part follows ORDER
def test_other_languages_never_picked(self):
    self.assertEqual(scummvm_pick.pick_version({"G (DOS)": {"a.dat"}, "Other Languages": {"x"}}), "G (DOS)")
def test_order(self):
    f = {f"G ({l})": {"a"} for l in ("Amiga", "Macintosh", "Windows", "DOS Floppy", "DOS EGA", "DOS VGA", "Windows CD", "DOS CD")}
    self.assertEqual(scummvm_pick.pick_version(f), "G (DOS CD)")
    del f["G (DOS CD)"], f["G (Windows CD)"]
    self.assertEqual(scummvm_pick.pick_version(f), "G (DOS VGA)")
def test_exo_id_prefers_folder_then_stem(self):
    idx = scummvm_pick.parse_index(fixture_text("scummvm.txt"))
    self.assertEqual(scummvm_pick.exo_id(idx, "Indiana Jones and the Fate of Atlantis (Mac CD)", "Indiana Jones and the Fate of Atlantis (Multi-Platform)"), "scumm:atlantis")
    self.assertEqual(scummvm_pick.exo_id(idx, "Beneath a Steel Sky (DOS CD)", "Beneath a Steel Sky (Multi-Platform)"), "sky:sky")
    self.assertIsNone(scummvm_pick.exo_id(idx, "Nope", "Nope"))
def test_version_entries_skip_side_files(self):
    names = ["G/V/a.dat", "G/V/sound.txt", "G/V/sub/b.dat", "G/W/c.dat", "G/V/"]
    self.assertEqual(scummvm_pick.version_entries(names, "V"), ["G/V/a.dat", "G/V/sub/b.dat"])
```

- [ ] **Step 2: Run them to see them fail** — `uv run python -m unittest tests.test_scummvm_pick -v`, FAIL (module missing).

- [ ] **Step 3: Implement** with `ORDER = ("DOS CD", "Windows CD", "Windows DVD", "CD Windows", "DOS VGA", "DOS Enhanced", "DOS", "DOS EGA", "DOS CGA", "DOS Floppy", "Windows", "Macintosh CD", "Mac CD", "Macintosh", "Mac", "FM Towns CD", "FM Towns", "FM-Towns", "Amiga", "Atari ST")`; a folder's label is its trailing `(...)`, compared case-insensitively; labels not in `ORDER` rank after it, by name; a label containing a non-English language word (`German`, `French`, `Spanish`, `Italian`, `Japanese`, `Russian`, ...) ranks after every English one. Define `SIDE_FILES` here; `scummvm_unpack` (Task 7) imports it.

- [ ] **Step 4: Run the tests** — all PASS.
- [ ] **Step 5: Commit** — `feat(scummvm): pick each exo game's version and id`

---

### Task 2: `scummvm_detect`: the Mac's ScummVM detection

**Files:**
- Create: `src/sync_roms/scummvm_detect.py`, `tests/test_scummvm_detect.py`, `tests/fixtures/exoscummvm/detect-*.txt` (real `--detect` outputs)

**Interfaces:**
- Produces:
  - `binary() -> str | None` — `shutil.which("scummvm")`, else `/Applications/ScummVM.app/Contents/MacOS/scummvm` if it exists.
  - `parse(output: str) -> list[str]` — the `engine:gameid` ids `scummvm --detect` lists, in order.
  - `detect(path: str, exe: str) -> list[str]` — runs `[exe, "--detect", f"--path={path}"]` (stdin closed, 120 s timeout), returns `parse(stdout)`; `[]` on a non-zero exit or timeout.
  - `choose(detected: list[str], exo: str | None) -> tuple[str | None, str]` — `(id, how)`: one detected → it, `"detected"`; several → the one whose game id (after `:`) equals `exo`'s game id or whole `exo`, else the first, `"detected"` / `"ambiguous"`; none → `(exo, "exo")` if `exo` has a `:`, else `(None, "none")`.

- [ ] **Step 1: Install ScummVM and capture real output** — `brew install --cask scummvm-app` (the user approved ScummVM on the Mac in the design) if `scummvm_detect.binary()` finds none. Unpack three picked versions from the pack to the scratchpad (Fate of Atlantis DOS CD, a `wage` World Builder game, a `kq6-cd-win` game) and save each `scummvm --detect --path=<dir>` stdout as `tests/fixtures/exoscummvm/detect-<name>.txt`. Note the real line format in the test file's docstring.
- [ ] **Step 2: Write the failing tests** — `parse` on each fixture returns the expected id (`scumm:atlantis` for Atlantis; the World Builder one is `wage:<something>`; read the right values off the fixtures); `choose(["a:x", "b:y"], "b:y") == ("b:y", "detected")`; `choose(["a:x", "a:z"], "kq6-cd-win") == ("a:x", "ambiguous")`; `choose([], "wage") == (None, "none")`; `choose([], "sky:sky") == ("sky:sky", "exo")`; `detect` with a fake exe (a tiny script in a temp dir printing a fixture) returns its ids; with an exe exiting 1 returns `[]`.
- [ ] **Step 3: Run them to see them fail**, **Step 4: implement**, **Step 5: run them to pass.**
- [ ] **Step 6: Commit** — `feat(scummvm): detect game ids with the mac's scummvm`

---

### Task 3: `exo import` for the eXoScummVM pack

**Files:**
- Create: `src/sync_roms/scummvm_games.py`
- Modify: `src/sync_roms/exo_import.py` (pack kinds), `src/sync_roms/cli.py` (`TOPICS["exo"]` text), `README.md` (Commands row wording)
- Test: `tests/test_exo_import_scummvm.py` (a fake pack in a temp folder: `eXo/eXoScummVM/*.zip`, `eXo/util/utilSVM.zip` holding `scummvm.txt`; storage a temp folder via `helpers`; `scummvm_detect.detect`/`binary` patched)

**Interfaces:**
- Consumes: Task 1 and 2 functions; `upload.plan_rom_upload`, `upload.run_uploads`, `upload.scrape_uploaded`, `inventory.files`, `shared.load`/`shared.update`, `drivers.can_write`, `ui.confirm`, `ui.ProgressBar`.
- Produces:
  - `scummvm_games.KEY = "os/scummvm/games.json"`, `BUCKET = "scummvm"`, `load() -> dict` (`{}` when absent; through `shared.load`), `update(changes: dict[str, dict]) -> None` (merge, through `shared.update`, keys sorted, `ensure_ascii=False`, indent 1).
  - `exo_import.find_pack(path) -> Pack` now returns `Pack(kind: str, games: str, metadata: str)`: `kind "dos"` as before, `kind "scummvm"` when `eXo/eXoScummVM/` and `eXo/util/utilSVM.zip` exist (`metadata` = the utilSVM path); neither → fail naming both packs' markers.
  - `exo_import.scummvm_entries(pack, zips: list[str], exe: str) -> tuple[dict[str, dict], dict[str, list[str]]]` — `({zip name: entry}, {"ambiguous"|"exo"|"none"|"no version": [zip names]})`; unpacks each zip's picked version into one `tempfile.TemporaryDirectory` per game (removed after), with a `ui.ProgressBar(len(zips), ..., glyph="🔍", unit="games")`.

- [ ] **Step 1: Write the failing tests**

```python
# fake pack: "A (DOS).zip" (A (DOS)/A (DOS)/a.dat), "B (Multi-Platform).zip" (B (Multi-Platform)/B (Amiga)/b.adf, .../B (DOS CD)/b.dat),
# "C (IF).zip" (C (IF)/C (IF)/c.z5); scummvm.txt: "A (DOS);scumm:a;scummvm.exe", "B (Multi-Platform);b;2.9.0\scummvm.exe"; no C line
# fake detect: {"a.dat": ["scumm:a"], "b.dat": ["engb:b"], "c.z5": []}
def test_find_pack_kinds(self): ...            # dos pack -> kind "dos"; scummvm pack -> kind "scummvm"; empty dir -> SystemExit naming both
def test_entries(self):
    entries, report = exo_import.scummvm_entries(pack, ["A (DOS).zip", "B (Multi-Platform).zip", "C (IF).zip"], "scummvm")
    self.assertEqual(entries["B (Multi-Platform).zip"], {"version": "B (DOS CD)", "id": "engb:b", "size": len(B_DAT)})
    self.assertNotIn("C (IF).zip", entries)
    self.assertEqual(report["none"], ["C (IF).zip"])
def test_dry_run_writes_nothing(self): ...     # import_command(dry_run) == 0; no scummvm/ and no os/ in storage; detect not called
def test_import_writes_zips_and_games_json(self): ...  # --yes: storage zips byte-equal; scummvm_games.load() == entries
def test_rerun_detects_nothing(self): ...      # second --yes run: detect call count 0, nothing uploaded
def test_changed_zip_is_detected_again(self): ...  # replace A's zip with a bigger one: only A detected and uploaded
def test_no_scummvm_stops_before_uploading(self): ...  # binary() -> None: SystemExit naming "brew install --cask scummvm-app"; storage empty
def test_never_writes_the_pack(self): ...      # pack listing and mtimes unchanged
```

- [ ] **Step 2: Run them to see them fail** — `uv run python -m unittest tests.test_exo_import_scummvm tests.test_exo_import -v`.
- [ ] **Step 3: Implement.** `import_command` branches on `pack.kind`; the ScummVM branch: list zips (`os.scandir`, ignored ROMs left out) → `plan_rom_upload` → zips to detect = new + changed + those with no `games.json` entry → report counts (`--dry-run` stops here, before detection) → `scummvm_detect.binary()` or fail `"ScummVM isn't installed: brew install --cask scummvm-app"` → `scummvm_entries` → report each non-clean kind with `ui.print_head` → checks and one confirm as DOS does → `upload.run_uploads(zip jobs)` → `scummvm_games.update(entries)` only for zips that uploaded (or were already there) → ask to scrape (Task 4 adds the eXo fill after it). DOS behaviour and its tests unchanged.
- [ ] **Step 4: Run the tests plus** `tests.test_readme tests.test_commands` — all PASS.
- [ ] **Step 5: Commit** — `feat(scummvm): import exoscummvm packs`

---

### Task 4: eXo metadata fills what ScreenScraper misses

**Files:**
- Create: `src/sync_roms/scummvm_exo_meta.py`, `tests/test_scummvm_exo_meta.py`, `tests/fixtures/exoscummvm/launchbox.xml` (three real `<Game>` elements from `xml/all/ScummVM.xml` in `Content/XOScummVMMetadata.zip`, one of them `Inside the Chest (DOS)`)
- Modify: `src/sync_roms/exo_import.py` (`Pack` gains `images: str` = `Content/XOScummVMMetadata.zip` for scummvm packs, optional: missing → the fill is skipped with a note; call `fill` after the scrape)

**Interfaces:**
- Consumes: `scrape_plan.load_metadata`, `scrape_plan.metadata_key`, `scrape_plan.dump_json`, `s3.put_text`, `upload.run_uploads`, `scrape_state` (non-game list: whatever `scrape review` reads for `notgames.json`).
- Produces:
  - `games(xml_text: str) -> dict[str, dict]` — `{zip stem casefolded: {"name", "desc", "developer", "publisher", "releasedate", "genre"}}` from each `<Game>` (stem = the `.bat` name in `ApplicationPath`, `.bat` dropped; `releasedate` as ScreenScraper's entries store it — copy the format from an existing `metadata.json` entry; empty fields left out).
  - `cover(names: list[str], stem: str) -> str | None` — the image member for a stem: `Images/ScummVM/Box - Front/<stem>*` first, then `Images/ScummVM SVN/Box - Front/`, then the two `Screenshot - Game Title/` folders (LaunchBox names files `<stem>-01.png`; match on the stem with LaunchBox's character replacements, case-insensitively).
  - `fill(pack, zips: list[str], dry_run: bool) -> int` — for each zip with no `metadata.json` entry or a non-game result: writes the entry (one read, one write of `metadata.json`) and uploads the cover to `scrapes/scummvm/covers/<zip stem>.<ext>`; never touches a ROM that has a ScreenScraper entry; returns the count filled.

- [ ] **Step 1: Write the failing tests** — `games()` on the fixture gives the expected name/developer for each of the three; `cover()` finds `Box - Front` before `Screenshot - Game Title` and returns `None` for an unknown stem; `fill()` against temp storage with an existing ScreenScraper entry for game 1 and none for game 2 writes only game 2's entry and cover, leaves game 1's entry byte-equal; game 3 in the non-game list gets eXo's entry and leaves the non-game list; `dry_run` writes nothing.
- [ ] **Step 2: fail**, **Step 3: implement**, **Step 4: pass** (`uv run python -m unittest tests.test_scummvm_exo_meta tests.test_exo_import_scummvm -v`).
- [ ] **Step 5: Commit** — `feat(scummvm): fill scrapes from exo metadata`

---

### Task 5: Which games a release runs (`scummvm-compat.json`)

**Files:**
- Create: `tools/update_scummvm_compat.py`, `src/sync_roms/data/scummvm-compat.json`, `src/sync_roms/scummvm_compat.py`, `tests/test_scummvm_compat.py`, `tests/fixtures/exoscummvm/compat-page.html` (a trimmed real release page, a few rows)
- Modify: `src/sync_roms/data/systems.json` (`scummvm.versions`, `folders.onion`/`allium` → `null`), the systems schema/data test if it pins keys

**Interfaces:**
- Produces:
  - `tools/update_scummvm_compat.py [VERSION ...]`: fetches `https://www.scummvm.org/compatibility/<v>/` for each version in `systems.json` `scummvm.versions` (or given), parses rows ("ScummVM ID", "Support Level"), writes `{"<v>": {"<engine:gameid>": "<level>"}}` sorted, plus a top-level `"note"` saying where it comes from. A function `parse_page(html: str) -> dict[str, str]` the test imports.
  - `systems.json` `scummvm.versions`: `{layout: release}`; Knulli `"2.9.0"`, muOS `"2026.1.0"`; Spruce: read the ScummVM version spruceOS ships (its `Emu/SCUMMVM/` binary or build script on the Development branch) and record it; `esde`: the newest release on scummvm.org (the Android core builds from mainline); `emudeck`: read EmuDeck's ES-DE `scummvm` default emulator — standalone flatpak tracks the newest release, so the same value. Note each source in the commit message.
  - `scummvm_compat.release(layout_name: str) -> str | None`; `runs(layout_name: str, game_id: str) -> bool` — `True` when the layout has no version (or `full`); else the id is listed for that release and not `"Broken"`.

- [ ] **Step 1: Write the failing tests** — `parse_page(fixture)` returns the fixture's ids and levels; `runs("knulli", <a 2.9.0 Excellent id>)` True, a Broken one False, an unlisted one False; `runs("full", "x:y")` True; every `versions` value is a key of the data file (a data test).
- [ ] **Step 2: fail**, **Step 3: implement and run the tool** (`uv run python tools/update_scummvm_compat.py`), **Step 4: pass** with `tests.test_scummvm_compat tests.test_data` (whichever module checks `systems.json`).
- [ ] **Step 5: Commit** — `feat(scummvm): record which games each scummvm release runs`

---

### Task 6: The card editor hides games the card can't run

**Files:**
- Modify: `src/sync_roms/cardedit.py` (`edit_system` and the all-games/tag paths that list one system's rows), `src/sync_roms/cli.py` (a warning per picked hidden game before the ROM jobs)
- Test: `tests/test_cardedit.py` (or the module that tests `edit_system`'s rows), `tests/test_cli_sync.py`

**Interfaces:**
- Consumes: `scummvm_compat.runs`, `scummvm_games.load`.
- Produces: `scummvm_compat.hidden(layout_name: str, keys: list[str], picked: set[str]) -> set[str]` — keys of the `scummvm` system whose `games.json` id doesn't run there (no entry: hidden too), minus `picked`.

- [ ] **Step 1: Write the failing tests** — a knulli card: an unpicked Broken game's row is absent from `edit_system`'s shown rows, a picked one stays; the list's note reads `"<n> hidden: this card's ScummVM (2.9.0) can't run them"`; a `full` card shows all; sync on a card with a picked hidden game prints `⚠️  <title>: this card's ScummVM (2.9.0) can't run it` and still makes its job.
- [ ] **Step 2: fail**, **Step 3: implement** (filter where `shown_rows` is computed for the `scummvm` bucket; the tag editor and site pages are untouched), **Step 4: pass.**
- [ ] **Step 5: Commit** — `feat(scummvm): hide games a card's scummvm can't run`

---

### Task 7: `scummvm_unpack`: card shapes and the per-file plan

**Files:**
- Create: `src/sync_roms/scummvm_unpack.py`, `tests/test_scummvm_unpack.py` (small zips built in temp dirs)

**Interfaces:**
- Consumes: `scummvm_pick.version_entries`, `scummvm_pick.SIDE_FILES`, `cardfs.write_text`, `downloads.name_key`.
- Produces:
  - `paths(layout_name: str, dest: str, stem: str, game_id: str) -> tuple[str, str]` — `(data folder, .scummvm file path)`: spruce/muos `(<dest>/<stem>, <dest>/<stem>.scummvm)`; esde/emudeck `(<dest>/<stem>.scummvm, <dest>/<stem>.scummvm/<stem>.scummvm)` (EmuDeck uses `<game id after ':'>.scummvm` as the inner name if Task 5 found its default is standalone); knulli `(<dest>/<stem>, <dest>/<stem>/<stem>.scummvm)`.
  - `plan(zf: zipfile.ZipFile, version: str, folder: str) -> tuple[list[zipfile.ZipInfo], list[str]]` — `(entries to write: missing or a different size on the card, card paths to delete: in the folder's old LIST but not in this version)`.
  - `unpack(source, entry: dict, layout_name, dest, stem, dry_run) -> int` — `source` a path or file object of the zip; writes the plan's entries (each to a temp name in its folder, then `os.replace`), deletes the plan's stale listed files, writes `LIST` last, then the `.scummvm` file with the id when missing or different (muOS: only when missing). Returns the failure count; dry run returns 0 having written nothing.
  - `remove(layout_name, dest, stem, game_id) -> list[str]` — the card paths deleting a game means: every path in its `LIST`, the `LIST`, the `.scummvm` file, and its folders once empty (never a file the list doesn't name).
  - `unpacked_size(zf, version) -> int`.

- [ ] **Step 1: Write the failing tests**

```python
# zip G.zip: G/V1/a.dat (3 bytes), G/V1/sub/b.dat, G/V1/sound.txt, G/V2/a.dat (5 bytes), G/V2/c.dat
def test_shapes(self):
    self.assertEqual(scummvm_unpack.paths("spruce", "/c/Roms/SCUMMVM", "G", "e:g"), ("/c/Roms/SCUMMVM/G", "/c/Roms/SCUMMVM/G.scummvm"))
    self.assertEqual(scummvm_unpack.paths("esde", "/c/scummvm", "G", "e:g"), ("/c/scummvm/G.scummvm", "/c/scummvm/G.scummvm/G.scummvm"))
    self.assertEqual(scummvm_unpack.paths("knulli", "/c/roms/scummvm", "G", "e:g"), ("/c/roms/scummvm/G", "/c/roms/scummvm/G/G.scummvm"))
def test_first_unpack_writes_files_list_and_id(self): ...   # spruce: G/a.dat, G/sub/b.dat, no sound.txt; G/.sync-roms-files == "a.dat\nsub/b.dat\n"; G.scummvm == "e:g\n"
def test_second_run_writes_nothing(self): ...               # plan -> ([], [])
def test_version_change_deletes_only_listed_stale_files(self): ...  # add G/save.sav by hand; unpack V2: c.dat added, a.dat rewritten (size), sub/b.dat deleted, save.sav kept
def test_stopped_unpack_has_no_list_and_is_finished_next_time(self): ...  # write only a.dat, no LIST; unpack: b.dat written, nothing deleted
def test_muos_keeps_an_existing_scummvm_file(self): ...     # G.scummvm holding "g-1": unchanged after unpack
def test_dry_run_writes_nothing(self): ...
def test_remove_lists_only_its_files(self): ...             # extra file in G/ -> not in remove(); G/ itself not removed while it holds it
```

- [ ] **Step 2: fail**, **Step 3: implement**, **Step 4: pass** (`uv run python -m unittest tests.test_scummvm_unpack -v`).
- [ ] **Step 5: Commit** — `feat(scummvm): unpack a game's version onto a card`

---

### Task 8: Sync unpacks ScummVM games

**Files:**
- Modify: `src/sync_roms/cli.py` (ROM job loop ~1473-1493: no zip job for `scummvm` on `scummvm_unpack.LAYOUTS`; after the downloads, an unpack step; card field; dry-run line; guest), `src/sync_roms/downloads.py` (`find_extras` keep rule, `card_only`), `src/sync_roms/budget.py` (scummvm size from `games.json`), `src/sync_roms/store.py` (nothing if `update_card` takes any field)
- Test: `tests/test_cli_sync.py`, `tests/test_downloads.py`, `tests/test_budget.py`

**Interfaces:**
- Consumes: Task 7's `paths`, `unpack`, `remove`; `scummvm_games.load`; `s3.read_root()` (folder storage: open the zip at `<root>/scummvm/<name>`), the local mirror path when the sync uses one (as ROM downloads read it), else `s3` download to a temp file; `store.update_card`.
- Produces: card field `scummvm`: `{ROM key: {"zip": <inventory.tag of the zip>, "version": <folder>}}`, written after each game unpacks (never on a dry run); `downloads.find_extras(..., scummvm=None)` — `scummvm` a dict `{stem: (data folder rel, .scummvm rel)}` of the recorded games: their folders' files and `.scummvm` files are never extras; a recorded game that is no longer wanted yields `remove()`'s paths as extras instead of its whole folder.

- [ ] **Step 1: Write the failing tests** — folder storage with `scummvm/G.zip` and `games.json`; a spruce card picking G: after sync `Roms/SCUMMVM/G/a.dat` and `G.scummvm` exist, no `G.zip` on the card, card field `scummvm` has G's tag; a second sync unpacks nothing (no writes: compare mtimes); deselect G and sync: G's listed files and `G.scummvm` go through the delete prompt, a user file `Roms/SCUMMVM/G/save.sav` and a folder `Roms/SCUMMVM/Mine/` stay; dry run prints `🧪 Would unpack 1 ScummVM game(s) (<size>)` and writes nothing; a guest card gets G only when `G.scummvm` is missing; `card_only(folder, "G/a.dat")` and `card_only(folder, "G.scummvm")` are True when `G/.sync-roms-files` exists; `budget` counts G's `games.json` `size`, not the zip's.
- [ ] **Step 2: fail**, **Step 3: implement**, **Step 4: pass** with `tests.test_cli_sync tests.test_downloads tests.test_budget tests.test_scummvm_unpack`.
- [ ] **Step 5: Commit** — `feat(scummvm): unpack picked games on sync`

---

### Task 9: Docs and full suite

**Files:**
- Modify: `CLAUDE.md` (storage rows `scummvm/` writer `exo import`, `os/scummvm/games.json`; Repo data: `scummvm-compat.json`, `systems.json` `versions`; Card fields: `scummvm`; What sync puts on a card: the unpack shapes per layout, `.sync-roms-files`, hidden games, Onion/Allium/ROCKNIX off), `README.md` (`exo import` row covers both packs; ScummVM note)

- [ ] **Step 1:** Update the docs as listed.
- [ ] **Step 2:** `uv run python tools/run_tests.py` — all pass.
- [ ] **Step 3: Commit** — `docs(scummvm): document exo import and unpacking on sync`

---

### Task 10: Checks on real data and devices (with the user)

- [ ] **Step 1:** `uv run sync-roms exo import /Volumes/RetroRocket/eXoScummVM --dry-run` → 832 zips, counts per class; nothing written. Show the user.
- [ ] **Step 2:** The real import (≈270 GB to storage plus a detection pass over every picked version) only when the user says so; then report the detection classes (`ambiguous`, `exo`, `none`) and the eXo fill count.
- [ ] **Step 3:** With the user: sync two games (one SCUMM, one World Builder) to a Spruce card and an Android ES-DE card; each launches and quitting returns to the list. Fix what doesn't before merging.
