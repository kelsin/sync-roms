# Blank scraped art and eXo covers

## Why

The public games page showed black frames instead of box art for 935 games: 910 Windows 9x, 21 Xbox 360 and 4 PS3. All of them had the same file, an empty miximage from ScreenScraper with a black screen and no box or logo (`windows9x/miximages/*.png`, sha1 `5a6fa50b…`, 745x745). The pages, the Onion and Spruce box art (`scrape art`) and ES-DE all use it. None of the 910 Windows 9x games has a ScreenScraper cover. eXo's own LaunchBox art has a Box - Front for 901 of them.

The eXo systems are short of covers in general. These games have no ScreenScraper cover, and eXo has a box front for nearly all of them:

| system | ROMs | without a ScreenScraper cover | eXo box front for |
|---|---|---|---|
| dos | 7666 | 3920 | 3901 |
| windows9x | 1443 | 980 | 970 |
| windows3x | 1138 | 293 | 104 |
| apple2gs | 460 | 196 | 196 |
| scummvm | 832 | 106 | 104 |

`exo import` fills eXo's metadata and cover only for games ScreenScraper doesn't know (`scummvm_exo_meta.fill`). These games were known, so eXo was skipped. `dos` isn't in `EXO_META` at all.

## Goals

- Blank scraped pictures are never stored, and the ones already in storage are removed.
- Every eXo-system game with no ScreenScraper cover gets eXo's cover, and its Onion and Spruce art is remade from it.
- The page build never shows a blank picture, even one that slips into storage later.

## Non-goals

- Replacing ScreenScraper covers that exist. They stay.
- Taking eXo's metadata (names, descriptions) over ScreenScraper's for games ScreenScraper knows.
- The no-art placeholder on the pages. That is the title-card work on branch `claude/noart-title-card-b9abb5`.

## Approaches

1. **Detect blank pictures by content, fill covers from eXo, clean up once with a tools script (picked).** It fixes storage, the devices and the pages, and future scrapes and imports keep it fixed.
2. **Only skip blanks in the page build.** This fixes the pages but leaves ES-DE and the devices showing black frames, and gives no better art.
3. **Prefer eXo over ScreenScraper for every eXo system.** This loses ScreenScraper's covers where they're fine, and the user didn't ask for that.

## Design

### Blank detection (`src/sync_roms/blank_art.py`)

`is_blank(data: bytes) -> bool`: True when the picture has no real content: it is fully transparent, or none of its visible pixels (alpha over 128) has a channel above 80 and at least 90% of them are black (every channel ≤ 8). ScreenScraper's template is 97% pure black, with a grey bezel that goes up to 63. A real dark cover or a black title screen has some brighter pixels. Unreadable bytes return False, so a bad file is never treated as blank. The storage scan confirms which pictures the rule catches before `apply` runs.

### Scraping (`scrape_online._scrape_rom`)

After `_media_ext`, a downloaded picture (`covers`, `miximages`, `titlescreens`, `screenshots`, and any other image type) that `is_blank` is dropped and added to `unusable`. It is then recorded in `nomedia.json`, so later scrapes don't ask for it again until `--retry`.

### eXo covers (`scummvm_exo_meta.fill`, `exo_import.EXO_META`)

- `fill` also takes the zips that have a `metadata.json` entry but no `covers/<stem>.*` in storage. For those it uploads eXo's cover only and leaves the metadata entry as it is. The zips ScreenScraper doesn't know still get the full entry and cover, as today.
- `EXO_META` gains `dos`: `("Content", "XODOSMetadata.zip")`, `("xml/all/MS-DOS.xml",)`, `("Images/MS-DOS/Box - Front/", "Images/MS-DOS/Screenshot - Game Title/")`.
- The cover fill for existing games runs from the pack zips in storage's `os/exo/<stem>/Content/`. Neither a staged pack nor a new import is needed.

### One-time cleanup (`tools/blank_art.py plan|apply [SYSTEM ...]`)

- `plan` checks every `scrapes/<system>/{covers,miximages,titlescreens,screenshots}/` picture in storage with `is_blank`. To keep reads low, it first groups files by size from the storage cache and reads only sizes shared by three or more files. Then it reads just those bytes, and only checks content for byte groups of three or more. It lists the blank files per system and type, the Onion and Spruce art made from them, and, for the eXo systems, the covers it would fill from eXo.
- `apply` asks once, then:
  - deletes the blank files and the `onion/` and `spruce*/` art of those ROMs;
  - marks each type in `nomedia.json` (`scrape_state.mark_nomedia`, merged with the types already there);
  - fills the eXo covers;
  - makes the Onion and Spruce art again for the ROMs it touched (`scrape_art`, without `--replace`).

### Page build (`previews.game_thumb` / `_image`)

`_image` skips a picture whose source bytes are blank and takes the next `GAME_MEDIA` kind. A game whose pictures are all blank has no `img`, and the title card shows. The result is cached by storage tag (as the thumbnail is), so each picture is checked once.

### Docs and tests

- Unit tests: `is_blank` on synthetic pictures (the black template shape, a dark but real cover, a fully transparent one, bad bytes); the scrape drop; `fill` covering existing entries without changing their metadata; the `dos` entry; the tools script's plan and apply on a temporary folder storage; `_image` skipping a blank.
- CLAUDE.md: the `exo import` and `scrapes/` notes and a `tools/blank_art.py` line, as for `dat_names.py`.

## Left to the builder

- Where the blank verdict is cached for `_image`. It can sit next to the preview cache, keyed like the thumbnail.
- How `apply` calls `scrape_art` for just the touched ROMs.

## Addendum: ES-DE cards (approved 2026-12-04)

After `apply`, ES-DE and EmuDeck cards keep the old black `miximages/<ROM>.png`. Sync only copies files that are missing or have another size, and `stale_media` only removes media for ROMs that are gone. The Pixel and Zelda ES-DE themes show only `miximage`.

- **Sweep (sync, `esde` and `emudeck`, not guest cards):** for each synced system, a card picture under the media root's `covers/`, `miximages/`, `titlescreens/` or `screenshots/` is deleted when storage's scrape index has no picture of that type for its stem and `blank_art.is_blank` says its bytes are blank. Only those candidates are read. The deletion goes through the existing stale-media path: `--no-delete` keeps the files and lists them, and `--dry-run` lists them. It has its own message, not "for ROMs that aren't on this card".
- **Theme fallback:** in the Pixel (`custom_themes/esde/build.py`) and Zelda (`custom_themes/zelda_esde/build.py`) ES-DE themes, the game picture's `imageType` becomes `miximage,cover,screenshot`, so a game without a miximage shows its cover.
- Knulli, ROCKNIX and Art Book Next are out of scope.
