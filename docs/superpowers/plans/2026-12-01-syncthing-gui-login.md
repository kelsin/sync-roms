# Syncthing GUI Login Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A hand-edited `syncthing_gui` setting puts one Syncthing GUI username and password on spruce cards, Android Syncthing-Fork and SteamOS, replacing spruceOS's public default login.

**Architecture:** `spruce_syncthing` validates the setting and owns the bcrypt helpers. spruce cards get the hash written into `Saves/syncthing/config/config.xml` by `merge_config`; Android and SteamOS get `PATCH /rest/config/gui` from `android_syncthing.configure`, which both already use. `bcrypt.checkpw` against the device's stored hash decides whether anything changes.

**Tech Stack:** Python 3.12+, `bcrypt` (new runtime dependency), `xml.etree.ElementTree`, Syncthing REST API, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-01-syncthing-gui-login-design.md`

## Global Constraints

- Always `uv`: `uv add bcrypt`, `uv run python tools/run_tests.py`. Code must run on Python 3.12.
- Test modules import `isolate` (directly or via `helpers`) before `sync_roms`.
- Setting: `syncthing_gui` = `{"user": str, "password": str}`, both non-empty; malformed → one `ui.warn` naming `syncthing_gui in settings.json is ignored: <problem>` and treated as unset.
- Unset `syncthing_gui` → every device behaves exactly as today (fresh spruce config keeps `spruce` / `GUI_PASSWORD`).
- The password (plain or hashed) is never printed: its `applied.Entry` has `secret=True`; `merge_config` lines say `   config.xml: GUI login`, never the value.
- Hashes are made with `bcrypt.hashpw(password.encode(), bcrypt.gensalt(10, b"2a"))` (Syncthing's `$2a$`, cost 10).
- Not a `config set` name. SteamOS never installs Syncthing for the login alone.
- Conventional Commits, lowercase imperative; every commit ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A stored password that isn't a bcrypt hash (plaintext, empty, missing `<password>`) must count as different, never raise (`bcrypt.checkpw` raises `ValueError` on an invalid hash) — Task 1 `test_differs_on_invalid_hash`.
2. A password over 72 UTF-8 bytes: bcrypt 5 raises and Syncthing's Go bcrypt refuses it, so `gui_login` rejects it with a warning — Task 1 `test_password_over_72_bytes_ignored`.
3. The password showing up in output on a dry run or a real run — Task 2 `test_password_never_printed`, Task 3 `test_gui_password_never_printed`.
4. A config.xml with no `<gui>`, or a `<gui>` without `<user>`/`<password>` — Task 2 `test_merge_login_creates_gui_elements`.
5. Login set but `syncthing_server` unset: spruce, Android and SteamOS must still set the login (today they skip everything without the server) — Task 2 `test_login_without_server_*`, Task 3 `test_android_login_without_server`, `test_steamos_login_without_server`.

---

### Task 1: Setting and bcrypt helpers

**Files:**
- Modify: `pyproject.toml`, `uv.lock` (via `uv add bcrypt`)
- Modify: `src/sync_roms/spruce_syncthing.py` (next to `server()`)
- Modify: `src/sync_roms/usersettings.py:47` (docstring: add `"syncthing_gui": {"user", "password"} Syncthing GUI login, hand-edited`)
- Test: `tests/test_spruce_syncthing.py` (new class `GuiLogin(helpers.DataDir)`)

**Interfaces:**
- Produces:
  - `spruce_syncthing.gui_login() -> tuple[str, str] | None` — validated `(user, password)`; None when unset or malformed (malformed warns).
  - `spruce_syncthing.hash_password(password: str) -> str` — `$2a$10$...` hash as text.
  - `spruce_syncthing.login_differs(login: tuple[str, str], user: str | None, stored: str | None) -> bool` — True when `user != login[0]` or `stored` doesn't verify against `login[1]` (None, empty or not a bcrypt hash → True).

- [ ] **Step 1: `uv add bcrypt`**, then `uv run python -c "import bcrypt"` exits 0.
- [ ] **Step 2: Write the failing tests** in `GuiLogin`:
  - `test_unset_is_none`: no setting → `gui_login()` is None, no warning.
  - `test_valid`: `{"user": "kelsin", "password": "pw"}` → `("kelsin", "pw")`.
  - `test_malformed_warns_and_ignored`: for each of `"x"`, `{"user": "", "password": "pw"}`, `{"user": "k"}`, `{"user": "k", "password": 5}` → None and stderr/stdout contains `syncthing_gui in settings.json is ignored`.
  - `test_password_over_72_bytes_ignored`: password `"é" * 37` (74 bytes) → None with the warning.
  - `test_hash_roundtrip`: `h = hash_password("pw")`; `h.startswith("$2a$10$")`; `login_differs(("k", "pw"), "k", h)` is False.
  - `test_differs_on_user`: same hash, user `"spruce"` → True.
  - `test_differs_on_password`: `login_differs(("k", "other"), "k", h)` → True.
  - `test_differs_on_invalid_hash`: stored `None`, `""`, `"pw"` (plaintext) → True, no exception.
  - `test_default_spruce_hash_is_happygaming`: `login_differs(("spruce", "happygaming"), "spruce", spruce_syncthing.GUI_PASSWORD)` is False (pins that the helper reads `$2a$` hashes).
- [ ] **Step 3: Run** `uv run python -m unittest tests.test_spruce_syncthing.GuiLogin -v` → FAIL (`AttributeError: gui_login`).
- [ ] **Step 4: Implement** the three functions. Validation mirrors `server()`'s style (one `problem` string, one warn). `login_differs` catches `ValueError` from `bcrypt.checkpw` and returns True.
- [ ] **Step 5: Run** the same command → PASS.
- [ ] **Step 6: Commit** `feat(syncthing): add the syncthing_gui login setting` (`pyproject.toml uv.lock src/sync_roms/spruce_syncthing.py src/sync_roms/usersettings.py tests/test_spruce_syncthing.py`).

### Task 2: spruce cards' config.xml

**Files:**
- Modify: `src/sync_roms/spruce_syncthing.py` (`_fresh_root`, `merge_config`, `_config_plan`, `config_writes`, `_config_entries`, `entries`, `run`)
- Test: `tests/test_spruce_syncthing.py` (`Config` and `Card` classes)

**Interfaces:**
- Consumes: Task 1's `gui_login`, `hash_password`, `login_differs`.
- Produces:
  - `merge_config(old: str | None, srv: dict | None, login: tuple[str, str] | None = None) -> (str | None, list[str], list[str])` — `srv` None skips the server and folders; `login` None leaves `<gui>` as it is.
  - `_fresh_root(login=None)` — uses `login` (hashed) instead of `spruce` / `GUI_PASSWORD` when given.
  - `_config_plan(card, base, srv, login)` — nothing to do when both are None or the device has no WiFi.

- [ ] **Step 1: Write the failing tests** (`Config` class, `LOGIN = ("kelsin", "pw")`):
  - `test_fresh_config_with_login`: `merge_config(None, SRV, LOGIN)` → `<gui><user>` is `kelsin`, `login_differs(LOGIN, "kelsin", <password text>)` False; address still `0.0.0.0:8384`.
  - `test_fresh_config_without_login_keeps_default`: existing `test_fresh_config` still passes unchanged (user `spruce`, password `GUI_PASSWORD`).
  - `test_merge_replaces_default_login`: an existing config with `spruce`/`GUI_PASSWORD` → new user `kelsin`, password verifies, lines contain `   config.xml: GUI login`, server/folders merged as before.
  - `test_merge_right_login_untouched`: an existing config already holding `kelsin` + `hash_password("pw")` and the server/folders → returns `(None, [], [])`.
  - `test_merge_login_creates_gui_elements`: config with no `<gui>`; and one with `<gui>` holding only `<address>` → both end with `<user>`/`<password>` set, other children kept.
  - `test_merge_login_only`: `merge_config(old, None, LOGIN)` changes only `<gui>`; no `<device>`/`<folder>` added.
- [ ] **Step 2: Write the failing card tests** (`Card` class, following `test_fresh_config_written` / `test_existing_config_merged`):
  - `test_login_without_server_existing_config`: settings `{"syncthing_gui": {...}}` only, card config with default login → after `spruce_syncthing.run(card, "spruce", base, False)` the file holds the new login and no server device.
  - `test_login_without_server_fresh_config`: no `config.xml`, `Saves/` present, login only → a fresh config with the login is written.
  - `test_login_no_wifi_device_skipped`: a `"network": false` device → config untouched.
  - `test_password_never_printed`: dry run and real run with password `"s3cret-pw"` → captured stdout contains neither `s3cret-pw` nor `$2a$`; `entries(card, base)` includes `gui user` (`secret=False`) and `gui password` (`secret=True`).
- [ ] **Step 3: Run** `uv run python -m unittest tests.test_spruce_syncthing -v` → new tests FAIL.
- [ ] **Step 4: Implement.** In `merge_config`, after parsing: when `login` and `login_differs(login, gui.findtext("user"), gui.findtext("password"))`, set both (creating `<gui>` and its children as needed) and append the line. `_config_plan` takes `login` and returns `[], [], []` when `srv is None and login is None`. `config_writes` and `run` pass `gui_login()`. `_config_entries(base, srv, login)` adds `Entry(where, "gui user", <stored user>, user, False)` and `Entry(where, "gui password", new if verified else <stored or None>, new, True)` where `new` is the stored hash when it verifies and otherwise the placeholder `"(new)"`, so `changed()` is exact; server/folder entries only when `srv`. `entries` calls it when `srv` or `login`.
- [ ] **Step 5: Run** `uv run python -m unittest tests.test_spruce_syncthing -v` → PASS.
- [ ] **Step 6: Commit** `feat(syncthing): set the gui login on spruce cards`.

### Task 3: Android and SteamOS over REST, and docs

**Files:**
- Modify: `src/sync_roms/android_syncthing.py` (`configure`, `_folder_part`, `apply`)
- Modify: `src/sync_roms/steamos_syncthing.py` (`apply`)
- Modify: `README.md` (Settings section, next to `syncthing_server`), `CLAUDE.md` (`settings.json` list; the `spruce_syncthing.py` bullet; Android Syncthing-Fork sentence in `config apply`)
- Test: `tests/test_android_syncthing.py`, `tests/test_steamos_syncthing.py`

**Interfaces:**
- Consumes: Task 1's `gui_login`, `login_differs`.
- Produces:
  - `android_syncthing.gui_plan(gui: dict, login: tuple[str, str], where: str = WHERE) -> (list[applied.Entry], list[tuple])` — `gui` is `GET /rest/config/gui`'s answer; calls is `[("PATCH", "/rest/config/gui", {"user": u, "password": p})]` when `login_differs(login, gui.get("user"), gui.get("password"))`, else `[]`. Entries as in Task 2 (`gui user`, `gui password` secret).
  - `configure(port, key, srv, paths, dry_run, scheme="https", where=WHERE, mod_time_window=None, wait=True, login=None)` — `srv` may be None (no server/folder plan); `login` adds `gui_plan`.

- [ ] **Step 1: Write the failing tests** (`tests/test_android_syncthing.py`):
  - `test_gui_plan_differs_patches`: `gui_plan({"user": "spruce", "password": spruce_syncthing.GUI_PASSWORD}, ("k", "pw"))` → one PATCH with `{"user": "k", "password": "pw"}`.
  - `test_gui_plan_same_is_empty`: stored `hash_password("pw")`, user `k` → no calls, entries unchanged.
  - `test_configure_sends_gui_patch`: with `_api` mocked, `configure(..., srv=None, login=LOGIN)` GETs `/rest/config/gui` and PATCHes it; no `/rest/config/devices` call.
  - `test_android_login_without_server`: settings with only `syncthing_gui` → `apply` reaches `_folder_part` (export read, PATCH sent).
  - `test_gui_password_never_printed`: dry and real `apply` with password `"s3cret-pw"` → output lacks `s3cret-pw`.
- [ ] **Step 2: Write the failing test** (`tests/test_steamos_syncthing.py`, `ApplyTest`):
  - `test_steamos_login_without_server`: Syncthing found, only `syncthing_gui` set → `configure` called with `srv=None` and `login`.
  - Existing `test_apply_no_server_skips_configure` keeps passing when `syncthing_gui` is unset; with login only and no Syncthing found, nothing is installed (the existing "isn't installed" message is printed).
- [ ] **Step 3: Run** `uv run python -m unittest tests.test_android_syncthing tests.test_steamos_syncthing -v` → new tests FAIL.
- [ ] **Step 4: Implement.** `configure` GETs `/rest/config/gui` only when `login`, extends entries and calls; sends calls unless dry run, as now. `_folder_part(serial, srv, dry_run, ps2=None, login=None)` guards the ps2 branch with `srv`; `apply` runs it when `srv or login`. SteamOS `apply` calls `configure` when `srv or login` (Syncthing found) and keeps `found is None and not srv` as the no-install path.
- [ ] **Step 5: Docs.** README: one paragraph after `syncthing_server`: `syncthing_gui` (`{"user": "...", "password": "..."}`, edited by hand, never printed, at most 72 bytes) sets the Syncthing web UI login on `spruce` cards (sync and `config apply`, replacing the default `spruce` / `happygaming`), Syncthing-Fork and SteamOS (`config apply`), with or without `syncthing_server`; update the "login `spruce` / `happygaming`" sentence to say it's the default without `syncthing_gui`. CLAUDE.md: add `syncthing_gui` to the `settings.json` list and one clause each to the spruce Syncthing bullet and the Syncthing-Fork/SteamOS text.
- [ ] **Step 6: Run** `uv run python tools/run_tests.py` → all pass (including `tests/test_readme.py`).
- [ ] **Step 7: Commit** `feat(syncthing): set the gui login on android and steamos`.
