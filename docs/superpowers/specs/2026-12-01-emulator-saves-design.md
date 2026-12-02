# Emulator saves in storage: `saves stash`, `saves apply`, `saves manage`

Status: **design written, awaiting the user's approval** (2026-12-01). Nothing built.
Earlier design of the commands: `2026-11-18-save-transfer-design.md`.

## Intent

Syncthing is hard to get working with standalone emulators (Dolphin above all), so game saves need another way
between Android handhelds. The `saves` commands become that way, per game and whatever Syncthing does:

- a **backup** of each game's saves kept in storage, off the device;
- a **view** of which saves exist, for which game, from which card;
- a way to **put** a game's saves from one card onto another.

## Goals

- `saves stash`, `saves apply` and `saves manage` work for the standalone Android emulators whose save layout has been
  checked on a real device: **Dolphin, PPSSPP, ARMSX2, Azahar, WatermelonDS**, next to RetroArch (and muOS Pickles)
  as today.
- Stashes live in **storage** at `saves/<user>/<system>/<game>/<card>/`, one per game per card, cached locally.
- Every row names its game readably: the ROM file name when matched, else a title read from the save, else its id.

## Non-goals

- The other standalone emulators (ARMSX3, M64Plus FZ Pro, Eden, Vita3K, SeedlessDS, Cemu, XenDroid, hakuX, gba-ds,
  PICO-8): a TODO, documented for later (see "Later emulators").
- File memory cards: ARMSX2's `mcd002.ps2` and any card file, Dolphin raw `.raw` cards. Never stashed or applied.
- Dolphin save states (Dolphin advises against them).
- Standalone emulators off Android (SteamOS, Windows): only the Android paths are covered.
- Syncthing changes; the setup guide changes (a separate small change, see "Follow-ups").
- Migration code for old local stashes.

## Anti-goals

- A stash that silently loses a game's saves: a stash is replaced only after its new copy is fully in storage.
- A save applied to the wrong emulator's folder.
- Deleting from storage without asking.

## Constraints

- Storage rules (CLAUDE.md): go through `s3.py`/`inventory.py`, work for a bucket and a folder, `s3.check_root()`
  before treating a missing file as absent, confirm deletes. Saves become the **one kind of personal data written to
  storage**: update CLAUDE.md's "Repo data and personal data are never read from or written to storage", its Storage
  table, and the README's data folder paragraph ("None of it is ever written to storage").
- Python 3.12+; tests import `isolate`; `tests/test_readme.py` keeps the README in step with the parsers.
- adb reaches `/storage/<volume>/...` and `/storage/emulated/0/Android/data/<package>/files/` (checked on the Nova,
  Android 14, for Dolphin) but not private app storage.

## Approaches

Where each emulator's knowledge lives:

- **A. One Python module per emulator (picked).** `saves_emulators/<name>.py`, listed in a registry as
  `spruce_fixes/` and `custom_themes/` are. Each emulator has real logic (Dolphin's GCI header and region folders,
  ARMSX2's `BA` + serial folder names, PPSSPP's `PARAM.SFO` and save id differing from its disc id, Azahar's title id
  path) that a data file can't express; each module is tested against real files from the Nova; a later emulator is
  one module and its test.
- **B. A data file plus title parsers.** `data/emulators.json` with path patterns and id regexes, shared walking code.
  Tidier while emulators look alike, but these five need special cases in the shared code, splitting the logic.

The user picked A.

## Decided

### Storage layout

```
saves/<user>/<system>/<game>/<card>/
    stash.json
    <stamp>/<emulator>/<the emulator's files, at their paths relative to its root>
```

- **Several emulators, one stash** (builder-check call): a game with saves in two emulators on one card (RetroArch's
  melonDS core and WatermelonDS) is still one stash per game per card, holding each emulator's files under its own
  `<emulator>/` folder, so stashing never drops another emulator's saves. Apply puts each emulator's files back into
  that emulator only, and skips (greyed, named) the emulators not set up on the target.
- **No half-replaced stash** (builder-check call): a stash's files sit in a `<stamp>/` folder (the stash time).
  A re-stash uploads into a new `<stamp>/`, then writes `stash.json` (which names its `<stamp>`), then deletes the
  old `<stamp>/`. A failure before `stash.json` leaves the earlier stash whole; readers trust only `stash.json`, and
  a later stash deletes any `<stamp>/` it doesn't name.

