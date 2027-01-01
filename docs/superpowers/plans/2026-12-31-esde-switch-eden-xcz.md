# ES-DE custom systems on Android (Eden Nightly and `.xcz` for Switch)

**Goal:** after `config apply` on an Android device, ES-DE lists `.xcz` and `.nsz` Switch games and launches them in Eden Nightly.

**Why:** ES-DE 3.5.0's Android `es_systems.xml` gives `switch` only `.nca .nro .nso .nsp .xci`, and its default emulator is `Eden (Standalone)`, the stable app that sync-roms replaces with Nightly. Its bundled find rules already know `EDEN-NIGHTLY`, so no find rule is needed. Eden loads `.xcz` and `.nsz`. ES-DE reads `ES-DE/custom_systems/es_systems.xml` first and skips a bundled `<system>` whose `<name>` was already loaded (`SystemData::loadConfig`), so a custom `switch` replaces the bundled one whole. A custom file that doesn't parse, or has no `<systemList>`, stops ES-DE loading ANY system: never write a file that doesn't parse.

## Global Constraints

- Data, in `src/sync_roms/data/esde-emulators.json`: `android` gains `"switch": "Eden Nightly (Standalone)"`; new key `systems`, `{ES-DE system name: {"fullname", "extension", "commands": {label: command}, "platform", "theme"}}`, with `switch` exactly:
  - fullname `Nintendo Switch`, platform `switch`, theme `switch`
  - extension `.nca .NCA .nro .NRO .nso .NSO .nsp .NSP .nsz .NSZ .xci .XCI .xcz .XCZ`
  - commands, in this order:
    - `Eden (Standalone)`: `%EMULATOR_EDEN% %ACTION%=android.nfc.action.TECH_DISCOVERED %DATA%=%ROMPROVIDER%`
    - `Eden Nightly (Standalone)`: `%EMULATOR_EDEN-NIGHTLY% %ACTION%=android.nfc.action.TECH_DISCOVERED %DATA%=%ROMPROVIDER%`
    - `Kenji-NX (Standalone)`: `%EMULATOR_KENJI-NX% %ACTION%=org.kenjinx.android.LAUNCH_GAME %EXTRA_bootPath%=%ROMSAF%`
    - `Skyline (Standalone)`: `%EMULATOR_SKYLINE% %ACTION%=android.intent.action.VIEW %DATA%=%ROMPROVIDER%`
  - Extend the file's `note` to say why `systems` exists (a copy of ES-DE 3.5.0's entry with extensions added; it replaces the bundled one, so it must be kept in step with ES-DE's).
- Remote file: `/storage/<volume>/ES-DE/custom_systems/es_systems.xml`, handled only when `/storage/<volume>/ES-DE` is a directory. Mirror the existing find-rules code in `src/sync_roms/android_settings.py` (`FIND_RULES`, `find_rules_entries`, `find_rules_apply`, `_pull_find_rules`, `_find_rules_part`, `_write_esde`); share helpers with it where that makes less code.
- Text in, text out; everything else in the user's file is kept byte for byte (other systems, comments, `<loadExclusive/>`, CRLF).
  - Missing or blank: made as `<?xml version="1.0"?>\n<systemList>\n` + blocks + `</systemList>\n`.
  - A `<system>` whose `<name>` is exactly ours is replaced whole; one not there is added before the last `</systemList>`. The match must never span from one `<system>` into the next, and must ignore a `<system>` inside an XML comment.
  - Text that is there but doesn't parse as XML or has no `<systemList>` element: warn naming the remote path and skip, no write. `<loadExclusive/>` sits beside `<systemList>` at the top level in ES-DE's format, so a file with both is valid for ES-DE though not for a strict single-root parser: accept it.
- Block format as in ES-DE's own file (4-space indents, values XML-escaped): `<system>`, `<name>`, `<fullname>`, `<path>%ROMPATH%/<name></path>`, `<extension>`, one `<command label="...">` per command, `<platform>`, `<theme>`.
- One `applied.Entry` per system: `where` `ES-DE/custom_systems/es_systems.xml`, `key` the system name, `new` the wanted extension list, `secret` False. `old`: None when missing; equal to `new` only when every field and command (label, text, order) is as wanted, whitespace around values ignored; the old extension list when that differs; else `<old extension list> (other settings differ)`.
- Written in the existing ES-DE restart: one question, one force-stop, re-pulled after the stop, pushed only when changed, `report.unchanged` counted as find rules do. It runs when any gamelist, find-rules or systems entry changed; a find-rules file that can't be used must not stop the systems file, nor the reverse. Dry runs list it and write nothing.
- Android only: `steamos_settings.py` untouched. Python 3.12. Match the module's style; minimum code.

## Task 1: custom systems in `config apply`

Files: `src/sync_roms/data/esde-emulators.json`, `src/sync_roms/android_settings.py`, `tests/test_android_settings.py`, `wiki/Commands.md`, `CLAUDE.md`.

- Write the tests first, next to the find-rules ones: pure functions (missing, blank, insert keeping others and comments, replace without touching neighbouring systems, commented-out `switch` left alone, CRLF, already right, extensions right but a command different, unparsable and no-`systemList` text, `<loadExclusive/>` accepted), and `Apply` (both custom files written in one restart; already right means no restart; no `ES-DE/`; declined; dry run; bad systems file skipped while find rules are still written). Update existing find-rules tests whose push counts change, and `EsdeEmulatorsData.test_shape` (among others: each `android` label of a system in `systems` is one of its commands).
- Docs: `wiki/Commands.md`, where it describes the ES-DE find rules, and `CLAUDE.md`'s `esde-emulators.json` bullet, briefly, in the same style.
- Run `uv run python tools/run_tests.py < /dev/null` (already parallel), then make one commit: `feat(android): list xcz and nsz switch games in ES-DE and launch them in Eden Nightly`, including this plan file, ending with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`. Don't push.
