# eXoScummVM games in storage and on cards: raw zips, unpacked on sync

## Why

The user has eXoScummVM (832 games, 270 GB) at `/Volumes/RetroRocket/eXoScummVM/` and wants every game in storage's `scummvm/` so sync-roms puts them on handhelds like any other system, the way eXoDOS was just done (`2026-12-01-exodos-dos-design.md`). The eXo drive stays as it is; storage gets a copy. Tags and collections from eXo's metadata are a later design.

## What was checked (2026-12-01)

- **The pack is complete.** 832 zips in `eXo/eXoScummVM/` (largest 8.3 GB; every central directory reads, no CRC pass), 832 matching folders in `Content/!ScummVMmetadata.zip`, and LaunchBox's `xml/all/ScummVM.xml` (725) plus `ScummVM SVN.xml` (109) in `Content/XOScummVMMetadata.zip` list the same set (three names differ only in case: `Escape From Hell (DOS)`, `Once Upon A Time - Baba Yaga (Multi-Platform)`, `TeTriks (Windows)`).
- **A zip holds `<Stem>/<Version>/<game files>`.** 555 zips have one version folder, 277 have 2 to 10 (Macintosh 225, DOS 78, Windows 76, Amiga 69, Atari ST 47, DOS CD 39, DOS Floppy 39, then C64, Spectrum, PC-98, ...). Version folders may hold eXo's launcher side files: `platform.txt` (`amiga`, `mac`, `fmtowns`), `sound.txt` (a driver menu), `audio.txt`/`video.txt` (extra command-line flags), `menu.txt` (a sub-menu of further folders), `note.txt`, `subtitle.txt`. 93% of entries are deflated; unpacked size is about 1.5x the zip.
- **Game ids.** `eXo/util/utilSVM.zip` holds `scummvm.txt`, lines `<name>;<engine:gameid>;<exe>` (953 lines). eXo's launcher (`launch_svm.bat`) finds a game's line by prefix match on the zip's stem (`findstr /b`), and for a `menu.txt` sub-menu on the chosen folder's name, then runs `scummvm ... -p "<stem>\<version>\" <gameid>`. 831 of 832 stems have a line; `Escape From Hell (DOS)` has none.
- **eXo's `<exe>` column is not a minimum version.** It names the build eXo tests each game with: `2.5`, `2.9.0`, `2026.1.0`, a Dec 2023 build at the root, and three dev builds (`svn2.3_18903`, `svn2.8_9335`, `svn3.0.0git19492`). eXo keeps old builds for games later releases broke. The 109 games of `ScummVM SVN.xml` need development builds.
- **ScreenScraper (system 123)**, 50 random zips: 0 by hash (20 were over 64 MB and sent no hash, none of the rest matched), 26 by name and size, 24 not found (mostly Mac World Builder, IF and small Windows games), 1 wrong (`Inside the Chest (DOS)` matched a non-game entry).
- **eXo's metadata** (`XOScummVMMetadata.zip`): per game `Title`, `Developer`, `Publisher`, `ReleaseDate`, `Notes`, `Genre`, `Series`, `PlayMode` in the LaunchBox XML (`ApplicationPath` ends in `!ScummVM\<stem>\<stem>.bat`), and `Images/ScummVM/` and `Images/ScummVM SVN/` (`Box - Front` 775+122, `Screenshot - Gameplay`, `Screenshot - Game Title`, `Clear Logo`, ...).
- **No ScummVM plays a zip.** Standalone ScummVM refuses it (ticket #7257, wontfix); the libretro core takes only `.scummvm` content and scans the folder that holds it. Games must be unpacked on the card.
- **ScummVM's per-release compatibility lists**, `https://www.scummvm.org/compatibility/<version>/` (0.1.0 to 2026.4.0, plus DEV at `/compatibility/`): one row per game with "ScummVM ID" in `engine:gameid` form and a support level (Excellent, Good, Bugged, Broken, Untested). Release pages list stable releases only, so dev-only games are absent. No machine-readable source is linked (the scummvm-web repo's data files were not checked).
- **Per firmware** (from the firmware sources; versions as of Dec 2026):

