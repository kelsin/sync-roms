# eXo torrents Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Drive `exo gaps` and `exo import` from the torrents in storage's `os/exo/`, fold `exo archive` into `import`, add `exo update`, and add a `windows9x` storage system.

**Architecture:** Pure planning code (`exo_torrent.py`: parsing, pack layout, storage mapping, resolution; `exo_plan.py`: gaps, deletions, renames, manifest) feeds two commands. `exo import` downloads gap files with `aria2c` into a local staging folder in batches that fit the disk, runs the existing per-pack import code on each batch as a partial pack, then carries over or drops the references of games the torrent dropped (`exo_refs.py`). `exo update` refreshes the seven torrents over HTTPS.

**Tech Stack:** Python 3.12–3.15 stdlib, `aria2c` (external, installed by `sync-roms install`), the repo's storage layer (`s3`, `inventory`, `shared`, `upload`), `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-03-exo-torrents-design.md` (read it first; this plan argues from it).

## Global Constraints

- Always `uv run`; tests: `uv run python tools/run_tests.py` (whole suite) or `uv run python -m unittest tests.test_x -v`. Run tests with stdin closed (`</dev/null`).
- Code must run on Python 3.12.
- Test modules import `isolate` first (directly or via `helpers`); storage tests use `helpers.StorageDir` (folder storage at `self.root`). No network in tests: torrents are bencoded in the test, `aria2c` is a fake script, HTTP is mocked.
- Storage access only through `s3.py`, `inventory.py`, `shared.py`; catch `s3.ERRORS`; call `s3.check_root()` before treating a missing file as absent. Ask `inventory` what storage holds.
- Never write staging or test files to storage. Staging lives in `store.cache_dir()/exo-staging/<stem>/`.
- Conventional Commits, lowercase imperative (`feat(exo): ...`); end each commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Every command change keeps `cli.TOPICS["exo"]`, `cli.SUBCOMMANDS["exo"]`, `wiki/Commands.md` (Commands and Options tables) and `tests/test_wiki.py` in step in the same task.
- Prompts: `--yes` answers (`ui.ASSUME_YES`), no terminal and no `--yes` → `ui.fail(..., 2)`; `--dry-run` reports and stops before any download or write.
- Exit codes: 0 ok, 1 something listed/failed, 2 usage, 3 storage.
- Don't touch `play_*.py`, `gamecols.py`, `tests/test_play_*` (another branch is changing them). `os/exo/eXoIF/` and `os/exo/eXoDREAMM/` paths must stay as they are.
- Seven torrent URLs, exactly: `https://www.retro-exo.com/eXoDOS.torrent`, `https://www.retro-exo.com/eXoWin3x.torrent`, `https://www.retro-exo.com/eXoWin9x%2095-97.torrent`, `https://www.retro-exo.com/eXoIF.torrent`, `https://www.retro-exo.com/eXoScummVM.torrent`, `https://www.retro-exo.com/eXoDREAMM.torrent`, `https://www.retro-exo.com/eXoAppleIIGS.torrent`.

## Review Focus

1. **aria2c's partial neighbour files**: with `--select-file`, aria2c writes the boundary pieces of unselected files. A partial neighbour in the staged `eXo/<Pack>/` folder would be uploaded as a game. Expected: after each batch, every staged file not selected in it is deleted before import (Task 6 test `test_prune_removes_unselected`).
2. **Interrupted run, then rerun**: uploads from finished batches must be in the manifest, so the rerun neither re-downloads them nor forgets them for later deletion. Expected: the manifest is written after every batch (Task 9 test `test_manifest_written_per_batch`).
3. **A failed upload in any batch**: nothing is deleted from storage on that run (Task 9 test `test_no_deletions_after_failure`).
4. **The same file name in two year folders of eXoWin9x**: both map to `windows9x/<name>`. Expected: exit 2 naming them before anything is downloaded (Task 1 test `test_duplicate_game_names_fail`).
5. **Second run right after a complete import**: no prompts, no download, "Nothing to do ✨", exit 0, storage unchanged, even for eXoScummVM zips that have no `games.json` entry (Task 9 test `test_rerun_is_noop`).

---

### Task 1: `windows9x` system and torrent layout (`exo_torrent.py`)

**Files:**
- Modify: `src/sync_roms/data/systems.json` (new row after `windows3x`), `src/sync_roms/custom_themes/esde/systems.py:24-25`, `src/sync_roms/exo_import.py:31-35` (PACKS) and `:45-48` (EXO_META)
- Create: `src/sync_roms/exo_torrent.py`
- Modify: `src/sync_roms/exo_gaps.py` (import `bdecode`/`torrent_files` from `exo_torrent`; delete its own copies)
- Test: `tests/test_exo_systems.py`, `tests/test_exo_torrent.py` (new; move the bdecode/torrent tests from `tests/test_exo_gaps.py` here)