- `<user>`: the login name, as `site publish` (`getpass.getuser()`, `--user NAME` on the three commands, the
  `pages_site.valid_user` rule).
- `<system>`: the system id (`gc`, `psp`, `ps2`, `n3ds`/`3ds`, `nds`, ...), so same-named ROMs of two systems stay
  apart.
- `<game>`: the matched ROM's file name without extension; else the title read from the save; else the id (see
  "Naming a game"). Characters a folder name can't hold are replaced (builder's call how).
- `<card>`: the card name. Over adb it comes from the SD card's volume (`android.resolve`, the card's
  `android_volume`), e.g. POCKETNOVA. No device id is recorded.
- `stash.json`: `system`, `game`, `card`, `layout`, `stashed` (ISO time), `stamp`, `files` (each `emulator`: a
  module id such as `dolphin`, or `retroarch`; `core` for RetroArch; `kind`: `save` or `state`; its path relative to
  `<stamp>/<emulator>/`), plus whatever the emulator module needs to put files back (e.g. Dolphin's region).
  No `note`.
- RetroArch and muOS Pickles stashes move to the same layout (Pickles' `rel` stays in `stash.json`).
- **Local cache**: listing through `inventory.files("saves/<user>/")`, refreshed from storage itself for that prefix
  at the start of each `saves` command (a new `inventory.py` function, so a stash made on another machine shows
  without `cache update`; builder-check call); file contents downloaded into
  `cache/saves/` keyed by storage tag (`inventory.tag`), reused while the tag matches (builder's call how, on the
  lines of `cache/preview-cache/`). `~/.sync-roms/saves/` is no longer read.

### `saves stash [CARD]`

- Finds every game with saves or states: RetroArch as today, plus each registered emulator that is set up on the
  device (its package installed and its root folder present).
- **One screen**: the game list, nothing ticked, **sorted by Name by default** (its own `picker.Sort`; other lists
  keep `GAMES_SORT`). Columns as today plus Emulator. No file screen: every save and state of a picked game is
  stashed.
- **One stash per game per card**: the new files are uploaded under `<card>/`, then `stash.json`, then storage files
  under that `<card>/` that the new stash doesn't have are deleted (no question: this is the replace the user asked
  for). Other cards' stashes stay. A failed upload leaves the earlier stash in place.
- `--dry-run` lists what would be uploaded and replaced.

### `saves apply [CARD]`

Keeps today's flow (`saves._apply`):

- One row per game per card, from storage, **sorted by Name**. Columns: From, Stashed, Saves, Emulator, On card.
  No Note.
- One stash per game: two rows of one game are refused ("Pick one stash per game"), as today.
- Files that differ on the device are listed and asked about ("Overwrite them?"); identical ones are skipped.
- A stash goes back **only to its own emulator** (a WatermelonDS stash never into RetroArch's melonDS folder; the rule
  that already keeps Pickles and RetroArch stashes apart). A stash whose emulator isn't set up on the device is
  listed greyed out, "<emulator> not set up", and can't be picked.
- Each emulator is waited on until closed before anything is pushed (`android.wait_closed` with its package).
- Files go where that emulator keeps them (see "Emulators").

### `saves manage`

- Rows from storage, one per game per card, the same columns as apply, sorted by Name.
- Keys: `Enter files · m move · d delete · Esc done`. `w` label and `p` prune are removed.
- `m` (move to another system) stays for RetroArch stashes; refused for emulator stashes (their system is fixed).
- `d` deletes from storage, always asking first and naming what goes (`--yes` answers it, as today).

### Naming a game

ROMs are matched against **storage's** ROMs, never the card's, so a game gets the same `<game>` and system from every
card (builder-check call). Headers are read with ranged reads from storage and cached by storage tag.

1. **ROM match** → `<game>` is the ROM file name without extension, and the row shows `names.title` of that key
   (the file name, or the scraped name for MAME, FBNeo, PICO-8), like every game list.
2. Else the **title read from the save** (Dolphin's GCI comment, PPSSPP's `PARAM.SFO` `TITLE`, ARMSX2's `icon.sys`).
3. Else the **id** (`UCUS98712`, `000400000F700100`).

A save and a state of one game with different ids join through the ROM match, so they stay one game when matched.

**ROM matching per emulator**:

| Emulator | Id in the save | Matched to a ROM by |
|---|---|---|
| WatermelonDS | the ROM stem itself | storage's `nds` ROM of that stem (exact) |
| Dolphin | GCI game code `GFZE` | the game id in each `gc`/`wii` ROM's header (RVZ and ISO keep it readable near the start) |
| Azahar | title id `000400000F700100` | the media id in each `3ds`/`n3ds` ROM's NCSD header (offset 0x108; `.3ds` directly, `.zip` through its first member) |
| PPSSPP | save `UCES00465`, state `UCUS98712` | disc serial → ROM name from a Redump serial list (ROM names are Redump names); else `PARAM.SFO` `TITLE` compared with ROM titles |
| ARMSX2 | `SCUS-97258` (from `BASCUS-97258freqs` and the state name) | the same Redump serial list for PS2 |

`psp` and `ps2` ROMs are `.chd`, whose header can't be read without decoding CHD, so they go through **serial lists**
(decided by the user):

- Redump's PSP and PS2 lists (disc serial → official release name, the names storage's ROMs use), fetched into
  storage as `scrapes/psp/serials.json` and `scrapes/ps2/serials.json` (`{serial: release name}`), refreshed by a
  new `sync-roms saves serials` command (name: my call). A new Storage table row. The exact Redump download URL is
  for the builder to confirm.
- Lookup order: the serial's release in storage → the same game's release of another region that storage holds
  (same Redump title without the region and language parentheses; the European WipEout Pulse save id finds the USA
  ROM) → the title read from the save → the id.

## Emulators (all checked on the Nova, 2026-12-01)

`<SD>` is `/storage/<volume>` of the card's SD card; `<data>` is
`/storage/emulated/0/Android/data/<package>/files`.

### Dolphin (`org.dolphinemu.dolphinemu`; `gc`; saves only)

- Root: `<data>/`. Saves: `GC/<USA|EUR|JAP>/Card A/*.gci` (and `Card B/`), GCI folder mode, Dolphin's default.
  File name `<maker>-<game code>-<file name>.gci`, e.g. `8P-GFZE-f_zero.dat.gci`.
- GCI header: game code at 0 (4 bytes, `GFZE`), maker at 4 (`8P`), file name at 8 (32 bytes); the comment offset
  at 0x3C (big-endian) points, after the 0x40-byte header, to two 32-byte strings: `F-ZERO GX` (the title) and
  `26/12/01 Kelsin`.
- Region folder for apply: the game code's last letter, E → `USA`, P → `EUR`, J → `JAP` (others: builder's call).
- Not saves: `GC/SRAM.raw` (console settings), `Wii/` system files. Wii game saves are not in scope yet (none seen).

