# Windows card support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Windows (and Linux) users can name a card, sync it, and eject it safely; `unmount` works and `mount` explains itself on Windows.

**Architecture:** A new `winvol.py` wraps PowerShell (JSON out) and the Shell "Eject" verb. A new `store.card_folder(name)` replaces four hardcoded `/Volumes/<name>` lookups. `clean.eject` and `unmount.run` gain a Windows branch; the macOS code is untouched. `format` and `flash` stay macOS only.

**Tech Stack:** Python 3.12+, `unittest` + `mock` (fixture JSON, `subprocess` and `sys.platform` patched), PowerShell 5.1+ (`powershell.exe -NoProfile`), GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-02-windows-card-support-design.md`

## Global Constraints

- Run everything through `uv run` (`uv run python -m unittest discover -s tests`, or `uv run python tools/run_tests.py`); code must run on Python 3.12.
- No new dependencies; no admin elevation; no raw disk writes.
- macOS behaviour is unchanged; Windows branches are guarded by `sys.platform == "win32"` (read at call time so tests can patch it).
- A test module that imports `sync_roms` imports `isolate` first (copy the header of `tests/test_unmount.py`).
- Messages use the existing `ui.failure(ui.red("❌ ..."))` / `ui.green("✅ ...")` style.
- Conventional Commits, one per task, ending with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Never touch `__version__`, `CHANGELOG.md`, or the release-please manifest.
- Repo files must not describe storage contents; tests start with no tags/ignore list.

## Review Focus

- Card label with spaces, non-ASCII or a quote (`'`) must survive the PowerShell round trip (UTF-8 output, quoting): tested in Task 1.
- Two removable volumes with the same label (case differs): `card_folder` fails with exit 2 listing the drive letters instead of picking one: Task 2.
- PowerShell missing, failing or printing non-JSON: `volumes()` returns `[]`, `eject()` returns False with a message, nothing raises: Task 1.
- Eject of a path that is a UNC share, a fixed disk or the system drive does nothing and returns True: Task 3.
- sync-roms's own working directory on the card would block the eject: `clean.eject` changes to the system drive first: Task 3.

---

### Task 1: `winvol.py`

**Files:**
- Create: `src/sync_roms/winvol.py`
- Test: `tests/test_winvol.py`

**Interfaces:**
- Consumes: `flash.Disk` (namedtuple `id size name volumes mounts`), `subprocess`, `ui`.
- Produces:
  - `volumes(exclude_drives=()) -> list[flash.Disk]`: one `Disk` per removable/USB/SD physical disk: `id` `"Disk3"`, `size` bytes or None, `name` the friendly name, `volumes` the labels, `mounts` drive roots like `"E:\\"`; disks with no lettered volume and disks that are system/boot are left out; drive letters in `exclude_drives` (e.g. `{"D:"}`, case-insensitive) drop their disk.
  - `folder_for_label(label) -> list[str]`: drive roots (`"E:\\"`) of removable volumes whose label equals `label` case-insensitively; `[]` when none or PowerShell fails.
  - `is_removable(path) -> bool`: True when `path`'s drive letter is a removable volume (False for UNC paths and no drive).
  - `eject(path) -> bool`: flush the drive's cache (`Write-VolumeCache`), run the Shell "Eject" verb on its drive letter and every other letter of the same physical disk, then wait up to 5 s for the letters to vanish (`os.path.exists`); True on success.
  - `_powershell(script) -> object | None`: runs `["powershell", "-NoProfile", "-NonInteractive", "-Command", script]` with the script prefixed by `[Console]::OutputEncoding=[Text.UTF8Encoding]::new();`, `capture_output=True`, `encoding="utf-8"`, `timeout=30`; returns `json.loads(stdout)` or None on any `OSError`, `subprocess.SubprocessError`, non-zero exit or `ValueError`. A single-object JSON result is wrapped in a list by callers (PowerShell collapses one-element arrays: use `@(...)` in scripts and also normalise in Python).

