# Play picker with filters, tags, sizes, reset and offline play — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the `sync-roms play` picker manage the local library (filter by system, tag and "local only", show sizes and tags, reset with `R`, install with `i`, edit a DOSBox config with `e`) and let unpacked games launch with storage unreachable.

**Architecture:** Launch-time storage reads move into the game's local folder the first time (`play.conf`, `scummvm_id` in `play.json`). `play_games` learns whether storage is reachable, carries each game's size, and builds rows for local games. `play_picker` is rebuilt on the shared games-list pieces (`gamecols`, `tagui`, `picker.filter_list` hotkeys).

**Tech Stack:** Python 3.12+, Textual list app (`picker.filter_list`), unittest (`tests/`, run with `uv run python tools/run_tests.py`).

**Spec:** `docs/superpowers/specs/2026-12-03-play-picker-offline-design.md`

## Global Constraints

- Always `uv run`; code must run on Python 3.12.
- Test modules import `isolate` (directly or through `helpers`) before `sync_roms`.
- Nothing is written to storage except tag edits through `tagui` (`t`).
- `play check`, `play reset SYSTEM GAME`, and `play SYSTEM QUERY` with one match keep their behaviour.
- A local copy is never refreshed behind the user's back; only reset refreshes it.
- `if` and `dreamm` rows are never tagged (keys under `os/exo/`).
- Size column marks: `📦` storage size (zip + DOSBox conf), `💾` installed size on disk. Formatted with `cardedit.size_text`. Unknown: `—`.
- Reset question: `Delete the local copy and saves of <title>?`, default No.
- Offline filter-line text: `storage unreachable: local games only`.
- Commits: Conventional Commits, lowercase imperative, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **`play.json` written by `mark` after the first launch must keep `scummvm_id` and `title`** — today `mark` rewrites the whole file; losing the id breaks offline ScummVM. Test in Task 1.
2. **A game unpacked before this change (no `play.conf`) launched offline** must fail with a clear message, not a traceback. Test in Task 2.
3. **Share unmounted while a storage cache exists** must open the local-only list, not cached storage rows. Test in Task 3.
4. **`R` on a row that isn't copied** must say so and delete nothing; `R` declined must delete nothing. Test in Task 5.
5. **An edited `play.conf` must survive later launches and `i`** — only a reset may replace it. Test in Task 2.
6. **A local game no longer in storage** must still be listed (online) and resettable. Test in Task 3 and Task 5.

---

### Task 1: `play_library` keeps extra fields and knows titles

**Files:**
- Modify: `src/sync_roms/play_library.py`
- Test: `tests/test_play_library.py`

**Interfaces:**
- Produces:
  - `mark(system: str, stem: str, tag: str, title: str | None = None) -> None` — merges into the existing `play.json` (keeps every other key, e.g. `scummvm_id`), bumps `count`, sets `played`, sets `title` when given.
  - `update(system: str, stem: str, **fields) -> None` — merges fields into `play.json` (creates folder/file if missing), `store.write_json`.
  - `size(system: str, stem: str) -> int` — bytes of the game's local folder (public wrapper of `_size`).

- [ ] **Step 1: Write the failing tests**

```python
def test_mark_keeps_other_fields(self):
    play_library.update("scummvm", "Robin", scummvm_id="lilliput:robin")
    play_library.mark("scummvm", "Robin", "t1", title="Robin Hood")
    info = play_library.played("scummvm", "Robin")
    self.assertEqual(info["scummvm_id"], "lilliput:robin")
    self.assertEqual(info["title"], "Robin Hood")
    self.assertEqual(info["count"], 1)

def test_mark_without_title_keeps_title(self):
    play_library.mark("dos", "A", "t", title="Alpha")
    play_library.mark("dos", "A", "t")
    self.assertEqual(play_library.played("dos", "A")["title"], "Alpha")
```

- [ ] **Step 2:** `uv run python -m unittest tests.test_play_library -v` → FAIL (`update` missing / `title` param).
- [ ] **Step 3:** Implement `mark`, `update`, `size` as above.
- [ ] **Step 4:** Same command → PASS.
- [ ] **Step 5:** Commit `feat(play): keep extra fields in play.json`.

