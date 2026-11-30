# Zelda art page on the public site

## Intent
Show off all the custom art of the Zelda spruceOS theme on the public Pages site, as `https://sync-roms.games/zelda/`, built like `pixel-art/` and linked next to it.

## Goals
- Sections (all from committed files in `data/themes/zelda/`; no storage or base theme needed): system icons (78, normal and selected, 132x143), system cards (78, 336x480), collection art (156, 336x480 with the 210x300 and 140x200 sizes), app icons (35, 70x70), main menu cards (4 characters x focused/normal, 156x328), title pictures (Kelsin, James, 196x51). Each with its theme file paths and sizes.
- All the character art: the Sidon, Riju, Mineru and Rauru cards (156x328, focused and normal) are shown in full, in their own section.
- Every item says what it does to the base ToTK theme: **Added** (a file the base lacks: the four extra system icons `atomiswave`, `jaguar`, `pc98`, `saturn`; the character cards; the system cards; `Collections/Zelda/` collection art) or **Replaces** (a file the base has: the other system icons, `skin/bg-title.png`). App icons are marked "Adds or replaces" since the base's own set varies. A badge on each tile and in the detail row, and a legend under the intro.
- A footer links to the base theme: ToTK, from the spruceUI PyUI-Themes release repo (`https://github.com/spruceUI/PyUI-Themes`), adapted by CraigN (CruxisMithos) from NaraMakesGames' Onion theme (as credited in `data/themes/zelda/README.md`); character art (c) Nintendo.
- A short intro listing the 8 variants (Kelsin/James x Grid, Fullscreen Grid, Carousel, Text & Image).
- Rebuilt by every `collections publish`.

## Non-goals
ToTK base art (loading screens, backgrounds), character artwork, pixel grid, artist brief.

## Constraints
Python 3.12; tests import `isolate` first; no external URLs on the page; the repo never holds the built page.

## Approaches
1. **Separate template folder `data/zelda-page/` and module `zelda_art_page.py`, reusing `pixel_art_page._Writer` (chosen).** Copies the nav, sticky headings, hash links and detail row; smooth (not pixelated) images; Zelda look (dark and gold, light/dark mode).
2. One shared template for both pages with flags. Rejected: couples the pages and hides the pixel grid and brief behind flags.

## Design
`zelda_art_page.write(out_dir)` empties `out_dir`, writes `index.html` (template filled with a data block via `collections_page.fill`), `page.css`, `page.js` and `img/<section>/*.png` (previews of collection art and cards at about a third of their size, full-size files for the detail view). `pages_site.build` calls it for `<site>/zelda/`; the root `index.html` template links `zelda/`. Docs (README, `docs/github-pages.md`, CLAUDE.md data section) and tests (`test_zelda_art_page.py`, `test_pages_site.py`) updated.