- [ ] **Step 1: Write failing tests** in `tests/test_winvol.py`, patching `winvol._powershell`:
  - `test_volumes_parses_disks`: fixture `[{"Number":3,"Size":32000000000,"Name":"Generic SD","Volumes":[{"Letter":"E","Label":"SPRUCE"}]}]` → `[flash.Disk("Disk3", 32000000000, "Generic SD", ("SPRUCE",), ("E:\\",))]`.
  - `test_volumes_single_object_and_empty`: a bare dict is treated as a one-item list; `None` and `[]` give `[]`.
  - `test_volumes_skips_unlettered_and_excluded`: a disk with `"Volumes": []` is dropped; `exclude_drives={"e:"}` drops the E: disk.
  - `test_folder_for_label_case_insensitive_unicode`: labels `"Spruce"`, `"Café"`, `"it's"` found by `"SPRUCE"`, `"café"`, `"IT'S"`; no match → `[]`; `None` from PowerShell → `[]`.
  - `test_powershell_script_quotes_label`: the script passed for `folder_for_label("it's")` contains `it''s` (single quote doubled) and not a bare `it's`.
  - `test_powershell_returns_none_on_failure`: patch `subprocess.run` raising `FileNotFoundError`, returning code 1, returning stdout `"nope"` → `_powershell("x")` is None each time.
  - `test_is_removable`: `"E:\\Roms"` with a removable E: fixture → True; `"C:\\x"` (fixed) → False; `"\\\\nas\\roms"` → False without calling PowerShell.
  - `test_eject_success_and_failure`: patch `_powershell` (record scripts) and `os.path.exists` to return False after the first call → `eject("E:\\")` True and the script has `Write-VolumeCache` and `Eject`; with `exists` always True and `time.sleep`/`time.monotonic` patched to expire → False.

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_winvol -v` — Expected: FAIL (module missing).

- [ ] **Step 3: Implement `winvol.py`** per the Interfaces block. The disk script: `Get-Disk | Where-Object { $_.BusType -in 'USB','SD','MMC' -and -not $_.IsSystem -and -not $_.IsBoot } | ForEach-Object { $d=$_; [pscustomobject]@{Number=$d.Number;Size=$d.Size;Name=$d.FriendlyName;Volumes=@(Get-Partition -DiskNumber $d.Number | Where-Object DriveLetter | ForEach-Object { $v=Get-Volume -DriveLetter $_.DriveLetter; [pscustomobject]@{Letter=[string]$_.DriveLetter;Label=$v.FileSystemLabel} })} } | ConvertTo-Json -Depth 4 -Compress`. `folder_for_label` and `is_removable` reuse `volumes()`'s data through one private `_disks()` helper (labels are compared in Python, so the quoting test applies to any value interpolated into a script: escape `'` as `''` through one `_quote(text)` helper used for drive letters in `eject`/`is_removable` scripts).

- [ ] **Step 4: Run** `uv run python -m unittest tests.test_winvol -v` — Expected: PASS.

- [ ] **Step 5: Commit** `feat(windows): add winvol for removable volume lookup and eject`.

---

### Task 2: `store.card_folder` replaces `/Volumes` lookups

