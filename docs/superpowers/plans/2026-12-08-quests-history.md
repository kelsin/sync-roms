# Quests history Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Merge the Quests app's history files into `~/.sync-roms/quests-history.jsonl` on sync and `config apply`, and show them on a Quests page (local share and published `/quests/<user>/`).

**Architecture:** `quests_history.py` owns the merge and the two pulls (mounted spruce card, adb). `quests_page.py` mirrors `games_page.py` (template dir, `page_data`, `write_public`/`write_local`/`update_local`) and reuses `collections_page._game_arts`, `fill`, `system_sprites`. `pages_site.build`, `tailshare.share`, `commands.site_page_cmd` and nav gain the page.

**Tech Stack:** Python 3.12+, unittest, `uv run`; plain HTML/CSS/JS template like `data/games-page/`.

**Spec:** `docs/superpowers/specs/2026-12-08-quests-history-design.md` (history format: https://github.com/kelsin/quests/blob/main/docs/history-export.md)

## Global Constraints

- Always `uv run`; tests: `uv run python -m unittest discover -s tests` (or `uv run python tools/run_tests.py`). Test modules import `isolate` (via `helpers`) first.
- Code must run on Python 3.12. Conventional Commits, lowercase imperative.
- History is personal data: only in `store.data_dir()`, never in storage; written with `store.write_text` (atomic), only when content differs.
- Spec merge rules: v2 lines (`v`==2, has `id`) dedupe on `id`; v1 (no `v`/`id`) on `(assigned_at, completed_at, type, game, system)`; skip blank/corrupt/non-object lines; read UTF-8 with `errors="replace"`; sort by `completed_at` (stable); unknown `type` values are kept in the file but ignored by the page.
- Android pull path: `/sdcard/Android/data/io.github.kelsin.quests/files/history.jsonl`. Spruce path: `Saves/quests-history.jsonl` on the card. Guest cards and other layouts: no import.
- Public pages carry no ROM paths/URLs; repo files hold no real game list (use synthetic fixtures); CLAUDE.md "Repo files must not contain notes about storage's contents".
- Storage code goes through `inventory.py`/`s3.py`; page builds are strict (raise when storage can't be reached, before the output folder is emptied).

## Review Focus

- Merging the same file twice, or a file that is a prefix/superset of the local one, changes nothing (file bytes untouched, mtime not rewritten).
- A partly written last line, blank lines and invalid UTF-8 don't abort the import.
- A quest whose `game` is null or maps to no system/storage ROM still appears (title card, title from `title` or the file name).
- `title` null, `credited` empty or missing, `target` missing keys: the page renders without JS errors.
- No history file, or a card/device without one: sync and `config apply` finish normally (dim note), page build is skipped, not failed.

---

### Task 1: History merge and pulls

**Files:**
- Create: `src/sync_roms/quests_history.py`
- Test: `tests/test_quests_history.py`

**Interfaces:**
- Produces:
  - `PATH() -> str`: `<data_dir>/quests-history.jsonl`.
  - `load() -> list[dict]`: the merged local records ([] when missing).
  - `merge(*sources: str) -> tuple[int, int]`: merge text blobs (JSONL contents) into the local file per Global Constraints; returns `(added, total)`; writes only when changed.
  - `card_source(base: str) -> str | None`: contents of `<base>/Saves/quests-history.jsonl` or None.
  - `import_card(card_name, layout, base, dry_run) -> int`: for non-guest `spruce` cards only; prints `Quests history: +N new (T total)` (dim note when no source file); dry run reports counts, writes nothing; returns failure count (0 or 1, OSError → warn + 1).
  - `import_android(serial, tmp, dry_run) -> int`: `adb.pull` into `tmp`, merge; a missing remote file is a dim note, other adb errors warn and return 1.

- [ ] **Step 1: Write failing tests** in `tests/test_quests_history.py`: `test_merge_dedupes_v2_by_id`, `test_merge_dedupes_v1_by_tuple`, `test_merge_twice_is_noop` (file mtime/bytes unchanged on 2nd run), `test_merge_skips_corrupt_and_partial_lines`, `test_merge_sorts_by_completed_at`, `test_invalid_utf8_tolerated`, `test_import_card_reads_saves_file`, `test_import_card_ignores_non_spruce_and_guest`, `test_import_card_dry_run_writes_nothing`, `test_import_android_missing_file_is_note` (mock `adb.pull` to raise the adb "does not exist" error; check `adb.py` for the error type).
- [ ] **Step 2:** `uv run python -m unittest tests.test_quests_history` → FAIL (module missing).
- [ ] **Step 3: Implement** `quests_history.py` with the signatures above; keep each record as parsed (all fields), write one `json.dumps(record, ensure_ascii=False, separators=(",", ":"))` per line.
- [ ] **Step 4:** run the module's tests → PASS.
- [ ] **Step 5: Commit** `feat(quests): merge quests history files`.

### Task 2: Wire the import into sync and config apply

**Files:**
- Modify: `src/sync_roms/cli.py` (`stage_spruce`, near `spruce_wifi.install`, ~line 1643, non-guest only, dry-run aware), `src/sync_roms/settings_apply.py` (`_spruce`, both the dry-run and real branches), `src/sync_roms/android_settings.py` (`apply`, after `_obtainium_part` in both the dry-run and real paths; use the existing `tmp` dir and add to `failed`)
- Test: `tests/test_quests_history.py` (extend), plus existing `tests/test_settings_apply*.py`/cli tests must stay green

**Interfaces:**
- Consumes: Task 1's `import_card`, `import_android`.

- [ ] **Step 1: Write failing tests**: `config apply` on a temp spruce card with `Saves/quests-history.jsonl` writes the local file; `--dry-run` does not; a guest card does not; Android `apply` (mock adb like existing android_settings tests) calls `import_android` once per run, and a failure raises the returned count into `apply`'s result.
- [ ] **Step 2:** run them → FAIL.
- [ ] **Step 3: Implement** the three call sites; sync's call goes where other non-guest spruce card steps run (after `spruce_wifi.install`), `quests_history.import_card` already ignores non-spruce layouts.
- [ ] **Step 4:** `uv run python tools/run_tests.py` → all PASS.
- [ ] **Step 5: Commit** `feat(quests): import history on sync and config apply`.

### Task 3: Quests page data and template

**Files:**
- Create: `src/sync_roms/quests_page.py`, `src/sync_roms/data/quests-page/page.html`, `page.css`, `page.js`
- Test: `tests/test_quests_page.py`

**Interfaces:**
- Consumes: `quests_history.load()`; `games_page` helpers' patterns (`_system_metadata`, `names.scraped_name`), `collections_page._game_arts(keys, art_dir)`, `collections_page.system_sprites`, `collections_page.fill`, `check_ours`, `same_files`, `MARKER`.
- Produces:
  - `storage_key(game: str | None, folders: dict[str, str]) -> str | None`: maps `Roms/<SYS>/<file>` to `<bucket>/<file>` using a `{folder name (case-insensitive): bucket}` table built by `folder_buckets()` from `systems.json` `folders` of the `spruce` and `esde` layouts (first match wins, `ports` excluded); None when unmapped.
  - `page_data(art_dir=None, local=False) -> dict`: `{"systems": [[bucket, short name]], "sprites", "devices": [[card, latest device name]], "types": [...], "summary": {...}, "quests": [...], "games": [...]}`; each quest `{"id","ty","s"(system idx),"d"(device idx),"t"(title),"at","from","tg","cr":[[title, seconds]],"img"?}` sorted newest first; `games`: per-game totals (quests done, credited seconds, last completed); unknown types dropped; raises like `games_page.page_data` when storage can't be reached.
  - `write_public(out_dir)`, `write_local(games_dir)`, `update_local(out_dir) -> bool`, `TEMPLATE_FILES = ("page.html","page.css","page.js")`, `have_history() -> bool`. Public page includes the ScreenScraper credit; local page doesn't.

- [ ] **Step 1: Write failing tests** (synthetic history; patch `inventory`/`names`/`scrape_plan` as `tests/test_games_page.py` does): `test_storage_key_maps_spruce_folder`, `test_unmapped_game_has_no_img_and_title_from_file`, `test_null_title_and_null_game`, `test_summary_counts_and_play_time`, `test_device_is_latest_per_card`, `test_unknown_type_ignored`, `test_per_game_totals`, `test_public_page_has_no_rom_paths`, `test_write_public_files_and_art`, `test_no_history_file_raises_or_have_history_false`.
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3: Implement** `quests_page.py` mirroring `games_page._write`; template: summary strip, filters (type, system, device), feed with cover (title-card fallback exactly as the games page does), per-game totals tab, per-device/per-type breakdown; copy the games page's markup/CSS conventions and escape every string (use `textContent`).
- [ ] **Step 4:** run tests → PASS; open a built page in the Browser pane with a synthetic history and check it renders with no console errors.
- [ ] **Step 5: Commit** `feat(quests): add quests page`.

### Task 4: Site wiring

**Files:**
- Modify: `src/sync_roms/pages_site.py` (`build`: after games, `quests_page.write_public(<site>/quests/<user>)` only when `quests_page.have_history()`, `_with_nav(..., "quests", user)`, offload `art`; `quests/` redirect and `quests` folder in the root's nav), `src/sync_roms/data/pages-site/nav.js` (`Quests` link after Games, `/quests/<user>/`), `src/sync_roms/tailshare.py` (`share`: `quests_page.update_local(<SHARE_DIR>/quests)` when history exists, `built` or-ed), `src/sync_roms/commands.py` (`site_page_cmd` default site branch builds `quests/` too), `src/sync_roms/data/games-page/` and `collections-page/` JS/HTML (a link to `../quests/index.html` on the local pages only when the data block carries `quests`; `collections_page`/`games_page` set it when the local quests page is built)
- Test: `tests/test_pages_site.py`, `tests/test_games_page.py`, `tests/test_quests_page.py` (extend)

**Interfaces:**
- Consumes: Task 3's `have_history`, `write_public`, `update_local`.

- [ ] **Step 1: Write failing tests**: `build` with history writes `quests/<user>/index.html` with nav `data-area="quests"` and CDN offload called for its `art`; without history it writes none and doesn't fail; `nav.js` contains the Quests link; `tailshare.share` builds `quests/index.html` (mock tailscale like existing tests).
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3: Implement** the wiring listed above.
- [ ] **Step 4:** `uv run python tools/run_tests.py` → PASS.
- [ ] **Step 5: Commit** `feat(quests): publish and share the quests page`.

### Task 5: Docs

**Files:**
- Modify: `wiki/Syncing-a-card.md`, `wiki/Publishing-to-GitHub-Pages.md`, `wiki/Commands.md` (only if `config apply` text lists its steps), `CLAUDE.md` (Personal data: `quests-history.jsonl`; Repo data: `quests-page/`; pages-site nav), `.github`-none
- Test: `tests/test_wiki.py` stays green

- [ ] **Step 1:** Edit the docs; wiki links out are full URLs, no new page.
- [ ] **Step 2:** `uv run python tools/run_tests.py` → all PASS.
- [ ] **Step 3: Commit** `docs(quests): document history import and page`.

---

Self-review: spec coverage — import (T1, T2), sources (T2), page content (T3), wiring/nav/local share (T4), docs (T5). Review Focus items are pinned in T1 (merge idempotence, corrupt lines), T3 (unmapped games, null fields, no history), T4 (no history skips).
