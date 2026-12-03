# eXo packs from their torrents: design

## Intent
Keep storage's eXo packs current without unpacking a pack on a drive by hand. The torrents in storage's `os/exo/` are the source of truth: `exo update` refreshes them from retro-exo.com, `exo gaps` compares one with storage, and `exo import` downloads only what storage lacks, imports it (games to the system folders, everything else to `os/exo/`), removes what the torrent dropped, and offers scraping and tags. Run again, it does nothing. eXoWin9x joins as a storage system, `windows9x`, like `windows3x`.

## Goals
- `exo gaps [NAME|FILE]` reads only the torrent and storage.
- `exo import [NAME|FILE]` = today's `import` + `archive`, torrent-driven, idempotent, offers `exo tags` after (`--yes` runs it).
- Downloads only the files storage lacks or holds at another size, in batches that fit the local disk.
- Files a torrent no longer lists are deleted from storage; a game renamed by eXo keeps its tags, collections, card picks, scrapes.
- `exo update` refreshes the seven torrents and offers `import` for each one that changed.
- `windows9x` system: storage folder, ES-DE (`esde`, `emudeck`) folders, import.

## Non-goals / anti-goals
- No `play` support for `windows9x` and no on-device setup (DOSBox Pure/DOSBox-X configs, BIOS, device recommendations): eXoWin9x's game zips are VHDs that need eXo's parent OS images, and how they run is unverified.
- No seeding, no torrent client kept running.
- Never delete a storage file the torrent didn't put there (a non-eXo zip in `dos/` is never touched).
- Never put staging/download files in storage.
- `exo archive` and the unpacked-drive mode of `gaps` and `import` are removed (see Decisions).

## Approaches
- **A. aria2c into a local staging folder, in batches (chosen).** `aria2c --select-file` fetches only the gap files into `cache/exo-staging/<torrent stem>/`; each batch is imported and its staged files deleted before the next. Works for bucket and folder storage; batching handles packs bigger than the disk (eXoWin9x 649 GB vs 542 GiB free here). `aria2c` is already installed by `sync-roms install` and is what CLAUDE.md prescribes for big downloads.
- B. aria2c straight into storage paths (`--index-out`). Folder storage only (storage code must work for buckets too), and aria2c writes partial neighbouring files at piece boundaries, which would litter storage.
- C. Python `libtorrent`. PyPI wheels stop at cp313; the repo runs 3.15 and CI 3.12 to 3.15.

## Facts the design rests on (checked)
- Storage holds `os/exo/<stem>.torrent` for all seven packs. The six known packs match storage exactly today (every game zip in its system folder at the torrent's size, every archivable file in `os/exo/<pack>/`, nothing extra), so the first `import` of each is a no-op.
- Each torrent's files sit under one top folder (`eXoDOS/`, `95-97/` for Win9x); `exo_gaps.torrent_files` returns paths under it. Layout below it: `eXo/<Pack>/…` (games), `eXo/util/…`, `Content/…`, root files.
- eXoWin9x: `eXo/eXoWin9x/<year>/<Game (year)>.zip` (1443 zips in year folders 1995–1999), `eXo/util/utilWin9x.zip` (2.9 GB), `Content/!Win9Xmetadata.zip` (8 GB), `Content/XOWin9xMetadata.zip` (9.8 GB), `Content/LaunchBox.zip`.
- `upload.move_references(bucket, renames)` already moves tags, metadata, card picks, collections, surprise history, scraped media and scrape state from old to new ROM paths (used by `upload --replace`).
- `play_games.py` reads `os/exo/eXoIF/eXo/eXoIF/` and `os/exo/eXoDREAMM/eXo/eXoDREAMM/`: those paths must not change.

## Design

### Torrent resolution (shared by `gaps`, `import`, `tags`)
`exo_torrents.resolve(arg)`:
- no arg: picker over the `.torrent` files in storage's `os/exo/` (listed through `inventory`), shown by stem; no terminal → exit 2 naming the choices.
- an existing local file path (relative or absolute) → that file.
- otherwise `os/exo/<arg>` then `os/exo/<arg>.torrent` in storage (read with `shared.read`/`s3`), else exit 2 listing the stored stems.

The pack is the one `eXo/<Pack>/` folder among the known packs (`exo_archive.PACK_NAMES` + `eXoWin9x`); none or several → exit 2. The **archive folder** is `os/exo/<torrent stem>/` (`eXoDOS`, …, `eXoWin9x 95-97`), so each Win9x volume keeps its own `Content/` and manifest; the six existing packs' folders are unchanged. A local file's stem is not used: it is matched to the stored torrent whose `info.name` (the top folder) is the same, and that stored torrent's stem names the folder and manifest (a browser's `eXoDOS (1).torrent` still works on `os/exo/eXoDOS/`); with no such stored torrent, the local file's own stem is used. `import`/`gaps` never write a torrent to storage; only `exo update` does.

