# `sync-roms play` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `sync-roms play` copies a dos, windows3x, scummvm, apple2gs, eXoIF or eXoDREAMM game from storage into a local library on first play, checks the emulator is installed (printing the install command if not), and launches it; later plays reuse the local copy and its saves.

**Architecture:** Small modules, one responsibility each: `play_tools` (emulator lookup and install hints), `play_library` (local folders, `play.json`), `play_games` (what can be played, from `inventory`), `play_unpack` (storage zip to local folder), `play_launch` (per-system command lines), `play` (the command), `play_picker` (Textual list). Pure functions are tested directly; subprocess launches are mocked.

**Tech Stack:** Python 3.12+, `uv`, stdlib `unittest`, Textual (existing dependency), `subprocess` with argument lists.

**Spec:** `docs/superpowers/specs/2026-12-02-play-command-design.md`

## Global Constraints

- Code must run on Python 3.12 and on macOS and Windows: `os.path`, no shell strings, `subprocess` with arg lists, no POSIX-only calls.
- Storage is read only through `inventory.py`, `shared.read` and `s3.py` (`s3.check_root()` before treating a missing file as absent; catch `s3.ERRORS`). Nothing is ever written to storage.
- Local library: `<store.data_dir()>/play/<system>/<zip stem>/` with `game/` and `play.json` `{"tag", "played", "count"}`.
- Never install anything; print the command.
- A test module that imports `sync_roms` imports `isolate` first (directly or through `helpers`).
- CLAUDE.md CLI rules: new command in `commands.build_parser`, `commands.COMMANDS`, `cli.TOPICS`, `cli.SUBCOMMANDS`, `commands.second_words`; no mode flags (`play check`, `play reset` are second words). `tests/test_wiki.py` compares the wiki Commands table and Options table with the parsers; the new wiki page goes in `wiki/_Sidebar.md`.
- Conventional Commits, imperative lowercase. Run tests with `uv run python -m unittest discover -s tests` (or `uv run python tools/run_tests.py`).

## Review Focus

- A zip with unsafe member names (`..`, absolute, drive letters, backslashes) must not write outside `game/` (Task 4).
- A half-copied game (Ctrl-C or error mid-unpack) must be redone next time, not treated as played (Task 4, Task 6).
- Title or file names with spaces, quotes, `!`, `'` and `$` must pass through argv and the DOSBox `mount` line unbroken (Tasks 5, 3).
- A missing emulator stops `play` before anything is copied (Task 6).
- No terminal and an ambiguous query: error listing matches, exit 2, no picker (Task 6).

---

### Task 1: Spikes: confirm the four launch lines on this Mac

**Files:**
- Modify: `docs/superpowers/specs/2026-12-02-play-command-design.md` (append a "Spike results" section)

**Interfaces:**
- Produces: the verified argv for each emulator that Task 5 implements. Write each as a literal command line in the spec.

- [ ] **Step 1: Install what's missing for the spike (ask the user first; this Mac has only `mame`)**: `brew install --cask dosbox-staging scummvm-app gargoyle` and DREAMM from https://dreamm.aarongiles.com/.
- [ ] **Step 2: DOS**: unpack `dos/1 Ton (1996).zip` to a temp folder, copy its conf from `os/dosbox/conf/`, insert `mount c "<folder>"` first under `[autoexec]`, run `dosbox -conf <file>`. Record whether the game starts and the binary path inside the cask.
- [ ] **Step 3: Windows 3.x**: same for one `windows3x/` zip and its conf in `os/dosbox/conf/windows3x/`. If it doesn't reach Windows, record why; `windows3x` is then gated (greyed "not supported yet") in Task 3.
- [ ] **Step 4: Apple IIGS**: one single-image zip with `mame apple2gs -rompath <dir with BIOS/apple2gs.zip> -flop3 <Game.po>` (try `-flop3`, then `-sl7 cffa2 -hard1` for a `.po` hard disk). Record the working line, which image extensions work, and the rule that separates the multi-image zips (gated in Task 3).
- [ ] **Step 5: IF and DREAMM**: record the Gargoyle command on a `.z8` file (and the extensions it plays); record how DREAMM starts a game from the command line (read the DREAMM 4.0 docs and the `utilDRM.zip` launch scripts in `os/exo/eXoDREAMM/eXo/util/`). If neither macOS nor the CLI works, say so; Task 5 then marks `dreamm` unsupported on that OS.
- [ ] **Step 6: Commit**

```bash
git add docs/superpowers/specs/2026-12-02-play-command-design.md
git commit -m "docs(play): record the emulator launch spikes"
```

