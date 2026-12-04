## eXo packs

The [eXo projects](https://www.retro-exo.com/) put whole libraries of PC games in one torrent each, every game ready to run. sync-roms keeps storage in line with those torrents: the torrents themselves live in storage's `os/exo/`, and the `exo` commands compare one with storage, download only what storage lacks, and remove what the pack dropped. You never unpack a pack on a drive by hand.

| Pack | Games go to | Notes |
| --- | --- | --- |
| eXoDOS | `dos/` | each game's DOSBox config converted for DOSBox Pure into `os/dosbox/conf/` |
| eXoWin3x | `windows3x/` | configs too, in `os/dosbox/conf/windows3x/` |
| eXoWin9x | `windows9x/` | flat, out of the pack's year folders; no configs |
| eXoScummVM | `scummvm/` | each game's version and ScummVM id in `os/scummvm/games.json` |
| eXoAppleIIGS | `apple2gs/` | |
| eXoDREAMM, eXoIF | `os/exo/<torrent>/` | archived whole, games included (`play` runs them from there) |

The game zips go up unchanged. Every other file of a pack (its `Content/` metadata and images, `eXo/util/`, ...) goes to `os/exo/<torrent>/` under its path in the torrent, except the `.bat` files, `Content/LaunchBox.zip` and `Content/Dependencies/`. `<torrent>` is the torrent's name in `os/exo/` without `.torrent` (`eXoDOS`, `eXoWin9x 95-97`).

### Before you start

- `aria2c` downloads the files: `sync-roms install` installs it.
- eXoScummVM needs ScummVM on the Mac, which detects each game's id: `brew install --cask scummvm-app`.
- Room on the local disk: files are downloaded into a staging folder in the data folder's cache (`~/.sync-roms/cache/exo-staging/<torrent>/`), and 10 GiB of that disk is always left free.
- Storage must be writable (for a bucket, the write profile).

### Getting the torrents (`exo update`)

```bash
sync-roms exo update
```

It downloads the seven torrents from retro-exo.com (eXoDOS, eXoWin3x, eXoWin9x 95-97, eXoIF, eXoScummVM, eXoDREAMM, eXoAppleIIGS) and says `new`, `updated` or `unchanged` for each, writing the new and updated ones to `os/exo/<name>.torrent`. Then it asks, for each one it wrote, whether to import it now (`--yes` answers yes; without a terminal it prints the `sync-roms exo import` commands instead). One failed download or import doesn't stop the others. `--dry-run` downloads and compares but writes nothing.

A torrent you got elsewhere (another eXoWin9x volume, say) can go in `os/exo/` by hand. Run `sync-roms cache update` after, so the commands that list the stored torrents see it; naming it works right away.

Exits 1 when a download, a torrent or an import failed, 3 when storage can't be read or written.

### Checking a pack (`exo gaps`)

```bash
sync-roms exo gaps eXoDOS
```

`TORRENT` is a torrent in `os/exo/` (with or without `.torrent`) or a local `.torrent` file; with none you pick one from the stored torrents. A local file is matched to the stored torrent of the same pack and name, so a browser's `eXoDOS (1).torrent` still works on `os/exo/eXoDOS/`.

It compares the torrent with storage only and lists:

- **Missing games**: game zips the system's folder lacks.
- **Different size**: games and other files storage holds at another size (an import overwrites them).
- **Missing files**: the pack's other files that `os/exo/<torrent>/` lacks.
- **Would be deleted**: files the torrent no longer lists that it put in storage (see [Deletions](#deletions-and-renames)).
- **Name collisions**: two eXoWin9x game zips with the same file name in different year folders. They would both be `windows9x/<name>`, so only the first in the torrent is imported.

It writes nothing. Exits 0 when every list is empty, 1 otherwise, 3 when storage can't be read.

### Importing a pack (`exo import`)

```bash
sync-roms exo import eXoDOS --dry-run
sync-roms exo import eXoDOS
```

`TORRENT` is as for `exo gaps`. It prints a report: the game zips and other files to download with their sizes, the files at another size it would overwrite, the files the torrent dropped that it would delete, the games eXo renamed, the configs to convert and any name collisions. `--dry-run` stops there.

Then it checks for `aria2c` (and ScummVM for eXoScummVM) and that storage can be written, shows the list of renames when there are any, and asks once whether to go ahead (default yes). `--yes` answers it and keeps every rename; without a terminal and without `--yes` it exits 2.

#### Batches and resuming

Files are downloaded in batches of at most 100 GiB, each also small enough to leave 10 GiB of the disk free, the metadata files the import reads first. Each batch is imported before the next starts: game zips to the system's folder (with their configs or `games.json` entries), other files to `os/exo/<torrent>/`, and `os/exo/<torrent>/manifest.json`, the record of what the torrent put in storage, is written. A file leaves the staging folder once it is in storage.

When a download fails or you stop the run with `Ctrl-C`, what was downloaded stays in the staging folder. Run the same command again: storage's gaps are what's left, and aria2c resumes the staged files, checking what they hold, instead of downloading them again. A file too big for the disk (counting what is already staged) stops the import before anything is downloaded, exit 3.

#### Deletions and renames

Once every batch went well, it deletes the files the manifest lists that the torrent no longer does, with their DOSBox configs and `games.json` entries. Nothing is deleted after a failure (the next run does it), and never a file another torrent's manifest in `os/exo/` lists, so a game that moved from one eXoWin9x volume to another stays. A file the torrent never put there, like a zip you uploaded to `dos/` yourself, is never touched.

A dropped game whose title (leaving out the parts in brackets) matches exactly one new game is a rename. The list of renames starts all checked: a kept rename carries the old zip's tags, collections, card picks, scrapes and ignore entry to the new zip, then deletes the old one. An unchecked one is a plain drop: like every other dropped game, its tags, collections, card picks, Surprise history, scraped metadata and media and ignore entry are removed. `Esc` cancels the import.

A game in `ignored.json` (the ROMs [`scrape review`](Scraping) ignores) is never downloaded, but the torrent still owns it: it is recorded in the manifest and deleted when the torrent drops it. A renamed ignored game stays ignored under its new name.

#### After the import

When games were uploaded it offers to [scrape](Scraping) them (for eXoDOS, eXoScummVM, eXoWin3x, eXoWin9x and eXoAppleIIGS, eXo's own titles, descriptions and covers then fill in what ScreenScraper doesn't know, and give a game with no cover eXo's; a cover already there is kept), then, for eXoDOS and eXoScummVM, to suggest [tags](#tags-exo-tags). Run again right after, it says `Nothing to do ✨` and asks nothing.

Exits 1 when a download or upload failed, 2 without `aria2c` or ScummVM, 3 when storage can't be read or written or a file doesn't fit on the disk.

### Tags (`exo tags`)

```bash
sync-roms exo tags
```

It reads each pack's LaunchBox metadata from storage (`os/exo/<torrent>/Content/XODOSMetadata.zip` or `XOScummVMMetadata.zip`) and matches its games to the zips in `dos/` and `scummvm/`. A game's series and genres suggest [tags](Editing-games#tags-tags-edit-tags-suggest) through [`exo-tags.json`](https://github.com/kelsin/sync-roms/blob/main/src/sync_roms/data/exo-tags.json) (genres only for games ScreenScraper gave none), and a series also suggests the game for your collection of that name. With no `TORRENT` it reads every stored eXoDOS and eXoScummVM torrent.

After the counts, one list holds every suggestion, all checked: the checked ones are added, the others turned down, so a rerun only suggests what is new. `--yes` takes them all, `--dry-run` stops after the counts.

### Where things land in storage

| Storage path | What |
| --- | --- |
| `dos/`, `scummvm/`, `windows3x/`, `windows9x/`, `apple2gs/` | the game zips, unchanged |
| `os/dosbox/conf/` | the eXoDOS and eXoWin3x games' DOSBox Pure configs, `<zip stem>.conf` (in `windows3x/` there for eXoWin3x) |
| `os/scummvm/games.json` | each eXoScummVM zip's version folder and ScummVM id, which a sync uses to unpack it on a card |
| `os/exo/<torrent>.torrent` | the torrents |
| `os/exo/<torrent>/` | every other file of the pack, and `manifest.json` |

The staging folder is only ever on the local disk; nothing of it goes to storage.
