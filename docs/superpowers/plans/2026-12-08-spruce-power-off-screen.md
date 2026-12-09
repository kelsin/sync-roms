# Spruce power-off screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Pixel and Zelda spruce themes ship a `shutdown.png` that PyUI draws on a power-off from the menu.

**Architecture:** PyUI's `Theme.get_shutdown_image()` reads `shutdown.png` from the active skin folder (`skin_<W>x<H>/`, else `skin/`) and draws it at 33% of the usable screen height, top-centred, above "Powering off..." in the theme's own font. Pixel adds a drawn sprite icon through `ui_status.add` (the existing `ICONS`/`CREATE` path, which already makes the per-`skin_<W>x<H>/` files and redoes them nearest-neighbour). Zelda adds a committed PNG from a new `tools/gen_zelda_shutdown.py`, copied by `zelda.build` and resized per skin folder.

**Tech Stack:** Python 3.12+, Pillow, `uv run`, unittest.

**Spec:** `docs/superpowers/specs/2026-12-08-spruce-power-off-screen-design.md`

## Global Constraints

- Always `uv run`; tests: `uv run python -m unittest tests.<module>` (full: `uv run python tools/run_tests.py`). Code must run on Python 3.12.
- Conventional Commits, lowercase imperative (`feat(themes): ...`). Never hand-edit `__version__`, `CHANGELOG.md`, `.release-please-manifest.json`.
- Pixel sprites: mirrored symmetry, regular 1:1 / 2:1 steps, one-pixel outlines, no stray pixels. Zelda line art: no wobble, every line end lands on a stroke or is an obvious free mark.
- File name is exactly `shutdown.png`, in `skin/` and every `skin_<W>x<H>/` folder of the built theme.
- Look at the built PNGs enlarged (2x) before finishing; keep review images out of the commit.
- Repo files must not mention storage contents; user-visible docs stay in `CLAUDE.md` (and `wiki/` only if a wiki page lists theme files: check with `grep -rn "bg-title\|screensaver" wiki`).

## Review Focus

- A `skin_<W>x<H>/` folder the base theme has but whose scale differs (`skin_480x800` keeps 640x480-sized art): the image must still fit the folder's screen width and 33% of its height.
- A Zelda build where `options/` variants copy `skin/` files: `shutdown.png` must appear in each variant that has its own skin folders, not only the top level.
- Every Pixel palette and both kinds (Consoles, Controllers) produce the file (the sprite uses fixed colours, so no palette may drop it).
- Rebuilding over an existing output folder leaves one `shutdown.png`, with no stale copy.
- The Pixel art page (`pixel_art_page`) lists drawn skin icons: adding one must not break `tests/test_pixel_art_page.py`.

---

### Task 1: Pixel moon-and-stars shutdown icon

**Files:**
- Modify: `src/sync_roms/custom_themes/pixel/ui_status.py` (add the sprite and `add("shutdown", moon_and_stars, (W, H))` beside the other `add(...)` calls)
- Test: `tests/test_custom_themes.py` (or `tests/test_pixel_options.py` if that is where full Pixel builds are tested: put it next to the existing build assertions)

**Interfaces:**
- Consumes: `Sprite(w, h)` with `.rect`, `.rrect`, `.art(x, y, rows, {char: colour})`, `.px` (`pixel/sprite.py`); `ui_status.add(name, fn, size=None)` writes `ICONS["skin/<name>.png"]` and, with `size`, `CREATE["skin/<name>.png"]`. `build_theme` renders a drawn sprite at `scale = max(1, min(4, size[0] // (w + 2), size[1] // (h + 2)))` and centres it on a transparent canvas of `size`.
- Produces: `skin/shutdown.png` in every built Pixel theme, `skin_<W>x<H>/shutdown.png` at each folder's base scale, all RGBA.