### PPSSPP (`org.ppsspp.ppssppgold`; `psp`)

- Root: `<SD>/PSP/` (Memory Stick folder set to the SD card's root, per the setup guide).
- Saves: `SAVEDATA/<save id><suffix>/` folders, e.g. `UCES00465P0000/` with `PARAM.SFO`, `PROFILE.BIN`, `ICON0.PNG`,
  `ICON1.PMF`, `PIC1.PNG`, `SND0.AT3`. `PARAM.SFO` keys: `TITLE` "WipEout® Pulse" (the game), `SAVEDATA_TITLE`,
  `SAVEDATA_DIRECTORY` (the folder name). A save folder is stashed whole.
- States: `PPSSPP_STATE/<disc id>_<version>_<slot>.ppst` plus a `.jpg` thumbnail, e.g. `UCUS98712_1.00_0.ppst`.
- The save id (`UCES00465`, European) differs from the disc id (`UCUS98712`, USA) for the same game and ROM.

### ARMSX2 (`com.armsx2`; `ps2`)

- Root: `<SD>/PS2/` (data folder set there, per the setup guide; `android_ps2.ps2_root`).
- Saves: game folders in the slot 1 folder card, `memcards/mcd001.ps2/<B><region letter><serial><suffix>/`, e.g.
  `BASCUS-97258freqs/` (`BA` + `SCUS-97258` + `freqs`) with `icon.sys`, `amp.icn`, `_pcsx2_index`, the game's own
  files. `icon.sys`: magic `PS2D`, title at 0xC0 in Shift-JIS full width (`Ａｍｐｌｉｔｕｄｅ　Ｄａｔａ`, the save's
  title, not a clean game name). The card root's `_pcsx2_superblock` is never stashed or replaced. A game folder is
  stashed whole.
- States: `sstates/<serial> (<CRC>).<slot>.p2s`, e.g. `SCUS-97258 (2F7B4DB8).00.p2s`.
- `memcards/` is also shared over Syncthing; stash and apply ignore that.

### Azahar (`org.azahar_emu.azahar`; `3ds`/`n3ds`)

- Root: `<SD>/3DS/`.
- Saves: `sdmc/Nintendo 3DS/<id0>/<id1>/title/<high>/<low>/data/` (both ids were 32 zeros), e.g.
  `title/00040000/0f700100/data/00000001/` (`monado01..03`) plus `data/00000001.metadata`. The `data/` folder is
  stashed whole; apply puts it back under the device's own `<id0>/<id1>/`.
- States: `states/<title id>.<slot>.cst`, e.g. `000400000F700100.01.cst`.
- No title in the save; the name comes from the ROM match.

### WatermelonDS (`me.magnum.melondualds`; `nds`)

- Root: `<SD>/NDS/`.
- Saves `<ROM stem>.sav`, states `<ROM stem>.ml<slot>` (melonDS style). The stem equals the ROM's on the card and
  in storage.

## Later emulators (TODO)

To keep in the repo (`docs/emulator-saves.md`): for each, what is known or believed, and the steps to add it: set
its data folder on the SD card, make a save and a state on a device, read them over adb, write the module and a test
from the real files.

| Emulator | Package | Believed |
|---|---|---|
| ARMSX3 (PS3) | `com.armsx3` | RPCS3-style `savedata/<id>/PARAM.SFO` |
| M64Plus FZ Pro (N64) | `org.mupen64plusae.v3.fzurita.pro` | per-game folder named after the game |
| Eden (Switch) | `dev.eden.eden_emulator.nightly` | `nand/user/save/.../<title id>/`; needs a title id → name list: [blawar/titledb](https://github.com/blawar/titledb) `US.en.json` (about 90 MB, last commit 2026-10-16), trimmed to `{title id: name}` in storage |
| Vita3K (Vita) | `org.vita3k.emulator` | `ux0/user/00/savedata/<title id>/`, `sce_sys/param.sfo`; ROM names carry the id (`[PCSE00775]`) |
| SeedlessDS (DS) | `com.seedlessds.app` | likely as WatermelonDS (same author) |
| Cemu (Wii U) | `info.cemu.cemu` | `<data>/mlc01/usr/save/...`, `meta/meta.xml` with the name |
| XenDroid (Xbox 360) | `xendroid.compose` | `<data>/compose/...`; save headers hold the title |
| hakuX (Xbox) | `com.rfandango.haku_x` | saves possibly inside a virtual HDD image: per-game saves may be impossible |
| gba-ds (GBA) | `io.github.kyannon.gbads` | likely `.sav` named after the ROM |
| PICO-8 | `io.wip.pico8` | `cdata/<id>.p8d.txt`, an id the cart picks |

Not supported: DuckStation (PS1 is RetroArch SwanStation now), standalone Flycast and Redream (moving to RetroArch
Flycast), Yaba Sanshiro 2 Pro, DraStic, GameNative (Steam Cloud keeps its saves).

## Old local stashes

`~/.sync-roms/saves/` holds two. After the storage version works: move `snes/Chrono Trigger (USA)/<stash>/` to
`saves/<user>/snes/Chrono Trigger (USA)/<card>/` by hand (with a `stash.json` in the new shape), delete the Super
Mario All-Stars + Super Mario World stash, and confirm with the user before deleting the local folder.

**Android cards only over adb** (builder-check call): as today, an Android card is reached over adb, so emulator saves
are read and written only that way; a mounted card folder keeps RetroArch and Pickles only.

## Left to the builder

- Module interface details (what `scan` returns, how `place` maps a stashed file back), the registry's shape.
- How adb staging generalizes `android.Session` (today shaped around RetroArch) to several emulator roots.
- Folder-name sanitizing for `<game>`; the local cache's file layout.
- Test fixtures: the small real files pulled from the Nova (`PARAM.SFO`, the GCI, `icon.sys`), with made-up
  stand-ins for the large state files.

## Follow-ups (separate changes)

- Setup guide: DuckStation → RetroArch SwanStation, standalone Flycast → RetroArch Flycast, drop Yaba Sanshiro 2 Pro
  and DraStic if unused; add each emulator's data-folder step on the SD card.

## Open questions

None.