| Layout | Card layout | `.scummvm` content | Emulator, ScummVM version | In this design |
|---|---|---|---|---|
| `spruce` | `Roms/SCUMMVM/<Name>.scummvm` beside `Roms/SCUMMVM/<Name>/` (PyUI hides folders without listed files) | game id (`engine:gameid` accepted) | standalone only (`spruce/scripts/emu/lib/scummvm_functions.sh`: `scummvm --path=<Name>/ <id>`); version to check | yes |
| `esde` (Android) | `scummvm/<Name>.scummvm/<Name>.scummvm`, data in that folder (ES-DE "directories interpreted as files") | game id | RetroArch `scummvm_libretro` core (mainline ScummVM) | yes, core |
| `emudeck` | as `esde` | game id | EmuDeck defaults to standalone (`scummvm %BASENAME%`); `config apply` switches the system to the core | yes |
| `knulli` | `roms/scummvm/<Name>/<Name>.scummvm` with the data | id or target | standalone 2.9.0 (`scummvmGenerator.py`: `--path=<folder> <id>`) | yes |
| `muos` | `ROMS/ScummVM/<Name>.scummvm` beside `<Name>/` (or `.<Name>/`) | empty is autodetected and the target written back into the file; content with a colon is re-detected | standalone 2026.1.0 | yes |
| `allium` | `.scummvm` inside the data folder (core rule) | id | core 2.7.0 | no: whether Allium opens a folder as a game is unverified |
| `onion` | unverified | | | no |
| `rocknix` | needs the on-device scan into internal storage | | | no (already `null`) |
| `nextui` | | | | no (already `null`) |

- **Android:** the standalone ScummVM app launches only games added in the app by hand; the core launches by id from the `.scummvm` file with no per-game setup.
- **Quitting returns to the list** with no setting: standalone started with a game id exits when the game quits (`gui_return_to_launcher_at_exit` is off by default), and the core closes the content.

## Approaches considered

Storage format:
1. **eXo's zips byte for byte, unpacked on sync (chosen).** Storage stays one file per game, so the editors, tags, scrapes, the storage cache and the local mirror work unchanged; repacking would gain nothing since no hash matches ScreenScraper anyway.
2. Unpacked folders in storage: card copies become plain file copies, but storage, inventory and the editors would have to treat a folder as one game. Dropped.

Multi-version zips:
1. **One version per game, picked at import (chosen).** Each game shows once, no wasted card space, and one storage file stays one game.
2. Every version as its own entry: duplicates in lists, and tags, editors and scrapes see one game where the card shows several. Dropped.

Unpacking:
1. **Straight from the zip to the card (chosen).** Read only the picked version's entries from the zip (storage itself on a folder, the local mirror's copy when there is one, a temp download on a bucket), checking the card file by file against the zip's index sizes. Costs: decompression per card, a bucket downloads whole zips, a stopped sync leaves a half-written folder until the next sync fills it.
2. Keep an unpacked copy on the Mac and copy from it: no repeated unpacking, but up to 270 GB of extra disk. Dropped.

## Design

### Storage

- `scummvm/<Stem>.zip`: eXo's zip, unchanged. All 832 are imported, the dev-only ones included.
- `os/scummvm/games.json`: `{"<Stem>.zip": {"version": "<version folder>", "id": "<engine:gameid>"}}`, one entry per imported zip: the folder sync unpacks (a path under `<Stem>/`, more than one level deep when a `menu.txt` sub-menu is followed) and the id ScummVM gets. Written only by `exo import`, through `shared.py` (re-read and merged). Outside `scummvm/`, so nothing lists it as a game. CLAUDE.md storage table gets a row.
- `scrapes/scummvm/`: ScreenScraper's results as for any system, plus eXo's for the games ScreenScraper doesn't know (below).

### `sync-roms exo import PATH` recognises the ScummVM pack

PATH with `eXo/eXoScummVM/` and `eXo/util/utilSVM.zip` is the ScummVM pack (bucket `scummvm`); the eXoDOS check stays as it is. Same flags and flow as DOS (`--dry-run`, `--yes`, plan with `upload.plan_rom_upload`, one confirmation, `upload.run_uploads(quiet=False)` with its per-file progress, rerun resumes).

