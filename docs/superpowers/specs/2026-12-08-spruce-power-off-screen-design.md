# Spruce power-off screen for the Pixel and Zelda themes

## Why
A power-off from the PyUI menu draws a farewell frame (spruceOS `App/PyUI/docs/shutdown_readme.txt`, in v4.6.0 and v4.7.0): the theme background, `Theme.get_shutdown_image()` at 33% of the usable height near the top (PyUI scales the picture to fill that band, so a pixel sprite can look soft off the integer scale; unverified on a device), and the localized "Powering off..." in the theme's list font and colours. A theme supplies the picture as `shutdown.qoi` or `shutdown.png` (PyUI falls back from .qoi to .png) in `skin_<W>x<H>/`, else `skin/`. Without one, spruce's tree image shows.

## Goals
- Pixel: a moon with stars, drawn in the theme's pixel style.
- Zelda: a dimmed Triforce in gold line art.

## Non-goals
- The power-off from a game or app, reboot and the low-battery shutdown keep spruce's own screens (not themable).
- The text stays PyUI's.

## Approaches
One sensible way: a PNG in `skin/` and in each `skin_<W>x<H>/` of each theme, through the existing build paths. A QOI file was rejected (PyUI reads the PNG, and the build has no QOI writer for theme files).

## Design
- Pixel (`custom_themes/pixel/`): a moon-and-stars sprite (sprite.py style, canvas 104x88); fixed colours (yellow moon, white stars, like the theme's other drawn icons). Built with the other drawn skin files (`drawn`/`native`, `make_variants`) as `skin/shutdown.png`, redone nearest-neighbour at each `skin_<W>x<H>/` size by `resize_variants`. Same art for Consoles and Controllers and every palette.
- Zelda: `tools/gen_zelda_shutdown.py` writes `src/sync_roms/data/themes/zelda/shutdown.png` (gold line art, transparent: lit outline plus a faint inner triangle); commit both. `zelda.build` copies it to `skin/shutdown.png` and resizes it for each `skin_<W>x<H>/` as the other Zelda skin files are.
- Tests: the file exists in `skin/` and every `skin_<W>x<H>/` of both themes, is RGBA, and fits the 33% band's aspect (fits the screen width and 33% of the height).
- Docs: CLAUDE.md's Repo data and custom themes notes name the new files.

## Left to the builder
Exact sprite and line-art drawing (the approved mockups: moon with a few stars; Triforce with the top triangle lit and the other two dimmed), image size per skin folder, and how the Zelda skin copies are scaled. Look at the enlarged results before finishing.
