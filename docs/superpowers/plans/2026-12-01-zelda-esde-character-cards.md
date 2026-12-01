# Zelda ES-DE Character Cards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In the Zelda ES-DE theme, ES-DE's seven special top-menu entries show the Zelda character art, the same art the Spruce Zelda theme uses on its main menu, instead of the gold line drawings.

**Architecture:** The tool `tools/gen_zelda_systems.py --esde` also writes seven committed *templates* to `src/sync_roms/data/themes/zelda/esde-characters/<ES-DE name>.png`. Each template is a 336x480 card with the swirls, frame, divider and HYLIA title, and no drawing. At theme-build time, `custom_themes/zelda_esde/build.py` pastes each entry's character art onto its template. The art is the ToTK base theme's `skin/ic-<name>-f.png` from storage, or the repo's `data/themes/zelda/cards/<name>-f.png`. The build does this only when it is given the ToTK folder and every ToTK source is there at 156x328; otherwise all seven keep today's line-art cards from `esde-systems/`.

**Tech Stack:** Python 3.12+, Pillow, unittest. Run everything through `uv run`.

## Global Constraints

- Mapping (ES-DE name → art):
  - `auto-allgames` → ToTK `ic-game`
  - `auto-lastplayed` → ToTK `ic-recent`
  - `auto-favorites` → ToTK `ic-favorite`
  - `androidapps` → ToTK `ic-app`
  - `emulators` → ToTK `ic-retroarch`
  - `custom-collections` → repo `rauru`
  - `androidgames` → repo `mineru`

  Only the `-f` (lit) files are used. ES-DE dims and desaturates the cards that aren't selected.
