# Boot logos in storage

## Intent

Boot logos live only in one machine's data folder (`~/.sync-roms/bootlogos/`), so they aren't backed up and other machines can't sync them. Move them to storage, beside the other spruceOS files, so every machine stages the same logos. This replaces the earlier design's anti-goal "no personal image in storage" (`2026-11-22-spruce-boot-logos-design.md`): boot logos become the second kind of personal data kept in storage, after saves.

## Goals, non-goals, anti-goals

- Goals: sync stages logos from `os/spruceos/bootlogos/<W>x<H>/` exactly as it staged them from the data folder; folder and bucket storage both work.
- Non-goals: any upload command (logos are put in storage by hand, like `os/bezels/`); resizing or checking images; a fallback to the old data folder.
- Anti-goals: an unreachable or unmounted storage reading as "no logos" and removing staged logos from a card; logo art or names in the repo.

## Approaches

- **Read storage like `bezels.py` (chosen).** List `os/spruceos/bootlogos/<resolution>/` through `inventory.files`, read each wanted logo's bytes from storage and compare them with the card's copy. The files are small, so reading them each sync is cheap, and the rest of `spruce_bootlogo.install` (spruce's own names, stale removal, `--no-delete`, dry run, `boot_logos`) stays as it is.
- **Download jobs, compared by size**, as bezels are. Rejected: a redrawn logo can keep its byte size and never reach the card.
- **Keep the data folder and mirror it to storage.** Rejected: two copies to keep in step for no gain.

## Design

- `PREFIX = "os/spruceos/bootlogos/"`. Wanted logos for a resolution: the keys directly in `PREFIX + resolution + "/"` (no subfolders) ending in `.png` or `.bmp`, without `Yes, flash` in the name, from `inventory.files` (cache, else storage). Their card name is the key's file name.
- Content: read with `s3.get_bytes` (storage itself), only for logos the card may need: missing on the card, or present and recorded in `boot_logos`. Compare bytes with the card file; copy with `store.replace_file` when they differ.
- Storage that can't be read (`s3.ERRORS`, or `s3.check_root` refusing): warn once, skip the step, remove nothing, and leave `boot_logos` as it is. A logo whose bytes can't be read: warn, count a failure, keep the card's copy and keep it recorded.
- Dry run: listing only, no content reads; it says it would copy the logos the card lacks (a content difference can't be known without reading, so a dry run doesn't report changed ones).
- Anything else in `os/spruceos/bootlogos/` (the drawing scripts, other files) is never read.
- Docs: CLAUDE.md's storage table (`os/` row), the Data files intro line (personal data in storage: saves and boot logos), the Personal data list (drop `bootlogos/`), and the `spruce_bootlogo.py` bullet.
- Tests: the existing `tests/test_spruce_bootlogo.py` cases rewritten against a storage folder (`runtime.ROOT` under the test's throwaway HOME), plus: an unreadable storage removes nothing; subfolder keys and non-image keys are ignored; a dry run makes no content read.

## Moving the existing logos (outside the repo)

The data folder's `bootlogos/<W>x<H>/` files and `draw.py` are copied to `os/spruceos/bootlogos/` (scripts in `os/spruceos/bootlogos/src/`) after the user confirms; the local folder is left in place until the user says to remove it.

## My calls

- Path `os/spruceos/bootlogos/`, scripts under its `src/`.
- Content compare by reading storage rather than recording a storage tag in the card: no card schema change.
- No warning about a leftover local `bootlogos/` folder.
- With a storage cache, a logo put in storage by hand shows up after `sync-roms cache update`, as bezels do.
