# Syncthing GUI login hash Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** Store the Syncthing GUI login as a bcrypt hash made by `htpasswd`, drop the `bcrypt` dependency.

**Architecture:** `spruce_syncthing.gui_login()` returns `(user, password_hash)`; every comparison is plain text equality; a new `config syncthing-login` action makes the hash.

**Tech Stack:** Python 3.12+, uv, unittest.

**Spec:** `docs/superpowers/specs/2026-12-02-syncthing-login-hash-design.md`

## Global Constraints

- Setting: `syncthing_gui` = `{"user": str, "password_hash": str}`; hash regex `^\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}$`.
- Old shape (`password` key, no `password_hash`) warns `syncthing_gui in settings.json is ignored: ...` naming `sync-roms config syncthing-login`, returns None.
- Hash command: `htpasswd -niBC 10 USER`, password + `\n` on stdin, never in argv. Password limit 72 bytes (UTF-8).
- Never print the password or the hash (entries stay `secret=True`).
- No `bcrypt` import anywhere; remove it from `pyproject.toml` with `uv remove bcrypt` (updates `uv.lock`).
- Tests: import `isolate`/`helpers` first; run with `uv run python -m unittest discover -s tests -p '<file>'`; full suite `uv run python tools/run_tests.py`.
- Conventional Commits, `fix(syncthing): ...`.

## Review Focus

- A settings.json still holding v6.0.0's `{"user", "password"}`: one warning, login skipped, sync/apply still run.
- A `$2y$` hash from htpasswd written to config.xml unchanged, and a second sync writes nothing.
- Android: `GET` returns the same hash → no PATCH; different user or hash → PATCH with the hash.
- `htpasswd` missing or failing: clear error, nothing saved.
- No terminal: the command refuses, nothing saved.

---

### Task 1: Hash-only login, no bcrypt

**Files:** `src/sync_roms/spruce_syncthing.py`, `src/sync_roms/android_syncthing.py`, `src/sync_roms/steamos_syncthing.py` (only if needed), `pyproject.toml`, `uv.lock`, `tests/test_spruce_syncthing.py`, `tests/test_android_syncthing.py`, `tests/test_steamos_syncthing.py`.

**Produces:** `gui_login() -> (user, password_hash) | None`; `login_differs(login, user, stored) -> bool` = `user != login[0] or stored != login[1]`; `hash_password` removed.

- [ ] Tests first: replace every `hash_password(...)` in tests with fixed hash literals (e.g. `"$2y$10$" + 53 valid chars`; `GUI_PASSWORD` for the spruce default). Add: valid hash setting returns the tuple; bad hash text warns and returns None; old `password` shape warns naming `config syncthing-login`; `login_differs` equal → False, other user → True, other hash → True, None stored → True; spruce fresh config and merge write the hash verbatim and a second merge changes nothing; Android `gui_plan` PATCH body is `{"user", "password": <hash>}` and empty when equal. Keep the existing "hash never printed" tests.
- [ ] Run them, see them fail.
- [ ] Implement: `gui_login` validates `password_hash`; `_fresh_root`/`merge_config` write `login[1]`; `gui_plan` sends `login[1]`; the entries' `new` is `login[1]` (secret). Remove `import bcrypt`, `hash_password`; `uv remove bcrypt`.
- [ ] Run the three test files, then the full suite.
- [ ] Commit: `fix(syncthing): store the gui login as a bcrypt hash and drop the bcrypt dependency`.

### Task 2: `config syncthing-login` and docs

**Files:** new `src/sync_roms/syncthing_login.py`, `src/sync_roms/commands.py` (add `"syncthing-login"` to the `config` action choices at the `sub.add_parser("config", ...)` line and dispatch in `config_cmd`), `src/sync_roms/cli.py` (`TOPICS["config"]` usage string and help text), `src/sync_roms/usersettings.py` docstring, `README.md`, `CLAUDE.md`, `src/sync_roms/data/setup-guide.html` if it names `password`, `tests/test_syncthing_login.py`.

**Consumes:** Task 1's setting shape.

**Produces:** `syncthing_login.htpasswd_hash(user: str, password: str) -> str` (runs `htpasswd -niBC 10 user` with `input=password + "\n"`, returns the text after the first `:`, stripped; raises a clear error when `htpasswd` is missing or exits non-zero); `syncthing_login.run() -> int` (exit code).

- [ ] Tests first (`subprocess.run` and `getpass` mocked): argv is exactly `["htpasswd", "-niBC", "10", user]` with the password only in `input`; result parsed from `user:$2y$...`; missing htpasswd → error, settings unchanged; mismatch, empty, >72 bytes → refused, unchanged; success saves `{"user", "password_hash"}` and keeps other settings; nothing printed contains the password or hash; no terminal → refused. Plus one `skipUnless(shutil.which("htpasswd"))` test that the real output matches the hash regex.
- [ ] Run them, see them fail.
- [ ] Implement, wire the parser and help; `tests/test_readme.py` must pass after the README update.
- [ ] Docs: README Settings `syncthing_gui` passage (hash via the command, `htpasswd` built into macOS / `apache2-utils` / `httpd-tools`), CLAUDE.md `settings.json` list and the spruce/Android/SteamOS Syncthing text (hash, `config syncthing-login`, no bcrypt).
- [ ] Full suite.
- [ ] Commit: `fix(syncthing): add config syncthing-login to store the gui login hash`.
