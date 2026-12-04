# [T-En] Collection DATs

## Why

Storage's fan translations follow the [T-En] Collection's naming (`[T-En by X vN]`, `[Add by …]`, `[i]`, `[n]`). The user wants those names checked and kept up to date the same way as the No-Intro, Redump and arcade DATs. On 2026-12-04, 58 storage zips held exactly a T-En entry's bytes under an older or garbled name (`[Relocalized]` where the DAT now says `[Retranslated]`, `Lo議` for `Loïc`, `v3.06` for `v3.06a`).

## Goals

- `tools/dats.py fetch` stores the newest T-En DATs in storage, once per system, like the other sources.
- `tools/dat_names.py plan|apply` renames translation zips to their T-En name when the bytes prove it.

## Non-goals

- Disc systems: their T-En DATs hash no disc images (only docs), so nothing there is renamed. Their DATs are still stored.
- Non-zip files (`.hdi`, `.d88`, `.chd`, `.rvz`, ...): `dat_names` reads zips only, as today.
- Dropping `[n]`: the T-En names carry it, so it stays.

## Approaches

1. **Fetch from archive.org (picked).** The DATs are dated zips in the `DATs/` folder of the public archive.org item `Retroplay-En-ROMs-2025` (`DATs [T-En] Collection - <YYYY-MM-DD>.zip`, about 1 MB, 50 system DATs). There are no terms to accept, so `fetch` can download them.
2. **Hand import, like No-Intro.** This needs a manual download for nothing: No-Intro is imported by hand only because its terms must be accepted.

## Design

### `tools/dats.py`

- `T_EN`: system id → regex of the DAT name without ` [T-En] Collection (<date>).dat`, like `NO_INTRO`. Mapped systems: `wonderswan`, `wonderswancolor`, `msx`, `msx2`, `xbox`, `xbox360`, `tg16` (PC Engine), `tg-cd` (PC Engine CD), `pc98` (PC-9801), `pcfx`, `nes` (Famicom), `fds`, `gb` and `sgb` (Game Boy), `gba`, `gbc`, `gc`, `3ds` and `n3ds` (Nintendo 3DS), `n64`, `n64dd`, `nds`, `pokemini`, `snes` (Super Famicom), `virtualboy`, `wii`, `3do`, `dreamcast`, `gamegear`, `mastersystem` and `mark3` (Master System), `segacd` (Mega CD), `genesis` (Mega Drive), `saturn`, `sg1000`, `neogeocd`, `ngpc`, `psx`, `ps2`, `ps3`, `psp`. The DATs with no system (Loopy, FM-Towns, MSX Turbo-R, J2ME, PC-6001, PC-8001, PC-8801, DSi, N-Gage, X1, X68000, Zeebo) are skipped.
- `fetch [SYSTEM ...] [--refresh] [--dry-run]` also covers T-En. The pack is downloaded once per run when a wanted `T_EN` system has no `t-en` DAT, or with `--refresh`. It reads `https://archive.org/metadata/Retroplay-En-ROMs-2025`, picks the newest `DATs/DATs [T-En] Collection - <date>.zip`, downloads it from `https://archive.org/download/Retroplay-En-ROMs-2025/<path>` and stores each wanted system's DAT at `os/dats/t-en/<name> [T-En] Collection.dat` (the date dropped, so a newer one replaces it) with source `t-en`. The version is the DAT header's `<version>`. Bytes that are already stored aren't rewritten (`save`). A system with no Redump, arcade or T-En DAT still warns. `--dry-run` reports what it would fetch and downloads nothing.
- `list` also shows `t-en` per `T_EN` system.

### `tools/dat_names.py`

- `load_dat` also reads `<machine>` entries.
- Per system, the T-En DATs (index source `t-en`) are loaded as `{entry name: frozenset of (CRC, size)}`. Entries named `_…` (docs) and entries with no hashed files are left out.
- In `plan`, a zip whose name has `[` is a T-En candidate: the entries whose file set equals the zip's (CRC, size) set exactly. When the zip's stem already is one of them (`s3.name_key`), it is left alone. When exactly one fits, it is renamed to that name, through the same checks as a No-Intro rename (stem shared, already in storage, and two zips claiming one name: the second is reported as already in storage). When several fit, it is skipped and they are listed. The No-Intro rule is unchanged and still never renames a `[` name.
- The systems walked are those with a No-Intro or a T-En DAT. A system can have either or both.
- `apply` is unchanged: it moves the files with `upload.move_references(..., same_bytes=True)`.

### Docs and tests

- CLAUDE.md: the `os/dats/` row of the Storage table gains `t-en/<name>.dat`; the Downloads paragraph on `tools/dats.py` and `tools/dat_names.py` names the T-En source and rule; the `dats.py` docstring says how it updates.
- `tests/test_dats.py`: picking the newest pack from the metadata, mapping and storing the DATs (date dropped, unmapped ones skipped), skipping a fetch when the systems have one, `--refresh`, `--dry-run`, and a failed download warning and going on.
- `tests/test_dat_names.py`: a `<machine>` DAT, a `[Relocalized]` zip renamed, a partial file set not renamed, an exact name kept, two fitting entries skipped, doc entries ignored, a system with only a T-En DAT, and a non-`[` name ignored by T-En.

## Left to the builder

The exact metadata JSON handling (archive.org's `files` list of `{"name": ...}`), the helper names, and how the fetch loop shares code with Redump and arcade.