---

### Task 2: Install step and launch without storage

**Files:**
- Modify: `src/sync_roms/play_launch.py` (`write_files`, `_dosbox`, `_scummvm`, `_bios`), `src/sync_roms/play_unpack.py` (`install`, title in `ensure`), `src/sync_roms/play.py` (`_start`)
- Test: `tests/test_play_launch.py`, `tests/test_play_unpack.py`, `tests/test_play.py`

**Interfaces:**
- Consumes: `play_library.update`, `play_library.played`, `play_library.mark(..., title=)` (Task 1).
- Produces:
  - `play_launch.write_files(game: Game) -> None` — writes the game's local launch files when missing: `dos`/`windows3x` `play.conf`, `scummvm` `scummvm_id` in `play.json`, `apple2gs` the BIOS copy (`_bios`). Reads storage only for what is missing; does not need the emulator installed.
  - `prepare(game, variant=None)` unchanged in signature; calls `write_files(game)` first, then builds argv from the local files only.
  - `play_unpack.install(game: Game) -> bool` — `play_games.probe`; blocked → print `<title>: <reason>`, return False; `ensure(game)` (False → False); then `play_launch.write_files(game)` (`FileNotFoundError`/`s3.ERRORS` → print `can't install <title>: <error>`, return False); True. Never launches.
  - `play._start` uses `play_unpack.install` in place of `play_unpack.ensure` (after the tool check, as today).

Behaviour:
- `_dosbox`: if `<lib>/play.conf` exists, return `[exe, "-conf", path]` without reading storage (and without requiring `game.conf`). Else read storage as today and write it. When it doesn't exist and the read fails (`s3.ERRORS` or `FileNotFoundError`), raise `FileNotFoundError("<title> needs one launch with storage reachable (or play reset)")`.
- `_scummvm`: use `played(...)["scummvm_id"]` when it is a string; else read `games.json` as today, then `play_library.update(system, stem, scummvm_id=id)`. Same `FileNotFoundError` message when neither works.
- `_bios`: when `dest` exists and reading storage raises `s3.ERRORS` or `FileNotFoundError`, keep the local copy; otherwise as today (compare, recopy when sizes differ).
- `play._start`: `play_library.mark(game.system, game.stem, tag, title=game.title)`.
- `play_unpack.ensure` (unpack) also records the title: `play_library.update(system, stem, title=game.title)` after writing `play.json`.

- [ ] **Step 1: Write the failing tests** (in `test_play_launch.py`, reusing its `put`/`tree`/`game` helpers)

```python
def test_dos_reuses_play_conf_offline(self):
    stem = "A"
    self.put("os/dosbox/conf/A.conf", CONF.encode())
    self.tree("dos", stem, "A/x.exe")
    first = play_launch.prepare(self.game("dos", stem, "os/dosbox/conf/A.conf"))
    with mock.patch("sync_roms.shared.read", side_effect=FileNotFoundError("offline")):
        self.assertEqual(play_launch.prepare(self.game("dos", stem, None)), first)

def test_dos_never_launched_offline_says_why(self):
    self.tree("dos", "A", "A/x.exe")
    with mock.patch("sync_roms.shared.read", side_effect=FileNotFoundError("offline")):
        with self.assertRaisesRegex(FileNotFoundError, "storage reachable"):
            play_launch.prepare(self.game("dos", "A", "os/dosbox/conf/A.conf"))

def test_scummvm_id_kept_for_offline(self):
    self.put("os/scummvm/games.json", json.dumps({"Robin (DOS).zip": {"version": "v", "id": "lilliput:robin", "size": 1}}).encode())
    self.tree("scummvm", "Robin (DOS)", "a.dat")
    play_launch.prepare(self.game("scummvm", "Robin (DOS)"))
    self.assertEqual(play_library.played("scummvm", "Robin (DOS)")["scummvm_id"], "lilliput:robin")
    with mock.patch("sync_roms.play_games._games_json", side_effect=AssertionError("read storage")):
        self.assertEqual(play_launch.prepare(self.game("scummvm", "Robin (DOS)"))[-1], "lilliput:robin")

def test_apple2gs_bios_local_copy_offline(self):
    # after one launch (test_apple2gs setup), a launch with BIOS/apple2gs.zip unreadable still returns argv
    ...
```

