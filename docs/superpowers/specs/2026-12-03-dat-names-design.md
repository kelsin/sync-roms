# Fill in ROM names from the DATs

## Why

Some cartridge ROMs in storage have names that are bare (`Deadeus.zip`) or are missing tags the current No-Intro name has
(`Astro Robo Sasa (Japan)` → `(Japan) (En)`). The DATs in `os/dats/` already know the right names. Fill in what's
missing and keep every reference and all scrape data, so no rescrape is needed.

## Goals

- Rename a storage ROM to its No-Intro name when that name only adds to the current one.
- Keep tags, metadata, scraped media and art, card picks, collections, surprises, manual matches, **saved hashes and
  the no-media record** on the new name.

## Non-goals and anti-goals

- No exact DAT conformity: never drop or change a tag a file already has (amiibo franchise tags, Arduboy `(v1.0)`,
  regions) and never retitle (`Megaman` → `Mega Man`).
- Never touch a file with `[…]` tags (translations, hacks), even when its bytes match a DAT entry.
- No disc systems (Redump/CHD needs track hashes from inside each CHD), no arcade sets, no PS Vita (its zips share
  inner files, so a match means nothing). No `sync-roms` command. No tag changes in `tags.json` (homebrew included).

## Approaches

1. **`tools/dat_names.py` script, like `tools/arcade_sets.py` (picked).** Fits beside `tools/dats.py`, run now and then
   after importing new DATs.
2. A `sync-roms storage names` command: help, completion and wiki entries for something run rarely. Not picked.

## Design

`uv run python tools/dat_names.py plan [SYSTEM ...]` and `apply [SYSTEM ...]` (systems default to every system
`os/dats/index.json` gives a `no-intro` DAT, minus `psvita`).

- **Matching.** For each top-level `.zip` in the system folder (from `inventory`), read the zip's central directory
  (folder: the file; bucket: `s3.read_range`) and take each member's CRC32 and size. The candidates are the DAT games
  holding every member (CRC and size). Zips that can't be read are listed and skipped.
- **Rename rule.** Title = the name before the first ` (`. Tags = the `(...)` groups, compared as whole strings. A
  candidate qualifies when its title equals the file's title and its tags include every tag of the file, and it has at
  least one more. Exactly one qualifying candidate → rename to `<DAT name>.zip`; several → listed as ambiguous and
  skipped. A file with `[` in its name is skipped. A target already in storage (case and Unicode form ignored) is listed
  and skipped.
- **Plan output.** Per system: the renames (`old → new`) and the skipped ones with their reason.
- **Apply.** Shows the plan, asks once (default no), then per system `s3.move_keys` and
  `upload.move_references(bucket, moved, same_bytes=True)`.
  Confirms with the user before running against storage, as `CLAUDE.md` requires for moves.
- **Scrape state.** `scrape_state.move_roms` and `upload.move_references` get `same_bytes=False`. With `True` (the
  file's bytes are unchanged) `move_roms` also carries the saved hashes and the no-media record to the new name instead
  of forgetting them. `upload --replace` (content-matched renames) passes `True` too; `bbs` (a newer revision, other
  bytes) keeps the default.

## Left to the builder

Tests with a throwaway storage folder (zips built in the test, a tiny DAT), following `tests/` conventions
(`isolate`/`helpers` first). Reuse `dats.py`'s helpers where they fit.
