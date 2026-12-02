# Android standalone emulators: RetroAchievements and folder reminders in `config apply`

**Goal:** `sync-roms config apply` on an Android device sets RetroAchievements (login, enabled, hardcore) in PPSSPP, Flycast, Dolphin and ARMSX2 from the `ra_*` settings, the way it already does for RetroArch, and tells the user to pick an emulator's data folder (ARMSX2 and PPSSPP) whenever that emulator is installed and its folder isn't picked yet.

No spec beyond this plan; the facts below come from each emulator's source (checked 2026-12-01).

## Global constraints

- Python 3.12+; run with `uv run`. Tests: `uv run python -m unittest tests.<module>`; whole suite `uv run python tools/run_tests.py`. Test modules import `isolate` first (see `tests/test_android_ps2.py`).
- Follow the patterns of `src/sync_roms/android_ps2.py`, `android_access.py`, `android_settings.py` (`_proxy_part`, `_push`, `_read`/`_write`), `applied.Entry(where, key, old, new, secret)` + `applied.show(entries, dry_run)`.
- adb only through `adb.shell`, `adb.shell_ok`, `adb.is_file`, `adb.is_dir`, `adb.pull`, `adb.push`. adb errors (`adb.AdbError`) for one emulator warn (`ui.warn(f"{name}: {e}")`) and append the name to `failed`; other emulators still run.
- Nothing secret is ever printed: the token and password entries are `secret=True`.
- Edit only the wanted lines of an existing file; keep every other line, its order and its line ends (CRLF stays CRLF). A missing key is appended at the end of its section; a missing section is appended at the end of the file.
- A dry run (`dry_run=True`) reads but never writes, never force-stops, never calls the network; it lists every entry (changed or not).
- Conventional Commits; never edit `__version__`, `CHANGELOG.md`.

### Emulator facts (verbatim values)

Every emulator below is handled only when its package is installed (`pm list packages` lists `package:<id>`); an emulator that isn't installed is skipped silently.

| Emulator | Packages | Config file (on the device) | Section | Enabled key | Hardcore key | User key | Token | Bool words |
|---|---|---|---|---|---|---|---|---|
| PPSSPP | `org.ppsspp.ppssppgold`, then `org.ppsspp.ppsspp` (first installed wins) | `/storage/<volume>/PSP/SYSTEM/ppsspp.ini` | `[Achievements]` | `AchievementsEnable` | `AchievementsChallengeMode` | `AchievementsUserName` | own file `/storage/<volume>/PSP/SYSTEM/ppsspp_retroachievements.dat`: the raw token, **no trailing newline** | `True`/`False` |
| Flycast | `com.flycast.emulator` | `/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg` | `[achievements]` | `Enabled` | `HardcoreMode` | `UserName` | key `Token` in the same section | `yes`/`no` |
| Dolphin | `org.dolphinemu.dolphinemu` | `/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config/RetroAchievements.ini` | `[Achievements]` | `Enabled` | `HardcoreEnabled` | `Username` | key `ApiToken` in the same section | `True`/`False` |
| ARMSX2 | `com.armsx2` | `/storage/<volume>/PS2/achievements.ini` (`android_ps2.ps2_root(volume)` + `/achievements.ini`) | `[Achievements]` | — (never written: ARMSX2 overwrites it from its own preferences; defaults already on) | — (same; default off) | `Username` | key `Token` in the same section | — |

Lines are written as `Key = value`.

Where each file must already exist (else that emulator is skipped with the note given, nothing written):
- PPSSPP: `ppsspp.ini` missing → it's the folder reminder (below), nothing written.
- Flycast: `emu.cfg` missing → `print(ui.dim("Flycast: open it once, keeping its default folder, then run config apply again"))`.
- Dolphin: the `files/Config/` folder missing → `print(ui.dim("Dolphin: open it once, then run config apply again"))`. The ini itself may be missing (start from empty text).
- ARMSX2: `achievements.ini` may be missing (start from empty text; `mkdir -p` the PS2 folder before pushing). It is read only once ARMSX2 uses that folder.

### What to write, from `usersettings.load_settings()`

- `ra_mode` (`Disabled`, `Casual`, `Softcore`, `Hardcore`; `Manual` or unset = leave enabled/hardcore alone): Disabled → enabled false; Casual/Softcore → enabled true, hardcore false; Hardcore → enabled true, hardcore true. (Same mapping as `android_settings.RA_MODES`.) ARMSX2 never gets these two.
- Login, only when both `ra_username` and `ra_password` are set: the user key = `ra_username`, and the token. One `Entry(where, "login", old, new, True)`-style entry per emulator stands for both: `new` = `ra_username`; `old` = the file's user value when that equals `ra_username` (compare case-insensitively) **and** its token is non-empty, else the file's user value or None. When unchanged nothing about the login is written and no token is fetched. When changed, the run fetches a token (once per run, shared by every emulator) and writes user + token.
- Token: `POST https://retroachievements.org/dorequest.php` with form body `r=login2&u=<user>&p=<password>` (urllib, `User-Agent: sync-roms/<__version__>`, timeout 30). JSON reply: `{"Success": true, "User": ..., "Token": ...}`. `Success` false or a network/JSON error → `ui.warn("RetroAchievements login failed: <Error field or exception>")` once, and every emulator's login is skipped that run (its other entries still written). Never print the password or token.

