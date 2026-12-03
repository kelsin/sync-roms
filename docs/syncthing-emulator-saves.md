# Syncthing for PPSSPP, WatermelonDS and Azahar saves

What it takes to share these three Android emulators' saves over Syncthing, the way `PS2/memcards` is shared for
ARMSX2 today. Android only: SteamOS and spruceOS come later (see the end).

## How PS2 works today (the pattern to copy)

| Piece | Where | What it does |
|---|---|---|
| Folder path | `syncthing.json` `android.folders.ps2` | `{"path": "PS2/memcards", "label": "PS2 memory cards"}`, relative to `/storage/<volume>` |
| Folder id | `settings.json` `syncthing_server.folders.ps2` | Optional; read and validated by `spruce_syncthing.server()`, returned as `srv["ps2"]` |
| Device prep | `android_ps2.apply` | Skips unless the id is set and the card's device plays `ps2`; waits for the app; gives it All files access; makes the folder card; returns the folder path or `None` |
| Sharing | `android_syncthing._folder_part(ps2=)` | Appends `("ps2", id, label)` to `srv["folders"]` and the path to `paths`; `plan()` adds the folder through the REST API |
| Wiring | `android_settings.py:568`, `:583` | Calls `android_ps2.apply` before `android_syncthing.apply` (dry run and real run) |
| Server | by hand | Make the folder on the server (simple versioning, keep 5), share it with the devices, accept it |

Each folder gets `ignorePerms`, `maxConflicts: 0` and simple versioning (`syncthing.json` `folder`): the newest copy
wins, and the server keeps the last five versions.

## Step 0: make the extra folders generic

Do this before adding any emulator. PS2 behaviour must stay the same, with its tests passing unchanged.

1. **`syncthing.json`**: `android.folders` becomes the list of every extra Android folder, keyed by role (`ps2`,
   then the new ones). Each has `path`, `label` and the `systems` that turn it on (`ps2`: `["ps2"]`).
2. **`spruce_syncthing.server()`**: instead of reading only `folders.ps2`, read every role in `android.folders` and
   return `"extra": {role: folder id}`, warning about a bad one by role, as `ps2` warns now. Keep `srv["ps2"]` until
   callers move over, or rename it in one go.
3. **`android_syncthing._folder_part` / `apply`**: take `extra={role: path}` instead of `ps2=path`, append one folder
   per role that has both an id and a path.
4. **`android_ps2.plays_ps2`** becomes a shared `plays(card_name, systems)` (a `full` card plays everything).
5. **`android_settings.py`**: collect `{role: path}` from each emulator's prep function, then pass it to
   `android_syncthing.apply`.
6. **Docs**: `wiki/Commands.md` (the `syncthing_server` paragraph lists the new optional ids), `CLAUDE.md`
   (`syncthing.json` and the Android `config apply` line).

## PPSSPP (PSP): ready to build

**Package**: `org.ppsspp.ppssppgold`, else `org.ppsspp.ppsspp` (as `android_emulators.py` does).
**Data**: `<SD>/PSP/` once the Memory Stick folder is set to the SD card's root (the setup guide and
`config apply` already ask for that).

**Folders**: two, not the whole `PSP/` folder, which also holds `SYSTEM/ppsspp.ini` (this device's own settings,
controls and RetroAchievements token), textures and cheats.

| Role | Path | Holds |
|---|---|---|
| `psp_saves` | `PSP/SAVEDATA` | one folder per save id (`PARAM.SFO`, `DATA.BIN`, ...) |
| `psp_states` | `PSP/PPSSPP_STATE` | `<disc id>_<version>_<slot>.ppst` and `.jpg` |

**`android_ppsspp.apply`** (new, like `android_ps2.apply`):
1. Skip unless `psp_saves`/`psp_states` ids are set and the device plays `psp`.
2. Skip unless one of the packages is installed (`android.wait_for` on a real run).
3. Skip with the existing Memory Stick reminder unless `PSP/SYSTEM/ppsspp.ini` exists. Without that file PPSSPP
   isn't using the card yet, and the shared folders would fill a place it never reads.
4. `mkdir -p` both folders; return their paths.

No All files access step: PPSSPP already has access to the folder it was pointed at.