### Mapping torrent files to storage
For each torrent file (path under the top folder, size):
- `.bat`, `Content/LaunchBox.zip`, `Content/Dependencies/…`, junk names (`s3.junk`): skipped (today's `exo_archive.skipped`).
- a game zip of a pack `import` takes (eXoDOS, eXoScummVM, eXoAppleIIGS, eXoWin3x, eXoWin9x; for eXoWin9x also one year folder deep) → `<bucket>/<file name>`. Ignored ROMs (`ignore.is_ignored`) are never gaps and never uploaded. Two torrent zips with the same file name → exit 2 naming them.
- everything else (DREAMM and IF games included) → `os/exo/<stem>/<path>`.

### `exo gaps [NAME|FILE]`
Prints, from the torrent and storage listings only: game zips storage lacks, game zips at another size, archive files storage lacks or holds at another size, and storage files the manifest lists that the torrent doesn't (would be deleted). Exit 0 when all are empty, 1 otherwise, 2 usage, 3 storage. `-P/--torrent` and `PATH` go.

### Manifest
`os/exo/<stem>/manifest.json` keeps today's shape, `{"files": {path: size}, "games": {path: size}}` (paths in the torrent, as now), and is the record of what this torrent put in storage. It is written after every batch (so an interrupted run never forgets uploaded files) and at the end. Deletions = manifest entries the torrent no longer lists, except a storage key that another stored torrent's manifest still lists (a game moving between Win9x volumes is never deleted by one and re-uploaded by the other). A missing manifest means nothing is deleted on that run; the manifest written by that run adopts every torrent file storage already holds at the torrent's size, so later runs can delete them.

### `exo import [NAME|FILE] [--dry-run] [--yes]`
1. Resolve the torrent; check `aria2c` (missing → exit 2 saying `sync-roms install`); `s3.check_root()`.
2. Plan: gap files (as `gaps`), deletions, and configs. Configs (eXoDOS, eXoWin3x) are converted for the game zips being uploaded, and for all game zips when the pack's metadata zip (`!DOSmetadata.zip`, `!Win3Xmetadata.zip`) is itself a gap; a config is written only when storage's text differs (as today). eXoScummVM: zips uploaded, or missing from `games.json`, are detected (as today). eXoWin9x: no configs.
3. Renames: each deleted game zip is matched to a new game zip of the same pack whose title is equal after dropping parenthesised groups and case (`"Foo (1990).zip"` ↔ `"Foo (1991).zip"`); only one-to-one matches. Shown in a multi-select picker, all checked; `--yes` takes them all. Matching is within the current torrent only. Renames are settled before the gaps are final: a confirmed rename of an ignored game carries its `ignored.json` entry to the new key (so the new zip is not downloaded), and the reference-dropping helper also removes a dropped game's `ignored.json` entry.
4. Report counts and sizes (download, upload, overwrite, delete, renames); `--dry-run` stops here; nothing to do → "Nothing to do ✨", exit 0, no prompts.
5. One confirmation (`--yes` answers; no terminal and no `--yes` → exit 2) covering download, upload, overwrite and delete; `drivers.can_write()` checked.
6. Batches: gap files in torrent order, the files `import` needs to read (the pack's metadata zip, `XO…Metadata.zip`, `utilSVM.zip`) first; each batch holds files up to the staging disk's free space minus 10 GiB; a single file larger than that → exit 3 naming it and the space needed. Per batch: `aria2c --select-file=<indices> --dir <staging> --seed-time=0 --file-allocation=none --auto-file-renaming=false --allow-overwrite=true -c <torrent>`; check each selected file's size; build a partial pack view over the staging folder (files `import` reads but that weren't downloaded come from storage's `os/exo/<stem>/` copy, read in place for a folder, downloaded to a temp file for a bucket); upload game zips, configs, `games.json` entries and archive files with the existing upload code; update the manifest; delete the batch's staged files and aria2's partial neighbours, keeping `.aria2` control files only in staging. An interrupted run resumes: the next run's gaps are what's left.
7. After the batches: `upload.move_references` for the confirmed renames; then delete the remaining deletions (game zips, their `os/dosbox/conf/…` configs and `games.json` entries, archive files) and drop every reference to the deleted games that weren't renamed (tags records, collection and card picks, surprise history, metadata entries, scraped media, scrape state) through a new helper beside `move_references`. Deletions are skipped when any upload failed (as `upload --replace` does).
8. Offers, each only when something was uploaded: scrape the new games (today's question, including eXo metadata fill), then `exo tags` for packs it reads (eXoDOS, eXoScummVM), default yes, `--yes` runs it.

`exo archive` is removed (parser, `cli.TOPICS`, `cli.SUBCOMMANDS`, `commands.second_words`, wiki); its scan/skip helpers move into the import code.

### `exo tags [NAME|FILE ...]`
Same resolution as `gaps` (no arg → eXoDOS and eXoScummVM torrents in storage). The LaunchBox XML zip is read from storage's `os/exo/<stem>/Content/` copy (in place for a folder, temp download for a bucket). Behaviour otherwise unchanged.

### `exo update [--dry-run] [--yes]`
Fetches the seven URLs (constant in code: `https://www.retro-exo.com/` + `eXoDOS`, `eXoWin3x`, `eXoWin9x 95-97` (URL-encoded), `eXoIF`, `eXoScummVM`, `eXoDREAMM`, `eXoAppleIIGS` + `.torrent`). Each must parse as a torrent (`torrent_files`), else it is reported and skipped. When its bytes differ from `os/exo/<name>.torrent` in storage (or that is missing) it is written there (no question: refreshing them is the command's job; `--dry-run` only reports). One failed download doesn't stop the others; exit 1 if any failed. Then, for each torrent that changed, "Import <stem> now?" (default yes; `--yes` imports; no terminal and no `--yes` → listed, not imported).

### `windows9x` system
- `systems.json`: `{"name": "Microsoft Windows 9x", "short": "Windows 9x", "company": "Microsoft", "bucket": "windows9x", "media": "other", "kind": "computer", "ratio": "4:3", "screenscraper": <PC Windows id, verify>, "folders": esde/emudeck `windows9x`, others `null`, "bios": {"files": []}}`. Not added to any `device-systems.json` tier.
- `exo_import.PACKS["eXoWin9x"]`: bucket `windows9x`, games one year-folder deep, `conf_prefix` `None`. `EXO_META["windows9x"]` from `Content/XOWin9xMetadata.zip` (member names follow the Win3x pattern; when the XML member isn't there, the fill warns and is skipped).
- Pixel ES-DE theme: stand-in sprite (`"windows9x": "dos"`, like `windows3x`). Zelda already maps `windows9x`.
- `play`, `dosbox_conf`, Android/SteamOS settings: untouched.

### Docs and tests
`cli.TOPICS`/`SUBCOMMANDS`/completion, `wiki/Commands.md` and any page that names `exo archive` or the drive path, `tests/test_wiki.py` tables, CLAUDE.md storage table (`os/exo/` row: per-torrent folder, torrents, manifest as the torrent's record; `windows9x/` written by `exo import`). Tests use small handmade torrents (bencoded in the test) and a fake `aria2c` that writes the selected files; no network.

## Decisions (the user's)
- `gaps` uses only storage and the torrent; no arg → picker; NAME → `os/exo/<NAME>.torrent`; an existing path → that file.
- `import` absorbs `archive`, is idempotent, offers `tags` after (`--yes` runs it); `archive` removed.
- `import` takes a torrent or picks one, downloads the gaps with a library/tool, imports, deletes files the torrent dropped.
- Renamed games: carry tags/collections/scrapes over to a matching new zip (asked), else drop the references.
- `exo update` fetches the seven URLs and offers import for changed ones.
- Download in batches through a local staging folder.
- `windows9x` like `windows3x` for storage and ES-DE folders; no `play`, no on-device support.

## Calls I made (check these)
- Drive mode removed from `import` too (I'd said it would stay): deletions and the manifest are per torrent, and a folder carries no torrent.
- Archive folder named by torrent stem, so later Win9x volumes don't overwrite each other's `Content/`.
- `exo update` overwrites changed torrents without asking.
- Configs are re-converted only for uploaded zips or when the metadata zip changed (keeps reruns no-ops).
- Staging in `cache/exo-staging/`, 10 GiB free-space margin, no seeding.
- `exo tags` takes the same arguments as `gaps`, reading the XML from storage.
- `windows9x` isn't recommended for any device.
- A local torrent file uses the stored torrent with the same top folder (its folder and manifest); `import` never writes torrents to storage.
- A pack with no manifest deletes nothing on its first run and adopts the files storage already holds at the torrent's sizes.
- Renames carry the ignore-list entry; dropped games lose theirs. Rename matching stays within one torrent.
- Deletions skip files another stored torrent's manifest lists; `exo update` fetches only the seven URLs (later Win9x volumes need adding to that list).

## Coordination
The open play session (branch `claude/sync-roms-local-games-management-f4643e`, design `2026-12-03-play-picker-offline-design.md`) changes `play_*.py`, `gamecols`, `tests/test_play_*` and the play help/wiki. This work doesn't touch those files; it shares `cli.py` (different `TOPICS` entries) and possibly `wiki/Commands.md` (different sections), so merges are textual only. `os/exo/eXoIF/` and `os/exo/eXoDREAMM/` paths, which play reads, are unchanged.

## Left to the builder
Module split (`exo_torrents.py` for resolution/mapping/aria2c is suggested), aria2c output parsing and progress display, picker wording, the reference-dropping helper's shape, the ScreenScraper id for Windows 9x (verify), and the exact eXoWin9x XML member names once a metadata zip is at hand.