### Stopping an emulator before writing

Each emulator rewrites its file from memory, so a running one would undo the edit. Before writing (real run, and only when that emulator has a changed entry): if `android.running(serial, package)`:
- with `ui.ASSUME_YES` or no terminal (`ui.has_terminal()` false): `ui.warn(f"{name} is open on the device: its RetroAchievements settings weren't written")`, skip it (not a failure);
- else `ui.confirm(f"{name} is open: save in-game first. Stop it now?", default=False)`; yes → `adb.shell(serial, "am", "force-stop", package)`; no → skip it with a dim note.

### Folder reminders (the user's ask: same treatment for every emulator whose folder you pick)

Printed on real runs and dry runs, only when the emulator is installed, as `📱 ...` lines like the existing ARMSX2 one:
- PPSSPP, when `/storage/<volume>/PSP/SYSTEM/ppsspp.ini` doesn't exist: `📱 In PPSSPP, set Settings > System > Memory Stick folder to the SD card's root (/storage/<volume>), then run config apply again for its RetroAchievements settings`.
- ARMSX2, when `<ps2_root>/PCSX2-Android.ini` doesn't exist (ARMSX2 writes it in its data folder on first start): the existing text from `android_ps2.apply` (`📱 In ARMSX2's setup, set the data folder to Custom → {root} (copy an existing memcards/ there first; ...)`), moved out of `android_ps2.apply` into the new module so it shows whether or not Syncthing shares PS2. `android_ps2.apply` no longer prints it (its `ls -A` check goes too).

## Task 1: pure functions (`src/sync_roms/android_emulators.py`) + tests

Create the module with, at least:
- `EMULATORS`: the table above as data (name, packages, file path template using `{volume}`, section, keys, bool words, token location).
- `ini_get(text, section, key)` and `ini_set(text, section, values: dict)` — section names matched exactly; key lines matched as `^\s*Key\s*=`; obeying the line-end and placement constraints above. Plus helpers to build `applied.Entry` lists for one emulator from (current text, current token text for PPSSPP, settings), following "What to write".
- `ra_token(user, password)` doing the login2 request, returning the token or None (warning once as specified); tests mock `urllib.request.urlopen`.

Tests in `tests/test_android_emulators.py`: ini_set keeps other lines/CRLF, adds a missing key at the end of its section and a missing section at the end; each ra_mode mapping per emulator (including Manual leaving keys alone, ARMSX2 never getting enabled/hardcore); login entry unchanged when user matches (case-insensitive) and token present; changed when token empty or user differs; no login entry without password; ra_token success, `Success: false`, and URLError.

## Task 2: the adb part + wiring + reminders

- `android_emulators.apply(serial, target, dry_run, failed)`: for each installed emulator, the existence checks, pull its file(s) into a temp dir, build entries, `applied.show(entries, dry_run)`, the reminders, and on real runs with changes: the stop step, fetch the token if a login entry changed (once per run), write the file(s) locally (PPSSPP's `.dat` with no newline) and `adb.push`. `mkdir -p` the folder first for ARMSX2.
- Call it from `android_settings.apply` right after `android_ps2.apply(...)` in both the dry-run and real paths.
- Remove the data-folder reminder (and its `ls -A` check) from `android_ps2.apply`; adjust `tests/test_android_ps2.py`.
- Tests in `tests/test_android_emulators.py` with a fake `adb.shell`/`pull`/`push` (see `tests/test_android_ps2.py` for the style): not installed → nothing; PPSSPP without `ppsspp.ini` → reminder, nothing pushed; Flycast without `emu.cfg` → note; dry run pushes nothing, stops nothing, makes no request; running emulator with `--yes` → warned and skipped; real run writes the expected file text and the `.dat` without newline; token fetched once for several emulators; ARMSX2 reminder shows without Syncthing when `PCSX2-Android.ini` is missing.

## Task 3: docs

- `src/sync_roms/data/setup-guide.html`, the `emulators` section: drop the rows now set by config apply (PPSSPP's RetroAchievements and Hardcore rows, all Flycast rows, all Dolphin rows, ARMSX2's three RetroAchievements rows). Keep PPSSPP's Memory Stick row and ARMSX2's data folder row, each with a note that config apply reminds you while it isn't set and writes the RetroAchievements settings once it is. Keep the WatermelonDS rows. Change the lede to say config apply sets RetroArch's, PPSSPP's, Flycast's, Dolphin's and ARMSX2's RetroAchievements settings from `ra_*`. Leave the `proxy: true` flags. Run `uv run python -m unittest tests.test_setup_guide`.
- `CLAUDE.md`: in the `config apply` paragraph (search "`android_ps2.py` (when `syncthing_server` has a `ps2` id"), describe `android_emulators.py` concisely (what it writes per emulator, the token fetch, the stop question, the two folder reminders), and drop "reminds to set ARMSX2's data folder ..." from the `android_ps2.py` part.
- `README.md`: in the `config apply` sentence, add the emulators' RetroAchievements settings and the reminders; drop the ARMSX2 data-folder reminder from the Syncthing PS2 clause. Run `uv run python -m unittest tests.test_readme`.
