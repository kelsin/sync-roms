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
