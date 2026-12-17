## Syncing a card (`sync`)

```bash
sync-roms sync CARD     # or just: sync-roms CARD
sync-roms               # the current directory is the card
```

`CARD` is the root folder of the card (or any folder to sync into); from a clone of the repo, run `uv run --project CLONE sync-roms` in place of `sync-roms`. You pick a device, then the layout, which is the firmware the card is for (a device with only one isn't asked). The layout decides the ROMs and BIOS folders inside `CARD` (`src/sync_roms/data/layouts.json`), and each device lists its layouts as `firmwares` in `devices.json`, the first being the default:

| Firmware | ROMs / BIOS folders | Notes |
| --- | --- | --- |
| `esde` | `ROMs/` `BIOS/` | Android devices with ES-DE |
| `knulli` | `roms/` `bios/` (SD card SHARE partition, `/userdata`) | Default for the Anbernic H700 handhelds (not the RG SP or RG34XX SP), the Anbernic RG DS Plus, RG353PS, RG353VS and RG503, and the Miyoo Flip |
| `muos` | `ROMS/` `MUOS/bios/` | [muOS](https://muos.dev/) on the Anbernic H700 handhelds and the RG Vita Pro (its default). Folder names are matched ignoring case and separators |
| `onion` | `Roms/` `BIOS/` | Miyoo Mini, Mini Plus and Mini Flip, on [Onion](https://onionui.github.io/) |
| `allium` | `Roms/` `BIOS/` | The same devices, on [Allium](https://github.com/goweiwen/Allium), with the same folders |
| `spruce` | `Roms/` `BIOS/` | Miyoo Mini, Mini Plus, Mini Flip, Flip and A30, the Anbernic H700 handhelds and the MagicX Zero 40, on [Spruce](https://github.com/spruceUI/spruceOS) (spruceOS). Its own upper-case folder names (`SFC`, `MD`, `FC`, `PS`, ...) |
| `rocknix` | `roms/` `roms/bios/` | [ROCKNIX](https://rocknix.org/) on Anbernic, AYANEO, AYN and Retroid handhelds |
| `nextui` | `Roms/` `Bios/` | Anbernic H700 handhelds (the default on the RG SP and RG34XX SP), on [NextUI](https://nextui.loveretro.games/) (MinUI style). System folders are named `<Name> (TAG)`, the tag picking the emulator; BIOS files go in `Bios/<TAG>/`. A multi-disc game gets a folder of its own with its discs and `.m3u` |
| `emudeck` | `Emulation/roms/` `Emulation/bios/` | [EmuDeck](https://emudeck.github.io/) on the Steam Deck and Steam Machine. Wii U, Xbox 360 and Model 2 ROMs go in a `roms/` subfolder of their system folder. Part of its files go on the machine, not the card: see [EmuDeck](Layouts#emudeck) |

NextUI multi-disc limits: a game folder left empty after its game is removed stays; `.gdi` and `.ccd` track files aren't moved into the game folder; a `.bin` is matched to its `.cue` by name only.

Folder names are case-sensitive. Folders that don't exist are shown as "will be created" and are created after you confirm. If they can't be created (no permission), sync-roms stops before asking.

The device and layout you pick are saved in `cards.json` in the [data folder](Commands#data-folder), under the name of the `CARD` folder (e.g. `SHARE`). The next sync of a folder with that name uses the saved setup without asking. `--ask` (or `-a`) confirms it first; answer `n` to pick again and save the new choice. Give cards the same name if they should share settings; renaming a card's folder makes it a new card.

### What a sync does

1. **Pick a device and a layout** (a card's first sync). Only the systems that run well on the device are listed: those of the tier it names in `src/sync_roms/data/device-systems.json` (`tiers` is an ordered chain: the first lists its systems, each later one `add`s to the tier before), adjusted by your own overlay. Its first layout is highlighted. Or choose Full (every system) and any layout. Systems with no folder in the chosen layout are skipped.
2. **Edit the card**: every system with games picked on the card syncs. After the [Surprise](Editing-games#surprise) step, a sync in a terminal opens the [card editor](Editing-games#editing-a-cards-games-edit-games) on the card; `Esc` there goes on with the sync. Its bottom line also shows how much a sync would download (`⬇️  12.3 GB to download`: ROMs not on the card yet; scraped files and BIOS aren't counted), updated as you add games and collections.
3. **Confirm the plan**: a summary shows how many files will be fetched and their total size (e.g. `💿 ROMs: 120 to download (3.4 GB), 5 already present`). Local ROMs no longer in the card's games, and [RetroArch overlays](Layouts#retroarch-overlays) the card no longer gets, are listed and deleted first (after you confirm, default no), so the free space shown is accurate. A card file whose name differs from storage's only in case or Unicode form is renamed, and an unwanted one with the name (compared the same way) and size of a missing file is moved to its place; neither is downloaded or deleted. Then the totals (scraped media included, on layouts that take it) and the card's free space are shown and you confirm. When there isn't enough space and nobody can be asked (`--yes`, or no terminal), the sync fails with exit 1.
4. **ROMs, then BIOS**: ROMs download into the layout's ROMs folder (`<system>/`), then the BIOS files for the card's systems into its BIOS folder (RetroArch system-dir layout). A system's `rom_files` (MAME-style BIOS zips such as `gamate.zip`) are kept in storage's `BIOS/` too, but copied into that system's ROM folder instead, while it has ROMs to sync. Each file prints as soon as it finishes, as `[i/N] ✅ gba/Game.gba` (`i` is the count finished so far, not the file's place in the queue); in a terminal the files downloading right now are listed under the progress bar (fewer when the terminal is short). When the local folder name differs from storage's (e.g. a Knulli device), it prints `[i/N] ✅ genesis → megadrive/Game.md` (storage folder → local folder/file).
5. **The layout's own files**: APKs, [GPU drivers](Layouts#gpu-drivers) and 3DS updates, DLC and SD data (`esde`), the PICO-8 app, the Onion Surprise app, the spruceOS Quests app, RAOfflineProxy and Onion's themes, as listed under [What each layout gets](Layouts#what-each-layout-gets). Then come the `.psvita` files of [Vita games](#vita-games).
6. **Scraped data** for the card's games is installed from storage's `scrapes/` folder, converted for the layout (see [Scraped data on the card](#scraped-data-on-the-card)).
7. **Clean-up**: media on the card for ROMs the card doesn't have is removed, with no confirmation, and so are system folders left empty on Onion, Allium and Spruce cards.
8. **Collections** and their art are written for the frontend, then Onion's `surprise.json` and, on Spruce cards, the spruceOS update file (see [What each layout gets](Layouts#what-each-layout-gets)).
9. **Card tidy and eject**: a sync that wrote to the card creates `.metadata_never_index` in the card root, empties `.fseventsd` and puts a `.fseventsd/no_log` file in it (on any OS), so macOS doesn't index or log the card. On a Mac it also deletes the card's `._` files. When Spotlight is indexing the card, a Mac sync offers to turn that off with `sudo mdutil` first thing, before anything is written to the card (with `--yes` or no terminal it only prints the command; it isn't asked again at the end). `--no-clean` skips this tidy and that offer. A run with no failures then ends, on a Mac, with `diskutil unmountDisk` on the card's disk (removable or external disks only), so every volume on it is unmounted, and on Windows with the Shell's Eject verb on the card's drive (removable drives only), so the card can be pulled, unless `--no-eject` or `"eject": false` in `settings.json` says otherwise.

**Quests history.** A sync of a non-guest `spruce` card also merges the card's `Saves/quests-history.jsonl` (the completed quests the [Quests app](https://github.com/kelsin/quests/blob/main/docs/history-export.md) logs) into `quests-history.jsonl` in the data folder, and `config apply` does the same for spruce cards and, over adb, for an Android device's Quests app. The merge is safe to repeat: quests are matched by their id (older records by their fields), unreadable lines are skipped and the file is rewritten only when something new came in. A card with no history file is noted and skipped; a dry run reports the counts and writes nothing. The file stays on this computer, never in storage. It feeds the Quests page of [`site share`](Editing-games) and [`site publish`](Publishing-to-GitHub-Pages).

A run ends with one line: the files and bytes downloaded, the time it took, the listed ROMs not in storage and any failures. A second `Ctrl-C` during downloads stops at once and removes the partly downloaded files.

### Scraped data on the card

| Firmware | Media | Metadata |
| --- | --- | --- |
| `esde` | `ES-DE/downloaded_media/<system>/<type>/…` (every type) | `ES-DE/gamelists/<system>/gamelist.xml` |
| `knulli` | `<system>/images`, `videos`, `manuals`, named `Game-image.png`, `-thumb`, `-marquee`, `-fanart`, `-boxback`, `-titleshot`, `-video`, `-manual` | `<system>/gamelist.xml` with name, description, rating, date and the media tags |
| `rocknix` | same as `knulli` | same as `knulli` |
| `onion` | `<system>/Imgs/Game.png`, the 250x360 box art [made when scraping](Scraping#scraping-from-screenscraper-scrape) | `<system>/miyoogamelist.xml` with name and image |
| `spruce` | `<system>/Imgs/`, `Imgs_med/`, `Imgs_small/` QOI box art (`Game.qoi`), [made when scraping](Scraping#scraping-from-screenscraper-scrape) or by `scrape art`; never PNG, so PyUI doesn't prompt to convert | `<system>/miyoogamelist.xml` with name and, when the ROM has art, an `image` pointing at the `.qoi` |
| `allium` | same `Imgs/` box art as `onion` | a full `<system>/gamelist.xml`: name, image, rating, date, developer, publisher and genre |
| `muos` | `MUOS/info/catalogue/<system>/box/Game.png` (cover, then 3D box) and `preview/Game.png` (screenshot, then title screen), as uploaded | `text/Game.txt` with the description |
| `nextui` | `Roms/<folder>/.media/<ROM name>.png` (the picture the theme shows) | none |
| `emudeck` | `Emulation/tools/downloaded_media/<system>/<type>/…` (every type) | `gamelists/<system>/gamelist.xml` as for `esde`, on the machine running the sync (see [EmuDeck](Layouts#emudeck)) |

- For `esde` and `emudeck`, `<system>` is the system's ES-DE folder name (`sg-1000`, `n3ds`): systems that share a ROM folder, like `3ds` and `n3ds`, share its media and gamelist folders.
- muOS keeps its media in folders of its own, flat even for ROMs in subfolders. An existing `.txt` is rewritten only when the description differs.
- Knulli's main image is the miximage, or the screenshot if there is none.
- Existing gamelists are updated in place: only these tags are set, so favorites, play counts and an `<alternativeEmulator>` block stay.
- ROMs in subfolders get no Onion or Spruce art. NextUI's `.media` picture is the same kind of file, so ROMs of the same name in different subfolders of one system share it.
- A PICO-8 `.p8.png` cart with no scraped picture is used as its own picture (not on muOS or Spruce).

The clean-up of step 7 looks at every system in the layout, not only the ones you synced, and leaves systems whose ROM folder doesn't exist, and folders that aren't systems in `src/sync_roms/data/systems.json` (like ES-DE's `androidapps`), alone. It assumes the card's art comes from this app: on muOS it removes `box`, `preview` and `text` files in `MUOS/info/catalogue/<system>/` (names compared ignoring case; systems that share a catalogue folder, like the arcade ones, are judged together; `grid`, `manual`, `overlay` and the other catalogue areas are left alone). A muOS folder whose ROM folders hold no ROMs is skipped, so art isn't wiped from a card whose ROMs are elsewhere (muOS can keep them on SD2). Art you add by hand or install from a `.muxcat` set for ROMs that aren't on the card is removed too.

On `esde` and `emudeck` cards (not guest cards), step 7 also removes the synced systems' blank pictures (black or empty covers, miximages, title screens and screenshots: ScreenScraper's empty templates, since deleted from storage) when storage has no picture of that type for the game. A picture storage still has, or one that isn't blank, stays. `--no-delete` keeps and lists them, and `--dry-run` lists them.

### Vita games

On `esde` and `emudeck` cards every Vita game zip in `psvita/` gets a `.psvita` file beside it holding the game's title id (read from the zip's `param.sfo`), which is what ES-DE launches Vita3K with; the zip itself is left as it is for Vita3K to install. The `.psvita` file is kept while its zip is in the selection and deleted with the other unwanted files once it isn't. A synced Vita game also brings its DLC and newest update from `psvita/` (matched by the title id in the file names), on every layout; the editors and Surprise list only games.

### Unattended use

`--yes` answers every prompt with its default (deleting local files stays "no"; `upload`, `clean` commands, `themes publish`, `download pico8`, `cards export` (over an existing file) and `scrape match` go ahead with it, and without it ask (the `clean` commands with default no, the others with default yes) and exit 2 without a terminal). A first sync can skip the setup picker:

```bash
sync-roms sync /Volumes/SD --device anbernic-rg-35xxsp --layout knulli --yes
sync-roms sync /Volumes/SD --dry-run     # preview a saved card
```

Without a terminal and without those flags the pickers fail with the flag to use. Prompts read from a closed stdin take their default.

Exit codes: `0` done (or nothing to do, or you declined), `1` some files failed, `2` bad usage, `3` setup problem (credentials, storage, missing tool, unreadable data file), `130` interrupted. Errors go to stderr.

`--dry-run` shows the same free space as a sync (counting the ROMs it would delete as freed) and says when the downloads would not fit. `sync --dry-run --json` prints `{downloads, delete, kept, theme_remove, rename, missing, stale_media, blank_media, totals, free_space}`: `downloads` lists every file with its `kind` (scraped media as `scrape`, counted in `totals`), `kept` lists the card's ROMs outside the selection that `--no-delete` keeps (not the retired collections it keeps), `theme_remove` the PyUI theme folders a `spruce` card would lose, `rename` holds `{from, to}` pairs, `missing` has `roms` and `bios`, `stale_media` and `blank_media` count the media files and blank pictures it would remove, and `free_space` is in bytes.

The other `--json` documents: `devices` is a list of `{id, name, soc, systems, firmwares}` (`systems` a count), or one device's entry with its `systems` and `system_names`; `layouts` is the `layouts.json` entries plus `id` and `devices`; `games list` is `{full_systems, games}`, each game `{system, bucket, title}`; `cards list` is a list of `{name, device, layout, size, used, sized, full_systems, games, extras, guest, surprise, theme, collections, raofflineproxy}`; `diff` is `{system, only_local, only_bucket}`, the last two lists of `{path, size}`.

### List keys

Every list works the same way, vim-style with Emacs line editing:

| Key | Action |
| --- | --- |
| `j` `k` `↑` `↓` `^N` `^P` | move |
| `g` `G` | top / bottom |
| `^D` `^U` | half page |
| `^F` `^B` `PgUp` `PgDn` `^V` | page |
| `/` | filter: type words that must all match |
| `Enter` (while filtering) | pick the highlighted row; in lists with checkboxes, keep the filter and go back to moving |
| `Tab` (while filtering) | keep the filter and go back to moving |
| `Esc` / `^G` | clear the filter, then go back / cancel |
| `Space` `Tab` | toggle (lists with checkboxes) |
| `a` `V` `u` | all or none shown / cycle view (all rows, only those that are on, only those you changed) / revert (lists with checkboxes; asks first when more than one row changed, the rows a filter hides included) |
| `o` `O` | sort by a column (a menu of them) / reverse the order (lists with sortable columns; game lists show Name, System and Year columns, sorted by year by default; picked with `o`, size, count and date columns start largest or newest first) |
| `?` | every key of the list, including the list's own (scroll with `j` `k`; `Esc`, `q` or `?` closes it) |

The hint line under the filter starts with `? help`. The bottom line ends with the highlighted row's number and how many rows the filter shows (`row 12 · 340/3700 shown`) when the list's own status (a card's size, say) leaves room for it. Leaving a game list for `s`, `m`, `p` or `v` and coming back keeps your row, filter and view when the list shows the same games.

While typing a filter (or a note, which `w` opens in the game list): `^A` `^E` start/end of line, `^B` `^F` left/right, `^D` delete a character, `^K` kill to end, `^U` kill to start, `^W` kill a word.