The last test: copy the setup of the existing `test_apple2gs`, launch once, then patch `sync_roms.scummvm_unpack.source` to raise `FileNotFoundError` and assert `prepare` returns the same argv.

In `test_play_unpack.py` add:

```python
def test_install_writes_conf_without_launching(self):
    g = self.game("dos", "A", {"A/x.exe": b""})._replace(conf="os/dosbox/conf/A.conf")
    self.put("os/dosbox/conf/A.conf", b"[autoexec]\n")
    with mock.patch("sync_roms.play_launch.run", side_effect=AssertionError("launched")), mock.patch("builtins.print"):
        self.assertTrue(play_unpack.install(g))
    self.assertTrue(os.path.isfile(os.path.join(play_library.folder("dos", "A"), "play.conf")))

def test_install_keeps_edited_conf(self):
    # install, overwrite play.conf with "edited", install again → still "edited"

def test_install_blocked(self):
    # probe returns blocked → False, nothing unpacked
```

In `test_play.py` add `test_mark_records_title`: run `play` on `game("Doom")` whose title differs from its stem (`play_games.Game("dos", "dos/doom.zip", "doom", "Doom", None, None)`), assert `play_library.played("dos", "doom")["title"] == "Doom"`.

- [ ] **Step 2:** `uv run python -m unittest tests.test_play_launch tests.test_play_unpack tests.test_play -v` → new tests FAIL.
- [ ] **Step 3:** Implement the behaviour above.
- [ ] **Step 4:** Same command → PASS (old tests too; `test_dos_without_conf` still raises "no DOSBox config" when there is no `play.conf` and `game.conf` is None).
- [ ] **Step 5:** Commit `feat(play): install games apart from launching and launch them without storage`.

---

### Task 3: `play_games` — reachability, sizes and local rows

**Files:**
- Modify: `src/sync_roms/play_games.py`
- Test: `tests/test_play_games.py`

