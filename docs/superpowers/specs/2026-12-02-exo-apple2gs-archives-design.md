# eXoAppleIIGS as a system, the other eXo packs archived, and a gap report against the original packs

Four parts: (A) `apple2gs` becomes a system fed by `exo import`, (B) so does `windows3x` (eXoWin3x), (C) `exo archive` keeps DREAMM and IF whole and every pack's extras under `os/exo/<pack>/`, (D) `exo gaps` reports what storage lacks compared with the packs.

## What was checked (2026-12-02)

- **eXoAppleIIGS** (`/Volumes/RetroRocket/eXoAppleIIGS`, 8.8 GB, 460 zips, Content 7.6 GB). 374 zips hold one disk image, 86 hold several (`Disk1.2mg`, `Disk2.2mg`, a 5 MB `Game.po` hard disk, `.hdv`). Images: 399 `.po`, 173 `.2mg`, 3 `.hdv`. Metadata zip `!AppleIIGSmetadata.zip` has a folder per game with `config.txt` and a `.bat`. `eXo/util/utilAppleIIGS.zip` has `Launch_IIGS.bat`, which runs **MAME** (`apple2gs -sl7 cffa2 -ramsize 8M -hard1 ... -flop3 ...`) or GSplus/GSport, chosen per game from `appleIIGS.txt`. `Content/XOAppleIIGSMetadata.zip` is LaunchBox's (xml, 2135 images, manuals, music).
- **ScreenScraper** system **217** (Apple IIGS) knows the raw zips: 10 random zips looked up by hash, 10 found. Windows 3.x is system 136 (`PC Win3.xx`); there is none for DREAMM or interactive fiction.
- **ES-DE** has an `apple2gs` system. Extensions `.2mg .zip .7z` (no `.po`, so `.po` games stay inside their zip). Linux: `mame_libretro` (`-flop3` or software list), standalone MAME, KEGS. Android: only **MAME4droid Current** (standalone). ES-DE also has `windows3x` (DOSBox-Pure on Android and Linux, `.zip/.dosz/.bat`).
- **libretro buildbot**: `mame_libretro` (current MAME) exists for linux x86_64 and aarch64, **not** android arm64 (only `hbmame`). `applewin_libretro` (Apple II only) exists everywhere. No GSplus core on the buildbot; `mcwild77/gsplus-libretro` is a third-party build. So "the best libretro core" for IIGS is current MAME, where RetroArch can load it.
- **spruceOS**: its `Emu/` has no Apple folder (only `MAME2003PLUS` for MAME, which has no IIGS). Spruce cannot play it.
- **Storage today**: `dos/` 7666 zips (523 GB) and `scummvm/` 832 zips (251 GB) match their packs' zip counts. NAS has 8.7 TB free.
- **Not on the NAS from the packs**: `eXoDOS/Content/GameData/eXoDOS` (120 GB, per-game zips of manuals and extras), `XODOSMetadata.zip` (5.5 GB of LaunchBox images and xml), eXoScummVM's `!ScummVMmetadata.zip` (8.4 GB, 4624 files) and `XOScummVMMetadata.zip` (3.9 GB), every pack's `util*.zip`, manuals and catalog PDFs, magazines, soundtracks, books.

## A. `apple2gs`

### Storage and data

