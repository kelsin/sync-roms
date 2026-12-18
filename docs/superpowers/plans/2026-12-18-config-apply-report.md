# config apply step report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `config apply` prints a header and a result (changed / already set / skipped / failed) for every step, and a summary table at the end.

**Architecture:** A new `report.py` keeps a process-wide current step. `settings_apply`, `steamos_settings.apply` and `android_settings.apply` wrap each step in `report.step(...)`. The step modules call `report.changed/unchanged/skipped/failed` where they decide what happened, and `applied.show` feeds its counts automatically. Outside a step every call is a no-op, so sync (which shares these installers) is unchanged.

**Tech Stack:** Python 3.12+, unittest, `uv run`.

**Spec:** `docs/superpowers/specs/2026-12-18-config-apply-report-design.md`

## Global Constraints

- Run everything with `uv run`; tests: `uv run python tools/run_tests.py`. Test modules import `isolate` (or `helpers`) before `sync_roms`.
- Code must run on Python 3.12.
- A report call outside `report.step` does nothing and prints nothing (sync output must not change).
- Exit codes of `config apply` don't change.
- Real runs never list the settings that were already set; they count them. Dry runs keep `applied.show`'s full listing.
- Conventional Commits, lowercase imperative (`feat(config): ...`).
- Secrets are never printed (`applied.Entry.secret`), including in skip or fail reasons.

## Review Focus

- A step that raises (`adb.AdbError`) must still print its ❌ result line, and the exception must still propagate so `settings_apply.run`'s "Lost the connection" handling works. Covered in Task 1 (`test_exception_marks_failed_and_propagates`).
- Nested `report.step` (a step module that is itself wrapped while calling another wrapped helper) must not lose the outer step. Covered in Task 1 (`test_nested_step_records_into_inner_then_restores_outer`).
- `ui.warn` inside `ui.silent_thread()` must not be captured as a failure reason. Covered in Task 1 (`test_silent_warn_not_captured`).
- A step that skipped and then also failed shows failed. Covered in Task 1 (`test_precedence`).
- Output that isn't a terminal goes through `ui.plain`: the result markers must still read (`ok`, `failed`). Covered in Task 1 (`test_plain_markers`).

---

### Task 1: `report.py` and the `applied.show` hook

**Files:**
- Create: `src/sync_roms/report.py`
- Modify: `src/sync_roms/ui.py` (`warn`: call hooks), `src/sync_roms/applied.py` (`show`: report counts)
- Test: `tests/test_report.py`, `tests/test_applied.py`

**Interfaces:**
- Produces:
  - `report.start(dry_run: bool) -> None`: clears the run's rows, remembers dry_run.
  - `report.step(title: str, failed: list | None = None)`: context manager. Prints `ui.bold(f"▸ {title}")` on entry. On exit prints the result line, appends `(icon, title, detail, status)` to the run's rows. If `failed` is given and it grew during the step, the step is failed. An exception marks the step failed (reason `str(e)`), prints the result line, records the row, then re-raises. Steps nest: the inner one restores the outer on exit.
  - `report.changed(n: int = 1)`, `report.unchanged(n: int = 1)`, `report.skipped(reason: str)`, `report.failed(reason: str | None = None)`, `report.check(failures) -> None` (marks failed when `failures` is a truthy int/list). All no-ops with no current step.
  - `report.summary() -> None`: prints nothing when no rows; else a blank line, `ui.bold("Summary")`, `ui.table` of `(icon, title, detail)` rows in run order with failed rows moved to the end, then a totals line `"<a> changed · <b> already set · <c> skipped · <d> failed"` (dry run: `would change`), counting steps, leaving out zero parts.
  - `ui.WARN_HOOKS: list` of callables `(text) -> None`; `ui.warn` calls each after its silent check.
- Status precedence: failed > changed > skipped > unchanged. Result lines (indent 3 spaces):
  - changed: `✅ changed 3` / `✅ would change 3`; with no count `✅ changed`; with unchanged too, append ` (9 already set)`.
  - unchanged: `· 12 already set`, or `· nothing to do` when nothing was recorded.
  - skipped: `⏭  skipped: <reason>` (several reasons joined with `; `).
  - failed: `❌ failed: <reason>`; reason is the explicit one, else the first `ui.warn` text captured during the step, else `failed`.
- `applied.show(entries, dry_run)` calls `report.changed(k)` and `report.unchanged(m)` for the counts among `entries` (only when nonzero), whether or not it prints them.