### Task 2: Emulator lookup and install hints

**Files:**
- Create: `src/sync_roms/play_tools.py`
- Test: `tests/test_play_tools.py`

**Interfaces:**
- Produces:
  - `SYSTEMS = ("dos", "windows3x", "scummvm", "apple2gs", "if", "dreamm")` (display order).
  - `TOOL_OF: dict[str, str]` system to tool id (`dosbox`, `scummvm`, `mame`, `gargoyle`, `dreamm`; `dos` and `windows3x` both `dosbox`).
  - `def find(tool: str, platform: str | None = None) -> str | None`: path of the executable or None. Looks on PATH (`shutil.which`) then the known macOS app-bundle and Windows Program Files locations (given `platform` = `sys.platform`).
  - `def hint(tool: str, platform: str | None = None) -> str`: the install command for the OS (values from the spec; winget ids `DOSBoxStaging.DOSBoxStaging`, `ScummVM.ScummVM`, `MAMEdev.MAME`; Gargoyle and DREAMM point to their release pages; brew line for each Mac tool).
  - `def check_command(args) -> int`: prints one line per tool (`ok <path>` or the hint), exit 1 when any needed tool is missing.

- [ ] **Step 1: Write the failing tests**: `find("mame")` returns the `shutil.which` result (mock it); `find("dosbox", "darwin")` falls back to `/Applications/DOSBox Staging.app/Contents/MacOS/dosbox` when `os.path.isfile` is mocked true; Windows lookup tries `%ProgramFiles%`; `hint("mame", "win32")` contains `winget install MAMEdev.MAME`; `hint("dosbox", "darwin")` contains `brew install --cask dosbox-staging`; every system in `SYSTEMS` has a `TOOL_OF` entry whose tool has both a darwin and win32 hint; `check_command` returns 1 and prints the hint when `find` returns None.
- [ ] **Step 2: Run to fail**: `uv run python -m unittest tests.test_play_tools -v` → FAIL (no module).
- [ ] **Step 3: Implement** the interfaces above in `play_tools.py`; paths and the Task 1 binary names in a single table `TOOLS`.
- [ ] **Step 4: Run to pass**: same command → PASS.
- [ ] **Step 5: Commit** `feat(play): find emulators and say how to install them`.

### Task 3: What can be played

**Files:**
- Create: `src/sync_roms/play_games.py`
- Test: `tests/test_play_games.py`

**Interfaces:**
- Consumes: `inventory.files(prefix)`, `shared.read`, `names.title`, `scummvm_compat`.
- Produces:
  - `class Game(NamedTuple): system: str; key: str; stem: str; title: str; conf: str | None; blocked: str | None`; `key` is the zip's storage key, `conf` the storage key of its DOSBox conf (dos, windows3x) or None, `blocked` a reason string when it can't be played (greyed in the picker) else None.
  - `def listing() -> list[Game]`: all six systems, sorted by system then title. Sources: `dos/`, `windows3x/`, `scummvm/`, `apple2gs/` and the archives `os/exo/eXoIF/eXo/eXoIF/`, `os/exo/eXoDREAMM/eXo/eXoDREAMM/` (`.zip` only; `.part` never listed).
  - `def find(query: str, system: str | None = None) -> list[Game]`: case-insensitive substring on title or stem.
- Blocked reasons: no conf in `os/dosbox/conf/` (`dos`, `windows3x`), no `games.json` entry or `scummvm_compat` Broken for the games's release (`scummvm`), the multi-image or unsupported rule from Task 1 (`apple2gs`), unplayable story format (`if`: reason `needs a retro-computer emulator`), plus any system gated in Task 1.

- [ ] **Step 1: Write failing tests** with `helpers.StorageDir`: a dos zip with and without conf (blocked `no DOSBox config`); `.part` file in the DREAMM folder not listed; a title with `!` and `'` kept intact; `find("tentacle")` finds one; `find` is case-insensitive; an IF zip whose members hold only `TI99/` is blocked, one with `Lectrote/x.z8` is not.
- [ ] **Step 2: Run to fail.**
- [ ] **Step 3: Implement** `Game`, `listing`, `find`; read `games.json` once per call with `shared.read`, `json.loads`, and treat a missing file as `{}` after `s3.check_root()`.
- [ ] **Step 4: Run to pass.**
- [ ] **Step 5: Commit** `feat(play): list the games that can be played`.

### Task 4: Local library and unpacking