1. **List** the zips with `os.scandir` and read each one's index.
2. **Pick the version** per zip: the only folder when there is one; otherwise the first by a fixed preference order on the folder's trailing `(...)` label: DOS CD, Windows CD/DVD, DOS (VGA before EGA before CGA, Enhanced before plain), DOS Floppy, Windows, Macintosh CD, Macintosh, FM Towns, Amiga, Atari ST, the rest by name. A folder holding `menu.txt` is followed into its sub-folders by the same order. English beats other languages ("Other Languages" folders are never picked).
3. **Find the id** with ScummVM's own detection: unpack the picked version folder to a temp folder (one game at a time, removed after) and run `scummvm --detect --path=<folder>`; the detected `engine:gameid` is the id. eXo's `scummvm.txt` id (the line for the picked folder's name, else for the stem, as eXo looks it up) breaks a tie when detection finds several games, and is kept, with a warning, when detection finds none. 186 of eXo's 953 ids aren't `engine:gameid` (`wage` alone for 140 World Builder games, made-up targets like `kq6-cd-win`), so eXo's index can't be used as it is. The ScummVM used is the Mac's (Homebrew `scummvm-app`; its path from `PATH` or `/Applications/ScummVM.app/Contents/MacOS/scummvm`); without it the import stops before uploading, saying how to install it. A rerun detects only zips that are new or changed (by size) or have no `games.json` entry. A zip with no id at all (`Escape From Hell (DOS)` has no eXo line) gets an entry only if detection finds one; otherwise it is uploaded, reported, and sync skips it.
4. **Plan** zips and `games.json` changes (new, changed, same), report counts and the per-version picks that differ from a single-folder zip, confirm, upload, write `games.json`.
5. **Scrape**, asked first: `scrape_uploaded("scummvm")` as DOS, then the eXo fill.

### Scraping: eXo fills what ScreenScraper misses

After ScreenScraper, for each imported zip with no metadata entry (or in `notgames.json` as a non-game, like Inside the Chest) the import writes eXo's: name (`Title`), description (`Notes`), developer, publisher, release date and genre from the LaunchBox XML entry whose `ApplicationPath` stem is the zip's (matched case-insensitively), and the `Box - Front` picture as the cover (else `Screenshot - Game Title`) from `Images/ScummVM/` or `Images/ScummVM SVN/`. These go through the same writers a scrape uses, so `scrape art` makes Onion and Spruce box art from them. A ScreenScraper result is never overwritten by eXo's. The pack's images are read from the zip, never written to the eXo drive.

### Which games a card offers: `scummvm-compat.json`

- `tools/update_scummvm_compat.py` fetches each stable release's compatibility page from scummvm.org and writes `src/sync_roms/data/scummvm-compat.json`: `{"<release>": {"<engine:gameid>": "<support level>"}}` for the releases any layout uses (kept small: only those). Rerun when a layout's version changes.
- `systems.json`'s `scummvm` entry gets `versions`: `{layout: ScummVM release}` for the layouts in this design (`knulli` 2.9.0, `muos` 2026.1.0, `spruce` and `esde`/`emudeck` as checked by the builder: the Android core follows mainline, so the newest release).
- The card editor's ScummVM list hides a game whose `games.json` id is missing from the card layout's release, or listed Broken there. Bugged and Untested stay. A line under the list says how many are hidden and why. A `full` card or a layout with no version hides nothing. Storage-wide lists (tag editor, `tags suggest`, the site pages) show every game.
- A game already in a card's picks that is now hidden still syncs, with a warning naming it.

### Sync: unpacking on the card (`scummvm_unpack.py`)

- On `spruce`, `esde`, `emudeck`, `knulli` and `muos` cards, for each picked `scummvm` ROM with a `games.json` entry: open the zip (local mirror copy when the sync uses one, else storage: random access on a folder, a temp download on a bucket), take the entries under the picked version folder, and write each to the layout's data folder at its path relative to that folder (eXo's side `.txt` files skipped), when missing or a different size. Then write the `.scummvm` file with the id, when missing or different (muOS: written with the id only when missing, since muOS re-detects content with a colon and writes its target back).
- Card shapes, `<Name>` the zip's stem:
  - `spruce`, `muos`: `<ROM folder>/<Name>.scummvm` + `<ROM folder>/<Name>/`.
  - `esde`, `emudeck`: `<ROM folder>/<Name>.scummvm/` holding the data and `<Name>.scummvm`.
  - `knulli`: `<ROM folder>/<Name>/` holding the data and `<Name>.scummvm`.