- [ ] **Step 1: Write the failing tests** in `tests/test_report.py` (capture stdout with `contextlib.redirect_stdout`, stderr likewise):
  - `test_outside_step_is_silent`: `report.changed(); report.skipped("x"); report.summary()` print nothing.
  - `test_changed_line`: `start(False)`; step "WiFi" with `changed(2); unchanged(3)` → output has `▸ WiFi` and `✅ changed 2 (3 already set)`.
  - `test_dry_run_would_change`: `start(True)` → `✅ would change 1`.
  - `test_nothing_to_do`: empty step → `· nothing to do`; `unchanged(4)` → `· 4 already set`.
  - `test_skipped`: `skipped("ARMSX2 isn't installed")` → `⏭  skipped: ARMSX2 isn't installed`.
  - `test_precedence`: `skipped("a"); changed(); failed("b")` → `❌ failed: b`.
  - `test_failed_list_growth`: `failed=[]`, append inside → `❌ failed: failed`; with `ui.warn("disk full")` before the append → `❌ failed: disk full`.
  - `test_check`: `check(0)` no change; `check(2)` → failed.
  - `test_exception_marks_failed_and_propagates`: `RuntimeError("gone")` raised inside → `assertRaises`, output has `❌ failed: gone`, summary lists it.
  - `test_nested_step_records_into_inner_then_restores_outer`: outer step, inner step with `changed()`, then `skipped("x")` after inner → two rows; outer is skipped.
  - `test_silent_warn_not_captured`: `ui.warn` in `ui.silent_thread()` then `failed()` → `❌ failed: failed`.
  - `test_summary`: three steps (changed, failed, unchanged) → after `Summary`, failed row is last; totals `1 changed · 1 already set · 1 failed`.
  - `test_plain_markers`: `ui.plain` of the changed and failed lines contains `ok` and `failed`.
  - In `tests/test_applied.py`, `test_show_reports_counts`: in a `report.step`, `applied.show(ENTRIES, False)` → result line `✅ changed 3 (1 already set)`.

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_report tests.test_applied -v` → FAIL (no module `report`).
- [ ] **Step 3: Implement** `report.py`, the `ui.WARN_HOOKS` call in `ui.warn`, and the counts in `applied.show`. `report` imports `ui`; `ui` must not import `report`.
- [ ] **Step 4: Run** the same command → PASS; then `uv run python tools/run_tests.py` → all pass.
- [ ] **Step 5: Commit** `feat(config): add a step report for config apply`.

### Task 2: spruce and Knulli steps

**Files:**
- Modify: `src/sync_roms/settings_apply.py` (`_spruce`, `_knulli`, `run`), `spruce_settings.py`, `spruce_wifi.py`, `spruce_syncthing.py`, `spruce_hotkeys.py`, `spruce_retroarch.py`, `dosbox_conf.py`, `quests_history.py` (`import_card`), `knulli_conf.py`
- Test: `tests/test_settings_apply.py`

**Interfaces:**
- Consumes: Task 1's `report.start/step/changed/unchanged/skipped/failed/check/summary`.

Steps, in order, each one `with report.step(title):` and `report.check(<its failure count>)`; the same titles in dry run (where `_spruce` now calls each module's dry-run path inside its step instead of one combined `applied.show`): `Spruce settings`, `WiFi networks`, `Syncthing`, `Quit hotkey`, `RetroArch settings`, `DOSBox Pure options`, `Quests history`. Knulli: one step `Knulli settings`. `run` calls `report.start(dry_run)` before the steps and `report.summary()` after them (spruce, Knulli).

Per module, record where it decides (real and dry run alike):
- `spruce_wifi.install`: `changed()` per added/updated network, `unchanged()` per network already there; no saved networks → `skipped("no wifi_networks in settings.json")`.
- `spruce_hotkeys.install` / `spruce_retroarch.install`: `changed(changed)` and `unchanged(<configs already right>)`; no configs found → `skipped("no RetroArch configs on the card")`.
- `dosbox_conf.install`: `changed()` when written, `unchanged()` when already set; its "RetroArch/ isn't on the card" warning → `skipped(...)` instead of a failure (it returns 0 today, keep that).
- `spruce_settings.install` and `spruce_syncthing.run`: they use `applied` entries or print their own lines; make sure each change and each already-set value is counted (via `applied.show` or explicit calls); "missing file / start the card once" paths → `skipped(...)`; Syncthing off for the card or no WiFi → `skipped("Syncthing is off for this card")` / `skipped("the device has no WiFi")`.
- `quests_history.import_card`: `changed(added)` when records were added, `unchanged()` when none, `skipped("no file on the card")`.
- `knulli_conf.install`: counts come from `applied.show`; missing file → `skipped(...)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_settings_apply.py`, reusing the module's existing spruce and Knulli card fixtures:
  - `test_spruce_lists_every_step`: real run on a spruce card → stdout contains each of the seven `▸ <title>` headers and `Summary`.
  - `test_spruce_second_run_is_all_noop`: run twice; the second run's summary has no `changed` and no `failed`, and `· ` lines for the settings steps.
  - `test_spruce_skip_reason`: a card without `Saves/` → the Spruce settings step reads `⏭  skipped:`.
  - `test_spruce_dry_run_headers`: dry run → same seven headers, `would change` in totals.
  - `test_knulli_step`: Knulli card → `▸ Knulli settings` and a `Summary`.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_settings_apply -v` → the new tests FAIL.
- [ ] **Step 3: Implement** the wrapping and the per-module calls above.
- [ ] **Step 4: Run** the module, then `uv run python tools/run_tests.py` → all pass (update existing assertions only where a message moved into a result line).
- [ ] **Step 5: Commit** `feat(config): report every spruce and knulli config apply step`.

### Task 3: EmuDeck (SteamOS) steps