**Interfaces:**
- Consumes: `play_library.local()`, `play_library.played()` (Task 1).
- Produces:
  - `Game` gains a last field `size: int | None = None` (storage size: zip + conf; existing positional constructions keep working).
  - `reachable() -> bool` — folder storage: `s3.root_problem() is None`; bucket: always True here (a bucket failure surfaces as `s3.ERRORS` from `listing()`, which callers treat as unreachable).
  - `listing()` reads `inventory.files(prefix)` and `inventory.files(CONF)` **with sizes** and sets `size` = zip size + conf size (conf only for `dos`/`windows3x` with a conf); a `None` size from the listing leaves `size` None.
  - `key_for(system: str, stem: str) -> str` — `FOLDERS[system] + stem + ".zip"`.
  - `local_games(storage: list[Game] | None) -> list[Game]` — one `Game` per `play_library.local()` entry not in `storage` (matched by `(system, stem)`); with `storage=None` (offline) every local entry. Title: `play.json` `title`, else the stem. `conf`: `<lib>/play.conf` path string when that file exists (so `_dosbox` doesn't refuse), else None. `blocked` None, `size` None. Sorted like `listing()`.

- [ ] **Step 1: Write the failing tests**

```python
def test_listing_sizes_include_conf(self):
    # put dos/A.zip (10 bytes) and os/dosbox/conf/A.conf (3 bytes); scummvm/B.zip (5 bytes) with a games.json entry
    games = {g.stem: g for g in play_games.listing()}
    self.assertEqual(games["A"].size, 13)
    self.assertEqual(games["B"].size, 5)

def test_local_games_online_only_missing_from_storage(self):
    play_library.mark("dos", "Gone", "t", title="Gone Game")
    play_library.mark("dos", "A", "t")
    rows = play_games.local_games([play_games.Game("dos", "dos/A.zip", "A", "A", None, None)])
    self.assertEqual([(g.stem, g.title, g.key) for g in rows], [("Gone", "Gone Game", "dos/Gone.zip")])

def test_local_games_offline_all(self):
    play_library.mark("dos", "A", "t", title="Alpha")
    self.assertEqual([g.title for g in play_games.local_games(None)], ["Alpha"])

def test_unreachable_when_share_unmounted_despite_cache(self):
    with mock.patch("sync_roms.s3.root_problem", return_value="The storage folder /x is missing"):
        self.assertFalse(play_games.reachable())
```

- [ ] **Step 2:** `uv run python -m unittest tests.test_play_games -v` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same command → PASS.
- [ ] **Step 5:** Commit `feat(play): list sizes and local games`.

---

### Task 4: `play` falls back to the local library offline

**Files:**
- Modify: `src/sync_roms/play.py` (`_matches`, `_choose`, `_play`)
- Test: `tests/test_play.py`

**Interfaces:**
- Consumes: `play_games.reachable`, `play_games.listing`, `play_games.local_games`, `play_games.find` (Task 3).
- Produces: `_matches(args) -> tuple[list[Game], bool] | None` — `(games, offline)`; `play_picker.pick(games, query, offline=offline)` (Task 5 adds the parameter).

Behaviour: when `not reachable()` or `listing()` raises `s3.ERRORS`, `games = local_games(None)`, `offline = True`, and a one-line `ui.warn("can't reach storage: local games only")` without a terminal. Online, `games = listing() + local_games(listing_result)`. The query and system filters apply to both as today (title or stem contains the query). No match offline prints `No games match` as today.

- [ ] **Step 1: Write the failing tests**

```python
def test_offline_plays_local_game(self):
    self.patches([])
    self.listing.side_effect = FileNotFoundError("offline")  # an OSError, so in s3.ERRORS
    mock.patch.object(play_games, "reachable", return_value=False).start()
    play_library.mark("dos", "Doom", "t", title="Doom")
    code, out = self.run_play(args(query="doom"))
    self.assertEqual(code, 0)
    self.run_.assert_called_once()

def test_offline_no_local_match(self):
    self.patches([])
    mock.patch.object(play_games, "reachable", return_value=False).start()
    code, out = self.run_play(args(query="doom"))
    self.assertEqual(code, 2)
    self.assertIn("No games match", out)
```

- [ ] **Step 2:** `uv run python -m unittest tests.test_play -v` → FAIL.
- [ ] **Step 3:** Implement. Keep `pick`'s call working before Task 5 by passing `offline` only as a keyword the picker accepts (add `offline=False` to `play_picker.pick`'s signature in this task, unused until Task 5).
- [ ] **Step 4:** Same command → PASS.
- [ ] **Step 5:** Commit `feat(play): fall back to the local library offline`.

---

### Task 5: The picker — columns, tags, `s` filter menu, `c`, `t`, `R`

**Files:**
- Modify: `src/sync_roms/play_picker.py`
- Test: `tests/test_play_picker.py`

**Interfaces:**
- Consumes: `Game.size`, `play_games.key_for` (Task 3); `play_library.local/size/reset/played` (Task 1); `gamecols.GameColumns`; `tagui.column`, `tagui.summary`, `tagui.FILTER` (`keep`, `pick`, `describe`, `clear`), `tagui.handle_key`, `tagui.tag_key`, `tagui.TAG_KEY`; `cardedit.size_text`; `ui.confirm`; `picker.filter_list(... hotkeys=, filters=, tag_info=, key_help=, **cols.kwargs(extras))`.
- Produces: `pick(games: list[Game], query: str = "", offline: bool = False) -> Game | None`.

Columns (via `GameColumns(rows=[(g.system, g.title, g.key)], extra_columns=[Column("size","Size",True,descending=True), Column("status",""), Column("tags","Tags")], extra_values=...)`):
- Size: `💾 <size_text(play_library.size(...))>` in green for a game in `play_library.local()`, else `📦 <size_text(g.size)>` (dim), else `—`. Sort value: the number shown.
- status: as today (blocked reason red, ✓ / ⟳ green). Offline: ✓ for every row (no tag to compare).
- Tags: `tagui.column` cell; empty for `if`/`dreamm` and offline.
- `tag_info=tagui.summary(keys)` online only, with `if`/`dreamm` rows mapped to no tags.

