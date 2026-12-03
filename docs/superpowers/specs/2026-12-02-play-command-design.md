# `sync-roms play`: play dos, scummvm, apple2gs and windows3x games on a Mac or Windows PC

## Intent

Storage holds the eXo games as plain zips (`dos/`, `windows3x/`, `apple2gs/`, `scummvm/`), so eXo's own launchers can't be used. `play` gets one running on the desktop without eXo: it checks the emulator is installed (and says what to install if not), copies the game from storage into a local library the first time, and runs it. A game played before is relaunched from its own local folder, so its saves and state are still there. Saves stay local and never go back to storage.

## Goals

- `sync-roms play [SYSTEM] [GAME]` on macOS and Windows (Linux is a non-goal, not forbidden).
- `sync-roms play check` reports, per system, whether its emulator is found and, if not, the install command.
- Bare `sync-roms play` opens a Textual picker over the four systems' games (search, system filter, shows played / not played). `play SYSTEM QUERY` skips it when the query matches one game.
- Reuses `inventory.py` (the storage cache) for listings, `names.title` for scraped titles, `shared.read` for `games.json` and the confs, and the existing storage access (`s3.py`).

## Non-goals / anti-goals

- No GUI toolkit (decided: CLI, Textual picker only).
- Never installs anything; it prints the command.
- Nothing is written to storage, ever (saves included).
- Not a launcher for eXo's `.bat` files or LaunchBox, and no eXo tools needed.
- No syncing of local state between machines.

## Approaches considered

1. **Standalone emulators + Textual picker (chosen).** DOSBox Staging, ScummVM, MAME. Native, per-game folders keep saves apart, no RetroArch needed.
2. RetroArch + cores: reuses handheld settings, but one more large install and per-game save/state isolation is harder.
3. Tkinter/Qt GUI: rejected by the user; CLI is enough.

## Design

### Library

`<data_dir>/play/<system>/<zip stem>/` (`store.data_dir()`):
- `game/` the zip's contents, unpacked as is (cache-friendly: skipped when `play.json` says the storage tag still matches).
- `play.json`: `{"tag": storage tag of the zip (inventory.tag), "played": ISO date, "count": n}`.
- Per-system extras below (`home/` for MAME, `saves/` for ScummVM).

First play of a game unpacks it, writes `play.json`, runs it. Later plays go straight to the emulator and never re-copy, even if storage's tag changed (saves live in or beside `game/`); a changed tag is only mentioned, and `play --refresh`-style mode flags don't exist (CLAUDE.md: new mode = new command), so a re-copy is `play reset SYSTEM GAME`, which deletes the local copy after asking. Zips are read in place from a folder storage and downloaded to a temporary file from a bucket (as `scummvm_unpack.source` does), and a space check precedes unpacking.

### Per system

- **dos, windows3x**: DOSBox Staging (`dosbox`). The converted conf (`os/dosbox/conf/<stem>.conf`, `os/dosbox/conf/windows3x/<stem>.conf`) already has `[cpu]`, `[sblaster]` and an `[autoexec]` that does `cd ..`, `c:`, `cd \<Top>` and starts the game, so `play` writes `game/../play.conf` = the conf with `mount c "<game/>"` inserted first in `[autoexec]`, and runs `dosbox -conf play.conf`. Games' own saves land in `game/`. DOSBox-Pure-only keys are ignored by Staging.
- **scummvm**: native ScummVM. `os/scummvm/games.json` gives the zip's `version` folder and `engine:gameid`; unpack that folder (reusing `scummvm_unpack`'s file-by-file logic) to `game/`, run `scummvm --path=<game/> --savepath=<saves/> <engine:gameid>`.
- **apple2gs**: MAME. The machine zip `BIOS/apple2gs.zip` is copied (once) into `<data>/play/mame-roms/`; run `mame apple2gs -rompath <mame-roms> -flop3 <disk image>` (single-image zips; the multi-image ones are the open item from the eXo design and are marked "not supported yet" in the picker until a spike settles it), with `-cfg_directory`/`-nvram_directory`/`-state_directory` under `<library>/home/` so progress is per game.

