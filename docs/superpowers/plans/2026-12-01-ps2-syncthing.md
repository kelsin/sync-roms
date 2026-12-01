# PS2 saves over Syncthing on Android Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Share ARMSX2's PS2 memory cards between Android devices through the existing Syncthing server, and give Android cards empty `PSP/` and `PS2/` folders.

**Architecture:** An optional `ps2` folder id in `syncthing_server` adds a third folder to the existing Android Syncthing REST step (`android_syncthing`). A new `android_ps2` module prepares ARMSX2 for it over adb (All files access, an empty folder card at `/storage/<volume>/PS2/memcards/mcd001.ps2`) and gives the REST step the path to share. `cli.prepare_dirs` creates `PSP/` and `PS2/` on non-guest Android `esde` cards.

**Tech Stack:** Python 3.12+ (stdlib), `unittest`, adb over the existing `adb.py` wrappers, `uv`.

**Spec:** `docs/superpowers/specs/2026-12-01-ps2-syncthing-design.md`

## Global Constraints

- Code must run on Python 3.12; run everything through `uv run`; tests import `isolate` (or `helpers`) before `sync_roms`.
- Run tests with stdin closed: `uv run python -m unittest tests.<module> -v </dev/null`.
- ARMSX2's package id is `com.armsx2`; its memory cards live in `<data root>/memcards/`, slot 1 `mcd001.ps2`.
- The shared PS2 folder is `/storage/<volume>/PS2/memcards`; its label is `PS2 memory cards`.
- A missing or empty `syncthing_server.folders.ps2` changes nothing and warns nothing; `saves`/`states` behave exactly as today in every case.
- Never overwrite or delete a memory card: an existing `mcd001.ps2` folder or file is left as it is.
- Spruce and SteamOS Syncthing setups never get the `ps2` folder.
- Conventional Commits, lowercase imperative; end each commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Docs: README and CLAUDE.md describe every new setting key, folder and step (CLAUDE.md is the project's own spec: update the `settings.json`, `syncthing.json` and `config apply` lines).

## Review Focus

- **A `ps2` id that isn't a string** (e.g. `"ps2": 5`): expect one warning naming `folders.ps2`, the saves and states folders still set. Test in Task 1.
- **An existing file card** at `mcd001.ps2`: expect a warning saying it is a file card, nothing written there, and the Syncthing folder still added. Test in Task 2.
- **A device that doesn't play PS2** (or a `full` card, which plays everything): expect no ARMSX2 step at all on the former, the step on the latter. Test in Task 2.
- **ARMSX2 not installed with `--yes`/no terminal**: expect a dim note, no PS2 folder added to Syncthing, nothing counted as failed. Test in Task 2.
- **A guest Android card**: expect no `PSP/`/`PS2/` created. Test in Task 3.

---

### Task 1: `ps2` folder id in `syncthing_server` and its repo data

**Files:**
- Modify: `src/sync_roms/data/syncthing.json`
- Modify: `src/sync_roms/spruce_syncthing.py` (`server()`, around line 64)
- Modify: `README.md` (the `syncthing_server` sentence in the Settings section), `CLAUDE.md` (`settings.json` and `syncthing.json` bullets)
- Test: `tests/test_spruce_syncthing.py` (class `Config`)

**Interfaces:**
- Produces: `spruce_syncthing.data()["android"]["folders"]["ps2"] == {"path": "PS2/memcards", "label": "PS2 memory cards"}`.
- Produces: `spruce_syncthing.server()` returns its current dict plus `"ps2": str | None` (the folder id, None when absent, empty or invalid). `"folders"` is unchanged (saves and states only).

- [ ] **Step 1: Write the failing tests** in `Config`:

```python
def test_data_has_android_ps2_folder(self):
    self.assertEqual(spruce_syncthing.data()["android"]["folders"]["ps2"],
                     {"path": "PS2/memcards", "label": "PS2 memory cards"})

def test_server_ps2_id(self):
    srv = self.server({**SETTING, "folders": {**SETTING["folders"], "ps2": "ps2-memcards"}})
    self.assertEqual(srv["ps2"], "ps2-memcards")
    self.assertEqual([f[0] for f in srv["folders"]], ["saves", "states"])

def test_server_without_ps2_is_none_and_quiet(self):
    with contextlib.redirect_stderr(io.StringIO()) as err:
        self.assertIsNone(self.server()["ps2"])
        self.assertIsNone(self.server({**SETTING, "folders": {**SETTING["folders"], "ps2": ""}})["ps2"])
    self.assertEqual(err.getvalue(), "")

def test_server_bad_ps2_warns_and_keeps_saves(self):
    with contextlib.redirect_stderr(io.StringIO()) as err:
        srv = self.server({**SETTING, "folders": {**SETTING["folders"], "ps2": 5}})
    self.assertIsNone(srv["ps2"])
    self.assertEqual(len(srv["folders"]), 2)
    self.assertIn("folders.ps2", err.getvalue())
```

(Use the module's existing `SETTING` and imports; add `contextlib`/`io` imports if missing. If warnings go to stdout in this module's helpers, capture whichever stream `ui.warn` writes to.)

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_spruce_syncthing -v </dev/null` — expected: the four new tests FAIL (KeyError `android` / `ps2`).

- [ ] **Step 3: Implement.** Add `"android": {"folders": {"ps2": {"path": "PS2/memcards", "label": "PS2 memory cards"}}}` to `syncthing.json`. In `server()`, after the existing validation succeeds, read `setting["folders"].get("ps2")`: a non-empty string is the id; absent, `None` or `""` gives None silently; anything else gives None plus `ui.warn('syncthing_server in settings.json: "folders.ps2" must be a folder id; PS2 saves aren\'t shared')`. Update the docstring's shape. Update README (`"ps2": "<folder id>"` optional in the example, one sentence: shared on Android devices that play PS2, see `config apply`) and CLAUDE.md.

- [ ] **Step 4: Run** `uv run python -m unittest tests.test_spruce_syncthing tests.test_android_syncthing tests.test_steamos_syncthing tests.test_readme -v </dev/null` — expected: all PASS.

- [ ] **Step 5: Commit** — `feat(syncthing): accept an optional ps2 folder id in syncthing_server`

---

### Task 2: ARMSX2 memory cards in `config apply` on Android

**Files:**
- Create: `src/sync_roms/android_ps2.py`
- Modify: `src/sync_roms/android_syncthing.py` (`_folder_part`, `apply`)
- Modify: `src/sync_roms/android_settings.py` (`apply`, the dry-run and real branches, lines ~497-511)
- Modify: `README.md` (`config apply` Android paragraph), `CLAUDE.md` (`config apply` bullet)
- Test: `tests/test_android_ps2.py` (new), `tests/test_android_syncthing.py` (class `Apply`)

**Interfaces:**
- Consumes: `spruce_syncthing.server()["ps2"]` and `data()["android"]["folders"]["ps2"]` (Task 1).
- Produces, in `android_ps2`:
  - `PACKAGE = "com.armsx2"`, `WHERE = "ARMSX2"`
  - `memcards(volume: str) -> str` → `f"/storage/{volume}/PS2/memcards"`
  - `plays_ps2(card_name: str) -> bool` — True for a `full` card or a card whose device (`store.load_catalog()["devices"]`) lists `ps2` in `systems`.
  - `apply(serial: str, target: android.Target, dry_run: bool, failed: list) -> str | None` — the memcards path to share, or None to share nothing.
- Produces, in `android_syncthing`: `apply(serial, dry_run, failed, ps2=None)` where `ps2` is a path; when it and `server()["ps2"]` are set, the REST plan also covers `("ps2", <id>, "PS2 memory cards", None)` at that path.

`android_ps2.apply` runs only when `spruce_syncthing.enabled()`, `server()` and its `"ps2"` are set, and `plays_ps2(target.card)`; otherwise it returns None and prints nothing. Then, inside `try/except (adb.AdbError, OSError, ValueError)` (warn `ARMSX2: <error>`, append `"ARMSX2"` to `failed`, return None):

1. Installed check as in `android_syncthing.apply` (`pm list packages`; waited for with `android.wait_for("install ARMSX2 (from Obtainium)", ...)` unless a dry run). Not installed: `print(ui.dim("ARMSX2 isn't installed: PS2 memory cards aren't shared"))`, return None.
2. `android_access.entries(serial, PACKAGE, WHERE)` without its `battery optimization` entry; applied (unless a dry run) like `android_syncthing`.
3. Card at `memcards(volume) + "/mcd001.ps2"`: a folder → `Entry(WHERE, "memory card 1", "folder card", "folder card", False)`; a file → `ui.warn(f"ARMSX2's {path} is a file card: make a folder card named mcd001.ps2 in ARMSX2's Memory Cards screen to sync PS2 saves per save")`, no entry; neither → `Entry(..., None, "folder card", False)` and, unless a dry run, `adb.shell(serial, "mkdir", "-p", path)`.
4. `applied.show(entries, dry_run)`.
5. When `/storage/<volume>/PS2` holds nothing but `memcards`, print `📱 In ARMSX2's setup, set the data folder to Custom → /storage/<volume>/PS2 (copy an existing memcards/ there first)`. (ARMSX2 creates other folders in its data root, so their absence means it isn't using it yet.)
6. Return `memcards(volume)`.