- [ ] **Step 1: Write the failing test** `test_shutdown_image_in_every_skin_folder`: build one Pixel theme the way the existing tests do (reuse their helper and base-theme fixture), then for `skin` and every `skin_<W>x<H>` folder assert `shutdown.png` exists, `Image.open(...).mode == "RGBA"`, has at least one non-transparent pixel, and `height <= round(0.33 * screen_height)` of that folder (`skin` counts as 640x480; parse W,H from the folder name) and `width <= screen_width`.
- [ ] **Step 2: Run it** `uv run python -m unittest tests.test_custom_themes -k shutdown`; expect FAIL (file missing).
- [ ] **Step 3: Implement `moon_and_stars() -> Sprite` in `ui_status.py`**: about 24x20 sprite, a crescent moon (colour `"yellow"`, one half drawn and the crescent cut with an ellipse so the steps stay regular) with 3 to 4 plus-shaped or single-pixel stars (`"white"`) around it, as in the approved mockup. Register with `add("shutdown", moon_and_stars, (96, 80))`: the canvas is 4x the sprite so the build renders at scale 4; check that 80 px of height at 640x480 stays under 33% of 480 (158 px) and that `skin_<W>x<H>` copies at their scales (largest 1280x720 folder: scale up to 2x) stay under 33% of their heights. Adjust the canvas if any folder fails the test.
- [ ] **Step 4: Run it** same command; expect PASS. Then build one theme to a scratch folder, open `skin/shutdown.png` enlarged 2x and check edges, symmetry and that the moon and stars sit well inside the canvas.
- [ ] **Step 5: Run `uv run python -m unittest tests.test_pixel_art_page tests.test_pixel_options`**; expect PASS (fix the art page's expectations only if it enumerates every drawn skin icon and now lists one more).
- [ ] **Step 6: Commit** `feat(themes): draw a moon and stars power-off screen for the pixel theme`

### Task 2: Zelda dimmed-Triforce shutdown image

**Files:**
- Create: `tools/gen_zelda_shutdown.py`, `src/sync_roms/data/themes/zelda/shutdown.png` (generated, committed)
- Modify: `src/sync_roms/custom_themes/zelda.py` (copy and per-folder resize in `build`)
- Test: `tests/test_zelda.py`

**Interfaces:**
- Consumes: `zelda.DATA` (the `data/themes/zelda` folder), `frames.scale(theme_dir, folder)` from `pixel/frames.py` (a skin folder's art scale over `skin/`), how `tools/gen_zelda_screensaver.py` draws gold on dark (colours `#FFE599` gold, `#FAF7DD` cream) and how `zelda.build` copies the screensaver files.
- Produces: `zelda.SHUTDOWN = "shutdown.png"` (module constant); `zelda._place_shutdown(dest: str) -> None` writing `skin/shutdown.png` and `skin_<W>x<H>/shutdown.png` in the built theme `dest`, each folder's image the source resized (LANCZOS) by that folder's `frames.scale`; the source PNG is RGBA, 180 px wide by 156 px tall (the image for `skin/`, the 640x480 base; 156 px is under 33% of 480, 158 px).

- [ ] **Step 1: Write failing tests** in `tests/test_zelda.py`: `test_shutdown_source_is_rgba_and_fits` (the data file is RGBA, size `(180, 156)`, has gold pixels near `(255, 229, 153)`); `test_build_puts_shutdown_in_every_skin_folder` (build as the existing tests do; every `skin`/`skin_<W>x<H>` folder of the output, and of each `options/variants/<id>/` that has skin folders, holds `shutdown.png` whose height is at most 33% of the folder's screen height and width at most its screen width); `test_rebuild_keeps_one_shutdown` (build twice into the same out dir; one file per folder).
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_zelda -k shutdown`; expect FAIL.
- [ ] **Step 3: Write `tools/gen_zelda_shutdown.py`** (`uv run python tools/gen_zelda_shutdown.py` writes the PNG; run it after changing the drawing and commit both): a Triforce in gold line art on transparent, as the approved mockup: outer triangle, top triangle outlined in full gold, the lower two outlined at about 35% opacity, a faint inner triangle outline; stroke about 4 px at 180 px wide, corners joined, no wobble, every line meeting a corner. Draw large (4x) and downsample for clean edges, as `gen_zelda_screensaver.py` does.
- [ ] **Step 4: Implement `zelda._place_shutdown`** and call it in `build` after `_fit_loading(dest)`; the per-folder size is `round(180 * s)` by `round(156 * s)` with `s = frames.scale(dest, folder)` (for `skin` itself `s = 1`), then reduced uniformly if it exceeds 33% of that folder's screen height or its width (`frames.screen(folder)` gives (W, H)). Make sure the same call covers the files that `options/variants/*/` copies (read how `build` assembles `options/` and add `shutdown.png` wherever skin files are carried per variant).
- [ ] **Step 5: Run** the Step 2 command; expect PASS. View the generated PNG and one built `skin_<W>x<H>/shutdown.png` enlarged 2x; check joins and the dim/lit contrast.
- [ ] **Step 6: Run** `uv run python -m unittest tests.test_zelda tests.test_zelda_art_page`; expect PASS (the art page lists theme pictures: update it only if it fails because it enumerates `data/themes/zelda`).
- [ ] **Step 7: Commit** `feat(themes): draw a dimmed triforce power-off screen for the zelda theme`

### Task 3: Docs and full run

**Files:**
- Modify: `CLAUDE.md` (Repo data: the `themes/zelda/` bullet names `shutdown.png` made by `tools/gen_zelda_shutdown.py`; the custom-themes paragraph in "What sync puts on a card" says both themes ship `skin/shutdown.png`, which PyUI draws only on a power-off from the menu, a game or app power-off keeping spruce's tree image)

- [ ] **Step 1: Edit `CLAUDE.md`** as described, one or two sentences each.
- [ ] **Step 2: Run** `uv run python tools/run_tests.py`; expect all PASS.
- [ ] **Step 3: Commit** `docs: note the power-off screens of the pixel and zelda themes`