### Program check

`play/tools.py` table `{system: Tool}`: executable names to look up (`shutil.which`, plus the standard macOS app bundle path and Windows Program Files paths), a minimum-version probe where it matters, and per-OS install hints: macOS `brew install --cask dosbox-staging scummvm-app` / `brew install mame`; Windows `winget install DOSBox-Staging.DOSBox-Staging ScummVM.ScummVM MAMEDev.MAME` (ids verified when building). A missing tool makes `play` stop before copying anything, print the hint, exit non-zero; `play check` lists all.

### CLI

New command `play` per CLAUDE.md's CLI rules (`commands.build_parser`, `COMMANDS`, `cli.TOPICS`, `cli.SUBCOMMANDS`, `second_words`: `check`, `reset`), wiki page entry in `wiki/Commands.md` and `Getting-started`-level doc (a new `wiki/Playing-on-a-computer.md`, in `_Sidebar.md`), tests per `tests/test_wiki.py` rules. Picker module `play_picker.py` (Textual, already a dependency).

## Constraints

- Python 3.12, `uv`; Windows path handling (`os.path`, no shell strings, `subprocess` with arg lists); tests use `helpers`/`isolate`.
- Storage rules in CLAUDE.md apply (inventory only, `s3.check_root`, catch `s3.ERRORS`).
- The user said not to touch the NAS for saves, and to reuse the storage cache.

## Left to the builder

- Exact MAME command line and BIOS file names for the IIGS (spike), whether `dosbox` needs `-noconsole` on Windows, picker layout, winget ids, how "played" rows sort.
- Whether launching waits for the emulator and records playtime (not required).

## Settled after the builder check

Answered by the repo (checked against real storage files):
- `game/` is the zip's contents as is, so the zip's single top folder (`1Ton/`) is a child of the mount root. The conf's `cd ..`, `cd ..`, `c:` are no-ops at the root and `cd \1Ton` then works. Tests use a real conf and zip shape as fixtures.
- Windows 3.x zips are self-contained (`WINDOWS/`, `AUTOEXEC.BAT`, `CONFIG.SYS` inside the game folder), and the converted conf has the same shape as DOS's, so they take the same path. A spike confirms one game boots; if it doesn't, that system is gated like the IIGS multi-image games.

Calls made (not the user's):
- `play` covers only zips in the four storage folders plus their `os/dosbox/conf` conf and `games.json` entry; the `os/exo/` extras are out of scope. A game with no conf or `games.json` entry shows greyed with the reason.
- ScummVM unpacking shares one file-by-file helper extracted from `scummvm_unpack` (the card-specific `.scummvm` and `.sync-roms-files` parts stay there); `scummvm_compat` Broken games are hidden as the card editor does, unless the user names one.
- Space check: unpacked size from the zip directory plus 64 MiB, like `spruce_os`. `play reset` is the only cleanup; `play check` also lists local copies and their size.
- A changed storage tag shows as a `⟳` mark in the picker and a line on stdout; it never re-copies.
- `play SYSTEM QUERY`: case-insensitive substring on the scraped title and file name; one match plays, several open the picker prefilled, none is an error; with no terminal, several matches or no query is an error listing the matches (exit 2).
- `mount c` path is quoted; Windows backslashes need no escaping in DOSBox. Binary lookup covers the macOS bundle path and Windows Program Files.

## Added: the eXoIF and eXoDREAMM packs (user: "both if possible")

These have no storage system; `play` reads their zips from the archive, `os/exo/eXoIF/eXo/eXoIF/*.zip` (2331) and `os/exo/eXoDREAMM/eXo/eXoDREAMM/*.zip` (62), listed through `inventory`. Picker systems: `if` and `dreamm`. Titles are the zip stems (no scrapes). Same library, copy-on-first-play and space check as the rest.

- **if**: each zip has a folder per interpreter (`Lectrote/`, `WinFrotz/`, ... each with `launch.file` and the story file) or per old computer (`TI99/`, `BBC Micro/`, ...). Interpreter: Gargoyle (macOS `brew install --cask gargoyle`, Windows via its release; hint verified when building), run on the story file. Games whose story file Gargoyle can't play (the retro-computer ones; decided from the file extension, Gargoyle's supported list kept in `play/tools.py`) are greyed in the picker as "needs a retro-computer emulator". Saves go to the game's local folder (Gargoyle's `--save`/working directory, builder's call).
- **dreamm**: the DREAMM emulator, which the pack's `utilDRM.zip` ships for Windows. First build step is a spike: confirm a DREAMM build exists for macOS and how a game is started from the command line. If macOS has none, `dreamm` is Windows-only and `play check` says so on a Mac. The `!DREAMMmetadata.zip` and `.part` files in `os/exo/eXoDREAMM/` mean `exo archive` must be rerun before DREAMM games are all listed; a `.part` is never listed (`s3.junk`).