In `android_settings.apply`, call `ps2 = android_ps2.apply(serial, target, dry_run, failed)` right before `android_syncthing.apply(serial, dry_run, failed, ps2)` in both branches.

- [ ] **Step 1: Write the failing tests** in `tests/test_android_ps2.py`, with a fake `adb.shell` like `test_android_syncthing.Apply.shell` (tracks calls, answers `pm list packages`, `appops get`, `getprop`, and the `sh -c test -d/-f` probes from a set of existing dirs and files, and `ls` of `/storage/V/PS2`), `spruce_syncthing.enabled/server` patched (`server` returning a dict with `"ps2": "ps2-memcards"`), `plays_ps2` patched True unless the test says otherwise, `target = android.Target("S", "Model", "V", "card")`:

```python
def test_creates_the_folder_card_and_returns_the_path(self):
    self.assertEqual(self.run_apply(), "/storage/V/PS2/memcards")
    self.assertIn(("mkdir", "-p", "/storage/V/PS2/memcards/mcd001.ps2"), self.shells)
    self.assertIn(("appops", "set", "com.armsx2", "MANAGE_EXTERNAL_STORAGE", "allow"), self.shells)
    self.assertFalse(any(w[:3] == ("dumpsys", "deviceidle", "whitelist") and len(w) > 3 for w in self.shells))

def test_existing_folder_card_left(self):
    self.dirs.add("/storage/V/PS2/memcards/mcd001.ps2")
    self.assertEqual(self.run_apply(), "/storage/V/PS2/memcards")
    self.assertFalse(any(w[0] == "mkdir" for w in self.shells))

def test_file_card_warns_writes_nothing_still_shares(self):
    self.files.add("/storage/V/PS2/memcards/mcd001.ps2")
    self.assertEqual(self.run_apply(), "/storage/V/PS2/memcards")
    self.assertIn("is a file card", self.err.getvalue())
    self.assertFalse(any(w[0] == "mkdir" for w in self.shells))

def test_dry_run_writes_nothing(self):
    self.assertEqual(self.run_apply(dry_run=True), "/storage/V/PS2/memcards")
    self.assertFalse(any(w[0] in ("mkdir",) or w[:2] == ("appops", "set") for w in self.shells))

def test_not_installed_without_terminal_shares_nothing(self):
    self.packages = "package:other"
    with mock.patch.object(android_ps2.android, "wait_for", lambda what, check: False):
        self.assertIsNone(self.run_apply())
    self.assertIn("ARMSX2 isn't installed", self.out.getvalue())
    self.assertEqual(self.failed, [])

def test_skipped_without_ps2_id_or_ps2_device(self):
    self.srv = {**self.srv, "ps2": None}
    self.assertIsNone(self.run_apply())
    self.srv = {**self.srv, "ps2": "ps2-memcards"}
    with mock.patch.object(android_ps2, "plays_ps2", lambda card: False):
        self.assertIsNone(self.run_apply())
    self.assertEqual(self.shells, [])

def test_reminder_only_while_ps2_holds_just_memcards(self):
    self.listing = "memcards\n"
    self.run_apply()
    self.assertIn("set the data folder to Custom → /storage/V/PS2", self.out.getvalue())
    self.out.truncate(0); self.out.seek(0)
    self.listing = "memcards\nsstates\n"
    self.run_apply()
    self.assertNotIn("set the data folder", self.out.getvalue())

def test_adb_error_fails(self):
    with mock.patch.object(adb, "shell", side_effect=adb.AdbError("gone")):
        self.assertIsNone(self.run_apply())
    self.assertEqual(self.failed, ["ARMSX2"])
```