**Files:**
- Modify: `src/sync_roms/store.py` (add `card_folder` near `data_dir`, ~line 418)
- Modify: `src/sync_roms/settings_apply.py:8-17` (`VOLUMES`, `_mounted`), `src/sync_roms/saves.py:285-297` (`card_setup`), `src/sync_roms/commands.py:739-755` (`import_settings`)
- Modify: help/prompt examples: `src/sync_roms/cli.py:710,917-918`, `src/sync_roms/usersettings.py:118,124`, `src/sync_roms/commands.py:731` — add a Windows form (`D:\`, `\\nas\roms`) next to the `/Volumes/...` example
- Test: `tests/test_card_folder.py` (and fix any existing test that references `settings_apply.VOLUMES`)

**Interfaces:**
- Consumes: `winvol.folder_for_label(label) -> list[str]`, `ui.fail(msg, code)`.
- Produces: `store.card_folder(name: str) -> str`: the mounted folder of the card called `name`. macOS (`darwin`): `/Volumes/<name>`. Windows: the one match of `winvol.folder_for_label(name)`; none → `<name>` unchanged (callers then report "No folder"); several → `ui.fail` exit 2 listing the roots. Linux/other: the first existing of `/media/$USER/<name>`, `/run/media/$USER/<name>`, `/mnt/<name>`, else `/media/$USER/<name>`. `$USER` from `getpass.getuser()`.

- [ ] **Step 1: Write failing tests** in `tests/test_card_folder.py`, patching `sys.platform`, `winvol.folder_for_label`, `os.path.isdir`:
  - `test_macos`: `card_folder("SD")` == `"/Volumes/SD"`.
  - `test_windows_single_none_many`: one match `["E:\\"]` → `"E:\\"`; none → `"SD"`; two matches → `SystemExit` code 2 and the message names both roots.
  - `test_linux_prefers_existing`: `/run/media/<user>/SD` existing → that path; none existing → `/media/<user>/SD`.
  - `test_callers_use_it`: `settings_apply._mounted("SPRUCE")` with `card_folder` patched to return `"/x/SPRUCE"` gives `("/x/SPRUCE", "SPRUCE")`; same for `saves.card_setup` and `commands.import_settings` reaching the "No folder" failure with the patched path.

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_card_folder -v` — Expected: FAIL.

- [ ] **Step 3: Implement** `store.card_folder` (import `winvol` inside the Windows branch to avoid a cycle) and replace the three `os.path.join("/Volumes", ...)` sites and `settings_apply.VOLUMES`; the "name is not an existing folder and has no `os.sep`" test stays as is (also treat `os.altsep` as a separator). Update the listed help text and the "No folder … e.g." messages to name the card by the new lookup (keep `/Volumes/<name>` wording on macOS).

- [ ] **Step 4: Run** `uv run python tools/run_tests.py` — Expected: all pass (wiki table tests included).

- [ ] **Step 5: Commit** `feat(windows): find a card by name on Windows and Linux`.

---

### Task 3: Windows eject, `unmount` and `mount`

**Files:**
- Modify: `src/sync_roms/clean.py` (`eject`, ~line 191)
- Modify: `src/sync_roms/unmount.py`, `src/sync_roms/mount.py`
- Modify: `src/sync_roms/format_card.py:64`, `src/sync_roms/flash.py:319` (message only: add "use Raspberry Pi Imager or balenaEtcher" when `sys.platform == "win32"`)
- Test: `tests/test_clean_eject_windows.py` (new), `tests/test_unmount.py`, `tests/test_mount.py` (add Windows cases)

**Interfaces:**
- Consumes: `winvol.volumes(exclude_drives)`, `winvol.is_removable(path)`, `winvol.eject(path)`.
- Produces: `clean.eject()` on `win32`: True when `_eject_root` is unset or `not winvol.is_removable(_eject_root)`; otherwise `os.chdir(os.environ.get("SystemDrive", "C:") + "\\")`, print `⏏️  Ejecting <drive>...`, call `winvol.eject`, print `✅ Safe to remove the card` or `❌ ...` with the advice "close anything using the card, then eject it from the taskbar", return the bool. `unmount.run` on `win32`: lists `winvol.volumes({drive of runtime.ROOT})` through the same picker/labels (`flash._disk_label`), tidies each mount with `clean.clean_dirs`, sets `clean._eject_root = disk.mounts[0]`, returns `0 if clean.eject() else 1`; `--dry-run` prints `Would tidy ... and eject <id>`; no cards → `❌ no SD card found`. `mount.run` on `win32` prints `Windows mounts the card when you re-insert it: pull it out and put it back` and returns 0.

- [ ] **Step 1: Write failing tests** (patch `sys.platform` to `"win32"`, `winvol` functions, `os.chdir`):
  - `test_eject_not_removable_is_noop`: `is_removable` False → True, `winvol.eject` never called, no `chdir`.
  - `test_eject_unset_root`: `_eject_root=None` → True.
  - `test_eject_success_changes_directory_first`: removable, `eject` True → True; `os.chdir` called with `"C:\\"` before `winvol.eject`; output contains `Safe to remove`.
  - `test_eject_failure_prints_advice`: `eject` False → False; stderr has `close anything using the card`.
  - `test_unmount_windows_lists_tidies_ejects`: one `Disk("Disk3", 1, "SD", ("A",), ("E:\\",))`, pick 0 → `clean_dirs` called with `_clean_root == "E:\\"`, `eject` roots `["E:\\"]`, returns 0; `runtime.ROOT = "D:\\roms"` passes `{"D:"}` as `exclude_drives`; no disks → returns 1; dry run prints the "Would" line and ejects nothing; `clean._clean_root`/`_eject_root` are reset afterwards (as in the macOS test).
  - `test_mount_windows_message`: returns 0, output mentions re-insert, `subprocess.run` not called.
  - `test_format_flash_windows_message`: `format_card.run` / `flash.run` on win32 return 1 and mention `balenaEtcher`.

- [ ] **Step 2: Run** the three test modules — Expected: FAIL.

- [ ] **Step 3: Implement** the branches above. In `clean.eject` and `unmount.run` put the `win32` branch before the existing `darwin` check; leave the macOS lines as they are.

- [ ] **Step 4: Run** `uv run python tools/run_tests.py` — Expected: all pass.

- [ ] **Step 5: Commit** `feat(windows): eject and unmount SD cards on Windows`.

---

### Task 4: CI on Windows and docs

**Files:**
- Modify: `.github/workflows/test.yml` (add a job), the test modules that cannot run on Windows (skip with `@unittest.skipIf(sys.platform == "win32", "needs POSIX")` only where a real failure shows up)
- Modify: `wiki/Commands.md` (`unmount`, `mount` rows at lines 35-36, `flash`/`format` rows keep "macOS only"), `wiki/Storage-and-SD-cards.md`, `wiki/Cards.md` as needed: say `unmount` works on Windows, `mount` on Windows tells you to re-insert, and cards are found by volume label on Windows and under `/media`, `/run/media`, `/mnt` on Linux
- Test: `tests/test_wiki.py` must still pass

**Interfaces:**
- Consumes: Tasks 1-3.
- Produces: a `windows` job: `runs-on: windows-latest`, one Python (3.12), `astral-sh/setup-uv@v10.4.0` as in the existing job, `uv sync --locked`, then `uv run python -m unittest discover -s tests`.

- [ ] **Step 1: Add the `windows` job** to `test.yml` next to `test`.
- [ ] **Step 2: Run** `uv run python tools/run_tests.py` locally — Expected: PASS (macOS).
- [ ] **Step 3: Update the wiki rows** and the card-lookup wording; keep links and the `_Sidebar.md` rule intact.
- [ ] **Step 4: Run** `uv run python -m unittest tests.test_wiki -v` — Expected: PASS.
- [ ] **Step 5: Commit** `ci(windows): test on windows-latest` and `docs(wiki): unmount and card lookup on Windows` (two commits). Push and read the first Windows CI run: failures that are real Windows bugs are fixed in a follow-up task; failures that are POSIX-only tests get the `skipIf` above. Report which of each.