## Spike results (Task 1, run on macOS 27, arm64, 2026-12-02)

Installed for the spike: `brew install --cask dosbox-staging gargoyle` (ScummVM.app was already there), DREAMM 4.0 from `https://dreamm.aarongiles.com/releases/dreamm-4.0-macos.dmg` copied to `~/Applications/dreamm.app`. Nothing was written to storage. "Ran" below means the process stayed up for the test window or exited 0 and left the expected files; no screen was watched, except where a MAME screenshot is named. Windows paths and winget ids were not verified anywhere (no Windows machine): they are marked unknown.

### Executables (macOS)

| Tool | Binary | Version |
|---|---|---|
| DOSBox Staging | `/Applications/DOSBox Staging.app/Contents/MacOS/dosbox` | 0.83.1 |
| ScummVM | `/Applications/ScummVM.app/Contents/MacOS/scummvm` | 2026.4.0 |
| MAME | `/opt/homebrew/bin/mame` | 0.289 |
| Gargoyle | `/Applications/Gargoyle.app/Contents/MacOS/Gargoyle` | 2026.2 |
| DREAMM | `~/Applications/dreamm.app/Contents/MacOS/dreamm` | 4.0 (macOS ARM64) |

Windows: unknown for all five (do not guess; Task 5 looks in `shutil.which` and marks Program Files paths as unverified).

### dos: works

`game/` is the zip unpacked as is (`1 Ton (1996).zip` gives `game/1Ton/...`). `play.conf` is the storage conf with `mount c "<abs path of game/>"` inserted as the first line under `[autoexec]` (conf read as UTF-8, CRLF normalised, rewritten with LF).

```
/Applications/DOSBox Staging.app/Contents/MacOS/dosbox -conf <library>/<stem>/play.conf
```