And `plays_ps2` tests against real repo data: a saved card on a device whose tier includes `ps2` (e.g. `anbernic-rg-cube`) is True, one on a device without it (pick any `device-systems.json` device whose resolved systems lack `ps2`) is False, a `full` card is True.

In `tests/test_android_syncthing.py` `Apply`:

```python
def test_ps2_folder_added_with_the_given_path(self):
    self.srv = {**SRV, "ps2": "ps2-memcards"}
    failed = []
    android_syncthing.apply("S", False, failed, "/storage/V/PS2/memcards")
    body = next(b for m, p, b in self.written() if p == "/rest/config/folders/ps2-memcards")
    self.assertEqual((body["path"], body["label"]), ("/storage/V/PS2/memcards", "PS2 memory cards"))

def test_no_ps2_folder_without_path_or_id(self):
    self.srv = {**SRV, "ps2": "ps2-memcards"}
    self.run_apply()
    self.srv = {**SRV, "ps2": None}
    android_syncthing.apply("S", False, [], "/storage/V/PS2/memcards")
    self.assertFalse(any("ps2" in p for _, p, _ in self.written()))
```

(Existing `SRV` lacks `"ps2"`: read it with `srv.get("ps2")` so those tests keep passing.)

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_android_ps2 tests.test_android_syncthing -v </dev/null` — expected: new tests FAIL (no module `android_ps2`, unexpected argument).

- [ ] **Step 3: Implement** `android_ps2.py` per the Interfaces and the six steps above; extend `android_syncthing.apply`/`_folder_part` to take `ps2` and, when `srv.get("ps2")` and the path are set, pass `{**srv, "folders": srv["folders"] + [("ps2", srv["ps2"], label, None)]}` and `paths={**PATHS, "ps2": path}` to `configure` (label from `spruce_syncthing.data()["android"]["folders"]["ps2"]["label"]`); wire `android_settings.apply`. Update README and CLAUDE.md.

- [ ] **Step 4: Run** `uv run python -m unittest tests.test_android_ps2 tests.test_android_syncthing tests.test_android_settings tests.test_readme -v </dev/null` — expected: all PASS.

- [ ] **Step 5: Commit** — `feat(android): share armsx2 memory cards over syncthing in config apply`

---

### Task 3: `PSP/` and `PS2/` on Android cards

**Files:**
- Modify: `src/sync_roms/android.py` (constant and helper next to `is_android`)
- Modify: `src/sync_roms/cli.py` (`prepare_dirs` line 844, `choose_card_setup` line 1002, its three `prepare_dirs` calls)
- Modify: `README.md` (where sync's `esde` folders are described), `CLAUDE.md` (the "What sync puts on a card" list: one bullet)
- Modify: `src/sync_roms/data/setup-guide.html` (the ARMSX2 entry's `settings`: one row `["Setup > Data folder", "Custom → the SD card's PS2 folder", "Copy an existing memcards folder there first; config apply shares PS2/memcards over Syncthing."]`)
- Test: `tests/test_firmware.py` (class `PrepareDirsTest`)

**Interfaces:**
- Produces: `android.CARD_DIRS = ("PSP", "PS2")`; `android.card_dirs(device_id: str, layout_name: str, guest: bool) -> tuple[str, ...]` — `CARD_DIRS` when `is_android({"layout": layout_name, "device": device_id})` and not `guest`, else `()`.
- Produces: `cli.prepare_dirs(base, layout, dry_run, ask=True, extra=())` — each name in `extra` is a folder at `base`, listed as `("🎮", name, path)` and created like the others.

- [ ] **Step 1: Write the failing tests** in `PrepareDirsTest`:

```python
def test_creates_extra_card_folders(self):
    layout = repo("layouts.json")["esde"]
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
        os.makedirs(os.path.join(tmp, "PSP", "GAME"))
        cli.prepare_dirs(tmp, layout, False, ask=False, extra=("PSP", "PS2"))
        self.assertTrue(os.path.isdir(os.path.join(tmp, "PS2")))
        self.assertEqual(os.listdir(os.path.join(tmp, "PSP")), ["GAME"])