**Files:**
- Modify: `src/sync_roms/steamos_settings.py` (`apply`), `src/sync_roms/steamos_syncthing.py` (`apply`)
- Test: the existing SteamOS test module (`grep -l steamos_settings tests/`)

**Interfaces:** Consumes Task 1. `settings_apply.run`'s emudeck branch calls `report.start(dry_run)` before and `report.summary()` after `steamos_settings.apply`.

Steps: `RetroArch settings`, `DOSBox Pure options`, `ES-DE emulators`, `EmuDeck checks` (the `warnings(...)` loop: each warning recorded as `skipped(<warning>)`, so it shows without changing the exit code; none → `unchanged()`), `Syncthing` — each `with report.step(title, failed=failed)`. Unreadable `retroarch.cfg` → RetroArch, DOSBox Pure and Syncthing each `skipped("can't read retroarch.cfg")`; no ES-DE (`frontend.emudeck_problem`) → `skipped(<its reason>)`. `steamos_syncthing.apply`: "isn't installed, since syncthing_server isn't set" → `skipped(...)`; a configured run with nothing to change → `unchanged()`.

- [ ] **Step 1: Write failing tests**: `test_emudeck_lists_every_step` (headers + `Summary`), `test_emudeck_unreadable_cfg_skips` (`⏭  skipped: can't read retroarch.cfg` for RetroArch settings).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the module and `uv run python tools/run_tests.py` → PASS.
- [ ] **Step 5: Commit** `feat(config): report every emudeck config apply step`.

### Task 4: Android steps

**Files:**
- Modify: `src/sync_roms/android_settings.py` (`apply` and its `_*_part` helpers), `android_releases.py`, `obtainium.py`, `android_mdns.py`, `android_quests.py`, `android_ps2.py`, `android_n64.py`, `android_emulators.py`, `android_syncthing.py`, `quests_history.py` (`import_android`), `settings_apply.py` (Android branch: `report.start` before, `report.summary` after, also when `adb.AdbError` stops the run — print the summary before `ui.fail`)
- Test: `tests/test_android_settings.py`

**Interfaces:** Consumes Task 1.

Steps, in run order (real and dry run alike), each `with report.step(title, failed=failed)`: `APK releases` (`android_releases.update`), `RetroArch settings`, `DOSBox Pure options`, `ES-DE emulators`, `Handheld settings`, `APKs`, `Obtainium list`, `android-mdns`, `Quests`, `RAOfflineProxy`, `PS2 memory cards`, `N64 saves`, `Standalone emulators`, `Syncthing-Fork`, `Obtainium updates`, `Quests history`. The dry run's combined `applied.show(ra + opt + esde + rules, True)` becomes one call per step.

Record:
- No RetroArch → RetroArch settings and DOSBox Pure `skipped("RetroArch isn't installed")`.
- ES-DE close declined (`↩️  Left ES-DE's gamelists`) → `skipped("ES-DE wasn't closed")`.
- APKs: `changed()` per install/upgrade, `unchanged(<entries already current>)`; dry run `changed()` per would-install.
- Obtainium list: not installed → `skipped("Obtainium isn't installed")`; no list → `skipped("no Obtainium list in storage")`; sent entries → `changed(n)`; nothing to send → `unchanged()`; no terminal → `skipped(...)`.
- Every dim "X isn't installed" / "open it once" message in `android_mdns`, `android_quests`, `android_ps2`, `android_n64`, `android_emulators` (per emulator, so several reasons join), `android_syncthing`, `_proxy_part` → `skipped(<same text>)`, keeping the printed line. `android_emulators._may_write` "left open" → `skipped(...)`.
- `android_mdns`: started → `changed()` (it starts every run; that's fine).
- `_obtainium_part`: not installed → `skipped(...)`; asked → `changed()`.
- `quests_history.import_android`: as `import_card` in Task 2, reason `no file on the device`.

- [ ] **Step 1: Write failing tests** in `tests/test_android_settings.py`, reusing its fake-adb fixtures: `test_apply_lists_every_step` (each of the 16 headers and `Summary` in a real run), `test_apply_dry_run_lists_every_step`, `test_missing_emulator_is_skipped` (ARMSX2 not installed → `PS2 memory cards` step reads `⏭  skipped: ARMSX2 isn't installed`), `test_failed_step_in_summary` (a failing part → its row is last in the summary with `❌`), `test_adb_error_prints_summary` (through `settings_apply.run`, an `AdbError` mid-run → summary printed, exit 1).
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_android_settings -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the module and `uv run python tools/run_tests.py` → PASS.
- [ ] **Step 5: Commit** `feat(config): report every android config apply step`.

### Task 5: Docs

**Files:** `wiki/` page that documents `config apply` (find with `grep -ln "config apply" wiki/`), `CLAUDE.md` (the `config apply [CARD]` bullet: one sentence).

- [ ] **Step 1:** Add one short paragraph: every step prints a header and a result (changed, already set, skipped with the reason, failed), and the run ends with a summary table, failures last; real runs count already-set settings instead of listing them.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_wiki -v` → PASS.
- [ ] **Step 3: Commit** `docs(config): describe the config apply step report`.
