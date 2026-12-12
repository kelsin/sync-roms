# ES-DE custom find rules on Android (XenDroid+)

**Goal:** `config apply` on an Android device makes ES-DE launch XenDroid+ for `xbox360`.

**Why:** XenDroid+ is the fork `xendroid.compose.fork` (activity `xendroid.compose.EmulatorHostActivity`, same VIEW intent as XenDroid). ES-DE's Android `es_systems.xml` gives `xbox360` the command label `XenDroid (Standalone)` → `%EMULATOR_XENDROID% %DATA%=%ROMSAF%`, and its bundled `es_find_rules.xml` finds `XENDROID` only at `xendroid.compose/.EmulatorHostActivity`. `config apply` already sets xbox360's `<alternativeEmulator>` to `XenDroid (Standalone)` (`esde-emulators.json`). ES-DE loads `ES-DE/custom_systems/es_find_rules.xml` first, and a bundled `<emulator>` whose name the custom file already defined is skipped (`FindRules::loadFindRules` in ES-DE's `SystemData.cpp`), so a custom `XENDROID` entry listing the fork first, then the original, makes the existing label launch whichever is installed (androidpackage entries are tried in order).

## Global constraints

- Data lives in `src/sync_roms/data/esde-emulators.json`, new key `find_rules`: `{"XENDROID": ["xendroid.compose.fork/xendroid.compose.EmulatorHostActivity", "xendroid.compose/.EmulatorHostActivity"]}`. Update its `note` to also say why `find_rules` exists (ES-DE's bundled rules don't know some forks; the custom file's emulator entry replaces the bundled one, so it lists the original package too). Keep the existing `android` map unchanged.
- The remote file is `/storage/<volume>/ES-DE/custom_systems/es_find_rules.xml` (same `/storage/<volume>/ES-DE` root `_pull_gamelist` uses). The step runs only when `/storage/<volume>/ES-DE` is a directory on the device (`adb.is_dir`); otherwise nothing (ES-DE not set up yet).
- Edits are text in, text out, preserving everything else in the user's file (other `<emulator>` / `<core>` entries, comments, line ends: CRLF kept when the file uses it).
  - Missing or blank file → `<?xml version="1.0"?>\n<ruleList>\n` + our blocks + `</ruleList>\n`.
  - An existing `<emulator name="NAME">…</emulator>` block (regex, non-greedy, `re.S`, name matched exactly, either quote style) is replaced whole by ours; a name not there is inserted just before `</ruleList>`.
  - A non-blank file without `</ruleList>` is not a find-rules file: warn (`ui.warn`) naming the remote path and skip it (no write).
  - Block format (4-space indents like ES-DE's own file, entries XML-escaped):
    ```
        <emulator name="XENDROID">
            <rule type="androidpackage">
                <entry>xendroid.compose.fork/xendroid.compose.EmulatorHostActivity</entry>
                <entry>xendroid.compose/.EmulatorHostActivity</entry>
            </rule>
        </emulator>
    ```
- One `applied.Entry` per emulator: `where` = `"ES-DE/custom_systems/es_find_rules.xml"`, `key` = the emulator name, `old` = the existing block's `androidpackage` `<entry>` values joined with `", "` (None when there is no block), `new` = the wanted entries joined with `", "`, `secret` False. Unchanged when old == new (then no write).
- Writing happens inside the existing ES-DE restart flow in `android_settings.py` (`_write_esde`): one "ES-DE must restart…" question, one `am force-stop org.es_de.frontend`, write changed gamelists and the find-rules file (re-pulled after the stop, like gamelists; `mkdir -p` its folder before push), then the existing HOME restart in `finally`. `apply` calls that flow when any gamelist entry OR any find-rules entry changed. Declining the question writes neither (existing message stays).
- Dry run: the find-rules entries are shown with the ES-DE entries via `applied.show(..., True)`. Real run: `applied.show([entries], False)` after a successful push, like gamelists.
- Not for SteamOS/EmuDeck (`steamos_settings.py` untouched).
- Python 3.12 compatible; follow `android_settings.py`'s style (small pure functions: `find_rules_entries(text)`, `find_rules_apply(text)` or similar; adb parts in private helpers).
- Tests in `tests/test_android_settings.py` (it imports `helpers` first): pure-function tests (missing file, blank file, insert before `</ruleList>`, replace existing block keeping other emulators and comments, CRLF kept, already right → unchanged entry, not-a-ruleList → skipped) and `Apply` tests (ES-DE dir present + file missing → file pushed with both entries and ES-DE force-stopped then restarted, once; already right → no force-stop; ES-DE dir absent → no pull/push of the file; declined question → file not written; dry run → nothing pushed and output lists `XENDROID`). Note the `Apply` fixture's `self.dirs` doesn't hold `/storage/6AF3-53E9/ES-DE`, so existing tests must keep passing unchanged. Update `EsdeEmulatorsData.test_shape` for the new key (each value a non-empty list of `package/activity` strings, names uppercase).
- Docs: in `wiki/Commands.md`, where `config apply` over adb lists "RetroArch's and ES-DE's settings", add briefly that it also adds ES-DE find rules for emulator forks ES-DE doesn't know (XenDroid+ for Xbox 360) in `ES-DE/custom_systems/es_find_rules.xml`, keeping the file's other rules. In `CLAUDE.md`, extend the `esde-emulators.json` bullet with `find_rules` and what `config apply` does with it (one or two sentences, same style).
- Run `uv run python tools/run_tests.py` (stdin closed: `< /dev/null`) before reporting. Commit with a Conventional Commit, e.g. `feat(android): launch XenDroid+ for xbox360 through ES-DE custom find rules`, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Task 1: ES-DE custom find rules in `config apply`

Implement everything in Global constraints: data, pure functions, wiring into `apply`/`_write_esde`, tests, wiki and CLAUDE.md, full test run, one commit.

Files: `src/sync_roms/data/esde-emulators.json`, `src/sync_roms/android_settings.py`, `tests/test_android_settings.py`, `wiki/Commands.md`, `CLAUDE.md`.