Filtering (applied before each `filter_list` call, list rebuilt each pass, `session` kept):
- system (None = all), `local_only` (forced True offline), `tagui.FILTER.keep(g.key)` online (if/dreamm rows pass only when no tag is required).
- `filters` line: parts joined with ` · `: `system: <short name>`, `local only`, `tagui.banner(...)` part, and offline `storage unreachable: local games only`.

Keys (`hotkeys=("s", "c", "R", tagui.TAG_KEY)`; hint `Enter play · s filter · R reset · t tags · c clear · / search`; `key_help` lists each):
- `s`: a 3-row `filter_list` menu: `System: <All|name>` → a list of "All systems" + the systems among the games → sets system; `Tags: <describe() or none>` → `tagui.FILTER.pick([g.key for g in rows if taggable])` (offline: `tagui.note` "Tags need storage"); `Local only: on|off` → toggles (offline: note "Storage can't be reached: only local games"). Esc returns to the games.
- `c`: `tagui.handle_key("c", ...)` plus system = None and local_only = offline.
- `t`: online and taggable → `tagui.tag_key("t", g.key, g.title)`; if/dreamm → note "These games can't be tagged"; offline → note "Tags need storage".
- `R`: row not in `play_library.local()` → note `<title> isn't copied to this computer`; else `ui.confirm(f"Delete the local copy and saves of {title}?", default=False)`; yes → `play_library.reset(system, stem)`. The list reopens on the same row (`session["row"]`).

- [ ] **Step 1: Write the failing tests** (pilot style as the existing tests; `run()` gains `offline=False`)

```python
def test_size_column_marks(self):
    play_library.mark("dos", "Doom", "t1")  # Doom is local
    games = [GAMES[0], GAMES[1]._replace(size=2_500_000)]
    rows = screen rows after open
    self.assertIn("💾", row("Doom")); self.assertIn("📦 2.5 MB", row("Keen"))

def test_reset_key_confirms_and_resets(self):
    play_library.mark("dos", "Doom", "t1")
    with mock.patch("sync_roms.ui.confirm", return_value=True) as ask:
        press "R" on Doom, then "q"
    ask.assert_called_once_with("Delete the local copy and saves of Doom?", default=False)
    self.assertIsNone(play_library.played("dos", "Doom"))

def test_reset_declined_keeps(self):  # confirm → False, played() still set

def test_reset_not_copied_does_nothing(self):  # R on Keen: confirm not called, screen shows "isn't copied"

def test_filter_menu_system(self):  # s, Enter on "System", pick "ScummVM" → only Monkey Island shown

def test_filter_menu_local_only(self):  # Doom local; s, move to "Local only", Enter, Esc → only Doom shown

def test_offline_forces_local_only(self):  # offline=True; filter line contains "storage unreachable: local games only"; "Local only" can't be turned off

def test_tag_filter_hides_untagged(self):  # helpers.storage_tags with Doom tagged; FILTER.required={tag}; Keen hidden; if/dreamm row hidden

def test_t_on_if_row_refuses(self):  # Game("if", "os/exo/eXoIF/eXo/eXoIF/Zork.zip", ...) — t shows "can't be tagged", tags.json untouched
```

Exact key sequences follow the existing tests' style; read `tests/test_play_picker.py` and `helpers.screen_text`.

- [ ] **Step 2:** `uv run python -m unittest tests.test_play_picker -v` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same command → PASS; then `uv run python tools/run_tests.py` → all pass.
- [ ] **Step 5:** Commit `feat(play): filter, tag, size and reset in the play picker`.

---

### Task 6: `i` install and `e` edit config in the picker

**Files:**
- Create: `src/sync_roms/play_edit.py`
- Modify: `src/sync_roms/play_picker.py`
- Test: `tests/test_play_edit.py`, `tests/test_play_picker.py`

