# PSP, 3DS and NDS saves over Syncthing (Android)

## Intent

Share PPSSPP's, Azahar's and WatermelonDS's saves and states between Android devices through the Syncthing server, the way
PS2 memory cards and N64 game data already are. The user has already created the five server folders and put their ids in
`settings.json`'s `syncthing_server.folders`: `psp-saves`, `psp-states`, `3ds-saves`, `3ds-states`, `nds`.

## Goals

- `config apply` on an Android device shares, with the server, each of these folders whose id is set, when the device
  plays the system (or the card is `full`) and the emulator is installed:

  | Key | Device path (`/storage/<volume>/...`) | Emulator (packages) | Systems |
  |---|---|---|---|
  | `psp-saves` | `PSP/SAVEDATA` | PPSSPP (`org.ppsspp.ppssppgold`, `org.ppsspp.ppsspp`) | `psp` |
  | `psp-states` | `PSP/PPSSPP_STATE` | PPSSPP | `psp` |
  | `3ds-saves` | `3DS/sdmc/Nintendo 3DS` | Azahar (`org.azahar_emu.azahar`) | `3ds`, `n3ds` |
  | `3ds-states` | `3DS/states` | Azahar | `3ds`, `n3ds` |
  | `nds` | `NDS` | WatermelonDS (`me.magnum.melondualds`) | `nds` |

- The folder is made (`mkdir -p`) when missing; the Syncthing-Fork step adds it with the same settings as the other
  folders (label, ignore permissions, no conflicts, simple versioning keeping 5). Device labels are the keys.
- `3ds-saves` gets Syncthing ignore patterns `/*/*/title/0004000e` (updates) and `/*/*/title/0004008c` (DLC): every device
  installs those from storage's CIAs, so only saves and extdata travel. Patterns are merged into the folder's ignores
  (missing ones added, the device's own kept), written through `POST /rest/db/ignores?folder=<id>` only when one is missing.

## Non-goals

- spruce, EmuDeck and other layouts (DraStic's `.dsv` saves aren't melonDS's `.sav`; spruce's PPSSPP lives elsewhere).
- Waiting for an emulator's install: a missing emulator is a dim note and a skipped report line, as with M64Plus FZ.
- Rewriting `android_ps2.py` / `android_n64.py`.

## Anti-goals

- Never share `PSP/` or `3DS/` whole: `PSP/SYSTEM/ppsspp.ini` is per-device and both hold the add-ons sync copies.
- Never replace a device's own Syncthing ignore lines.

## Approaches

1. **Table-driven new folders, generic plumbing (picked).** One new module lists the five folders; `spruce_syncthing.server()`
   and `android_syncthing` read every optional Android folder id from `syncthing.json`'s `android.folders` instead of
   hard-coded `ps2`/`n64` branches; ps2 and n64 feed the same dict. Small, no copy-paste, PS2's folder-card logic untouched.
2. Copy the N64 module three times: least change to existing code, five near-copies of the same plumbing.
3. Fold ps2 and n64 into the table too: cleanest end state, but rewrites working code that needs hooks (ARMSX2's folder card
   and install wait).

## Design

- `data/syncthing.json` `android.folders` gains the five entries (`path`, `label`), `3ds-saves` also `ignore` (the two
  patterns).
- `spruce_syncthing.server()` sets `srv[key]` for every key of `android.folders` (ps2 and n64 included): the folder id, or
  None when absent or empty; a non-string warns `"folders.<key>" must be a folder id; ... isn't shared` and is None.
- New `android_save_folders.py`: `EMULATORS` (name, packages, systems, keys). `apply(serial, target, dry_run, failed)`
  returns `{key: device path}` of the folders to share; per emulator, skipped silently when none of its keys has an id or
  the device doesn't play its systems; a dim note and `report.skipped` when not installed; entries listed with
  `applied.show`; adb errors warned and counted in `failed`.
- `android_syncthing.apply(serial, dry_run, failed, folders=None, card_name=None)`: `folders` is `{key: path}` (ps2, n64 and
  the new ones); `_folder_part` appends each key whose id is set, with its label. `plan()` gains ignore handling: for each
  folder whose `android.folders` entry has `ignore`, an entry `folder <id> ignores` and, when a pattern is missing, a
  `POST /rest/db/ignores?folder=<id>` with the merged list (after the folder's PUT). `configure()` reads the current
  ignores of existing folders with `GET /rest/db/ignores?folder=<id>`.
- `android_settings`: a "PSP, 3DS and NDS saves" report step before "Standalone emulators", its dict merged with ps2/n64
  into the Syncthing-Fork call.
- Docs: `wiki/Commands.md` (`syncthing_server` and `config apply`), `wiki/Emulator-saves.md` if it mentions sharing, and
  CLAUDE.md's `syncthing.json`, `syncthing_server` and `config apply` lines.

## Left to the builder

Exact messages, entry names beyond those above, test layout (following `tests/test_android_n64.py` and
`tests/test_android_syncthing.py`).