**Files:**
- Create: `src/sync_roms/play_library.py`, `src/sync_roms/play_unpack.py`
- Modify: `src/sync_roms/scummvm_unpack.py` (extract the file-by-file writer used by `unpack` into a public `extract(zf, names, version, folder) -> int` that both use; behaviour unchanged, existing tests still pass)
- Test: `tests/test_play_library.py`, `tests/test_play_unpack.py`

**Interfaces:**
- Produces (`play_library`):
  - `def folder(system: str, stem: str) -> str`: `<data_dir>/play/<system>/<stem>`; `def game_dir(system, stem) -> str`.
  - `def played(system, stem) -> dict | None`: parsed `play.json` or None.
  - `def mark(system, stem, tag: str)`: writes `play.json` through `store.write_json`, increments `count`, sets `played` to today's ISO date.
  - `def local() -> list[tuple[str, str, int]]`: `(system, stem, bytes)` of every local copy.
  - `def reset(system, stem)`: deletes the game's folder.
- Produces (`play_unpack`):
  - `def ensure(game: Game, yes: bool = False) -> bool`: if `played()` is set, returns True without copying (and prints a note when `inventory.tag(game.key)` differs). Otherwise checks free space (unpacked size from the zip directory plus 64 MiB via `shutil.disk_usage`), unpacks into `game_dir`, then writes `play.json`; returns False on any failure, leaving no `play.json` and removing the half-made `game/`. For `scummvm` only the `games.json` version folder is unpacked, via `scummvm_unpack.extract`. Zips are read in place from folder storage or downloaded to a temp file from a bucket (`scummvm_unpack.source`).
  - Member names failing `scummvm_unpack.safe` are skipped and counted as a failure.