Ran: the process stayed up (the conf's autoexec ends with `exit`, so a live process means the game was running). A variant whose game line was `@cd > c:\PWD.TXT` exited 0 by itself and wrote `C:\1TON`, proving `mount c` + `cd \1Ton` lands in the game folder. Notes: the conf's deprecated `cycles=` is accepted with a log warning (Staging prints it, nothing else); the primary config `~/Library/Preferences/DOSBox/dosbox-staging.conf` is also read first (pass `--noprimaryconf` if isolation is wanted; not tested). Staging has no `-noconsole` on macOS; Windows: unknown. Screenshot capture of the window failed (no screen-recording permission), so the picture was not seen.

### windows3x: works, but the mount root differs from dos and needs a conf tweak

Verified with `3DPC (1993).zip` (no CD) and `'Jongg CD!, The (1997).zip` (CD image). Same argv as dos. The rule that makes `win` start:

- `mount c` is the zip's single top folder (`game/<top>/`), not `game/`. Windows 3.x lives at `<top>/WINDOWS/` and the conf's `path=C:\;z:\;c:\windows\` needs it at `C:\WINDOWS`. With `mount c game/` the run failed (`Illegal command: win`, `File not found c:\windows\win.com`).
- Zip shapes seen across the 1138 zips (those with a conf; survey of zip directories): 1137 have exactly one top folder, 1136 of them hold `WINDOWS/` directly under it. 287 also have a nested `<top>/<top>/` game folder (as `3DPC`, where `cd \3DPC` then works); 833 do not (the game's files sit directly in the top folder, as in Jongg, and `cd \<top>` fails harmlessly). 1 zip has no `WINDOWS/` in the top folder (`101 Dalmatians - Escape From DeVil Manor (1997).zip`: unverified, gate or fall back to `mount c game/`).
- 1054 of the confs `imgmount d "C:\<top>\cd\<file>" -t cdrom`. With C = top folder and no nested `<top>/<top>/`, that path is wrong. Rewriting the prefix `C:\<top>\` to `C:\` in the conf (when `<top>/<top>` is not a directory) made it work: DOSBox logged `MSCDEX installed` and Windows started (`WINDOWS/WIN386.SWP` and `MSACM.INI` were written, the process stayed up). Without the rewrite: `IMGMOUNT: ... Can't create drive from file`. 3DPC (nested) needed no rewrite.
- Jongg's conf has a `pause`, so it waits for a key; that is the conf's own behaviour.
- DOSBox Staging runs it at the conf's `cycles=65000`. Not seen on screen; "Windows started" is inferred from files written and the live process.

Task 3/5 rule: windows3x `mount c` = the one top folder; rewrite `C:\<top>\` to `C:\` in the conf lines when `<top>/<top>/` does not exist.

### scummvm: works

`os/scummvm/games.json` `version` is the folder under the zip's top folder (`g/<zip stem>/<version>/`). Tested with `Adventures of Robin Hood, The (DOS).zip` (`lilliput:robin`, version folder equal to the top folder name, so the path is `g/<stem>/<stem>`).

```
/Applications/ScummVM.app/Contents/MacOS/scummvm --no-fullscreen --path=<game/<stem>/<version>> --savepath=<library>/<stem>/saves lilliput:robin
```

Ran: process stayed up 10 s with `--debuglevel=1` logging SDL/OpenGL init and no error; `scummvm --detect --path=<same>` reports `lilliput:robin  The Adventures of Robin Hood (DOS/English)` (and the three other languages). Nothing was seen on screen. `--no-fullscreen` is optional. ScummVM still writes `~/Library/Preferences/ScummVM Preferences` (not tested whether launching by id with `--path` adds a game entry; `--no-config`-style isolation untested). Windows: unknown.

### apple2gs: works for floppy images; hard-disk images cannot run with the BIOS in storage

`BIOS/apple2gs.zip` (11 files, includes the four the `apple2gs` driver needs: `341s0632-2.bin`, `344s0047.bin`, `341-0728`, `341-0748`) passes `mame apple2gs -rompath <dir with the zip> -verifyroms`: `romset apple2gs is good`. Copy it unchanged to `<data>/play/mame-roms/apple2gs.zip`.

Working line (floppy, single image; `-flop3` is the 3.5" drive and takes `.po` and `.2mg`):

```
/opt/homebrew/bin/mame apple2gs -rompath <data>/play/mame-roms -flop3 <Game.2mg|Game.po> -cfg_directory <lib>/home/cfg -nvram_directory <lib>/home/nvram -state_directory <lib>/home/state -skip_gameinfo
```

(create the three `home/` folders first; MAME did write `cfg/apple2gs.cfg`, `cfg/default.cfg`, `nvram/apple2gs/rtc`). Verified with a headless run (`-video soft -window -nothrottle -sound none -autoboot_script <lua taking manager.machine.video:snapshot()> -seconds_to_run 90`, that is test-only): `Aaargh! (1988)/Game.2mg` booted to the game's village scene (screenshot read), and `Bard's Tale - Tales of the Unknown, The` with `-flop3 game.po -flop4 Characters.2mg` showed the Interplay title screen. So two floppies map to `-flop3` and `-flop4` (a second floppy; `-flop1/-flop2` are the 5.25" drives and don't take `.2mg`).

