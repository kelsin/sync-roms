## Playing on a computer

`sync-roms play` runs a game from storage on the computer you are sitting at, without a card. It covers the systems whose games are PC-style folders and disk images:

| System | Id | Emulator |
| --- | --- | --- |
| DOS | `dos` | DOSBox Staging (uses the game's DOSBox config from `os/dosbox/conf/`) |
| Windows 3.x | `windows3x` | DOSBox Staging |
| ScummVM | `scummvm` | ScummVM |
| Apple IIGS | `apple2gs` | MAME |
| Interactive fiction | `if` | Gargoyle |
| DREAMM games | `dreamm` | DREAMM |

These games come from the [eXo packs](eXo-packs).

```
sync-roms play                    # pick from every game
sync-roms play dos                # pick from the DOS games
sync-roms play dos 1 ton          # start the one game that matches "1 ton"
```

With a name that matches one game it starts at once. Otherwise a picker opens (it needs a terminal; without one the matches are listed). The first time, the game is unpacked into the local library; later runs start it straight away, and a file that changes in storage is only noted (`⟳` in the picker, a line when you start it); reset the game (`R` in the picker, or `play reset`) to copy it again. `play` only reads storage.

### The picker

Enter plays the highlighted game. The Size column shows 📦 the game's size in storage, or 💾 its size on this computer once it is installed; a ✓ marks an installed game and `⟳` one that changed in storage since. The highlighted game's scraped picture shows at the right, as in the editors' games lists (none while storage can't be reached, and none for interactive fiction or DREAMM games).

| Key | Does |
| --- | --- |
| `i` | install the game without starting it |
| `e` | edit an installed DOS or Windows 3.x game's local `play.conf` (`$VISUAL`, then `$EDITOR`, then the system's text editor); your edits stay until a reset |
| `s` | filter menu: system, tags and local only (only games already on this computer) |
| `c` | clear the filters and the `/` search |
| `t` | tag the game (not interactive fiction or DREAMM games) |
| `R` | reset: delete the game's local copy and saves (asks first) |
| `/` | search |

When the filters match no game the list says so, and `s` and `c` still work. After a failed install, edit or launch the picker waits for Enter so you can read why.

### Offline

When storage can't be reached (an unmounted share, an unreadable bucket) the picker shows only the games already on this computer, with "storage unreachable: local games only"; tags and installing are off. An installed game starts without storage. A game unpacked by an older version needs one launch, or `i`, with storage reachable first. The Apple IIGS BIOS is compared with storage only while storage is reachable.

A game whose title is `check` or `reset`, or a query that begins with a system id, must be typed with the system first: `play dos check`. Lowercase `if` is the interactive fiction system id, so a query starting with the word must be capitalised to be a title: `play If Only`.

### Installing the emulators

`sync-roms play check` lists each emulator, whether it is found, and the install command when it is missing. They are:

| Emulator | macOS | Windows |
| --- | --- | --- |
| DOSBox Staging | `brew install --cask dosbox-staging` | `winget install DOSBoxStaging.DOSBoxStaging` |
| ScummVM | `brew install --cask scummvm-app` | `winget install ScummVM.ScummVM` |
| MAME | `brew install mame` | `winget install MAMEdev.MAME` (it isn't added to `PATH`) |
| Gargoyle | `brew install --cask gargoyle` | download from https://github.com/garglk/garglk/releases |
| DREAMM | download the DMG from https://dreamm.aarongiles.com/ | download from https://dreamm.aarongiles.com/ |

Windows is untested.

### The local library

Unpacked games live in `<data folder>/play/<system>/<game>/` (the data folder is `~/.sync-roms` by default). Saves the game writes stay there too and are never uploaded; `saves stash` doesn't read them. `sync-roms play reset SYSTEM GAME` deletes one game's copy and its saves (it asks first; `--yes` answers). `play check` lists what the library holds. DREAMM is given `<game>/home` as its user folder, so its settings and saves stay in the library too. ScummVM writes its own global preferences file (in its usual place for your system) besides the saves in the library; `play reset` doesn't touch it.

### What can't be played

- An Apple IIGS game on a hard-disk image needs the CFFA2 ROM (`a2cffa2.zip` in storage's `BIOS/`); until it is there such games are listed as blocked.
- Apple IIGS games that need disk swapping or have no disk image, Windows 3.x zips without a single top folder holding a `WINDOWS` folder, and interactive fiction with no story file are blocked, with the reason shown.
