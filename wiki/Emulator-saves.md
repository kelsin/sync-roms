`sync-roms saves stash` copies a game's saves and states from a card into storage, `saves apply` puts them on another
card and `saves manage` lists, moves and deletes them. RetroArch (and Pickles on muOS) are covered on every layout; the
emulators below only on an Android card, over adb. `<SD>` is `/storage/<volume>`, the card's SD card; `<data>` is
`/storage/emulated/0/Android/data/<package>/files`.

## Where stashes are

```
saves/<user>/<system>/<game>/<card>/
    stash.json
    <stamp>/<emulator>/<the emulator's files, at their paths under its root>
```

- One stash per game per card. A game with saves in two emulators on one card is one stash, each emulator's files in
  its own `<emulator>/` folder; `apply` puts each back into that emulator only.
- A stash's files go to a new `<stamp>/` folder, then `stash.json` (which names the `<stamp>`), then the old `<stamp>/`
  is deleted. Readers trust only `stash.json`, so a failed stash leaves the earlier one whole. A restash within the
  same second takes the next second's stamp. A card folder holding files but no valid `stash.json` (one that can't
  be read, isn't valid, names a missing file or another system than its folder) is listed by `saves manage` by its
  folder, to delete; so are files above the card folders, by the folder holding them (deleting them never touches the
  stashes beside them).
- `<user>` is the login name or `--user NAME`; `<system>` the system id; `<card>` the card name (over adb, the SD
  card's volume name).
- `<game>` is the ROM's file name without extension, matched against storage's ROMs (never the card's, so every card
  names a game the same), by file name, header id, serial list, then the title read from the save compared with the
  ROMs' titles (the name before the first ` (`; both casefolded, NFKC, without ®, ™ and punctuation; of several, USA,
  then Europe, then sorted); else the title read from the save; else the id.
- `stash.json` keeps the storage ROM key the game matched as `rom` (RetroArch: the card's ROM, at its path under the
  system's ROM folder; ignored unless it is a safe path under the stash's system); the stash, apply and manage lists show a MAME or FBNeo set or a PICO-8 cart by its scraped
  name, others by `<game>`.
- Stashes are cached in `cache/saves/` by storage tag (a dry run of `apply` downloads the picked ones too, to compare
  them with the card). Ids read from ROM headers are cached in `cache/rom-ids.json` (per storage),
  Redump serial lists in `cache/serials/`.

## Matching a save to a ROM

| Emulator | Id in the save | Matched to a ROM by |
|---|---|---|
| WatermelonDS | the ROM's file name | the `nds` ROM of that name |
| Dolphin | GCI game code (`GFZE`) | the game id in each `gc` ROM's header (ISO, GCM, RVZ, WIA); Wii saves aren't stashed yet |
| Azahar | title id (`000400000F700100`) | the media id in each `3ds` and `n3ds` ROM's NCSD header (offset 0x108; `.3ds`, `.cci`, or a `.zip`'s first member) |
| PPSSPP | save id (`UCES00465`), state id (`UCUS98712`) | the disc serial in Redump's PSP list, then the ROM of that name; else `PARAM.SFO`'s `TITLE` compared with the `psp` ROMs' titles |
| ARMSX2 | serial (`SCUS-97258`) | the same, with Redump's PS2 list |
| DuckStation | serial (`SCUS-94163`), or the title a card is named after | the same, with Redump's PS1 list; a title card by the `psx` ROM of that name, else of that title |
| M64Plus FZ | the ROM's MD5 (`57A9719AD547C516342E1A15D5C28C3D`) | the ROM name in the save's file name (`Legend of Zelda, The - Ocarina of Time (U) (V1.2) [!]`) compared with the `n64` ROMs' titles, else the folder's header name |

PS1, PSP and PS2 ROMs are CHD, whose header can't be read without decoding it, so `sync-roms saves serials` downloads
Redump's lists into storage (`scrapes/psx/serials.json`, `scrapes/psp/serials.json`, `scrapes/ps2/serials.json`, `{serial: release name}`). A
serial is looked up as: its release in storage, else the same game's release of another region in storage (the Redump
name without its region and language parentheses), else the title in the save compared with the ROMs' titles, else
the title, else the id. Without a list in storage, `saves stash` says once per system to run `sync-roms saves serials`.

A title is compared with the ROMs' titles (a ROM name before its first ` (`) whole, then before its own first ` (` or
` [` tag. A ROM matched by any of these that is a disc of a multi-disc game whose playlist (`.m3u`) is in storage names
the game after the playlist, so a DuckStation card named after the set (`Final Fantasy VII (USA)`) and the states of
each disc (`SCUS-94163`, `SCUS-94164`) land in one stash.

## Supported emulators

### Dolphin (`org.dolphinemu.dolphinemu`, system `gc`)

- Root: `<data>/`. Saves only (Dolphin advises against states).
- Saves: `GC/<USA|EUR|JAP>/Card A/*.gci` (and `Card B/`), Dolphin's default GCI folder mode. File name
  `<maker>-<game code>-<file name>.gci`.
- GCI header: game code at 0 (4 bytes), maker at 4, file name at 8 (32 bytes). The comment offset at 0x3C (big-endian)
  points, after the 0x40-byte header, to two 32-byte strings: the game title, then a date line.