**Interfaces:**
- Produces:
  - `exo_torrent.bdecode(data: bytes)`, `exo_torrent.torrent_files(data: bytes) -> dict[str, int]` (moved unchanged).
  - `exo_torrent.Torrent` (NamedTuple): `stem: str` (archive folder name), `name: str` (`info.name`, the top folder), `pack: str` (e.g. `"eXoWin9x"`), `files: list[tuple[int, str, int]]` (1-based aria2c index, path under the top folder, size; padding files keep their index slot but are left out), `data: bytes`.
  - `exo_torrent.parse(data: bytes, stem: str) -> Torrent`; raises `ValueError` (not a torrent; no or several known `eXo/<Pack>/` folders; two game zips mapping to the same key).
  - `exo_torrent.PACK_NAMES = ("eXoDOS", "eXoScummVM", "eXoAppleIIGS", "eXoWin3x", "eXoWin9x", "eXoDREAMM", "eXoIF")`, `GAME_BUCKETS = {"eXoDOS": "dos", "eXoScummVM": "scummvm", "eXoAppleIIGS": "apple2gs", "eXoWin3x": "windows3x", "eXoWin9x": "windows9x"}`, `NESTED = {"eXoWin9x"}` (games one folder deeper).
  - `exo_torrent.skipped(pack, rel) -> bool` and `exo_torrent.game_zip(pack, rel) -> bool` (from `exo_archive`; `game_zip` accepts `eXo/<pack>/<year>/<x>.zip` for `NESTED` packs).
  - `exo_torrent.storage_key(torrent: Torrent, rel: str) -> str | None`: `None` if skipped, `<bucket>/<file name>` for a game zip, else `os/exo/<stem>/<rel>`.
  - `exo_torrent.archive_prefix(torrent) -> str` = `f"os/exo/{torrent.stem}/"`.

- [ ] **Step 1: Write the failing tests**

`tests/test_exo_systems.py`: `test_windows9x_row` asserts `screenscraper == 138`, `folders["esde"] == folders["emudeck"] == "windows9x"`, every other layout's folder is `None`, `bios == {"files": []}`, `kind == "computer"`, `media == "other"`, `ratio == "4:3"`; add `"windows9x"` to `test_every_layout_has_a_key`.

`tests/test_exo_torrent.py` (bencode a dict with a small helper `bencode(obj)` defined in the test):
- `test_parse_layout`: a torrent named `"95-97"` with `eXo/eXoWin9x/1995/A (1995).zip`, `eXo/util/utilWin9x.zip`, `Content/!Win9Xmetadata.zip`, `Content/LaunchBox.zip`, `Setup eXoWin9x.bat`, a BEP 47 padding file between two entries → `parse(data, "eXoWin9x 95-97")` has `pack == "eXoWin9x"`, `name == "95-97"`, files with indices 1, 2, 3, … skipping the padding index.
- `test_storage_key`: `windows9x/A (1995).zip`; `os/exo/eXoWin9x 95-97/eXo/util/utilWin9x.zip`; `None` for the `.bat` and `Content/LaunchBox.zip`; for an eXoDREAMM torrent, a game zip → `os/exo/eXoDREAMM/eXo/eXoDREAMM/x.zip`.
- `test_duplicate_game_names_fail`: two `eXo/eXoWin9x/<year>/Same.zip` → `ValueError` naming `Same.zip`.
- `test_unknown_pack_fails`: no `eXo/<known pack>/` → `ValueError`.

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run python -m unittest tests.test_exo_systems tests.test_exo_torrent -v </dev/null`
Expected: FAIL (no `windows9x` row; no module `exo_torrent`).

- [ ] **Step 3: Implement**

- `systems.json` row: `{"name": "Microsoft Windows 9x", "short": "Windows 9x", "company": "Microsoft", "bucket": "windows9x", "media": "other", "kind": "computer", "ratio": "4:3", "screenscraper": 138, "folders": {...every layout key, esde/emudeck "windows9x", others null}, "bios": {"files": []}}`. Not added to `device-systems.json`.
- Pixel ES-DE stand-in: `"windows9x": "dos"` beside `"windows3x": "dos"` (update the comment).
- `exo_import.PACKS["eXoWin9x"] = PackKind("windows9x", "windows9x", "eXo/eXoWin9x", "Content/!Win9Xmetadata.zip", "", None)`; `EXO_META["windows9x"] = ExoMeta(("Content", "XOWin9xMetadata.zip"), ("xml/Windows 9x.xml",), ("Images/Windows 9x/Box - Front/", "Images/Windows 9x/Screenshot - Game Title/"))`.
- `exo_torrent.py` as in Interfaces; `parse` decodes `info.name` as UTF-8.

- [ ] **Step 4: Verify the ScreenScraper id**

If a ScreenScraper login is saved (`settings.json` `screenscraper_user`), build a `screenscraper.Client` the way `scrape_online.py` does and print the `systemesListe.php` entry whose names mention Windows; set `screenscraper` to the id of "PC Windows"/"Windows 9x" if it isn't 138 and fix the test. Without a login, keep 138 and say so in the task report.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run python -m unittest tests.test_exo_systems tests.test_exo_torrent tests.test_exo_gaps -v </dev/null`, then `uv run python tools/run_tests.py </dev/null`
Expected: PASS (the systems/data shape tests, setup-guide and wiki tests included; run `uv run python tools/update_setup_guide.py` if `test_setup_guide` asks for it).

