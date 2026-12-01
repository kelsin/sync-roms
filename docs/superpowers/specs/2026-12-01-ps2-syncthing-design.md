# PS2 saves over Syncthing on Android

## Why

Share PS2 (ARMSX2) memory card saves across the user's Android handhelds with the same Syncthing server that already
syncs RetroArch saves and states, so a PS2 game picks up where it was left on any device.

## Goals

- `sync` creates empty `PSP/` and `PS2/` folders at the root of Android `esde` cards that lack them.
- `config apply CARD` on an Android device that plays PS2, with Syncthing on, sets ARMSX2 up for synced saves and
  shares `/storage/<SD volume>/PS2/memcards` with the server as a third Syncthing folder (`ps2`).

## Non-goals

- GameCube (Dolphin keeps its data in `Android/data`, which Syncthing-Fork can't reach on Android 11+).
- A merged "add only" saves collection.
- Converting an existing ARMSX2 file memory card to a folder card.
- Steam Deck, spruce and every non-Android platform.

## Anti-goals

- Never overwrite or delete a memory card or save on a device.
- Never break the existing `saves`/`states` setup: a missing `ps2` folder id changes nothing for it.

## Facts this rests on (ARMSX2 source)

- The GitHub build (what Obtainium installs) has a Custom data folder: with All files access it puts memcards, saves
  and configs under a picked shared-storage path. The choice is in ARMSX2's private prefs (`systemDir`); no intent sets
  it, so the user picks it on the device.
- Memory cards live in `<data root>/memcards/` (`Pcsx2Config.cpp`), slot 1 named `mcd001.ps2`.
- A card path that is a directory is a folder card (`MemoryCardFile.cpp`). ARMSX2's own "new folder card" makes the
  directory plus an empty `_pcsx2_superblock` (`FileMcd_CreateNewCard`), which reads the same as no superblock: an
  unformatted card that the first game to save formats. A folder card shows each game only its own saves.
- `_pcsx2_superblock` is the card's header (block 0: the format marker and layout); every device sharing the card
  shares it through Syncthing, so the card should be formatted on one device and synced before saving on another.

## Approaches

1. **Chosen:** Syncthing for PS2 (ARMSX2's data root on the SD card, folder card, `memcards/` shared), like the
   RetroArch folders. Live, newest-wins sync per save folder.
2. sync-roms over adb, merging saves add-only: works for GC too, but not live, and a save already on a device never
   updates. Dropped with GC.
3. ARMSX2 per-game cards: set by hand per game; folder cards already give each game its own view. Dropped.

## Design

### Settings

`syncthing_server.folders` takes an optional `"ps2"` id. `spruce_syncthing.server()` keeps requiring `saves` and
`states` only; a missing or empty `ps2` means no PS2 folder anywhere, with no warning. Its label and its path under
the SD volume (`PS2/memcards`) are repo data (`syncthing.json`).

### Sync: `PSP/` and `PS2/` on Android cards

`prepare_dirs` also lists and creates `PSP` and `PS2` at the card root for the `esde` layout when the card's platform
is Android (not `windows-pc`) and the card isn't a guest card. Shown in its folder list, "Would create" on a dry run.
Where the list of folders comes from (a `layouts.json` key or code) is the builder's call; it must stay covered by the
layout-shape tests.

### `config apply` on Android

Runs when Syncthing is on, the device's systems include `ps2`, and `syncthing_server` has a `ps2` id:

1. The card's volume is the one `config apply` already resolves for the device (`android.resolve`: the card's
   `android_volume`, else the SD card holding its `ROMs/`).
2. ARMSX2 (package id from its APK/Obtainium entry) installed: give it All files access the way `android_access.py`
   does for RAOfflineProxy. Missing: wait with `android.wait_for` like the other apps (`s` skips).
3. `PS2/memcards/mcd001.ps2`: absent → create the empty folder (nothing inside: ARMSX2 or a synced superblock
   formats it); a folder → leave it; a file → warn that it is a file card and how to make a
   folder card in ARMSX2's Memory Cards screen, and still add the Syncthing folder.
4. Add the `ps2` Syncthing folder at `/storage/<id>/PS2/memcards` shared with the server, through the existing REST
   plan (`android_syncthing.plan`), with the same folder settings as `saves`/`states`. Existing folders untouched.
5. Print a reminder to set ARMSX2's data folder to Custom → the SD card's `PS2` (and to copy existing memcards there
   first), since sync-roms can't set or read it.

`--dry-run` lists each step. Devices that already run Syncthing get the new folder by running `config apply` again.

### Server (user, by hand)

Create a folder (e.g. `ps2-memcards`) with the same versioning as the saves folders, share it with the Android
devices, put its id in `syncthing_server.folders.ps2`. Documented in the README's Syncthing section.

## Left to the builder

- Where the PSP/PS2 folder list lives, and the ARMSX2 package id source.
- CLAUDE.md and README updates for the new setting key, folders and steps.