def test_dry_run_only_names_extra_folders(self):
    layout = repo("layouts.json")["esde"]
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
        cli.prepare_dirs(tmp, layout, True, ask=False, extra=("PS2",))
        self.assertEqual(os.listdir(tmp), [])
    self.assertIn(os.path.join(tmp, "PS2"), out.getvalue())

def test_card_dirs(self):
    self.assertEqual(android.card_dirs("anbernic-rg-cube", "esde", False), ("PSP", "PS2"))
    self.assertEqual(android.card_dirs("full", "esde", False), ("PSP", "PS2"))
    self.assertEqual(android.card_dirs("anbernic-rg-cube", "esde", True), ())
    self.assertEqual(android.card_dirs("windows-pc", "esde", False), ())
    self.assertEqual(android.card_dirs("anbernic-rg-cube", "knulli", False), ())
```

- [ ] **Step 2: Run** `uv run python -m unittest tests.test_firmware -v </dev/null` — expected: new tests FAIL (unexpected keyword `extra`, no `card_dirs`).

- [ ] **Step 3: Implement** `card_dirs`, the `extra` parameter, and in `choose_card_setup` pass `extra=android.card_dirs(device["id"] if device else "full", layout_name, getattr(args, "guest", False) or guests.is_guest(saved.get(card, {})))` to every `prepare_dirs` call (the picker path computes it after `choose_setup`). Update README, CLAUDE.md and the setup guide row.

- [ ] **Step 4: Run** `uv run python tools/run_tests.py </dev/null` — expected: the whole suite PASSES.

- [ ] **Step 5: Commit** — `feat(android): create psp and ps2 folders on android cards`