- [ ] **Step 6: Commit** — `feat(exo): add the windows9x system and torrent layout parsing`

---

### Task 2: Resolving a torrent argument

**Files:**
- Modify: `src/sync_roms/exo_torrent.py`
- Test: `tests/test_exo_torrent.py`

**Interfaces:**
- Consumes: Task 1's `parse`, `Torrent`.
- Produces:
  - `exo_torrent.stored() -> dict[str, str]`: `{stem: storage key}` of the `os/exo/*.torrent` files (top level only, from `inventory.files("os/exo/", sizes=False)`).
  - `exo_torrent.read_stored(stem: str) -> Torrent` (bytes via `s3.get_bytes`).
  - `exo_torrent.resolve(arg: str | None, *, packs: tuple[str, ...] | None = None) -> Torrent`: `None` → picker (`picker.filter_list` over the stored stems filtered to `packs` when given; Esc → exit 0; no terminal → `ui.fail` exit 2 listing the stems); an existing local file → parsed, its `stem` replaced by the stored torrent's stem with the same `info.name` and pack, else its own file stem; else `os/exo/<arg>` then `os/exo/<arg>.torrent` in storage; else exit 2 listing the stems. A parse `ValueError` → exit 2. Storage errors → exit 3.
  - `exo_torrent.resolve_many(args: list[str], packs: tuple[str, ...]) -> list[Torrent]`: no args → every stored torrent whose pack is in `packs` (no picker); else `resolve` each.

- [ ] **Step 1: Write the failing tests** (`StorageDir`, torrents written to `self.root/os/exo/`)
- `test_resolve_by_name`: `resolve("eXoDOS")` and `resolve("eXoDOS.torrent")` → `stem == "eXoDOS"`.
- `test_resolve_local_file_uses_stored_stem`: a local `eXoDOS (1).torrent` with the same `info.name` → `stem == "eXoDOS"`; with a different `info.name` and no stored match → `stem == "eXoDOS (1)"`.
- `test_resolve_unknown_exits_2` (message lists `eXoDOS`), `test_resolve_no_arg_without_terminal_exits_2`, `test_resolve_bad_torrent_exits_2`.
- `test_resolve_many_defaults`: stored eXoDOS, eXoScummVM, eXoIF → `resolve_many([], ("eXoDOS", "eXoScummVM"))` stems `["eXoDOS", "eXoScummVM"]`.

- [ ] **Step 2: Run, verify FAIL** — `uv run python -m unittest tests.test_exo_torrent -v </dev/null`
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Run, verify PASS** (same command).
- [ ] **Step 5: Commit** — `feat(exo): resolve a torrent by name, file or picker`

---

### Task 3: Planning gaps, deletions, renames and the manifest (`exo_plan.py`)

**Files:**
- Create: `src/sync_roms/exo_plan.py`
- Test: `tests/test_exo_plan.py`

**Interfaces:**
- Consumes: `Torrent`, `storage_key`, `archive_prefix`, `GAME_BUCKETS`.
- Produces (all pure; storage passed in as dicts):
  - `Plan` (NamedTuple): `games: list[tuple[int, str, int, str]]` (index, rel, size, key) storage lacks or holds at another size; `files: list[...]` the same for archive files; `changed: set[str]` (keys present at another size); `deletions: list[str]` (storage keys); `renames: list[tuple[str, str]]` (old game key, new game key) candidates; `manifest: dict` (the old manifest, `{"files": {}, "games": {}}` when missing).
  - `exo_plan.plan(torrent, listing: dict[str, int], manifest: dict | None, others: set[str], ignored: set[str]) -> Plan`. `listing`: `{key: size}` of the pack's bucket folder and archive prefix. `others`: keys listed by other stored torrents' manifests. Rules: ignored game keys are never gaps; deletions = keys of old manifest entries (games → `<bucket>/<file name>`, files → `archive_prefix + rel`) whose rel isn't in the torrent, minus `others`, and only those storage holds; no manifest → no deletions.
  - `exo_plan.title_key(file_name: str) -> str`: stem with every `(...)` and `[...]` group removed, whitespace collapsed, casefolded.
  - `exo_plan.match_renames(deleted: list[str], new: list[str]) -> list[tuple[str, str]]`: one-to-one pairs with equal `title_key`; a key whose title matches several on the other side is left out.
  - `exo_plan.manifest_after(torrent, listing, old: dict, deleted: set[str]) -> dict`: `{"files", "games"}` with every torrent entry storage holds at the torrent's size, plus old entries not in the torrent whose keys weren't deleted; keys sorted.