- `emudeck`: ES-DE passes the inner file only when it has exactly the folder's name, so EmuDeck uses the `esde` shape and `config apply` sets the scummvm system's `<alternativeEmulator>` to ES-DE's core label "ScummVM" (EmuDeck's own default is the standalone, which would get `<Name>` instead of the id).
- A card field `scummvm` (`{ROM key: {"zip": <storage tag>, "version": <folder>}}`) records what was unpacked, and each game folder gets a `.sync-roms-files` list of the files sync wrote there (one relative path per line; written last, so a stopped sync is redone). A ROM leaving the picks has exactly its folder and `.scummvm` removed (through the delete prompt; `--no-delete` keeps them); a changed zip tag or version re-runs the per-file check and removes only listed files the new version lacks, so anything ScummVM or the firmware wrote in the folder stays. Nothing in the ScummVM folder that the field doesn't name is touched; `find_extras` treats a recorded game's folder and file as the ROM, not as extras.
- `upload` and `diff` from a card skip the unpacked folders and `.scummvm` files (`downloads.never_uploaded`: nothing in a subfolder of `scummvm/` and no `.scummvm` file is ever uploaded).
- The size budget counts the version's unpacked size from the zip index.
- Dry runs say how many games they would unpack and their size.
- Guest cards: unpack only games not on the card (a guest sync never overwrites); deselected seeded games are removed like other ROMs.
- Hidden from lists: on `esde`/`emudeck` the folder is the game; on `spruce` and `muos` the data folder has no listed extension; on `knulli` ES lists `.scummvm` only.
- The local mirror keeps the zips of the cards' `scummvm` picks, as for any ROM.

### Playing

Pick ScummVM games in the card editor; sync unpacks the picked version and writes the `.scummvm` file; the frontend lists one entry per game; launching starts the layout's ScummVM with that id and folder; quitting returns to the list. Saves go to each emulator's own save folder.

## Non-goals

- Tags and collections from eXo's metadata (series, genres, playlists).
- Onion, Allium and ROCKNIX ScummVM support (need a device check or an on-device scan).
- eXo's sound menus and extra launch flags (`sound.txt`, `audio.txt`, `video.txt`): the `.scummvm` file carries only an id, so games start with ScummVM's defaults. Writing them into a firmware's `scummvm.ini` is a possible follow-up.
- Choosing a different version per card, or changing a game's pick from the editor (edit `games.json` by hand or rerun the import with a changed order).
- eXo's Music, Manuals and other extras.

## Anti-goals

- Never write to the eXo drive.
- Never repack, rename or recompress a zip.
- Never put an unpacked file or a side file in `scummvm/`.
- Never delete or overwrite a card file the `scummvm` card field doesn't name.

## Decisions (the user's)

- eXo's zips in storage, unpacked on sync.
- One picked version per game.
- Import every game, the 109 dev-only ones too; a card hides games its ScummVM release doesn't list or lists Broken.
- ScreenScraper first; eXo's metadata fills the games it misses.
- Unpack straight from the zip to the card, no unpacked cache on the Mac.
- Game ids come from ScummVM's own detection on the Mac (ScummVM installed there for `exo import`), not from eXo's index.

## Calls made in the design (check these)

- Android `esde` cards use RetroArch's ScummVM core, not the standalone app (which needs each game added by hand).
- No quit setting is written: both standalone and the core return to the list.
- Spruce, ES-DE, EmuDeck, Knulli and muOS are in this build; Onion and Allium are not until checked on a device.
- The version preference order above, and English over other languages.
- eXo's per-version sound and launch flags are dropped.
- A hidden game already picked still syncs, with a warning.
- The local mirror stays (this branch is `claude/exoscummvm-2f3ea7`; the worktree's folder name is left over from another task).
- Each game folder's `.sync-roms-files` list, so a version change deletes only files sync wrote.
- `games.json` is one shared file (not one side file per game like the DOS confs), since sync needs every entry and it is small.

## Left to the builder

- Module and helper names, the report wording, how the compat tool parses the pages (or finds a data source in scummvm-web).
- Spruce's standalone ScummVM version and EmuDeck's default ScummVM emulator, checked from their sources.
- Tests (ScummVM detection behind one function, faked in tests): the version picker on real folder lists from the pack (Fate of Atlantis, Beneath a Steel Sky, a `menu.txt` game, a single-folder game), id lookup, the eXo metadata match and fill, the compat filter, the unpacker against a small fake zip per layout (new, unchanged, changed size, version change, removal, guest, dry run), `find_extras` and `card_only`, README and CLAUDE.md updates (storage rows, `What sync puts on a card`, `exo import`).