Failures: a 5 MB `.po` (`3D-Triss`) with `-flop3` fails: `Fatal error: Device Apple/Sony 3.5 DD (400/800K GCR) load failed: Unable to identify image file format`. `-sl7 cffa2 -hard1 <.po>` fails: `cffa20eec02.bin NOT FOUND (tried in a2cffa2 apple2gs)`; `cffa202`, `scsi`, `hsscsi`, `cmsscsi` likewise need ROM files (`cffa20ee02.bin`, `341-0437-a.bin`, `341-0803.bin`, `cms scsi ii interface card rom 3-1-90.bin`) that are not in `BIOS/apple2gs.zip`, nor anywhere found in `BIOS/`, `mame/`, `arcade/`. MAME's `apple2gs` has no built-in hard-disk media (`-listmedia` shows only floppies), so hard-disk images need `a2cffa2.zip` (the CFFA2 card ROM) added to MAME's rompath, which is a data decision for the user (not made here; the slot line would then be `-sl7 cffa2 -hard1 <image>`, untested).

Rule separating playable from gated (computed over all 460 zips by image-file size, images being `.po .2mg .hdv .dsk .do .woz .nib`; floppy = size <= 1,000,000 bytes: 800K `.po` = 819200, `.2mg` = 819264+):

- Playable now: zips whose images are all floppies, at most 2 of them: 74 with one floppy (`-flop3`) and 33 with two (`-flop3`, `-flop4`, in sorted file name order; `Game`/`Disk1` first, unverified for order). Floppy-only zips with 3+ images (6 with 3, 2 with 4, 1 with 6, 1 with 7) need disk swapping: gate them.
- Gated ("needs a hard-disk ROM" or "multi-disk"): every zip with any image over 1,000,000 bytes (312 with a single 5 MB `.po`, 8 with two, 1 with three; 10 with one floppy plus one hard disk, 9 with two floppies plus one, etc.). That is about 345 of 460 gated today; the 312 single-hard-disk games are the bulk and would become playable with the CFFA2 ROM.
- Images in the zip besides disk images (`config.txt`, `Extras/*.pdf`) are ignored.

Windows: MAME's Windows path unknown (`winget` id `MAMEDev.MAME` unverified).

### if (eXoIF): Gargoyle starts on a story file; per-variant folders map by `launch.file`

Zip layout: `<stem>/<interpreter or computer>/launch.file` plus the story file(s); `launch.file` is one line, the file to launch (`905.z5`, `GoldenVoyage.dat`, `gamedat1.dat`, `1893.gam`, `corrupt.mag`, `elvis.cas`, ...). A folder with its own `menu.txt` (e.g. Magnetic) holds sub-folders each with their own `launch.file`.

Gargoyle: `/Applications/Gargoyle.app/Contents/MacOS/Gargoyle <story file>` started and stayed up (verified for `905.z5` from the `Lectrote/` folder; also stayed up for `GoldenVoyage.dat` and `gamedat1.dat`, but nothing was seen on screen, so whether `.dat` is recognised is unverified). It does not return until the window closes. Extensions Gargoyle's `Info.plist` registers (the list Task 5 should use): `taf agx a3c acd blb blorb ulx glb gblorb hex jacl j2 l9 mag plus saga tay gam t3 z3 z4 z5 z6 z8 zlb zblorb`; its plugins are advsys, agility, alan2, alan3, bocfel, git, glulxe, hugo, jacl, level9, magnetic, plus, scarier, scott, tadsr, taylor.

