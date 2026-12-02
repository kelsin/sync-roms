# eXoDOS games in storage and on cards: raw zips plus a DOSBox Pure `.conf` beside each

## Why

The user has eXoDOS 6.04 (7,666 DOS games, 523 GB) at `/Volumes/RetroRocket/eXoDOS/` and wants every game in storage's `dos/` so sync-roms puts them on handhelds like any other system. The eXo drive stays as it is; storage gets a copy. eXoScummVM (still downloading) gets its own design later, as do tags and collections from eXo's metadata.

## What was checked (2026-12-01)

- **Layout of the pack.** `eXo/eXoDOS/<Title (Year)>.zip` holds one folder `<short>/` with the game (CD games' images in `<short>/discs/`). Each game's DOSBox config is `eXo/eXoDOS/!dos/<short>/dosbox.conf` inside `Content/!DOSmetadata.zip`, beside `<Title (Year)>.bat` (so the zip's stem names the `!dos` folder). `Content/GameData/` is manuals and extras, not games.
- **ScreenScraper knows the raw zips.** 50 random zips looked up on system 135: 44 matched by hash, 6 by name and size, none missed. The zips go to storage byte for byte, never renamed or repacked.
- **DOSBox Pure runs the raw zips** (core 0.9.9 on the Mac's RetroArch): the zip is drive C: with the `<short>/` folder in it. Without a `.conf` its start menu lists every program and the user picks one (once, with Set Auto Start). With `dosbox_pure_conf = "outside"` it reads `<zip stem>.conf` beside the zip and runs its settings and `[autoexec]`: 11th Hour mounted all four CUEs from inside the zip with `imgmount d "C:\11thHour\discs\1.cue" -t iso` and ran eXo's `run.bat` menu. `mount` only takes host folders (beside the zip, never inside it); `subst a: C:\AirBucks\floppy` does mount a folder of the zip as a drive.
- **What the configs do.** Of 7,666: 1,784 start through eXo's `run.bat` menu (sound card choice), 1,316 mount disc images (13 several at once), 3,725 set a fixed `cycles`, 720 a non-SVGA `machine` (CGA, Tandy, PCjr, Hercules). A dry classification of the `[autoexec]` mounts: 7,333 convert directly, 303 need `subst`, 13 mount C: on a subfolder of the game (approximate), 17 mount another game's folder (no `.conf`).
- **Per firmware** (`dosbox_pure_conf` lives in RetroArch's per-core `<config dir>/DOSBox-pure/DOSBox-pure.opt` when `global_core_options` is false, the default everywhere below):

| Layout | Core option | `.conf` in the game list | Verdict |
|---|---|---|---|
| `spruce` | `RetroArch/.retroarch/config/DOSBox-pure/DOSBox-pure.opt` on the card; launch scripts never rewrite it, updates may replace it | shown (`conf` is in `Emu/DOS/config.json` `extlist`); PyUI honours `ignoreList` (exact names) | `.conf` |
| `esde` (Android) | `/storage/emulated/0/RetroArch/config/DOSBox-pure/DOSBox-pure.opt` (the config dir is `rgui_config_directory` in the device's `retroarch.cfg`), over adb | shown (`.conf` is a `dos` extension); `<hidden>true</hidden>` hides it | `.conf` |
| `emudeck` | `~/.var/app/org.libretro.RetroArch/config/retroarch/config/DOSBox-pure/DOSBox-pure.opt`; EmuDeck writes `"inside"` there on every setup and update | as ES-DE | `.conf` |
| `knulli` | configgen rewrites the core options every launch; `dos.retroarchcore.dosbox_pure_conf=outside` in the system conf passes through (whether Scarab reads it from `system/knulli.conf` is unverified) | not listed (`.conf` isn't a `dos` extension) | `.conf` once verified on the device |
| `muos` | on internal storage (`/opt/muos/share/info/config/`), not on the card | shown | zips only |
| `allium` | `Saves/CurrentProfile/config/...` | shown, no way to hide | zips only |
| `rocknix` | internal storage | `.zip` isn't a `pc` extension: the games don't show at all | DOS off: `systems.json` `dos.folders.rocknix` becomes `null` (the user's decision; `.dosz` on ROCKNIX is a follow-up) |
| `onion`, `nextui` | no `dos` folder | | none |

## Approaches considered

1. **Raw zips plus a generated `.conf` beside each (chosen).** Storage keeps eXo's zips byte for byte (ScreenScraper matches them by hash), eXo's tuning comes along in a few KB per game, and a game without a `.conf` still runs from the start menu.
2. **Raw zips only.** Simplest, but every game needs a pick in the start menu, multi-disc and floppy games need fiddling, speed and machine settings are lost.
3. **Repacked `.dosz` with `DOSBOX.CONF` inside (`"inside"`).** One file per game, but the hashes no longer match ScreenScraper and 523 GB is rewritten. Dropped.

## Design

### Storage

- `dos/<Title (Year)>.zip`: eXo's zip, unchanged. The ROM, like any other system's.
- `os/dosbox/conf/<Title (Year)>.conf`: the converted config, named by the zip's stem. Outside `dos/`, so scraping, the editors, tags, Surprise and storage listings of `dos/` never see it (precedent: `os/portmaster/gamedata/`). Written only by `exo import`. Add the row to CLAUDE.md's storage table.

### `sync-roms exo import PATH [--dry-run] [--yes]` (new command `exo`, second word `import`)

`convert` is taken (`cards layout`); `exo` leaves room for `exo import` of eXoScummVM later. PATH is the pack's root (`/Volumes/RetroRocket/eXoDOS`), recognised by `eXo/eXoDOS/` and `Content/!DOSmetadata.zip`; anything else fails naming what's missing. Reads the pack, never writes to it.

1. **List** `eXo/eXoDOS/*.zip` (with `os.scandir`) and the `!dos/<short>/` folders of `!DOSmetadata.zip`; pair each zip with its folder by the `<stem>.bat` in it. A zip with no pair gets no `.conf` (reported).
2. **Convert** each pair's `dosbox.conf` (rules below) in memory. Report counts: converted, with `subst`, approximate (listed), skipped (listed, with the reason).
3. **Plan the zips** with `upload.plan_rom_upload(PATH/eXo/eXoDOS, "dos", inventory.files("dos/"))`: new, changed (size differs: an eXo update), same. Ignored ROMs (`ignored.json`) are left out, as `upload` does.
4. **Plan the confs**: new, or changed by content (read the storage copy through `shared`/`s3` reads, small files), against `os/dosbox/conf/`. A storage `.conf` whose zip isn't in this import is left alone.
5. **Confirm** once (sizes and counts; `--yes` skips it; storage must be writable), then `upload.run_uploads` for the zips and the confs (confs written from a temp folder). `--dry-run` stops after the report. A rerun picks up where an interrupted one stopped (same-size zips are skipped).
6. **Scrape** at the end like `upload` (`scrape_uploaded("dos")`: `scrape dos --all` and `scrape art`), asked first since 7,666 lookups take hours.

### Conversion rules (`exo_conf.py`, pure functions, tested on real configs copied into fixtures)

- **Sections.** Keep the settings DOSBox Pure reads: `[dosbox]` (`machine`, `memsize`), `[cpu]` (`core`, `cputype`, `cycles`), `[sblaster]`, `[gus]`, `[speaker]`, `[midi]` `mididevice`, `[joystick]`, `[dos]`, `[voodoo]`, `[composite]`. Drop `[sdl]`, `[render]`, `[serial]`, `[ipx]`, `[ethernet]`, `[printer]`, `[parallel]`, `[log]` and every line holding a host path (`mapperfile`, `romdir`, `soundfont`, anything with `.\`). Comments go.
- **`[autoexec]`**, line by line, `<short>` the game's folder:
  - `mount c .\eXoDOS\<short>[\] [options]`: removed; after the first `c:` add `cd \<short>`.
  - `mount c .\eXoDOS[\] [options]`: removed (the zip's root already holds `<short>\`; eXo's own `cd <short>` follows).
  - `mount <x> .\eXoDOS\<short>\<sub> [-t ...]` (x not C): `subst <x>: C:\<short>\<sub>`. Floppy and cdrom types are lost: such a game is reported as "subst".
  - `mount c .\eXoDOS\<short>\<sub>`: removed, `cd \<short>\<sub>` after `c:`; reported as "approximate".
  - `imgmount ... <path>`: each `.\eXoDOS\<short>\<p>` or `.\<p>` becomes `C:\<short>\<p>`, quoted.
  - A mount of another game's folder, of `.\eXoDOS` on another drive, of a host path (`..\`, `.\util\`), or a line that doesn't parse: no `.conf` for that game, reported with the line.
  - Everything else is kept as it is (`call run`, `choice`, `boot`, `cls`, `cycles` changes...).
- Output is CRLF text, deterministic (same input, same bytes), so a rerun uploads nothing new.

### Sync: the `.conf` beside its zip (`dosbox_conf.py`)

- On `spruce`, `esde`, `emudeck` and `knulli` cards, after the ROMs are copied: for each `dos` ROM on the card that storage has a `os/dosbox/conf/<stem>.conf` for, write `<ROM folder>/<stem>.conf` when missing or different (as ROM download jobs: compared by size like ROMs, read from the local mirror when the sync uses one, else storage). Guest cards get only missing ones (a guest sync never overwrites).
- `downloads.find_extras` keeps a `.conf` while its `.zip` is listed (like `.psvita`), so a deselected game's `.conf` goes with its zip and nothing else needs tracking.
- The local mirror (`mirroring.py`) keeps the confs of the cards' `dos` games.
- The size budget ignores them (a few KB).
- Dry runs say how many they would write.

### Sync and `config apply`: DOSBox Pure reads them

- **spruce**: set `dosbox_pure_conf = "outside"` in the card's `RetroArch/.retroarch/config/DOSBox-pure/DOSBox-pure.opt` on every sync and `config apply` (line edited in place, other lines and line ends kept, file created with that one line when missing, `RetroArch/` missing: skipped with a warning). Add each `.conf` name to `Emu/DOS/config.json` `ignoreList` through `spruce_emu` (its `owned` record already removes only the names sync added).
- **esde (Android)**: `config apply` writes the same line over adb into `<rgui_config_directory>/DOSBox-pure/DOSBox-pure.opt` (read from the device's `retroarch.cfg`, default `/storage/emulated/0/RetroArch/config`). The gamelist marks each `.conf` `<hidden>true</hidden>` (the `hidden` set `build_scrape_plan` already takes for discs).
- **emudeck**: `config apply` writes the line in the flatpak's `.opt` and says that EmuDeck sets it back to `inside` when it updates, so `config apply` must run again after one. Gamelist as ES-DE.
- **knulli**: `knulli_conf` adds `dos.retroarchcore.dosbox_pure_conf=outside`. First verified on a Knulli device (core options in RetroArch's quick menu show "outside" after a launch); if it doesn't take, Knulli cards get zips only and the line is dropped.
- Every place that sets `dosbox_pure_conf = "outside"` also sets `dosbox_pure_menu_time = "0"` (Knulli: `dos.retroarchcore.dosbox_pure_menu_time=0`).
- Set whether or not the card syncs `dos` (harmless without a `.conf`, and the user may add DOS later).

### Playing

Pick DOS games in the card editor as for any system; sync copies `<Title (Year)>.zip` and `<Title (Year)>.conf` into the layout's DOS folder; the frontend lists only the zip; launching it starts RetroArch's DOSBox Pure, which mounts the zip as C:, reads the `.conf` and runs eXo's startup (straight into the game, or eXo's `run.bat` menu). Saves land in RetroArch's saves folder as DOSBox Pure's overlay zip, which Syncthing already syncs.

## Non-goals

- eXoScummVM, tags and collections from eXo's metadata (own designs).
- DOS on ROCKNIX (turned off here; it needs `.dosz`), muOS and Allium `.conf` support (zips only there).
- eXo's alternate launchers, ScummVM choice, multiplayer and the eXo GameData extras.
- Renaming a `dos` ROM with `upload --replace` doesn't move its `.conf` (rare; the next `exo import` writes the new name's).

## Anti-goals

- Never write to the eXo drive.
- Never repack, rename or recompress a zip.
- Never put a `.conf` in `dos/` or anywhere the editors list games.

## Decisions (the user's)

- Raw eXo zips in storage, a `.conf` beside each on the card, ScreenScraper for scraping (eXo's metadata only later, for tags and collections).
- DOS is off on ROCKNIX until it gets `.dosz` support.
- Quitting a game returns to the game list: `dosbox_pure_menu_time = "0"` ("exit emulator immediately after auto started game ends") is set with `dosbox_pure_conf`. Checked on the Mac: with it, the `exit` that ends eXo's autoexec makes the core ask RetroArch to shut down ("[Environ] SHUTDOWN") and the game closes; without it DOSBox Pure refuses `exit` and stays at a DOS prompt. It also applies to games started from the start menu with Set Auto Start. The value isn't offered on statically linked RetroArch builds (iOS), none of which sync-roms targets.

## Calls made in the design (check these)

- **Knulli is built in this plan**, with its `.conf` writes and the `knulli_conf` line. The last step of the plan is the device check; if the option doesn't take, the Knulli line and Knulli's place in the `.conf` layouts are removed before merging (zips still sync).
- **A `.conf` beside its `.zip` in a card's DOS folder is never uploaded** (`downloads.never_uploaded`, the same pairing as the `find_extras` rule), so `upload` and `diff` from a card skip them instead of sending them to `dos/`.
- **An eXo update that changes a zip's size** is handled like `upload` handles a changed file: overwritten, scrape state kept (its hash is recomputed since `hashes.json` is keyed by size and mtime). Its metadata stays from the earlier version; `scrape dos --replace` refreshes it if wanted.

## Left to the builder

- Module and helper names, how the conf plan reads storage in bulk, the report's wording.
- Tests: conversion fixtures copied from real eXo configs (one per rule, including 11th Hour, Air Bucks, a C:-subfolder and an other-game case), the `.opt` line editor, the `find_extras` keep rule, the import plan against a fake pack, README and CLAUDE.md updates (`exo` command row, storage row, `What sync puts on a card`).
