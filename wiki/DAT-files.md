# DAT files

A DAT lists every known good dump of a system's games: their names, sizes and checksums. Storage's ROM names follow these lists, so they help with checking ROMs and naming them. [`tools/dats.py`](https://github.com/kelsin/sync-roms/blob/main/tools/dats.py) keeps one DAT for each system in storage's `os/dats/`, so organizing ROMs doesn't need to download them again.

| Folder | Source | Systems |
|---|---|---|
| `os/dats/redump/` | [Redump](http://redump.org/downloads/), downloaded by the tool | Disc systems (PlayStation, Saturn, GameCube, ...), plus the PlayStation, PS2, GameCube and Xbox BIOS DATs as `<name> - BIOS.dat` |
| `os/dats/no-intro/` | [No-Intro](https://datomatic.no-intro.org), from a pack you download | Cartridge and download systems (NES, Game Boy, Mega Drive, ...) |
| `os/dats/arcade/` | The libretro cores' own DATs, downloaded by the tool | `mame.dat` (MAME 2003-Plus), `fbneo.dat` (FBNeo), `arcade.dat` (MAME 0.139), see [Arcade sets](Arcade-sets) |
| `os/dats/t-en/` | The [T-En] Collection's fan-translation DATs, from the archive.org item `Retroplay-En-ROMs-2025`, downloaded by the tool | The systems it has translations for (Game Boy, PC Engine, WonderSwan, ...) |

`os/dats/index.json` records each DAT's source, systems and version. `tools/arcade_sets.py` reads the arcade DATs from there.

## Commands

Run them from the repo with the storage settings sync-roms uses:

```bash
uv run python tools/dats.py fetch [SYSTEM ...] [--refresh] [--dry-run]
uv run python tools/dats.py import PACK.zip [--dry-run]
uv run python tools/dats.py list
```

- `fetch` downloads the Redump, arcade and [T-En] Collection DATs storage lacks (all systems, or the ones named). With `--refresh` it downloads every one again and replaces only those whose bytes changed. A failed download is reported and the rest still go.
- `import` stores the No-Intro DATs of a daily pack zip, one per system, named without the pack's date, so a newer pack replaces the older DAT. When a system matches more than one DAT in the pack, it stores none for it and says so.
- `list` shows each system's DAT and its version, and `missing` for a system without one.
- `--dry-run` says what would be written and writes nothing.

## Updating the DATs

1. Run `fetch --refresh` for Redump, arcade and [T-En] Collection.
2. For No-Intro, open [datomatic's daily download](https://datomatic.no-intro.org) (Download > Daily). Set Type to **P/C** (Parent/Clone), check only **No-Intro** under Set, then prepare and download the pack. No-Intro's terms have to be accepted by you, so the tool never downloads it.
3. Run `import` on the downloaded zip, with `--dry-run` first to see which DAT each system gets.
4. Run `list` to check that no system is missing a DAT.

## Renaming ROMs to their DAT names

```bash
uv run python tools/dat_names.py plan [SYSTEM ...]
uv run python tools/dat_names.py apply [SYSTEM ...]
```

[`tools/dat_names.py`](https://github.com/kelsin/sync-roms/blob/main/tools/dat_names.py) renames storage zips to the name a DAT gives them, matching each file in the zip by its CRC and size. `plan` lists the renames and the zips it skipped, and why. `apply` asks once, then renames the zips and moves the references and scrape state.

- No-Intro: a zip is renamed when the DAT name keeps its title and every tag and adds at least one. Names with `[` and PlayStation Vita are left alone.
- [T-En] Collection: a zip whose name has `[` is renamed to a [T-En] Collection name when its files are exactly that entry's files and only one entry fits.