- [ ] **Step 1: Write the failing tests**
- `test_gaps`: missing game, game at another size (in `changed`), missing archive file, an ignored missing game (not a gap), a skipped `.bat` (never).
- `test_deletions_need_manifest`: same torrent, `manifest=None` → `deletions == []`; with a manifest listing `eXo/eXoDOS/Old (1990).zip` and `Content/old.pdf` → `["dos/Old (1990).zip", "os/exo/eXoDOS/Content/old.pdf"]`; with `"dos/Old (1990).zip"` in `others` → only the pdf.
- `test_match_renames`: `dos/Foo (1990).zip` ↔ `dos/Foo (1991).zip` matched; `Bar (1990)` with two new `Bar (...)` → unmatched; `title_key("Foo, The (1990) [v2].zip") == "foo, the"`.
- `test_manifest_after_adopts_and_keeps`: no old manifest; storage holds one game at the torrent size and one at another size → only the first listed; old entry `Content/gone.pdf` not in the torrent and not deleted → kept; deleted → dropped.

- [ ] **Step 2: Run, verify FAIL** — `uv run python -m unittest tests.test_exo_plan -v </dev/null`
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Run, verify PASS.**
- [ ] **Step 5: Commit** — `feat(exo): plan a torrent's gaps, deletions and renames`

---

### Task 4: `exo gaps [NAME|FILE]`

