## Uploading ROMs (`upload`)

`sync-roms upload [DIR]` uploads the ROMs in `DIR` (default: the current directory) and its subfolders to the storage folder of one system, keeping the relative paths (`DIR/Disc/a.chd` becomes `<system>/Disc/a.chd`). It asks which system, with the cursor already on a guess: the system whose storage folder or frontend folder name (`gba`, `megadrive`, `ARCADE`...) is the name of `DIR` (the top of the list when none is). Esc cancels. `--system ID` names the system instead (its storage folder, e.g. `gba`), with no question, for scripts.

- Arcade ROMs go in the folder of their set (`mame`, `arcade` or `fbneo`): see [Arcade sets](Arcade-sets).
- The eXo packs' games (DOS, Windows 3.x and 9x, ScummVM, Apple IIGS) come straight from their torrents instead: see [eXo packs](eXo-packs).
- It first runs [`prepare`](#preparing-disc-images-prepare) on `DIR` (with `--dry-run` too), so archives are unzipped and disc images converted before they go up; it prints nothing when no folder there converts, and asks as `prepare` does (`--yes` goes ahead).
- Files that already exist with the same size are skipped; a file with a different size overwrites the one in storage. Both counts are shown first, the overwrites are listed, and nothing uploads until you confirm (default yes; `--yes` uploads without asking, and without a terminal and `--yes` it exits 2). `--dry-run` shows the plan and uploads nothing.
- `--replace` makes the storage folder match `DIR`. Renamed files are moved by content (big bucket files without an MD5 are compared on samples, and those renames are marked), taking their tags, card picks, collections, metadata, scraped media and manual match with them, and left-over storage files are listed so you tick which to delete (none are ticked at first).
- Storage's [cache](Storage-and-SD-cards#storage-cache-cache) is updated with every file written. After an upload that wrote files, `upload` runs `sync-roms scrape SYSTEM --all` and `sync-roms scrape art SYSTEM --for both` for that system, so the new games are scraped and have their box art; a failure there is only a warning (`sync-roms refresh` finishes it). So `sync-roms refresh` after an upload has nothing left to do.
- Frontend and OS leftovers (`gamelist.xml`, `images/`, `Thumbs.db`, `.DS_Store`, `._*`...) are never uploaded; other dotfiles are. In a card's ROM folder, the layout's own `.multi-disc/` and `.media/` folders and the playlists a sync pointed into `.multi-disc/` are left out too (also with `--replace`).
- It uploads with the write profile through one shared pool of requests, four per CPU core (at most 16), which the parts of big files share (64MB and up go as 32MB parts). The biggest files start first. To a storage folder, 8 files are copied at once.

## Fixing playlists (`playlist`)

`sync-roms playlist [DIR]` creates or fixes the `.m3u` playlist of every multi-disc game (`Name (Disc 1) (Extra).chd`, `Name (Disc 2).chd`) in `DIR` and its subfolders (default: the current directory). The playlist is named after the title without `(Disc N)` or tags the discs don't share (`Name (Sega CD).m3u`). Playlists with the wrong discs are rewritten, ones with some missing files lose those lines, ones with no files left are deleted after asking, and ones listing exactly a game's discs under another name are renamed. Local only; `--dry-run` previews.

## Preparing disc images (`prepare`)

Run it on a downloaded rom pack, or one system folder of it, before you [upload](#uploading-roms-upload) it to storage:

```bash
sync-roms install                       # once
sync-roms prepare --dry-run ~/roms
sync-roms prepare ~/roms/psx
```

`DIR` is one system folder or a folder of them (default: the current directory). What happens to a file is the `chd` setting in `src/sync_roms/data/systems.json` of the system whose folder it is in; systems without one are ignored:

| `mode` | Systems | What happens |
|---|---|---|
| `cd` | Sega CD, Saturn, TurboGrafx-CD, PC-FX, Neo Geo CD, PS1, 3DO, Dreamcast | `chdman createcd` from the `.cue`/`.gdi`/`.toc` (or `.iso`); PS1 archives also keep their `.sbi` (LibCrypt) files beside the `.chd` |
| `dvd` | PS2, PS3, PSP | `chdman createdvd` for `.iso` files plus the system's `args` (PSP `-hs 2048`) and `-c` with its `codec` (PS2 `zlib`, PS3 `zstd`); bin/cue games use `createcd`, with `cdzl` for `zlib`. A `.chd` already there that isn't in its system's `codec` is recompressed. PS3 archives also keep their `.pkg`, `.rap`, `.dkey` and `.key` files (the system's `keep` list) beside the `.chd`s, so a PSN `.rar` just extracts to its PKG and RAP files for installing and an encrypted disc keeps the key it needs; an archive's other files (covers, readmes) are dropped. PS3 chds only load in ARMSX3 (Android), not in RPCS3, aPS3e or RPCSX |
| `extract` | GameCube, Wii, PC-98, 3DS, New 3DS | archives are unzipped and the files (e.g. `.rvz`, `.3ds`) left as they are; nothing is converted (Azahar can't open a zipped 3DS game) |
| `xiso` | Xbox | archives are unzipped, then each `.iso` is rewritten as an optimized xiso with `extract-xiso -r` into a hidden folder (a loose `.iso` is copied there first, an unpacked one is rewritten directly), and the result replaces the original only once `extract-xiso -l` lists it cleanly; isos already in xiso format are left alone |
| `zar` | Xbox 360 | archives are unzipped, then each `.iso` is compressed into a zstd [ZArchive](https://github.com/Rucadi/ZArchive) `.zar` with `iso2zar` (written under a hidden `.part` name, renamed once the tool succeeds and the file is not empty) and the iso is removed; Xenia Canary and XenDroid read `.zar` |

- **Archives**: every `.zip`/`.7z`/`.rar` is unzipped with 7z (or unar for `.rar` when installed, since 7-Zip can't decode some RAR 2.9 archives), with the archives inside it, up to 3 levels (not for `extract` systems). A `.chd` already in an archive is just unzipped. An archive that converts is unpacked in the system temp folder when that is on another drive than `DIR` and has room for it with a margin of 10% of its free space or 1 GiB, whichever is larger (the size comes from the `.zip`/`.7z` listing), else beside the archive; the outputs are always written and verified in `DIR`.
- **In parallel**: up to one file per CPU core, and only as many at once as their unpacked files fit in free space; with fewer files than cores each `chdman` gets the spare cores. The biggest files start first.
- **Verified**: every `.chd` is written under a hidden `.part` name and renamed only after `chdman verify` passes; only then are its archive, `.cue`, `.bin` and `.iso` files deleted. On any failure the originals are kept. When a `.chd` of that name is already there (left by a run that was stopped, or made from another archive or image of the same disc name), the file is converted anyway and removed only when both hold the same disc (the same SHA1 in `chdman info`); otherwise it is kept, reported as failed, and the existing `.chd` is left as it is.
- **Playlists**: the `.m3u` playlists of every system folder are fixed afterwards (as [`playlist`](#fixing-playlists-playlist) does), even when there was nothing to convert (also shown by `--dry-run`). `"m3u": false` (3DO, Xbox, Xbox 360, PC-98) skips that step (3DO: Opera can't load `.m3u` files).
- **Progress**: in a terminal a bar shows the files done and the percent of the total size (each file counts by its size, its unpacked size for a `.zip`/`.7z`; an archive counts 20% once unpacked and its discs share the rest, from `chdman`'s own progress), the rate and the time left; each file's result prints as it finishes. Under `--quiet` only failed files and the closing line of a run with failures are shown (on stderr).
- **`Ctrl-C`** stops `7z` and `chdman`, removes the partial files and exits (130) without starting anything else; a rerun picks up where it stopped, and also deletes the extraction folders (`.chd-*`) a hard kill left behind, beside the archives and in the system temp folder.

It is local only, so storage holds the `.chd` and `.m3u` files and the card's games list those names. Running it on a card synced from a storage that still has the `.zip` files makes the next sync list the `.chd` files as files not in the card's games (it asks before deleting, default no) and download the zips again. Before it starts it asks `Convert N file(s) and remove the originals?` (default yes: `--yes` goes ahead, and without a terminal it exits 2 unless `--yes` is given; `--dry-run` only lists). So when a folder in `DIR`'s path is named after a saved card, `prepare` warns and asks first (default no: with `--yes` or without a terminal it stops and exits 1; `--dry-run` only warns). When `DIR` is inside the storage folder and a file converted, it ends by saying to run `sync-roms cache update`.

## PICO-8 carts from the BBS (`download pico8`)

`sync-roms download pico8 [--count N] [--dry-run] [--yes]` fills storage's `pico8/` folder from the [Lexaloffle BBS](https://www.lexaloffle.com/bbs/?cat=7&sub=2&orderby=featured) Featured listing, with the write profile. It reads every page of the listing, lists the carts storage doesn't have (`new:`) and those the BBS has a newer revision of (`upgrade: old → new`), and asks once (default yes; `--yes` adds them without asking, and without a terminal it exits 2 unless `--yes`); `--dry-run` lists them and writes nothing.

- Each cart is checked to be a PNG and uploaded as `pico8/<BBS file name>` (`molemole-1.p8.png`), and its title and author go into `scrapes/pico8/metadata.json` right away, so the editors and frontends show the title. Other entries in that file are kept.
- A cart's revision is its `-<number>` suffix (none is revision 0). An upgrade deletes the old revision, moves its metadata entry and its `scrapes/pico8/` media to the new name, and points your cards, Surprise history, collections and `tags.json` at the new file.
- Carts in `ignored.json` are never downloaded.
- Requests go one at a time. The first HTTP error stops the run with a warning; carts already added stay.