**Why it works**: the SAVEDATA format is the same in every PPSSPP build (it is the PSP's own). States load across
devices with the same PPSSPP version; older states can fail on a much newer build, which the in-game save still
covers.

**Tests**: copy `tests/test_android_ps2.py` (skips, missing app, missing `ppsspp.ini`, dry run) and the
`test_ps2_folder_*` cases in `tests/test_android_syncthing.py`.

## Azahar (3DS): build after one device check

**Package**: `org.azahar_emu.azahar`. **Data**: `<SD>/3DS/` (the user folder, from the setup guide).

**Folders**:

| Role | Path | Holds |
|---|---|---|
| `3ds_saves` | `3DS/sdmc/Nintendo 3DS/<id0>/<id1>/title/00040000` | `<low title id>/data/` per game |
| `3ds_states` | `3DS/states` | `<title id>.<slot>.cst` |

The save path contains `<id0>/<id1>`, which `azahar.py:49` already treats as possibly different per device. That's
fine for Syncthing: the folder id is shared but each device has its own path, so `android_azahar.apply` reads the
device's own `<id0>/<id1>` (as `azahar.place` does) and gives that path. Rules:
- no id folders yet: skip with "open Azahar once, then run config apply again";
- more than one pair: warn and skip (don't guess).

The folder sits at `title/00040000` (games), not `title/`, so installed updates (`0004000e`) and DLC (`0004008c`),
which every device installs itself from `3DS/Install/`, are never synced. Add the ignore pattern `/*/content`
so a game installed as a CIA doesn't sync its whole content.

**Device check first**:
- On two devices, list `3DS/sdmc/Nintendo 3DS/` and note the id folders (expected: all zeros on both, unless
  system files were imported).
- Find out whether any game we play keeps its save in `extdata/` rather than `title/.../data/`. If so, a third
  folder `3ds_extdata` (`.../<id0>/<id1>/extdata/00000000`) is needed. `saves stash` doesn't cover extdata either
  today.

**New code this needs**: ignore patterns. `android_syncthing.plan` only sets folder config. Add an optional
`ignores` list per folder in `syncthing.json` and send it with `POST /rest/db/ignores?folder=<id>` after adding the
folder, only when it differs from `GET /rest/db/ignores`. WatermelonDS needs the same thing (below). Use the same
patterns on the server's copy.

## WatermelonDS (DS): build after one device check

**Package**: `me.magnum.melondualds`. **Data**: `<SD>/NDS/` (the data folder, from the setup guide).

`saves_emulators/watermelonds.py` reads saves and states straight in `NDS/` (`<ROM stem>.sav`,
`<ROM stem>.ml<n>`), next to WatermelonDS's settings and BIOS. Two ways to share it:

1. **Saves in a subfolder** (better): if WatermelonDS can put saves and states in their own folder (melonDS has a
   save-path setting), point it at `NDS/saves` and share that folder whole. Then `saves_emulators/watermelonds.py`
   needs the new path, or should look in both.
2. **Share `NDS/` with ignore patterns** (otherwise): `!/*.sav`, `!/*.ml[0-9]`, `*`, sent like Azahar's. Needs the
   ignore support above.

| Role | Path |
|---|---|
| `nds` | `NDS/saves` (option 1) or `NDS` (option 2) |

**`android_watermelonds.apply`**: skip unless the id is set and the device plays `nds`; wait for the app; skip with
"set WatermelonDS's data folder to the SD card's NDS folder" unless the folder holds its settings file (find its
name in the device check); `mkdir -p` the folder; return its path.

**Device check first**:
- Does WatermelonDS have a save-folder setting, and does it also move states?
- What files does `NDS/` hold after a few games (settings file name, BIOS, anything else written next to saves)?

**Cross-device note**: saves are named after the ROM, and every card gets the same ROM names from storage, so they
match. DS on spruceOS uses a different emulator, so this only syncs between Android devices (and SteamOS later).

## Server side (per new folder)

Same as `ps2`: create the folder with simple versioning keeping 5, share it with every Android device, run
`config apply` on each, accept the folder. Folder ids suggested in the wiki: `psp-saves`, `psp-states`,
`3ds-saves`, `3ds-states`, `nds-saves`.

## Order of work

1. Step 0 (generic extra folders): refactor only, PS2 tests unchanged.
2. PPSSPP: no blockers.
3. Ignore-pattern support in `android_syncthing`.
4. Azahar, after its device check.
5. WatermelonDS, after its device check (skip step 3's use here if option 1 works).

## Later: SteamOS and spruceOS

- **SteamOS** (`steamos_syncthing.apply`): doesn't share PS2 yet either. EmuDeck's PPSSPP, melonDS and Azahar
  flatpaks keep their saves under `~/.var/app/<id>/`; the exact folders need checking on the Deck. PPSSPP's SAVEDATA
  and DS `.sav` files are the same format there. Azahar's would need the Deck's own `<id0>/<id1>`, the same
  per-device path rule.
- **spruceOS**: PSP runs standalone PPSSPP on some devices; where it keeps SAVEDATA on the card needs checking
  before `spruce_syncthing` can share it. DS (DraStic) saves aren't melonDS's format.