**Files:**
- Modify: `src/sync_roms/exo_gaps.py` (rewrite `gaps_command`; delete `drive_gaps`, `storage_gaps`, `_walk`), `src/sync_roms/commands.py:2016` (parser: `p.add_argument("torrent", nargs="?", metavar="TORRENT")`, no `-P`), `src/sync_roms/cli.py` (`TOPICS["exo"]` gaps paragraph, `SUBCOMMANDS["exo"]`), `wiki/Commands.md` (`exo gaps` row; remove the `-P, --torrent` Options row)
- Add: `exo_plan.load_state(torrent) -> tuple[dict[str, int], dict | None, set[str]]` in `src/sync_roms/exo_plan.py`: listing (bucket + archive prefix via `inventory.files`), the stored manifest (`shared.read`, `None` when missing or invalid), and `others` (every other stored torrent's manifest keys).
- Test: `tests/test_exo_gaps.py` (rewrite), `tests/test_wiki.py` passes

**Interfaces:**
- Consumes: `exo_torrent.resolve`, `exo_plan.plan`, `exo_plan.load_state`, `ignore.keys()`.
- Produces: `exo_gaps.gaps_command(args)` with `args.torrent: str | None`; `exo_plan.load_state` (used by Task 9).

- [ ] **Step 1: Write the failing tests** (StorageDir; stored torrent + storage files)
- `test_no_gaps_exits_0`: storage holds every mapped file at size → prints `No gaps ✨`, exit 0.
- `test_lists_each_section_exits_1`: one missing game, one game at another size, one missing archive file, one manifest entry the torrent dropped → each appears under its heading ("Missing games", "Different size", "Missing files", "Would be deleted"), exit 1.
- `test_storage_error_exits_3`: `inventory.files` raising `OSError` → exit 3.

- [ ] **Step 2: Run, verify FAIL** — `uv run python -m unittest tests.test_exo_gaps tests.test_wiki -v </dev/null`
- [ ] **Step 3: Implement** — headings and counts in the style of today's `_section`; `TOPICS` text describes NAME/FILE/no-arg resolution and the four sections.
- [ ] **Step 4: Run, verify PASS.**
- [ ] **Step 5: Commit** — `feat(exo)!: compare gaps from the torrent and storage only`

---

### Task 5: Dropping and carrying references (`exo_refs.py`)

**Files:**
- Create: `src/sync_roms/exo_refs.py`
- Modify: `src/sync_roms/tags.py` (add `forget_many`), `src/sync_roms/bbs.py` (add `drop_references` beside `move_references`)
- Test: `tests/test_exo_refs.py`

**Interfaces:**
- Consumes: `upload.move_references(bucket, renames)`, `ignore.add/remove`, `scrape_state` (`forget_match`, `forget_hashes`, `clear_reviewed`, `mark_nomedia`), `scrape_plan` (`load_metadata`, `metadata_key`, `dump_json`, `media_entry`, `SCRAPES`).
- Produces:
  - `tags.forget_many(keys: set[str]) -> dict`: one write; each key's record goes, and the key leaves other records' `files`, `variants` and `declined`.
  - `bbs.drop_references(keys: set[str])`: removes games naming a key from cards' games (full-system kept lists too), excluded lists, surprises, surprise history and collections; each file saved only when changed.
  - `exo_refs.carry(bucket: str, renames: list[tuple[str, str]])` (file names in the bucket): `upload.move_references(bucket, renames)`, then for each old ROM in `ignored.json` add the new one and remove the old.
  - `exo_refs.drop(bucket: str, files: list[str])`: tags (`forget_many`), personal references (`bbs.drop_references`), metadata entries, scraped media whose stem no other ROM in the bucket uses, scrape state, ignore entries. Each step warns on `(*s3.ERRORS, ValueError)` and continues (as `move_references` does).

- [ ] **Step 1: Write the failing tests** (StorageDir with `tags.json`, a collection, a card, `scrapes/dos/metadata.json`, a media file, `ignored.json`)
- `test_drop_removes_every_reference`: after `drop("dos", ["Old (1990).zip"])` the key is in no tags record or variant, no collection, no card pick, not in metadata, its media gone, not ignored; an unrelated game untouched.
- `test_drop_keeps_shared_media_stem`: media named after a stem another ROM still has stays.
- `test_carry_moves_ignore_entry`: ignored `dos/Foo (1990).zip` renamed → `dos/Foo (1991).zip` ignored, old not; tags moved.

- [ ] **Step 2: Run, verify FAIL** — `uv run python -m unittest tests.test_exo_refs -v </dev/null`
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Run, verify PASS.**
- [ ] **Step 5: Commit** — `feat(exo): carry or drop the references of games a torrent dropped`

---

### Task 6: Batching and aria2c (`exo_download.py`)

**Files:**
- Create: `src/sync_roms/exo_download.py`
- Test: `tests/test_exo_download.py`, fake `tests/fixtures/fake-aria2c` (executable Python script run with `#!/usr/bin/env python3`: reads `--select-file`, `--dir`, `--index-out` and the torrent path (decoded with a tiny bdecode of its own); writes each selected file under `<dir>/<info name>/<path>` (or its `--index-out` path), copying `$FAKE_ARIA2C_SOURCE/<path>` when that env var is set, else zero bytes at its size; also writes a 1-byte partial file for the first unselected file; exits 0; `FAKE_ARIA2C_FAIL=1` exits 1)

**Interfaces:**
- Produces:
  - `exo_download.MARGIN = 10 * 2**30`.
  - `exo_download.batches(files: list[tuple[int, str, int, str]], free: int, first: set[str] = frozenset()) -> list[list[...]]`: files whose rel is in `first` lead the first batch; then greedy in torrent order while the batch's total ≤ `free - MARGIN`; a single file over that raises `ValueError(f"{rel} needs {size} bytes, {free - MARGIN} free")`.
  - `exo_download.staging(stem: str) -> str` = `os.path.join(store.cache_dir(), "exo-staging", stem)`.
  - `exo_download.fetch(torrent: Torrent, batch, root: str) -> None`: empties `root`, writes `torrent.data` to a temp `.torrent`, runs `external.find("aria2c")` (missing → `ui.fail("aria2c isn't installed: run sync-roms install", 2)`) with `--select-file=<comma indices> --dir=<root> --seed-time=0 --file-allocation=none --auto-file-renaming=false --allow-overwrite=true --bt-remove-unselected-file=true --console-log-level=warn --summary-interval=0` and, for `NESTED` packs, `--index-out=<i>=<name>/eXo/<pack>/<file name>` so games land flat; non-zero exit → `RuntimeError`; then `prune`; then checks each selected file exists at its size (`RuntimeError` naming the first that doesn't).
  - `exo_download.prune(root: str, keep: set[str]) -> None`: deletes every file under `root` whose path relative to `root` isn't in `keep` (`.aria2` files included), then empty folders.
  - `exo_download.free_space(path: str) -> int` (`shutil.disk_usage` of the nearest existing parent).

Check `external.py` for the actual lookup function name before using it (it maps tool names in `TOOL_NAMES`).

- [ ] **Step 1: Write the failing tests**
- `test_batches_fit_and_order`: sizes 4, 3, 5 GiB, `free = MARGIN + 8 GiB` → `[[a, b], [c]]`; `first={"c"}` → c leads.
- `test_batches_too_big_raises`.
- `test_prune_removes_unselected`.
- `test_fetch_with_fake_aria2c`: `external` lookup patched to the fake → selected files present at size, the neighbour gone, a Win9x game at `<name>/eXo/eXoWin9x/<file>`; `FAKE_ARIA2C_FAIL=1` → `RuntimeError`.

- [ ] **Step 2: Run, verify FAIL** — `uv run python -m unittest tests.test_exo_download -v </dev/null`
- [ ] **Step 3: Implement** as in Interfaces; stream aria2c's output to the terminal (no capture) so its progress shows.
- [ ] **Step 4: Run, verify PASS.**
- [ ] **Step 5: Commit** — `feat(exo): download torrent files in batches with aria2c`

---

### Task 7: Per-batch import core in `exo_import.py`

Split today's `import_command`/`scummvm_import` into prompt-free cores the torrent import calls per batch. Drive mode goes in Task 9; this task keeps `import_command` working on a drive by calling the cores, so the suite stays green.

**Files:**
- Modify: `src/sync_roms/exo_import.py`
- Test: `tests/test_exo_import.py`, `tests/test_exo_import_packs.py`, `tests/test_exo_import_scummvm.py`

**Interfaces:**
- Consumes: `Torrent`, `storage_key`.
- Produces:
  - `exo_import.pairs(pack, names: list[str] | None = None)`: `names` given → pair exactly those zip names (ignored ones still left out) instead of scanning `pack.games`.
  - `exo_import.pack_at(pack_name: str, root: str, metadata: str | None, images: str | None) -> Pack`: the Pack of a game pack (`GAME_BUCKETS` keys) over a staged root (`<staging>/<torrent.name>`), its games folder under `root`, its metadata/images at the given paths (a staged copy or storage's; `None` when the pack needs none, e.g. eXoWin9x's configs).
  - `exo_import.import_batch(pack, zip_names: list[str], conf_names: list[str]) -> BatchResult` (NamedTuple `uploaded: list[str]` storage keys, `failed: int`, `report: dict`): converts configs for `conf_names` (empty when `conf_prefix` is None), plans and uploads the staged zips in `zip_names` and the configs whose bytes differ; no prompts.
  - `exo_import.scummvm_batch(pack, zip_names: list[str]) -> BatchResult`: detects only `zip_names` (staged), uploads them, writes their `games.json` entries; ScummVM missing → `ui.fail(NO_SCUMMVM, 2)`.
  - `exo_import.offer_scrape(pack, keys: list[str])`: today's scrape question and `_exo_fill` for the new games (pack images may be a storage copy).

- [ ] **Step 1: Adapt tests to the cores**: existing import tests that call `import_command` keep passing; add `test_import_batch_only_named_zips` (two staged zips, `zip_names` one → one uploaded), `test_conf_names_independent_of_zips` (no staged zips, `conf_names` both → only configs uploaded), `test_scummvm_batch_detects_only_named` (a zip in storage with no `games.json` entry and not named → not detected).
- [ ] **Step 2: Run, verify the new tests FAIL** — `uv run python -m unittest tests.test_exo_import tests.test_exo_import_packs tests.test_exo_import_scummvm -v </dev/null`
- [ ] **Step 3: Implement** the cores; `import_command`/`scummvm_import` become report + prompt + core.
- [ ] **Step 4: Run, verify PASS**, then the whole suite.
- [ ] **Step 5: Commit** — `refactor(exo): split import into prompt-free per-batch cores`

---

### Task 8: `exo tags [TORRENT ...]` from storage

**Files:**
- Modify: `src/sync_roms/exo_tags.py` (`xml_source(torrent)` reads `os/exo/<stem>/Content/XODOSMetadata.zip` or `XOScummVMMetadata.zip` through `scummvm_unpack.source`; `pack_games(torrent)`; `tags_command` → `run(torrents)`), `src/sync_roms/commands.py` (`p.add_argument("torrents", nargs="*", metavar="TORRENT")`), `cli.TOPICS`/`SUBCOMMANDS`, `wiki/Commands.md` (tags row)
- Test: `tests/test_exo_tags.py`

**Interfaces:**
- Consumes: `exo_torrent.resolve_many(args, ("eXoDOS", "eXoScummVM"))`.
- Produces: `exo_tags.run(torrents: list[Torrent]) -> int` (the review list, unchanged), `exo_tags.tags_command(args)`.

- [ ] **Step 1: Adapt the tests**: fixtures put the metadata zip at `os/exo/eXoDOS/Content/XODOSMetadata.zip` in storage plus a stored torrent; `test_no_args_reads_both_packs`; `test_missing_metadata_zip_exits_2`.
- [ ] **Step 2: Run, verify FAIL** — `uv run python -m unittest tests.test_exo_tags tests.test_wiki -v </dev/null`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, verify PASS.**
- [ ] **Step 5: Commit** — `feat(exo)!: read exo tags' metadata from storage`

---

### Task 9: Torrent-driven `exo import`; `exo archive` removed

**Files:**
- Create: `src/sync_roms/exo_torrent_import.py` (the command; keeps `exo_import.py` the per-pack code)
- Modify: `src/sync_roms/commands.py` (`exo import [TORRENT]`, `exo_import_cmd` → `exo_torrent_import.import_command`; delete the `archive` parser and `exo_archive_cmd`), `src/sync_roms/exo_import.py` (delete drive-mode `import_command`, `scummvm_import`, `find_pack`'s failure messages that name a drive), `src/sync_roms/cli.py` (`TOPICS["exo"]` import paragraph rewritten, archive paragraph deleted; `SUBCOMMANDS["exo"]` usage `"import|gaps [TORRENT]|tags [TORRENT ...]"`; Task 10 adds `update`), `wiki/Commands.md` (import row rewritten, archive row deleted), `CLAUDE.md` (storage table: `os/exo/` row and `windows9x/` in the `<system>/` row's writers)
- Delete: `src/sync_roms/exo_archive.py`, `tests/test_exo_archive.py` (move `make_pack`, which `tests/test_exo_gaps.py` imports, into the tests that still need it)
- Test: `tests/test_exo_torrent_import.py`, `tests/test_wiki.py`

**Interfaces:**
- Consumes: Tasks 1–8 (`exo_tags.run` from Task 8).
- Produces: `exo_torrent_import.import_command(args)` (`args.torrent`, `args.dry_run`, `args.yes`), `exo_torrent_import.run(torrent, *, offer_tags: bool = True) -> int` (used by `exo update`), `exo_torrent_import.upload_files(torrent, root, rels) -> int` (archive files of a batch, failures), `scummvm_games.remove(names: list[str])` (one `shared.update` dropping those zip names).

Flow of `run` (spec §`exo import`, in order):
1. `s3.check_root()`; `listing, manifest, others = exo_plan.load_state(torrent)`; `p = exo_plan.plan(...)`.
2. Renames: new game keys = `p.games` keys not in `listing`; deleted game keys = `p.deletions` under the pack's bucket; `exo_plan.match_renames`; show them in `picker.filter_list(..., multi=True, initial=[True]*n)` (`--yes` or no terminal with `--yes` → all); for confirmed ones whose old key is ignored, `ignore.add` the new key now, then re-plan so it stops being a gap.
3. `conf_names`: for packs with configs, the zip names of `p.games`, or every non-ignored torrent game when the metadata zip (`PackKind.metadata`) is in `p.files`.
4. Report (games, files, sizes, overwrites, deletions, renames); `--dry-run` stops; nothing to do (no gaps, no deletions, no conf work) → `Nothing to do ✨`, exit 0, no question.
5. One question (default yes) naming download size, uploads, overwrites and deletions; `drivers.can_write()`.
6. `exo_download.batches(p.games + p.files, exo_download.free_space(staging), first=<metadata/images/utilSVM rels>)`, computed before any download; its `ValueError` → `ui.fail(msg, 3)`. Per batch: `exo_download.fetch`; build the Pack over the staged root with metadata/images from the staged copy, else storage's (`scummvm_unpack.source(archive key)`); `upload_files` for the batch's archive files; `import_batch`/`scummvm_batch` for its game zips (and `conf_names` on the first batch only); write `exo_plan.manifest_after(...)` from a fresh listing via `shared.update`; empty the staging folder. A `RuntimeError` from `fetch` stops the loop with exit 1 after writing the manifest.
7. No failure: `exo_refs.carry` for confirmed renames; delete `p.deletions` (plus each deleted game's `dosbox_conf.conf_key` when the pack has configs, and its `games.json` entry for eXoScummVM via a new `scummvm_games.remove(names)`), `exo_refs.drop` for deleted games not renamed; write the manifest again. Any failure → no deletions, a line saying so.
8. Uploaded anything: `exo_import.offer_scrape`; then for eXoDOS/eXoScummVM `ui.confirm("Suggest tags from eXo's metadata now?", default=True)` → `exo_tags.run([torrent])`.

- [ ] **Step 1: Write the failing tests** (StorageDir; stored torrent; Task 6's fake aria2c with `FAKE_ARIA2C_SOURCE` pointing at a folder of real pack files; `ui.has_terminal` patched; `upload.scrape_uploaded` and tags offer patched)
- `test_imports_gaps_into_storage`: eXoWin3x torrent with one new game + its metadata zip → `windows3x/<game>.zip`, its conf in `os/dosbox/conf/windows3x/`, `os/exo/eXoWin3x/Content/…` uploaded, manifest lists them, staging empty.
- `test_rerun_is_noop` (Review Focus 5).
- `test_manifest_written_per_batch` (two batches via a patched `free_space`; second fetch raises → manifest lists the first batch's files; exit 1).
- `test_no_deletions_after_failure` (Review Focus 3).
- `test_deletes_dropped_and_carries_rename`: manifest lists `Foo (1990).zip` and `Gone (1990).zip`; torrent has `Foo (1991).zip` → after `--yes`: `Foo (1990)` deleted with its conf, its tag now on `Foo (1991)`; `Gone` deleted and its tag dropped.
- `test_win9x_games_land_flat`: `eXo/eXoWin9x/1995/A (1995).zip` → `windows9x/A (1995).zip`, no config written.
- `test_dry_run_downloads_nothing`; `test_needs_yes_without_terminal` (exit 2).

- [ ] **Step 2: Run, verify FAIL** — `uv run python -m unittest tests.test_exo_torrent_import tests.test_wiki -v </dev/null`
- [ ] **Step 3: Implement** the flow; the staged pack root is `os.path.join(exo_download.staging(torrent.stem), torrent.name)`; delete `exo_archive.py` and its test.
- [ ] **Step 4: Run, verify PASS**, then `uv run python tools/run_tests.py </dev/null`.
- [ ] **Step 5: Commit** — `feat(exo)!: import a pack from its torrent and drop exo archive`

---

### Task 10: `exo update`

**Files:**
- Create: `src/sync_roms/exo_update.py`
- Modify: `src/sync_roms/commands.py` (`exo update`, `common(p, card=False)`), `cli.TOPICS`/`SUBCOMMANDS`, `wiki/Commands.md` (new row)
- Test: `tests/test_exo_update.py`

**Interfaces:**
- Consumes: `exo_torrent.parse`, `exo_torrent_import.run`.
- Produces: `exo_update.URLS` (the seven, verbatim from Global Constraints), `exo_update.fetch(url) -> bytes` (`urllib.request`, `User-Agent: sync-roms/<version>`, 60 s timeout), `exo_update.update_command(args) -> int`.

Behaviour: for each URL, stem = unquoted file name without `.torrent`; bytes must `parse`; compare with storage's `os/exo/<stem>.torrent` (`s3.get_bytes`, missing = differs); differing → write it (`s3.write_file` or a temp file + `upload.run_uploads`), print `updated`/`new`/`unchanged`; `--dry-run` writes nothing. A fetch or parse failure is reported and the rest go on (exit 1 at the end). Then for each written torrent `ui.confirm(f"Import {stem} now?", default=True)` → `exo_torrent_import.run(parse(...))`; no terminal and no `--yes` → list them with the command to run.

- [ ] **Step 1: Write the failing tests** (`fetch` patched): `test_writes_changed_and_offers_import` (one changed, one same → one write, one import call with `--yes`), `test_bad_download_reported_exit_1`, `test_dry_run_writes_nothing`, `test_urls_exact` (equals the seven strings).
- [ ] **Step 2: Run, verify FAIL** — `uv run python -m unittest tests.test_exo_update tests.test_wiki -v </dev/null`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, verify PASS**, then `uv run python tools/run_tests.py </dev/null`.
- [ ] **Step 5: Commit** — `feat(exo): refresh the eXo torrents in storage`

---

### Task 11: Real-storage smoke check (no writes)

- [ ] **Step 1:** `uv run sync-roms exo gaps eXoDOS </dev/null` — Expected: `No gaps ✨`, exit 0 (storage matched the torrent when this plan was written). Repeat for `eXoScummVM`, `eXoWin3x`, `eXoAppleIIGS`, `eXoDREAMM`, `eXoIF`.
- [ ] **Step 2:** `uv run sync-roms exo gaps "eXoWin9x 95-97" </dev/null` — Expected: exit 1, 1443 missing games and the pack's missing files, nothing to delete.
- [ ] **Step 3:** `uv run sync-roms exo import eXoDOS --dry-run </dev/null` — Expected: `Nothing to do ✨`.
- [ ] **Step 4:** `uv run sync-roms exo update --dry-run </dev/null` — Expected: seven lines, no writes. (Fetches from retro-exo.com; ask the user before running it.)
- [ ] **Step 5:** Report the outputs; don't run a real import or update without the user's go-ahead (they write to storage).
