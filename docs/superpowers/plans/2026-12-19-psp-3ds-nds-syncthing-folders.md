# PSP, 3DS and NDS Syncthing folders Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `config apply` on Android shares PPSSPP's, Azahar's and WatermelonDS's save and state folders with the Syncthing server, with update/DLC ignores on the 3DS saves folder.

**Architecture:** `syncthing.json`'s `android.folders` lists every optional Android folder (ps2, n64 and five new ones); `spruce_syncthing.server()` reads all their ids generically; a new `android_save_folders.py` prepares the new folders per emulator; `android_syncthing` takes one `{key: path}` dict and merges Syncthing ignore patterns.

**Tech Stack:** Python 3.12+, unittest, adb, Syncthing REST API.

**Spec:** `docs/superpowers/specs/2026-12-19-psp-3ds-nds-syncthing-folders-design.md`

## Global Constraints

- Always `uv run`; tests: `uv run python tools/run_tests.py` (whole suite) or `uv run python -m unittest tests.<module> -v`.
- Test modules import `isolate` before `sync_roms` (copy the header of `tests/test_android_n64.py`).
- Code must run on Python 3.12.
- Folder keys, paths and labels (verbatim): `psp-saves` → `PSP/SAVEDATA`, `psp-states` → `PSP/PPSSPP_STATE`, `3ds-saves` → `3DS/sdmc/Nintendo 3DS`, `3ds-states` → `3DS/states`, `nds` → `NDS`; each label equals its key.
- `3ds-saves` ignore patterns (verbatim, this order): `/*/*/title/0004000e`, `/*/*/title/0004008c`.
- Packages: PPSSPP `org.ppsspp.ppssppgold`, `org.ppsspp.ppsspp`; Azahar `org.azahar_emu.azahar`; WatermelonDS `me.magnum.melondualds`.
- Never replace a device's own ignore lines; never wait for an emulator's install; `android_ps2.py` and `android_n64.py` stay as they are.
- Conventional Commits, lowercase, imperative; end commit messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A device that doesn't play the system (or a card whose `syncthing` is off) gets no folder and no adb call: test in Task 2.
- A `3ds-saves` folder that already exists with the device's own ignore lines keeps them, and gets only the missing patterns: test in Task 3.
- A dry run makes no folder and sends no POST/PUT: tests in Tasks 2 and 3.
- A folder id already used on the device at another path gets no ignores call (it is warned and left): test in Task 3.
- Both PPSSPP packages installed counts as installed once, not twice: test in Task 2.

---

### Task 1: Generic optional Android folder ids

**Files:**
- Modify: `src/sync_roms/data/syncthing.json` (`android.folders`)
- Modify: `src/sync_roms/spruce_syncthing.py:76-111` (`server()`)
- Test: `tests/test_spruce_syncthing.py`

**Interfaces:**
- Produces: `spruce_syncthing.server()` returns, besides `id`, `address`, `folders`, one key per `data()["android"]["folders"]` key (`ps2`, `n64`, `psp-saves`, `psp-states`, `3ds-saves`, `3ds-states`, `nds`): the folder id string, or None when absent, empty or not a string. `data()["android"]["folders"]["3ds-saves"]["ignore"]` is the pattern list.

- [ ] **Step 1: Write the failing tests** in `tests/test_spruce_syncthing.py` next to the n64 ones:

```python
def test_data_has_android_save_folders(self):
    folders = spruce_syncthing.data()["android"]["folders"]
    self.assertEqual(folders["psp-saves"], {"path": "PSP/SAVEDATA", "label": "psp-saves"})
    self.assertEqual(folders["psp-states"], {"path": "PSP/PPSSPP_STATE", "label": "psp-states"})
    self.assertEqual(folders["3ds-saves"], {"path": "3DS/sdmc/Nintendo 3DS", "label": "3ds-saves",
                                            "ignore": ["/*/*/title/0004000e", "/*/*/title/0004008c"]})
    self.assertEqual(folders["3ds-states"], {"path": "3DS/states", "label": "3ds-states"})
    self.assertEqual(folders["nds"], {"path": "NDS", "label": "nds"})

def test_server_reads_every_android_folder_id(self):
    srv = self.server({**SETTING, "folders": {**SETTING["folders"], "psp-saves": "a", "3ds-states": "b", "nds": "c"}})
    self.assertEqual((srv["psp-saves"], srv["3ds-states"], srv["nds"]), ("a", "b", "c"))
    self.assertIsNone(srv["psp-states"])
    self.assertIsNone(srv["3ds-saves"])

def test_server_bad_nds_warns(self):
    with contextlib.redirect_stderr(io.StringIO()) as err:
        srv = self.server({**SETTING, "folders": {**SETTING["folders"], "nds": 5}})
    self.assertIsNone(srv["nds"])
    self.assertIn("folders.nds", err.getvalue())
```

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_spruce_syncthing -v` — expected: the three new tests FAIL (KeyError).

- [ ] **Step 3: Implement.** Add the five entries to `syncthing.json`'s `android.folders` (values above). In `server()`, replace the hard-coded ps2/n64 blocks with a loop over `data()["android"]["folders"]`: each key's id kept when a non-empty string; a value that isn't None, `""` or a string warns `syncthing_server in settings.json: "folders.<key>" must be a folder id; that folder isn't shared`. Update the docstring. Existing ps2/n64 tests (they assert `folders.ps2` / `folders.n64` in the warning) must still pass.

- [ ] **Step 4: Run** `uv run python -m unittest tests.test_spruce_syncthing -v` — expected: all PASS.

- [ ] **Step 5: Commit** `feat(syncthing): read every optional android folder id from syncthing.json`.

---

### Task 2: `android_save_folders.py`