Folders by count (2331 zips): Gargoyle-playable interpreters are `WinFrotz` (111), `Lectrote` (106), `Gargoyle` (51, story `.dat/.saga/...` per game), `Level9` (18), `TADS` (8), `Magnetic` (7), `Hugo` (3), `Glulxe`, `Adrift` (`.blorb`, plays in Gargoyle's scarier? unverified), `Quest` (`.cas`, not Gargoyle). Everything else (`C64`, `ZX Spectrum`, `MS-DOS`, `Apple II`, `BBC Micro`, `TRS-80`, `CPC`, `Amiga`, `Windows`, ...) is a retro-computer or DOS/Windows build and is greyed. Rule: a zip is playable when some folder holds a `launch.file` whose target ends in a Gargoyle extension above; prefer `Gargoyle`, `Lectrote`, `WinFrotz`, `Level9`, `TADS`, `Magnetic`, `Hugo`, `Glulxe` folders in that order, never launching by the folder name alone. For zips with both `WinFrotz/` and `Lectrote/` the story file is the same file in both.

Windows install hint for Gargoyle: unknown. macOS: `brew install --cask gargoyle`.

### dreamm: macOS build exists and the CLI works

DREAMM 4.0 (28 Feb 2026) has a macOS DMG (`dreamm-4.0-macos.dmg`, 29 MB, contains `dreamm.app`, executable `Contents/MacOS/dreamm`). From the DREAMM 4.0 docs, command line: `dreamm -run <path-to-game>` (bypasses the frontend; the path may also be given without `-run`), `-option <name>=<value>` (repeatable), `-windowed`, `-fullscreen`, `-noconfig`, `-userpath <dir>`, `-install`, `-list`, `-help`, `-version`. User data is `~/Library/Application Support/Aaron Giles/DREAMM` (macOS; Windows `%APPDATA%\Aaron Giles\DREAMM`), portable mode is an empty `config.json` next to the executable.

The eXoDREAMM launcher (`util/launch_drm.bat`) runs `Emulators\DREAMM\<version>\dreamm.exe -option window/fixaspect=true|false -option window/fullscreen=true|false -run ".\eXoDREAMM\<game>\<variant>\"`, where the game zip's top folder holds one folder per variant (`Maniac Mansion (1987)/Floppy DOS`, `Floppy Enhanced v1.01`, `Other Languages/<language>`; `Loom` has `DOS CD VGA v42`, `Floppy EGA v1.1`, ...). The launcher lists the variants and asks; if there is one it starts it; `Other Languages` holds language sub-folders and is a second menu level. `util/dreamm.txt` maps each game to `4.0\dreamm.exe`.

```
~/Applications/dreamm.app/Contents/MacOS/dreamm -option window/fullscreen=false -run "<game/<stem>/<variant>/>"
```

Ran: with `Maniac Mansion (1987)/Floppy DOS/` the process stayed up for 12 s with no error output; not seen on screen. The binary checks for new versions at startup (network). Note `play` must pick the variant (a picker or the first) since there is no single game folder to pass. Windows: the pack's own `EXTDRM.zip` ships `emulators/DREAMM/3.0.1/dreamm.exe` (and `4.0\` per `dreamm.txt`); install path unknown.

### Findings that change Task 3/5

1. windows3x: mount root is the zip's top folder, plus the `imgmount C:\<top>\` rewrite (above); dos is unchanged (mount `game/`).
2. apple2gs: only floppy-only zips with at most 2 images play today (107 of 460); 312 single `.po` hard-disk zips need `a2cffa2.zip` added to storage's BIOS (user decision).
3. if: story file comes from each folder's `launch.file`; only Gargoyle-extension targets play; `.dat/.cas` targets unverified.
4. dreamm: playable on macOS; each game zip holds variants, so `-run` takes `<stem>/<variant>/`.