- `apple2gs/<Title (Year)>.zip`: eXo's zip, byte for byte (ScreenScraper matches by hash).
- `systems.json` row: `name` Apple IIGS, `company` Apple, `bucket` `apple2gs`, `screenscraper` 217, `ratio` 4:3, `folders`: `esde`, `emudeck` and `knulli` `apple2gs` (Knulli's name unverified), every other layout `null` (spruce: no emulator; muos, onion, allium, nextui, rocknix unverified, off until someone checks). `bios.rom_files`: the MAME `apple2gs` ROM set, copied into the system's ROM folder because ES-DE passes `-rompath "<rom dir>"`. The exact files come from `mame -listroms apple2gs` (spike 1). `bios.libretro_cores`: `["mame"]`.
- `device-systems.json`: add `apple2gs` to the tiers that can run MAME (the `gc-ps2` tier and above, plus Steam Deck/desktop; MAME IIGS is light, so a lower tier is possible after a device test). Run `tools/update_setup_guide.py`.
- Setup guide: add `{ core: "mame", name: "Apple IIGS (MAME)", systems: ["apple2gs"], notPlatform: "android" }` to the cores list and a MAME4droid Current entry to Android's standalone emulators, each with the core's download path (Linux: RetroArch → Online Updater → Core Downloader → "Arcade (MAME - Current)"; Android: from MAME4droid's releases). Users pick one of the two per platform.
- Docs the tests check: CLAUDE.md storage table row, `wiki/Commands.md` rows, `cli.TOPICS`/`SUBCOMMANDS` text, `wiki/` Uploading-ROMs/Scraping mentions.

### `exo import` for the pack

- `find_pack` recognises a third kind, `apple2gs`: `eXo/eXoAppleIIGS/` and `Content/!AppleIIGSmetadata.zip`. Same flow as DOS: list zips, plan with `upload.plan_rom_upload(…, "apple2gs", …)`, one confirmation, upload, offer to scrape. No config conversion.
- Scrape: plain `scrape apple2gs` (hash match). Games ScreenScraper calls `notgame` or misses get eXo's own LaunchBox entry (title, year, developer, description from `xml/all/Apple IIGS.xml`, cover from `Images/Apple IIGS/`), the way `scummvm_exo_meta.py` does for ScummVM. Never overwrite a ScreenScraper entry.
- Manuals (194 PDFs) go through the existing scrape manual media if ScreenScraper lacks them (decided in the plan).

### Launching the 86 multi-image games (open)

ES-DE's command passes the zip to `-flop3`. That is right for the 374 single-floppy zips. A zip of several disks plus a hard disk needs eXo's `-hard1 … -sl7 cffa2` form. Spike 2 runs a floppy zip and a multi-image zip in `mame_libretro` with ES-DE's command. Outcomes: (a) both work, nothing more to do; (b) only single-image zips work: sync still copies all 460 and the editor flags the 86 as "needs eXo's launcher"; (c) a generated per-game launch hint (like the DOSBox `.conf`) later. Decide after the spike.

## B. `windows3x`: eXoWin3x as a system (decided: its zips go in `windows3x/`)

- Checked: a Win3x zip is self-contained (`Clue/` holds its own `WINDOWS`, `AUTOEXEC.BAT`, `CONFIG.SYS`, `run.bat`, `cd/` images), and eXo's `!win3x/<short>/dosbox.conf` is a DOSBox config of the same shape as eXoDOS's (`mount c .\eXoWin3x\<short>\`, `imgmount d .\eXoWin3x\<short>\cd\X.img -t iso`, `machine=svga_s3`, `cputype=486_slow`, `cycles=75000`). So DOSBox Pure runs it the way it runs DOS, and `exo_conf` converts it with one change: the mount prefix `.\eXoWin3x\` instead of `.\eXoDOS\`.
- Storage: `windows3x/<Title (Year)>.zip` byte for byte (1138 zips, 344 GB); ScreenScraper system **136**; confs in `os/dosbox/conf/windows3x/<stem>.conf`. Titles repeat across eXoDOS and eXoWin3x (e.g. `Clue (1996)`), so Win3x confs get their own subfolder; DOS's stay flat in `os/dosbox/conf/` (no migration), and the code reading the flat folder ignores the subfolder.
- `systems.json` row `windows3x`: `name` Microsoft Windows 3.x, `company` Microsoft, `screenscraper` 136, `ratio` 4:3, `folders`: `esde`, `emudeck` `windows3x` (extensions `.zip/.dosz/.bat/.7z`; ES-DE's DOSBox-Pure command, also on Android); other layouts `null` until checked (spruce has no Win3x folder, and putting them into `DOS` would mix two systems). `bios.libretro_cores` `["dosbox_pure"]`; the setup guide's DOSBox Pure row lists `windows3x` too.
- Sync: the `.conf` mechanism of DOS (`dosbox_conf.py`) is generalised from the `dos` system to a table `{dos: "os/dosbox/conf/", windows3x: "os/dosbox/conf/windows3x/"}`; the core options (`dosbox_pure_conf = outside`) are already set for every card. `.conf` isn't in ES-DE's `windows3x` extension list, so it never shows: no hide step.
- `exo import` recognises `eXo/eXoWin3x/` + `Content/!Win3Xmetadata.zip` (kind `win3x`); the conversion report and scrape offer are the DOS ones. Games are heavy for handhelds (486 at 75000 cycles, S3): devices go in `device-systems.json` from the `gc-ps2` tier up, adjustable after a test.

## C. `exo archive`: everything that isn't a game, plus DREAMM and IF whole

One command, `sync-roms exo archive PATH [--dry-run] [--yes]`, for any eXo pack root (DOS, ScummVM, AppleIIGS, Win3x, DREAMM, IF). It copies the pack's tree into `os/exo/<pack>/` **keeping the pack's own relative paths** (`os/exo/eXoDOS/Content/GameData/eXoDOS/<Title>.zip`, `os/exo/eXoIF/Content/IFBooks.zip`, `os/exo/eXoDREAMM/eXo/eXoDREAMM/<Title>.zip`). Keeping the paths means no mapping table, a torrent file list compares directly, and eXo's own tools still work if the tree is copied back.

- **What is skipped** (by rule, not per pack):
  - the game zips of a pack whose games are a system (`eXo/eXoDOS/*.zip`, `eXo/eXoScummVM/*.zip`, `eXo/eXoAppleIIGS/*.zip`, `eXo/eXoWin3x/*.zip`): they are in `dos/`, `scummvm/`, `apple2gs/`, `windows3x/`. DREAMM's and IF's game zips are archived (they have no system);
  - Windows-only programs that the torrents re-download any time: `Content/LaunchBox.zip`, `Content/Dependencies/`, `*.bat`, `.DS_Store`, litter (`s3.junk`).
- **Efficient**: nothing is repacked (zips are already compressed). Plan against one listing of `os/exo/<pack>/` from `inventory` and skip every file whose name and size already match, so an interrupted copy resumes and a rerun uploads nothing; uploads go through `upload.run_uploads` (its parallelism), after one confirmation with counts and GB per pack. Sizes: DREAMM 112 GB, IF 30 GB, plus per pack: eXoDOS extras 126 GB, eXoScummVM 12 GB, eXoWin3x 3 GB, eXoAppleIIGS 8 GB, so about 290 GB beyond the games; NAS has 8.7 TB free. A big file (the 12 GB `!DREAMMmetadata.zip`) is written to a `.part` name and renamed, as `s3.junk` already expects.
- **Manifest**: `os/exo/<pack>/manifest.json` is written last, through `shared.update`: `{"files": {relative path: size}, "games": {relative path: size}}` (`games` are the zips that went to their system bucket). Sizes only: hashing 600 GB is `exo gaps --verify`'s job, not the copy's. Part D compares against it.
- `os/exo/` goes into CLAUDE.md's storage table; `upload`/`diff`/sync never read it; `storage clean` already skips what isn't litter.

### Where each pack's extras live (answers "where on the NAS")

| Pack | Games | Extras (all under `os/exo/<pack>/`, same relative path as on the pack) |
|---|---|---|
| eXoDOS | `dos/` | `Content/GameData/eXoDOS/*.zip` (6335 files, 120 GB: manuals and extras per game), `Content/XODOSMetadata.zip` (LaunchBox xml and 37k images), `Content/!DOSmetadata.zip` (the per-game `!dos` folders: `.bat`, `dosbox.conf`, extras the `.conf` conversion drops), `eXo/util/*.zip`, catalog and manual PDFs, ReadMe |
| eXoScummVM | `scummvm/` | `Content/!ScummVMmetadata.zip` (8 GB), `Content/XOScummVMMetadata.zip`, `eXo/util/utilSVM.zip`, ReadMe |
| eXoAppleIIGS | `apple2gs/` | `Content/!AppleIIGSmetadata.zip` (config.txt and launch `.bat` per game), `Content/XOAppleIIGSMetadata.zip` (manuals, music, images), `Content/Mag!AppleIIGS.zip` (magazines, 3.6 GB), `eXo/util/utilAppleIIGS.zip`, manual PDF |
| eXoWin3x | `windows3x/` | `Content/!Win3Xmetadata.zip`, `Content/XOWin3xMetadata.zip` (2.2 GB), `eXo/util/util3x.zip`, ReadMes |
| eXoDREAMM | none (archive) | the whole pack: `eXo/eXoDREAMM/*.zip` (62 games), `Content/*metadata*.zip`, `eXo/util/utilDRM.zip`, ReadMe |
| eXoIF | none (archive) | the whole pack: `eXo/eXoIF/*.zip` (2331), `Content/IFBooks.zip`, `IFMagazines.zip`, `IFSoundtracks.zip`, metadata zips, `utilIF.zip` |

Extras stay as the zips eXo ships (one copy, hash-comparable with the torrent, no thousands of small files on SMB). Nothing in sync reads them yet. Pulling manuals and pictures out of them into `scrapes/<system>/manuals/` and the media folders, only where ScreenScraper has none, is the existing "eXo metadata fills ScreenScraper's gaps" step (`scummvm_exo_meta.py`'s idea) and is done per system at `exo import` time, not by the archive.

## D. Gaps against the original packs

Two comparisons, run by one read-only command `sync-roms exo gaps PATH [--torrent FILE]`:

1. **Drive vs the original torrent**: parse the pack's `.torrent` (stdlib bencode, no new dependency) into `(path, size)` for every file, compare with the drive. Output: files missing, short or extra on the drive. This says whether the drive copy is complete before it is archived. Needs the `.torrent` files (the user's to supply). Piece-hash verification (slow, reads everything) is an option: `--verify`.
2. **Drive/torrent vs storage**: for dos, scummvm and apple2gs, compare each zip by name and size against storage (`inventory`), then list what storage never gets: per-game `.conf` skipped by `exo_conf` (reasons), the `!dos`/`!scummvm`/`!appleiigs` folders' extras, `Content/GameData` manuals and extras, LaunchBox xml and images, util zips, PDFs.

Saving the gaps is Part C: `exo archive PATH`. `exo gaps` reads `os/exo/<pack>/manifest.json` plus the system buckets, so after an archive it reports nothing missing except by rule (the skipped Windows files).

## Approaches

1. **Systems for what a handheld can play (dos, scummvm, apple2gs, windows3x), a path-preserving raw archive for the rest (chosen).** Byte for byte, cheap, comparable by manifest.
2. **Mirror every eXo tree into storage.** Simple, but ~1 TB of Windows-only files and duplicate scrapes, and sync-roms has one storage layout.
3. **Repack everything into `.dosz`/`.7z`.** Saves little (already zipped), breaks ScreenScraper hash matches, rewrites TBs.

## Not decided here

- Spike 1: the exact MAME `apple2gs` ROM file list (needs MAME on this Mac: `brew install mame`). Spike 2: multi-image zips (above).
- Whether MAME4droid Current runs these zips on the user's Android devices (device test).
- Knulli, muOS, ROCKNIX: whether their firmware has an Apple IIGS system.