**Interfaces:**
- Consumes: `play_unpack.install` (Task 2), `pick(..., offline=)` and its row/session loop (Task 5).
- Produces: `play_edit.editor_command(path: str) -> list[str]` — `shlex.split($VISUAL)` + [path], else `$EDITOR`, else `["open", "-t", path]` (darwin), `["notepad", path]` (win32), `["xdg-open", path]`; `play_edit.edit(path: str) -> None` runs it with `subprocess.run` (OSError → `ui.warn(f"can't open an editor: {e}")`).

Picker keys (added to `hotkeys`, hint and `key_help`: `Enter play · i install · e edit config · s filter · R reset · t tags · c clear · / search`); both return from `filter_list`, act, and reopen on the same row:
- `i`: offline → note `Installing needs storage`; else `play_unpack.install(game)` (its own output shows while the list is suspended, as a launch's does); installed rows also go through it (writes missing launch files), then note `<title> is installed`.
- `e`: system not `dos`/`windows3x` → note `<title> has no config to edit`; no `play.conf` in `play_library.folder(...)` → note `Install <title> first (i)`; else `play_edit.edit(path)`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_play_edit.py
def test_visual_wins(self):
    with mock.patch.dict(os.environ, {"VISUAL": "code -w", "EDITOR": "vim"}):
        self.assertEqual(play_edit.editor_command("/p.conf"), ["code", "-w", "/p.conf"])

def test_editor_then_system(self):
    with mock.patch.dict(os.environ, {"EDITOR": "vim"}, clear=True):
        self.assertEqual(play_edit.editor_command("/p"), ["vim", "/p"])
    with mock.patch.dict(os.environ, {}, clear=True), mock.patch("sys.platform", "darwin"):
        self.assertEqual(play_edit.editor_command("/p"), ["open", "-t", "/p"])

# tests/test_play_picker.py
def test_i_installs_without_launching(self):  # patch play_unpack.install → True; press i on Doom; assert called with Doom; pick returns None after q
def test_e_opens_play_conf(self):  # write play.conf for dos/Doom; patch play_edit.edit; press e; assert called with its path
def test_e_not_installed_notes(self):  # Keen: edit not called; screen shows "Install Keen first (i)"
def test_e_non_dos_notes(self):  # Monkey Island: "has no config to edit"
def test_i_offline_notes(self):  # offline=True: install not called; "Installing needs storage"
```

- [ ] **Step 2:** `uv run python -m unittest tests.test_play_edit tests.test_play_picker -v` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same command → PASS; `uv run python tools/run_tests.py` → all pass.
- [ ] **Step 5:** Commit `feat(play): install and edit a game's config from the picker`.

---

### Task 7: Docs

**Files:**
- Modify: `src/sync_roms/cli.py` (`TOPICS["play"]` help text), `wiki/Playing-on-a-computer.md`, `CLAUDE.md` (Personal data: `play/<system>/<game>/` line — `play.json` keeps `title` and `scummvm_id`, `play.conf` written once; a launch reads storage only the first time), `tests/test_play_docs.py`

- [ ] **Step 1:** Add to `test_play_docs.py`: wiki contains `` `R` ``, `` `i` ``, `` `e` ``, `📦`, `💾` and `local only`; `CLAUDE.md` contains `scummvm_id`.
- [ ] **Step 2:** `uv run python -m unittest tests.test_play_docs -v` → FAIL.
- [ ] **Step 3:** Update the help text and wiki: picker keys (`i` install without launching; `e` edit an installed DOS/Windows 3.x game's local `play.conf`, kept until a reset; `s` filter menu: system, tags, local only; `c` clear; `t` tags; `R` reset with confirmation), Size column marks, offline behaviour (local games only; a game launches offline after one launch with storage reachable). Replace the wiki sentence "`⟳` in the picker ... `play reset` copies it again" so it still holds with `R`.
- [ ] **Step 4:** `uv run python tools/run_tests.py` → all pass (including `test_wiki.py`).
- [ ] **Step 5:** Commit `docs(play): document the picker's filters, sizes, reset and offline play`.
