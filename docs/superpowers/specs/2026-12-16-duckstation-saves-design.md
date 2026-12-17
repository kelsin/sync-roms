# DuckStation and M64Plus FZ saves: `saves stash` / `apply` and Syncthing

## Intent

PS1 on Android now runs in standalone DuckStation (`com.github.stenzek.duckstation`). Its saves can't be synced with
Syncthing: the app has no storage permission and can only write in its own `Android/data` folder, which Syncthing-Fork
can't read on Android 11 and later. Its settings are in private storage that adb can't reach, so `config apply` can't
set RetroAchievements either. adb can read and write the `Android/data` folder, so DuckStation saves move between
devices through `saves stash` and `saves apply`, like the other standalone emulators.

## Approaches

- **A module in `saves_emulators/` (picked).** It uses the existing stash/apply flow over adb, with a new module.
- Mirroring DuckStation's folder into a folder Syncthing shares on each `config apply`. Rejected: it only syncs when
  `config apply` runs, and two-way copies without Syncthing's conflict handling could lose saves.
- Sharing saves with spruce's SwanStation (`.srm` is the same raw 128 KB card). Left for later: it needs renaming
  between `<title>_1.mcd` and `<rom>.srm` and a cross-emulator apply.

## Design

- `saves_emulators/duckstation.py`: `ID` `duckstation`, `NAME` `DuckStation`, `PACKAGE`
  `com.github.stenzek.duckstation`, `SYSTEMS` `("psx",)`. `root(volume)` returns
  `/storage/emulated/0/Android/data/com.github.stenzek.duckstation/files`. `PULL` is `("memcards", "savestates")`.
  It is registered in `EMULATORS`.
- Saves: `memcards/<name>_<slot>.mcd`, grouped by `<name>`. DuckStation's default card type names a card after the
  game's title (or the file title when the game isn't in its database). Another card type names it after the serial.
  A name that looks like a serial (`SCUS-94163`) becomes the game's id. Any other name is used as both `stem` and
  `title`, so the stem matches a ROM file first and then the title. Shared cards (`shared_card_<n>.mcd`) hold many
  games and are never stashed, like ARMSX2's whole card files.
- States: `savestates/<serial>_<slot>.sav` and `<serial>_resume.sav`, grouped by serial, which becomes the id.
- `psx` joins the Redump serial lists (`serials.SYSTEMS` and `saves_match.SERIAL_SYSTEMS`). Then serial-named states
  and cards are named after their storage ROM and land with the title-named card. `saves serials` fetches the PS1
  list too. The hint names PS1.
- `place` returns `rel` unchanged: every DuckStation device uses the same folders and names.
- Docs: a DuckStation section in `wiki/Emulator-saves.md` (dropping it from "Not looked at yet"), and `serials.json`
  listing `psx` in CLAUDE.md's storage table.
- Tests: `tests/test_saves_emulators.py` covers the scan (title card, serial card, slot 2, shared card skipped,
  states with `resume`), and the serial list covers `psx`.

## N64: M64Plus FZ Pro (`org.mupen64plusae.v3.fzurita.pro`)

M64Plus FZ runs a game from its private `files/GameData/`. When its game data storage is "external", it copies the
game's folder in from a folder the user picked with Android's folder picker when the game starts, and back out when the
game exits ([CoreService.java](https://github.com/mupen64plus-ae/mupen64plus-ae/blob/master/app/src/main/java/paulscode/android/mupen64plusae/jni/CoreService.java)).
That folder is ordinary storage, so Syncthing-Fork can share it, like ARMSX2's `PS2/memcards`. The folder is
`<picked>/GameData/<header name> <country> <ROM md5>/` with `UserSaves/`, `SlotSaves/`, `AutoSaves/` and the SRAM
folder, plus loose files named after the game. The name comes from the ROM, so it is the same on every device with
the same ROM file. Saves sync between Android devices only: spruce's RetroArch core uses other names (the
`syncthing.json` note already says N64 doesn't sync with spruce).

- **Picked folder:** the card's `N64/` folder (already made by `android.CARD_DIRS`). The app's settings are private, so
  the user picks it once in M64Plus FZ, and `config apply` reminds them until `N64/GameData/` holds a game folder,
  like the ARMSX2 data folder reminder. Sync and `config apply` never write inside `N64/GameData` (apart from making
  the folder), so the app and Syncthing own its contents.
- **Syncthing:** `syncthing_server` takes an optional `n64` folder id, like `ps2`. With it, a card whose device plays
  `n64` (or a `full` card) and M64Plus FZ installed, `config apply` makes `/storage/<volume>/N64/GameData` and has the
  Syncthing-Fork step share it with the server. The label comes from `syncthing.json` (`android.folders.n64`,
  `N64/GameData`, `n64-gamedata`). The wiki and CLAUDE.md describe the new id.
- **Stash/apply:** `saves_emulators/m64plus.py`, `ID` `m64plus`, `NAME` `M64Plus FZ`, `SYSTEMS` `("n64",)`, root
  `/storage/<volume>/N64`, `PULL` `("GameData",)`, one `Found` per game folder:
  - saves: every file in `SramData/` and `UserSaves/`;
  - states: every file in `SlotSaves/`, and the newest `AutoSaves/<stamp>.v2.sav` with its `.complete` marker (the
    app resumes from it; it keeps only a few and deletes the rest);
  - not stashed: `CoreConfig/` (the app writes it per device) and older autosaves;
  - title: the stem of the first file in `SramData/` or `UserSaves/`, which the app names after the ROM's GoodName
    (`Legend of Zelda, The - Ocarina of Time (U) (V1.2) [!]`), so the title before ` (` matches a storage ROM; else
    the header name from the folder name. The folder's MD5 is the id (storage keeps no hash of the ROM inside a zip,
    so it only names a game no title matches);
  - `place` returns `rel`: the same ROM gives the same folder name on every device.
- **Checked on the Nova (2026-12-16):** after picking the SD card's `N64` folder and saving in Ocarina of Time, the
  card holds `N64/GameData/THE LEGEND OF ZELDA (U) 57A9719AD547C516342E1A15D5C28C3D/` with
  `SramData/Legend of Zelda, The - Ocarina of Time (U) (V1.2) [!].sra` (32 KB), two `AutoSaves/<stamp>.v2.sav` files
  each with an empty `.complete` marker, empty `SlotSaves/` and `UserSaves/`, and `CoreConfig/mupen64plus.cfg`. The
  header name alone (`THE LEGEND OF ZELDA`) doesn't match the storage ROM's title, but the SRAM file's name does.
- **Syncthing shares all of `N64/GameData`**, `CoreConfig/` and autosaves included. The app rewrites `CoreConfig/` when
  a game starts, and syncing autosaves lets another device resume where this one stopped. No ignore patterns.

## Non-goals

No Syncthing and no RetroAchievements for DuckStation (both impossible, see Intent). No apply onto RetroArch/SwanStation.
No N64 save sharing with spruce or RetroArch.

## Left to the builder

The exact serial pattern: PS1 serials look like `SCUS-94163`, `SLES-00972` or `SLPS-01234`, four letters, a dash and
five digits.