- Region folder on apply: the game code's last letter, `E` to `USA`, `P` to `EUR`, `J` to `JAP`.
- Not stashed: `GC/SRAM.raw` (console settings), `Wii/` system files, raw memory card files.

### PPSSPP (`org.ppsspp.ppssppgold`, system `psp`)

- Root: `<SD>/PSP/` (the Memory Stick folder set to the SD card's root).
- Saves: `SAVEDATA/<save id><suffix>/` folders (`PARAM.SFO`, `ICON0.PNG`, ...), each stashed whole. `PARAM.SFO`'s
  `TITLE` is the game's title, `SAVEDATA_DIRECTORY` the folder's name.
- States: `PPSSPP_STATE/<disc id>_<version>_<slot>.ppst` and its `.jpg` thumbnail.
- A game's save id (European, say) can differ from its disc id (American) for the same ROM; the serial lists join them.

### ARMSX2 (`com.armsx2`, system `ps2`)

- Root: `<SD>/PS2/` (the data folder set there).
- Saves: game folders of the slot 1 folder card, `memcards/mcd001.ps2/<B><region letter><serial><suffix>/` (for
  example `BASCUS-97258freqs/`), each stashed whole. `icon.sys` (magic `PS2D`, title at 0xC0 in full-width Shift-JIS)
  gives the save's title, which names the game only when no ROM matches. The card's `_pcsx2_superblock` is never
  stashed or replaced.
- States: `sstates/<serial> (<CRC>).<slot>.p2s`.
- Memory card files (`mcd002.ps2`, any card file) are never stashed or applied.

### Azahar (`org.azahar_emu.azahar`, systems `n3ds` and `3ds`)

- Root: `<SD>/3DS/`.
- Saves: `sdmc/Nintendo 3DS/<id0>/<id1>/title/<high>/<low>/data/`, stashed whole; `apply` puts it back under the
  device's own `<id0>/<id1>/`.
- States: `states/<title id>.<slot>.cst`.
- The save holds no title; the game's name comes from the ROM match.

### WatermelonDS (`me.magnum.melondualds`, system `nds`)

- Root: `<SD>/NDS/`.
- Saves `<ROM stem>.sav`, states `<ROM stem>.ml<slot>`. The stem is the ROM's file name without extension.

### DuckStation (`com.github.stenzek.duckstation`, system `psx`)

- Root: `<internal storage>/Android/data/com.github.stenzek.duckstation/files/` (the app's own data folder, on internal
  storage whatever the SD card).
- Saves: per-game memory cards `memcards/<serial or title>_<slot>.mcd`. A name that is a serial (`SCUS-94163`) names the
  game by Redump's PS1 list; any other name is the card's title. Shared cards (`shared_card_<n>.mcd`) are never stashed.
- States: `savestates/<serial>_<slot>.sav` and `<serial>_resume.sav`. Global slots (`savestate_<n>.sav`) are never
  stashed.

### M64Plus FZ (`org.mupen64plusae.v3.fzurita.pro`, system `n64`)

- Root: `<SD>/N64/`.
- A folder per game, `GameData/<header name> <country> <md5>/` (or just `<md5>`); the MD5 is the game's id.
- Saves: every file under `SramData/` and `UserSaves/`. The game's title is the first such file's name without its
  extension, else the header name from the folder.
- States: every file under `SlotSaves/`, plus the newest autosave in `AutoSaves/` (`<stamp>.v2.sav`, with its
  `<stamp>.v2.sav.complete` marker). Older autosaves and `CoreConfig/` are never stashed.

## Later emulators

Not supported yet. "Believed" is what is expected, not checked on a device.

| Emulator | Package | Believed |
|---|---|---|
| ARMSX3 (PS3) | `com.armsx3` | RPCS3-style `savedata/<id>/PARAM.SFO` |
| Eden (Switch) | `dev.eden.eden_emulator.nightly` | `nand/user/save/.../<title id>/`; needs a title id to name list ([blawar/titledb](https://github.com/blawar/titledb) `US.en.json`, about 90 MB, trimmed to `{title id: name}` in storage) |
| Vita3K (Vita) | `org.vita3k.emulator` | `ux0/user/00/savedata/<title id>/`, `sce_sys/param.sfo`; ROM names carry the id (`[PCSE00775]`) |
| SeedlessDS (DS) | `com.seedlessds.app` | likely as WatermelonDS (same author) |
| Cemu (Wii U) | `info.cemu.cemu` | `<data>/mlc01/usr/save/...`, `meta/meta.xml` holds the name |
| XenDroid (Xbox 360) | `xendroid.compose` | `<data>/compose/...`; save headers hold the title |
| hakuX (Xbox) | `com.rfandango.haku_x` | saves possibly inside a virtual HDD image: per-game saves may be impossible |
| gba-ds (GBA) | `io.github.kyannon.gbads` | likely `.sav` named after the ROM |
| PICO-8 | `io.wip.pico8` | `cdata/<id>.p8d.txt`, an id the cart picks |

Not planned: standalone Flycast and Redream (moving to RetroArch
Flycast), Yaba Sanshiro 2 Pro, DraStic, GameNative (Steam Cloud keeps its saves).