- [ ] **Step 1: Write failing tests**: `mark` then `played` round-trips and `count` rises; `reset` removes the folder; `ensure` unpacks a small zip, writes `play.json`, and a second call neither re-reads the zip nor changes files; a zip with member `../evil.txt` and one with `C:\evil` writes nothing outside `game/` and `ensure` returns False; an exception raised mid-unpack (mock `shutil.copyfileobj` or a corrupt member) leaves no `game/` and no `play.json`; insufficient space (mock `disk_usage`) returns False with a message naming the sizes; a scummvm zip unpacks only the version folder from `games.json`.
- [ ] **Step 2: Run to fail.**
- [ ] **Step 3: Implement**. Unpack to `game.partial/`, then `os.replace` it to `game/` only when everything wrote, so an interrupted copy is never taken for a played game. Run `uv run python -m unittest tests.test_scummvm_unpack -v` (or the repo's existing scummvm tests) to show the refactor changed nothing.
- [ ] **Step 4: Run to pass** (new tests and the existing scummvm tests).
- [ ] **Step 5: Commit** `feat(play): keep a local library and unpack games into it`.

### Task 5: Launch command lines

**Files:**
- Create: `src/sync_roms/play_launch.py`
- Test: `tests/test_play_launch.py`

**Interfaces:**
- Consumes: `play_tools.find`, `play_library.folder/game_dir`, the verified lines from Task 1.
- Produces:
  - `def prepare(game: Game) -> list[str]`: writes any per-game files (the DOSBox `play.conf`, the MAME rompath with `BIOS/apple2gs.zip` copied once into `<data_dir>/play/mame-roms/`, the MAME cfg/nvram/state folders under the game's `home/`, the ScummVM `saves/`) and returns the argv list, executable first.
  - `def dosbox_conf(conf_text: str, game_dir: str) -> str`: the conf with the line `mount c "<game_dir>"` inserted as the first line of its `[autoexec]` section (added at the end when there is none).
  - `def run(argv: list[str], cwd: str) -> int`: `subprocess.run(argv, cwd=cwd).returncode`.

- [ ] **Step 1: Write failing tests**: `dosbox_conf` on the `1 Ton (1996)` conf text puts the mount line directly after `[autoexec]`, keeps `cd ..`, and works with CRLF input and with no `[autoexec]`; a game dir with spaces and an apostrophe stays one quoted token; `prepare` for each system returns argv whose first element is the mocked `play_tools.find` result and whose arguments match the Task 1 lines (assert the full list); for scummvm `--path=` is the game dir, `--savepath=` the game's `saves/`, and the last element is the `engine:gameid`; for apple2gs, the rompath folder contains `apple2gs.zip`; a missing tool raises `play_launch.Missing(tool)`.
- [ ] **Step 2: Run to fail.**
- [ ] **Step 3: Implement** with a per-system function table; no shell strings.
- [ ] **Step 4: Run to pass.**
- [ ] **Step 5: Commit** `feat(play): build each emulator's command line`.

### Task 6: The `play` command

**Files:**
- Create: `src/sync_roms/play.py`
- Test: `tests/test_play.py`

**Interfaces:**
- Consumes: Tasks 2 to 5, `play_picker.pick(games) -> Game | None` (Task 7; mocked here).
- Produces: `def play_command(args) -> int` with `args.action` in `{None, "check", "reset"}`, `args.system`, `args.query`; `check` delegates to `play_tools.check_command` and also lists `play_library.local()` with sizes; `reset SYSTEM QUERY` asks before `play_library.reset` (`--yes` skips).
- Flow for play: `play_games.find` (or `listing()`), one match plays, several open the picker when `sys.stdin.isatty()` else print the matches and return 2, none returns 2 with a message; blocked game prints its reason and returns 1; `play_tools.find` missing prints `play_tools.hint` and returns 1 **before** `ensure`; then `ensure`, `prepare`, `run`.

- [ ] **Step 1: Write failing tests**: missing tool returns 1, prints the hint and `ensure` is never called (mock); first play calls `ensure` then `run`, second play skips the copy; three matches without a terminal returns 2 and lists them; no match returns 2; a blocked game returns 1 with its reason; `reset` without `--yes` and an answer of no deletes nothing; `check` returns 1 with a missing tool.
- [ ] **Step 2: Run to fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to pass.**
- [ ] **Step 5: Commit** `feat(play): the play command`.

### Task 7: Textual picker

**Files:**
- Create: `src/sync_roms/play_picker.py`
- Test: `tests/test_play_picker.py` (use `helpers.pilot_list`/`screen_text` as the existing picker tests do)

**Interfaces:**
- Produces: `def pick(games: list[Game], query: str = "") -> Game | None`: a searchable list (type to filter, prefilled with `query`), a system filter key, a `✓` for played (`play_library.played`), `⟳` when the storage tag changed, blocked games dimmed with their reason; Enter returns the game, Esc returns None; Enter on a blocked game does nothing.

- [ ] **Step 1: Write failing tests**: typing filters rows; the prefilled query narrows; a played game shows `✓`; Enter on a blocked game doesn't return; Esc returns None.
- [ ] **Step 2: Run to fail.**
- [ ] **Step 3: Implement** with Textual (follow the repo's existing list apps in `picker.py`/`listedit.py` for key handling and styling).
- [ ] **Step 4: Run to pass.**
- [ ] **Step 5: Commit** `feat(play): a picker for the games`.

### Task 8: CLI wiring, docs and the full suite

**Files:**
- Modify: `src/sync_roms/commands.py` (`COMMANDS`, `build_parser`, `second_words`), `src/sync_roms/cli.py` (`SUBCOMMANDS`, `TOPICS`), `wiki/Commands.md`, `wiki/_Sidebar.md`, `CLAUDE.md`
- Create: `wiki/Playing-on-a-computer.md`
- Test: existing `tests/test_wiki.py`, plus `tests/test_play_cli.py`

**Interfaces:**
- Consumes: `play.play_command`.
- Parser: `sync-roms play [check|reset] [SYSTEM] [QUERY]` with `--yes`; `play SYSTEM QUERY`, where SYSTEM is one of `play_tools.SYSTEMS`.

- [ ] **Step 1: Write failing tests**: `build_parser().parse_args(["play", "dos", "1 ton"])` sets `fn` to the play command; `play check` and `play reset dos x` parse; `play` appears in `COMMANDS`, `SUBCOMMANDS`, `TOPICS`, `second_words()["play"] == ["check", "reset"]`.
- [ ] **Step 2: Run to fail**, then wire the command (lazy import inside the `fn` like `exo_import_cmd`).
- [ ] **Step 3: Docs**: wiki Commands row(s) for `play`, the page `wiki/Playing-on-a-computer.md` (what each system needs, the install commands, where the local library is, that saves stay local and `play reset` removes a copy), the sidebar entry, and a CLAUDE.md paragraph (Personal data: `play/` in the data folder; Storage rules unchanged: `play` only reads).
- [ ] **Step 4: Run everything**: `uv run python tools/run_tests.py` → all pass, including `tests/test_wiki.py`.
- [ ] **Step 5: Commit** `feat(play): wire play into the CLI and document it`.

### Task 9: Try it for real

- [ ] **Step 1**: On this Mac, `uv run sync-roms play check`, then play one game of each system through the picker and by `play dos "1 ton"`; quit, play again and confirm the second run skips the copy and keeps its saves.
- [ ] **Step 2**: Report what was and wasn't tried; Windows could not be run from this Mac, so say so and list the Windows-specific paths (`Program Files` lookups, winget lines) as unverified.