- Titles come from the existing `tools/zelda_systems/names.py` `NAMES` for those ES-DE names.
- The source cards are all 156x328, and the art inside the cream border is the crop box `INNER = (16, 33, 140, 267)`. This was measured on all 10 cards: every one has its border at (7, 24)–(148, 275), cropped 9 px further in.
- Composition, settled with the user from a prototype (`PIC = (11, 11, 325, 362)`):
  - Scale the inner art with LANCZOS so it is exactly as wide as PIC (314 px). Keep the top 351 px (PIC's height), centred horizontally.
  - Paste it at (11, 11) through a mask that is fully opaque along the top edge, so the art meets the frame hard. The left, right and bottom edges are feathered: a rectangle inset 14 px on those sides, Gaussian-blurred with radius 7, with its top 14 rows forced to 255 between the side insets.
  - Intersect the mask with the frame's inner rounded rectangle, (11, 11)–(324, 468) with radius 15, so no art shows outside the rounded frame at the top corners.
  - The template's divider (y 370) and title sit below PIC and stay visible.
- Template rendering = `render()` in `tools/gen_zelda_systems.py` without the drawing: `z.swirls(seed, (44, 44, 40), (28, 28, 26))`, `z.frame`, `z.divider(img, 370, z.GOLD)`, `z.title(..., 392, font_path)`, the corner mask, saved like the other cards (`z.sizes(card)["Imgs"]`). The seed is `zlib.crc32(<ES-DE name>.encode())`.
- Built character cards are saved as RGBA PNGs, not palette images: the art needs full colour.
- HYLIA for the templates is at `/Volumes/roms/os/spruceos/themes/ToTK/HYLIA.TTF`, the tool's `--base` default. Read only; never write to storage.
- Run tests with stdin closed (`< /dev/null`). Review images go in the session scratchpad, never in the commit.
- Conventional Commits. End each commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Task 1: Templates, composition and build

**Files:**
- Modify: `tools/gen_zelda_systems.py`. With `--esde` it also writes the templates for `CHARACTERS` (all of them when no names are given, removing stray files in `esde-characters/`; with names, only those names that are in `CHARACTERS`).
- Create: `src/sync_roms/data/themes/zelda/esde-characters/*.png` (7, generated).
- Modify: `src/sync_roms/custom_themes/zelda_esde/systems.py`. Add `CHARACTERS = {es name: ("totk" | "repo", name)}`, `TEMPLATES` (the folder path) and `character_sources(base_dir)`. That function returns `{es name: absolute source path}` when base_dir is given and every source exists at 156x328, else `None`.
- Create: `src/sync_roms/custom_themes/zelda_esde/characters.py`. It holds `INNER`, `PIC` and `card(template_path, art_path) -> Image (RGBA 336x480)`, implementing the composition above.
- Modify: `src/sync_roms/custom_themes/zelda_esde/build.py`.
  - `build(out_dir, base_dir=None)`: base_dir is the ToTK theme folder. The font is HYLIA when base_dir holds `HYLIA.TTF`, else the fallback. Today's `font_dir` argument is replaced, and `_copy_font`'s license-file selection is kept as is.
  - For the special entries, write the composed card when `character_sources` returns sources; otherwise copy the line-art card as today.
  - Update the README line, and the module docstring if it mentions the cards.
- Modify: `src/sync_roms/esde_zelda.py`. `_build` passes the fetched folder (or None) as `base_dir` and no longer checks for HYLIA itself. Its docstring and the module docstring say the build also takes the character art from ToTK.
- Modify: `tests/test_zelda_esde.py`. Change the existing `font_dir=` calls to `base_dir=`.
- Add tests in `tests/test_zelda_esde.py`, using a fake base folder with `HYLIA.TTF` and `skin/ic-{game,recent,favorite,app,retroarch}-f.png`. Make those images with Pillow: 156x328 RGBA, a solid colour inside `INNER`.
  - `test_character_cards_with_base`: each of the 7 specials' `systems/<name>.png` is 336x480 RGBA. The pixel at (168, 100) is the art's colour; for rauru and mineru, compare against the repo card's pixel scaled the same way, or just check the result isn't the line-art bytes. The divider pixel (60, 370) still matches the template.
  - `test_line_art_without_base`: with no base, each special's file is byte-identical to `esde-systems/<name>.png`.
  - `test_line_art_when_a_source_is_missing`: remove one skin file, and every special gets line art.
  - `test_wrong_size_source_falls_back`: same, with one source at another size.
  - `test_templates_cover_the_characters`: `CHARACTERS` keys == `esde.systems.SPECIAL`, and each template exists at 336x480.
  - `test_corners_stay_outside_the_art`: with the base, the composed card's alpha at (2, 2) is 0, and pixel (12, 12) matches the template's pixel there. The rounded corner is not covered.
- Check whether `tests/test_esde_zelda.py` or `tests/test_zelda_systems.py` need updating, for example a test that lists the folders under `data/themes/zelda/`, or `_build` tests.

Steps:
- [ ] Write the failing tests and run them: `uv run python -m unittest tests.test_zelda_esde < /dev/null`.
- [ ] Implement `systems.py`, `characters.py`, the build and `esde_zelda._build`.
- [ ] Extend the tool and run `uv run python tools/gen_zelda_systems.py --esde`. Check that `git status` shows the existing `esde-systems/` PNGs unchanged (the line-art generation must be deterministic) and the 7 new templates.
- [ ] Build the real theme with the real ToTK folder `~/.sync-roms/cache/themes/base/ToTK` (read only) into the scratchpad. Make a contact sheet of the seven special cards and look at it: no art outside the frame, hard top edge, feathered sides and bottom, titles whole.
- [ ] Run the whole suite: `uv run python tools/run_tests.py < /dev/null`.
- [ ] Commit: `feat(esde): show zelda character art on the zelda theme's special entries`.

## Task 2: Docs

**Files:** `CLAUDE.md` (the repo data bullet on `themes/zelda/esde-systems/` gets a sibling for `esde-characters/`; the Zelda ES-DE theme sentences in "What sync puts on a card" mention the character cards and their fallback), `docs/zelda-system-art.md` (the `--esde` section mentions the templates), `src/sync_roms/data/themes/zelda/README.md` if it lists the folders.

- [ ] Edit these, keeping CLAUDE.md's terse style. Then commit: `docs: describe the zelda es-de character cards`.

## Review Focus

1. `esde_zelda`'s cache key changes with any file under `data/themes/zelda`, which includes the templates, and with the font. A cached fallback build is redone once ToTK is readable, because the font flips to HYLIA. Confirm nothing else needs to join `SOURCES`.
2. The fallback is all or none: never a mix of character and line-art special cards.
3. `test_readme.py` and other data-shape tests still pass. No storage writes.