**Files:**
- Create: `src/sync_roms/android_save_folders.py`
- Test: `tests/test_android_save_folders.py` (setUp modelled on `tests/test_android_n64.py`'s `Apply`)

**Interfaces:**
- Consumes: `spruce_syncthing.server()` keys from Task 1; `spruce_syncthing.enabled(card)`; `android_ps2.plays(card_name, system)`; `adb.shell`, `adb.is_dir`; `applied.Entry`, `applied.show`; `report.skipped`; `ui.dim`, `ui.warn`.
- Produces: `EMULATORS = (("PPSSPP", ("org.ppsspp.ppssppgold", "org.ppsspp.ppsspp"), ("psp",), ("psp-saves", "psp-states")), ("Azahar", ("org.azahar_emu.azahar",), ("3ds", "n3ds"), ("3ds-saves", "3ds-states")), ("WatermelonDS", ("me.magnum.melondualds",), ("nds",), ("nds",)))`; `path(volume, key) -> str` (`/storage/<volume>/<android.folders[key].path>`); `apply(serial, target, dry_run, failed) -> dict[str, str]` (`{key: device path}` of folders to share; `{}` when Syncthing is off for the card or there is no server).

- [ ] **Step 1: Write the failing tests** (`TARGET = android.Target("S", "Model", "V", "card")`; server mock with all five ids; `plays` patched on `android_ps2`; `adb.shell` fake answering `pm list packages` from `self.packages` and `sh -c` from `self.dirs`):

```python
def test_all_installed_shares_every_folder_and_makes_missing_ones(self):
    self.assertEqual(self.run_apply(), {
        "psp-saves": "/storage/V/PSP/SAVEDATA", "psp-states": "/storage/V/PSP/PPSSPP_STATE",
        "3ds-saves": "/storage/V/3DS/sdmc/Nintendo 3DS", "3ds-states": "/storage/V/3DS/states", "nds": "/storage/V/NDS"})
    self.assertIn(("mkdir", "-p", "/storage/V/3DS/sdmc/Nintendo 3DS"), self.shells)

def test_existing_folder_is_not_made(self):
    self.dirs.add("/storage/V/NDS")
    self.run_apply()
    self.assertNotIn(("mkdir", "-p", "/storage/V/NDS"), self.shells)

def test_dry_run_makes_nothing(self):
    self.assertEqual(len(self.run_apply(dry_run=True)), 5)
    self.assertFalse(any(w[0] == "mkdir" for w in self.shells))

def test_free_ppsspp_counts_and_both_count_once(self):
    self.packages = "package:org.ppsspp.ppsspp\npackage:org.ppsspp.ppssppgold"
    self.assertEqual(set(self.run_apply()), {"psp-saves", "psp-states"})

def test_missing_emulator_is_a_note_not_a_failure(self):
    self.packages = "package:org.ppsspp.ppssppgold"
    self.assertEqual(set(self.run_apply()), {"psp-saves", "psp-states"})
    self.assertIn("Azahar isn't installed", self.out.getvalue())
    self.assertIn("WatermelonDS isn't installed", self.out.getvalue())
    self.assertEqual(self.failed, [])

def test_only_keys_with_an_id(self):
    self.srv = {**self.srv, "psp-states": None, "3ds-saves": None, "3ds-states": None}
    self.assertEqual(set(self.run_apply()), {"psp-saves", "nds"})

def test_device_that_doesnt_play_or_syncthing_off_gets_nothing(self):
    with mock.patch.object(android_ps2, "plays", lambda card, system: system == "nds"):
        self.assertEqual(set(self.run_apply()), {"nds"})
    self.shells.clear()
    with mock.patch.object(spruce_syncthing, "enabled", lambda card=None: False):
        self.assertEqual(self.run_apply(), {})
    self.assertEqual(self.shells, [])

def test_3ds_plays_on_n3ds_only_device(self):
    with mock.patch.object(android_ps2, "plays", lambda card, system: system == "n3ds"):
        self.assertEqual(set(self.run_apply()), {"3ds-saves", "3ds-states"})

def test_adb_error_fails_that_emulator(self):
    with mock.patch.object(adb, "shell", side_effect=adb.AdbError("gone")):
        self.assertEqual(self.run_apply(), {})
    self.assertEqual(self.failed, ["PSP, 3DS and NDS saves"])
```

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_android_save_folders -v` — expected: FAIL (module missing).

- [ ] **Step 3: Implement** `android_save_folders.py` with the Interfaces above. Read `pm list packages` once per `apply` (only when some emulator is wanted). Per wanted emulator not installed: `ui.dim` and `report.skipped` with `f"{name} isn't installed: {' and '.join(keys)} aren't shared"`. Per folder: `applied.Entry(name, f"folder {key}", path if it exists else None, path, False)`, `mkdir -p` when missing and not a dry run; one `applied.show(entries, dry_run)` at the end. An `adb.AdbError`, `OSError` or `ValueError` warns `f"PSP, 3DS and NDS saves: {e}"`, appends `"PSP, 3DS and NDS saves"` to `failed` once and returns `{}`.

- [ ] **Step 4: Run** the module's tests — expected: all PASS.

- [ ] **Step 5: Commit** `feat(config): prepare psp, 3ds and nds save folders on android`.

---

### Task 3: Syncthing-Fork takes a folder dict and merges ignores

**Files:**
- Modify: `src/sync_roms/android_syncthing.py` (`plan`, `configure`, `_rest_part`, `_folder_part`, `apply`)
- Test: `tests/test_android_syncthing.py` (update the existing ps2/n64 `Apply` tests to the new signature; add the tests below)

**Interfaces:**
- Consumes: `spruce_syncthing.data()["android"]["folders"]` (label, `ignore`) and the `server()` keys from Task 1.
- Produces: `apply(serial, dry_run, failed, folders=None, card_name=None)` where `folders` is `{key: device path or None}` (ps2, n64 and Task 2's keys); a key is shared when its path is truthy and `srv[key]` is set. `wanted_ignores(role) -> list[str]` (the role's `ignore` list from `android.folders`, `[]` for others). `plan(config, srv, defaults_device, defaults_folder, paths=None, where=WHERE, mod_time_window=None, ignores=None)` where `ignores` is `{folder id: current ignore lines}` of existing folders. `steamos_syncthing`'s `configure` call is unchanged.

- [ ] **Step 1: Write the failing tests.**

In `Plan` (`ROLE` = a srv folder tuple `("3ds-saves", "3ds-id", "3ds-saves", None)`, path `/storage/V/3DS/sdmc/Nintendo 3DS`):

```python
def test_new_folder_with_ignores_posts_them_after_its_put(self):
    _, calls, _ = android_syncthing.plan({"devices": [], "folders": []}, SRV_3DS, DD, DF, paths=PATHS_3DS)
    paths = [p for _, p, _ in calls]
    self.assertLess(paths.index("/rest/config/folders/3ds-id"), paths.index("/rest/db/ignores?folder=3ds-id"))
    self.assertEqual(calls[paths.index("/rest/db/ignores?folder=3ds-id")][2],
                     {"ignore": ["/*/*/title/0004000e", "/*/*/title/0004008c"]})

def test_existing_ignores_are_kept_and_only_missing_added(self):
    _, calls, _ = android_syncthing.plan(CONFIG_3DS, SRV_3DS, DD, DF, paths=PATHS_3DS,
                                         ignores={"3ds-id": ["mine", "/*/*/title/0004000e"]})
    body = next(b for m, p, b in calls if p == "/rest/db/ignores?folder=3ds-id")
    self.assertEqual(body, {"ignore": ["mine", "/*/*/title/0004000e", "/*/*/title/0004008c"]})

def test_ignores_already_there_send_nothing(self):
    entries, calls, _ = android_syncthing.plan(CONFIG_3DS, SRV_3DS, DD, DF, paths=PATHS_3DS,
                                               ignores={"3ds-id": ["/*/*/title/0004008c", "/*/*/title/0004000e"]})
    self.assertFalse(any("ignores" in p for _, p, _ in calls))
    entry = next(e for e in entries if e.key == "folder 3ds-id ignores")
    self.assertEqual(entry.old, entry.new)

def test_folder_at_another_path_gets_no_ignores(self):
    config = {"devices": [], "folders": [{"id": "3ds-id", "path": "/elsewhere", "devices": []}]}
    _, calls, warns = android_syncthing.plan(config, SRV_3DS, DD, DF, paths=PATHS_3DS, ignores={"3ds-id": []})
    self.assertFalse(any("ignores" in p for _, p, _ in calls))
    self.assertTrue(warns)
```

(`CONFIG_3DS` holds the server device and a `3ds-id` folder at that path shared with it, with the wanted settings and label.)

In `Apply`:

```python
def test_new_folders_added_from_the_dict(self):
    self.srv = {**SRV, "nds": "nds-id", "psp-saves": None}
    android_syncthing.apply("S", False, [], {"nds": "/storage/V/NDS", "psp-saves": "/storage/V/PSP/SAVEDATA"})
    body = next(b for m, p, b in self.written() if p == "/rest/config/folders/nds-id")
    self.assertEqual((body["path"], body["label"]), ("/storage/V/NDS", "nds"))
    self.assertFalse(any("psp" in p for _, p, _ in self.written()))

def test_existing_folder_ignores_are_read(self):
    # self.config has a 3ds-id folder at /storage/V/3DS/sdmc/Nintendo 3DS; the fake api answers
    # GET /rest/db/ignores?folder=3ds-id with {"ignore": ["mine"]}
    android_syncthing.apply("S", False, [], {"3ds-saves": "/storage/V/3DS/sdmc/Nintendo 3DS"})
    body = next(b for m, p, b in self.written() if p == "/rest/db/ignores?folder=3ds-id")
    self.assertEqual(body["ignore"][0], "mine")

def test_dry_run_sends_no_ignores(self):
    android_syncthing.apply("S", True, [], {"3ds-saves": "/storage/V/3DS/sdmc/Nintendo 3DS"})
    self.assertEqual(self.written(), [])
```

Rewrite the existing ps2/n64 `Apply` tests to pass `{"ps2": ...}` / `{"n64": ...}` / both as `folders`, and `card_name=` by keyword.

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_android_syncthing -v` — expected: the new and rewritten tests FAIL.

- [ ] **Step 3: Implement.**
  - `wanted_ignores(role)`.
  - `plan(..., ignores=None)`: iterate `srv["folders"]` with their role. For a role with wanted ignores, on a new folder or one at the right path: entry `applied.Entry(where, f"folder {folder_id} ignores", ", ".join(p for p in wanted if p in current) or None, ", ".join(wanted), False)`, and when any is missing a `("POST", f"/rest/db/ignores?folder={folder_id}", {"ignore": current + missing})` after the folder's PUT (current is `[]` for a new folder).
  - `configure()`: when `srv`, `GET /rest/db/ignores?folder=<id>` (answer's `"ignore"`, `[]` when None) for each srv folder whose role has wanted ignores and whose id is in the config; pass them as `ignores`.
  - `_folder_part(port, key, srv, dry_run, folders=None, login=None)`: for each `(role, path)` of `folders` with a path and `srv.get(role)`, append `(role, srv[role], android.folders[role].label, None)` to `srv["folders"]` and `paths[role] = path`.
  - `_rest_part` and `apply` pass `folders` through; drop the `ps2`/`n64` parameters.

- [ ] **Step 4: Run** `uv run python -m unittest tests.test_android_syncthing tests.test_steamos_syncthing -v` — expected: all PASS.

- [ ] **Step 5: Commit** `feat(syncthing): share android folders from one dict and merge 3ds ignores`.

---

### Task 4: Wire `config apply` and document

**Files:**
- Modify: `src/sync_roms/android_settings.py:10` (import), `:719-726` (steps)
- Modify: `tests/test_android_settings.py` (the test patching `android_syncthing.apply` with `lambda *a: None` must keep working)
- Modify: `wiki/Commands.md` (`syncthing_server` paragraph and the `config apply` Android description, next to the `ps2`/`n64` text)
- Modify: `CLAUDE.md` (the `syncthing.json` bullet's `android.folders`, the `syncthing_server` description in `spruce_syncthing.py`'s bullet, and the `config apply` bullet next to `android_n64.py`)

**Interfaces:**
- Consumes: `android_save_folders.apply(serial, target, dry_run, failed) -> dict` (Task 2); `android_syncthing.apply(serial, dry_run, failed, folders=None, card_name=None)` (Task 3).

- [ ] **Step 1: Write the failing test** in `tests/test_android_settings.py`, beside `test_missing_emulator_is_skipped`:

```python
def test_save_folders_reach_syncthing(self):
    self.files[self.cfg_path] = RIGHT_CFG
    seen = {}
    with mock.patch.object(android_settings.android_save_folders, "apply", lambda *a: {"nds": "/storage/V/NDS"}), \
            mock.patch.object(android_syncthing, "apply", lambda serial, dry_run, failed, folders=None, card_name=None: seen.update(folders)):
        settings_apply.report.start(True)
        self.assertEqual(self.run_apply(True), 0)
    self.assertEqual(seen["nds"], "/storage/V/NDS")
    self.assertIn("PSP, 3DS and NDS saves", self.out.getvalue())
```

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_android_settings -v` — expected: the new test FAILS.

- [ ] **Step 3: Implement.** Add a `report.step("PSP, 3DS and NDS saves", failed=failed)` after "N64 saves" that sets `shared = android_save_folders.apply(serial, target, dry_run, failed)`; call `android_syncthing.apply(serial, dry_run, failed, {"ps2": ps2, "n64": n64, **shared}, target.card)`. Then the docs: in `wiki/Commands.md` add the five optional keys to the `syncthing_server` example and describe them like `n64` (server folders labeled with the key, simple versioning keeping 5; Android devices that play the system and have the emulator share `PSP/SAVEDATA`, `PSP/PPSSPP_STATE`, `3DS/sdmc/Nintendo 3DS` (updates and DLC ignored: `/*/*/title/0004000e`, `/*/*/title/0004008c`), `3DS/states`, `NDS`; a missing emulator isn't waited for). Mirror it briefly in CLAUDE.md.

- [ ] **Step 4: Run** `uv run python tools/run_tests.py` — expected: whole suite PASS (`tests/test_wiki.py` included).

- [ ] **Step 5: Commit** `feat(config): share psp, 3ds and nds saves over syncthing on android`.
