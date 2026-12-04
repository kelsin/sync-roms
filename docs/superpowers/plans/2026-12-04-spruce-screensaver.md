# Themed PyUI screensaver for Pixel and Zelda — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pixel and Zelda get their own PyUI screensaver (Pixel: digital clock over a palette-coloured wall shelf of sprites; Zelda: gold analog clock on Zonai swirls) with a 300 s timeout, Zelda's background right-sized per card by sync, and PyUI's double scaling of the screensaver fixed upstream and carried to cards.

**Architecture:** The themes' builds put a `screensaver` block in every config and draw the pictures (Pixel's shelf as palette templates per size and variant, Zelda's swirls as committed per-size PNGs). A new sync step (`spruce_screensaver.py`) copies the card's size of a theme's `screensaver-<W>x<H>.*` to `screensaver.*`. A spruceOS PR stops PyUI's ThemePatcher from scaling the block; a temporary `spruce_fixes/screensaver_scale.py` applies the same edit to cards.

**Tech Stack:** Python 3.12+, Pillow, unittest, uv. spruceOS PyUI (Python) for the upstream fix.

**Spec:** `docs/superpowers/specs/2026-12-04-spruce-screensaver-design.md` (read it; this plan argues from it).

## Global Constraints

- Code must run on Python 3.12. Run Python only through `uv run`. Tests: `uv run python tools/run_tests.py` (all) or `uv run python -m unittest tests.test_x -v`; run tests with stdin closed (`< /dev/null`).
- Test modules import `isolate` first (directly or through `helpers`).
- sync-roms commits and PR titles: Conventional Commits, lowercase, imperative. spruceOS commits follow that repo's own style (`PyUI: ...`).
- `screensaverTimeoutSec` is `300` in every config both themes ship.
- Widget values are in 640x480 units (PyUI multiplies by `min(W/640, H/480)` when it draws).
- Sprites and shelf: clean pixel art, regular 1:1 steps, exact symmetry; look at every generated picture before finishing a task that makes one.
- Never write to storage in tests or by hand (`themes publish` is the user's step, asked for after the plan is done).
- Never parse `ls`; use Python for file names.

## Review Focus

1. A card whose `Themes/Zelda/screensaver.png` the user replaced by hand → sync never overwrites or removes it (only files recorded in `spruce_screensavers`). Test in Task 6.
2. A card moved to a device with another resolution → its recorded `screensaver.png` is replaced by the new size's file on the next sync, with no theme file changed. Test in Task 6.
3. `--no-delete` while Zelda leaves the card's synced list → the recorded file and entry are kept. Test in Task 6.
4. A spruce card whose PyUI patcher is neither 4.6.0's, Development's nor already fixed (e.g. a future upstream rewrite) → `Mismatch` warning, nothing written. Test in Task 2.
5. Applying the Controllers variant then a palette on the device (the format's apply) gives configs pointing at the controllers shelf, and that shelf rendered in the palette, byte-identical to a direct Controllers build in that palette. Test in Task 4 (extends `test_applying_controllers_nord_equals_legacy`).

---

### Task 1: spruceOS PR — the patcher copies the screensaver block as is

**Files (in a new spruceOS worktree, never the user's checkout at `~/src/spruceOS`, which is on another branch):**
- Modify: `App/PyUI/main-ui/themes/default_theme_patcher.py` (`scale_config_json`)

- [ ] **Step 1: Make the worktree**

Run: `git -C ~/src/spruceOS fetch origin && git -C ~/src/spruceOS worktree add -b pyui-screensaver-scale /private/tmp/claude-501/s/211490302037/scratchpad/spruceOS-screensaver origin/Development`
Expected: a worktree on `pyui-screensaver-scale` at origin/Development.

- [ ] **Step 2: Edit `scale_config_json`**

Replace exactly this line (it appears once):

```python
            scaled_config = cls._scale_json_values(config, scale, width_multiplier, height_multiplier, aspect_ratio_reset)
```

with:

```python
            # The screensaver scales its own sizes when it draws (Theme._default_multiplier), so its block is copied as is
            screensaver = config.pop("screensaver", None)
            scaled_config = cls._scale_json_values(config, scale, width_multiplier, height_multiplier, aspect_ratio_reset)
            if screensaver is not None:
                scaled_config["screensaver"] = screensaver
```

- [ ] **Step 3: Check it compiles and behaves**

Run: `uv run --project <sync-roms worktree> python -I -m py_compile <worktree>/App/PyUI/main-ui/themes/default_theme_patcher.py`, then a throwaway script (scratchpad, not committed) that loads `DefaultThemePatcher._scale_json_values` by stubbing its imports (`sys.modules` entries for `display.display`, `utils.logger`, etc.) and checks: a config `{"list": {"fontSize": 20}, "screensaver": {"widgets": [{"fontSize": 64}]}}` scaled by 2 gives `list.fontSize` 40 and the widget's `fontSize` 64.
Expected: compiles; 40 and 64.

- [ ] **Step 4: Commit**

```bash
git -C <worktree> commit -am "PyUI: copy the screensaver block as is when scaling a theme config"
```

Body: one paragraph: PyUI scales every key ending in `Size` when it makes `config_<W>x<H>.json`, the screensaver's `fontSize` included, and the screensaver multiplies by `Theme._default_multiplier` again when it draws, so a theme with a `screensaver` block shows its clock 2.56x instead of 1.6x on 1024x768. No sync-roms attribution lines beyond the session's.

- [ ] **Step 5: Ask the user, then push and open the PR**

The controller asks the user before pushing (outward-facing). On yes: `git -C <worktree> push -u fork pyui-screensaver-scale`, then `gh pr create --repo spruceUI/spruceOS --base Development --head kelsin:pyui-screensaver-scale` with the commit's title and a body saying what breaks, at which sizes, and why the screensaver block is left unscaled. Record the PR URL: Task 2 needs it.

### Task 2: sync-roms carries the patcher fix (`spruce_fixes/screensaver_scale.py`)

**Files:**
- Create: `src/sync_roms/spruce_fixes/screensaver_scale.py`
- Modify: `src/sync_roms/spruce_fixes/__init__.py` (import, `FIXES`)
- Modify: `src/sync_roms/data/spruce-fixes.json`
- Create: `tests/fixtures/spruce-screensaver-scale/{4.6.0,development,4.6.0-patched,development-patched}/App/PyUI/main-ui/themes/default_theme_patcher.py` and `tests/fixtures/spruce-screensaver-scale/.gitattributes` (`* -text`)
- Create: `tests/test_spruce_screensaver_scale.py`

**Interfaces:**
- Consumes: the PR URL from Task 1; `spruce_fixes.Mismatch`, `spruce_fixes.ABSENT` (None), `cardfs.read`.
- Produces: `ID = "screensaver_scale"`, `MISSING = "PyUI isn't on the card"`, `REL = "main-ui/themes/default_theme_patcher.py"` (under `App/PyUI`), `OLD`, `NEW` (the exact Task 1 texts), `MARKER = 'config.pop("screensaver", None)'`, `plan(base) -> (writes, skip)`, `keeps(path) -> bool` (always False: no theme file).

- [ ] **Step 1: Fixtures**

`4.6.0` from `git -C ~/src/spruceOS show v4.6.0:App/PyUI/main-ui/themes/default_theme_patcher.py`, `development` from `origin/Development`; `*-patched` = each with Task 1's replacement (`development-patched` must equal the Task 1 commit's file byte for byte). Write bytes as git gives them.

- [ ] **Step 2: Failing tests** (`tests/test_spruce_screensaver_scale.py`, modelled on `test_spruce_highlight_last_collection.py`'s `Base`: temp card, copy fixture versions, `spruce_fixes.run("spruce", base, dry_run)` with captured output, one printed line naming the PR URL)

- `test_patches_4_6_0` / `test_patches_development`: card has that version → `run` returns 1, file equals `<version>-patched` byte for byte, line says `applied to 1 file(s)`.
- `test_already_fixed_is_skipped`: card has `development-patched` → returns 0, line says `the card's PyUI already has it`.
- `test_crlf_kept`: the 4.6.0 file with `\n` → `\r\n` → result is `4.6.0-patched` with `\r\n`.
- `test_unknown_version_is_a_mismatch` (Review Focus 4): the line `scaled_config = cls._scale_json_values(` removed → warning containing `isn't as expected`, file unchanged.
- `test_no_pyui_is_absent`: empty card → `skipped, PyUI isn't on the card`.
- `test_dry_run_writes_nothing`: `would apply to 1 file(s)`, file unchanged.

Run: `uv run python -m unittest tests.test_spruce_screensaver_scale -v < /dev/null` → FAIL (module missing).

- [ ] **Step 3: Implement `plan(base)`**

No `App/PyUI/main-ui/` dir → `([], ABSENT)`. Read the file (missing → `Mismatch`), keep its line ends (decode as `highlight_last_collection._decode` does), `MARKER` present → `([], "the card's PyUI already has it")`; `OLD` not exactly once → `Mismatch("default_theme_patcher.py isn't as expected")`; else one write with `OLD` → `NEW` and the original line ends. Register in `FIXES` (after `highlight_last_collection`) and in `spruce-fixes.json`: `"screensaver_scale": {"title": "Screensaver size", "upstream": "<Task 1 PR URL>"}`. Module docstring says what it fixes, the upstream PR, and to delete it (module, `FIXES` entry, json entry, test, fixtures) once a spruceOS release with that PR is on every spruce card.

- [ ] **Step 4: Pass** — the new tests and `tests.test_spruce_fixes` (it checks the json matches `FIXES`).

- [ ] **Step 5: Commit** — `fix(spruce): carry pyui's unscaled screensaver block to cards until it ships`

### Task 3: Pixel draws the shelf and writes the screensaver block

**Files:**
- Create: `src/sync_roms/custom_themes/pixel/screensaver.py`
- Modify: `src/sync_roms/custom_themes/pixel/build.py` (`build_theme`)
- Test: `tests/test_pixel_screensaver.py`

**Interfaces:**
- Consumes: `build.systems(kind)` (`{icon id: draw fn}` → `sprite.Sprite`), `sprite.render(sprite, scale, state)`, `frames.Canvas`, `frames.shades(palette)`, `recipe.shades()`.
- Produces (in `pixel/screensaver.py`):
  - `SPRITES = ("fc", "sfc", "md", "n64", "ps")`
  - `KINDS = {"consoles": "CONSOLES", "controllers": "CONTROLLERS"}` (variant id → build kind)
  - `def path(variant: str, size: tuple[int, int]) -> str` → `f"screensaver/{variant}-{w}x{h}.png"`
  - `def art_scale(size) -> int` → `max(2, int(3 * min(w / 640, h / 480)))` (640x480 → 3, 1024x768 → 4, 1280x720 → 4, 480x800 → 2)
  - `def shelf(size, kind, shades) -> frames.Canvas` — the S4 picture at that size, cells holding `shades`' colours (rgb, or Recipes when given `recipe.shades()`)
  - `def block(bg_image: str) -> dict` — the config's `screensaver` value
  - `def config_size(file_name: str) -> tuple[int, int]` → `config.json` is `(640, 480)`, `config_<W>x<H>.json` is `(W, H)`

- [ ] **Step 1: Failing tests** (`tests/test_pixel_screensaver.py`)

- `test_block_values`: `block("screensaver/consoles-640x480.png")` equals exactly:
  ```python
  {"bgImage": "screensaver/consoles-640x480.png", "bgColor": "#000000", "overlayOpacity": 0, "blur": 0,
   "screensaverTimeoutSec": 300,
   "widgets": [{"type": "clock", "x": 0.5, "y": 0.25, "fontSize": 120, "color": "#FFFFFF"},
               {"type": "date", "x": 0.5, "y": 0.44, "fontSize": 24, "color": "#FFFFFF"},
               {"type": "battery", "style": "segments", "x": 0.5, "y": 0.535, "fontSize": 24, "color": "#FFFFFF"}]}
  ```
  (colours are placeholders: `recolor.recolor_config` sets them from the palette).
- `test_art_scale`: the five sizes above.
- `test_shelf_layout` for every size in `((640, 480), (720, 480), (720, 720), (752, 560), (960, 720), (1024, 768), (1280, 720), (480, 800))` and both kinds: `canvas.image()` is that size; every non-black pixel is below `0.58 * h` (clear of the battery); all five sprites sit with their bottom row on the board's top row (no sprite pixel overlaps a board or bracket cell); the board is horizontally symmetric (`canvas.mirror()` of the board alone changes nothing).
- `test_shelf_recipes_match_rgb`: resolving the Recipe canvas (`recipe.resolve` per cell, `palettes.get("Gruvbox")`) gives the same cells as the rgb canvas drawn with `frames.shades(palettes.get("Gruvbox"))`.
- `test_config_size`: `config.json` → (640, 480); `config_1280x720.json` → (1280, 720).

Run → FAIL.

- [ ] **Step 2: Implement `pixel/screensaver.py`**

Canvas: `frames.Canvas((w, h), art_scale(size), (0, 0, w, h), background=(0, 0, 0))`. The approved mockup's geometry, in cells: board top row at `round(0.76 * h) // cell`, inset 6 cells from each side; rows: 3 `hi`, 5 `bar`, 1 `dark` (square ends); two brackets right under it with their wall edge at `cols // 4 - 2` and `3 * cols // 4 - 2`: right triangles 14 cells tall, 14 wide at the top, one cell narrower per row (1:1 steps), `mid`, the wall-side column `sh`. Sprites: `render(systems(kind)[id](), 1, "sel")` (full colour, the user's pick; one pixel per art pixel, outline included), centres at `cols * (i + 1) / 6`, bottom row on the row above the board's top, each opaque pixel a fixed-rgb cell. Keep the shapes in cell units so every size uses the same drawing.

- [ ] **Step 3: Wire into `build_theme`** (`pixel/build.py`)

After the icons are drawn and before `frames.apply`: for each config file at `dest`'s top level (`config_size`), for each variant in `KINDS`, draw `shelf(size, KINDS[variant], frames.shades(palette))`, save `.image()` to `path(variant, size)`, and when `recipes` is not None also draw it with `recipe.shades()` into `recipes[path(variant, size)]`. In the config loop, set `config["screensaver"] = screensaver.block(path(variant_of(kind), size))` where `variant_of` maps `spec`'s kind back to `consoles`/`controllers`, before `recolor.recolor_config` (which then colours the widgets). Remove the now-dead `if "screensaver" in config: ... bgColor` lines. Add both shelf paths to `drawn` only if `resize_variants` would otherwise touch them (it shouldn't: they're outside `skin*/` and `icons*/`; check).

- [ ] **Step 4: Pass** — new tests plus `tests.test_custom_themes`, `tests.test_frames`, `tests.test_pixel_preview`. Then build once for real and look: `uv run sync-roms themes build` (cache only), open `~/.sync-roms/cache/themes/build/Pixel/screensaver/` at 640x480, 1024x768, 1280x720 and 480x800 for both variants (crop and enlarge 2x) and compare with the approved S4 mockup.

- [ ] **Step 5: Commit** — `feat(themes): give pixel a wall-shelf screensaver with a 5-minute timeout`

### Task 4: Pixel's options carry the shelves and per-variant configs

**Files:**
- Modify: `src/sync_roms/custom_themes/pixel_options.py` (`build`)
- Modify: `tests/test_pixel_options.py`

**Interfaces:**
- Consumes: Task 3's `screensaver.path`, the `recipes` entries it records.

- [ ] **Step 1: Update tests first**

- `test_variant_files`: configs are now variant files — replace `assertFalse([... startswith("config")])` with: `config.json` is in both variants and the two differ only in `screensaver.bgImage` (`screensaver/consoles-640x480.png` vs `screensaver/controllers-640x480.png`).
- `test_templates`: allow `screensaver/` too (`all(r.startswith(("skin", "screensaver/")) ...)`) and assert `screensaver/consoles-640x480.png.tpl` and `screensaver/controllers-640x480.png.tpl` are there.
- `test_applying_controllers_nord_equals_legacy` (Review Focus 5) and `test_applying_consoles_snes_changes_nothing` must pass unchanged (the legacy builds now carry the shelves too).

Run → FAIL on the first two.

- [ ] **Step 2: Implement**

In `build`, stop excluding `config*.json` from `variant_files` (configs that differ between variants become variant files; identical ones stay top-level only). Templates already come from `recipes`; check the shelf PNGs are identical in both variant builds (both builds draw both shelves in SNES), so they are templates and not variant files (`test_no_template_on_a_variant_file`). Re-read `docs/theme-options-format.md` "Shipped" and apply step 4 and confirm in a comment-free way (a test) that every top-level `config_<W>x<H>.json` is also in each variant, so variant switches keep shipped sizes.

- [ ] **Step 3: Pass** — `tests.test_pixel_options`, `tests.test_sync_spruce_themes`, `tests.test_spruce_themes` (variant configs are generated files to `spruce_themes.generated`).

- [ ] **Step 4: Commit** — `feat(themes): carry pixel's screensaver shelves per variant and palette`

### Task 5: Zelda's swirl backgrounds and screensaver block

**Files:**
- Create: `tools/gen_zelda_screensaver.py`
- Create: `src/sync_roms/data/themes/zelda/screensaver/screensaver-<W>x<H>.png` (8 files, committed)
- Modify: `src/sync_roms/custom_themes/zelda.py` (`SCREENSAVER_SIZES`, `SCREENSAVER`, `build`)
- Modify: `src/sync_roms/zelda_art_page.py` (a `screensaver` section)
- Test: `tests/test_zelda.py`, `tests/test_zelda_art_page.py`

**Interfaces:**
- Produces: `zelda.SCREENSAVER_SIZES = ((640, 480), (720, 480), (720, 720), (752, 560), (480, 800), (960, 720), (1024, 768), (1280, 720))`; `zelda.SCREENSAVER` (the config's `screensaver` dict); top-level `screensaver-<W>x<H>.png` in the built theme (consumed by Task 6's generic rule).

- [ ] **Step 1: Failing tests**

`tests/test_zelda.py`:
- `test_screensaver_block`: `zelda.SCREENSAVER` equals exactly:
  ```python
  {"bgImage": "screensaver.png", "bgColor": "#000000", "overlayOpacity": 0, "blur": 0, "screensaverTimeoutSec": 300,
   "widgets": [{"type": "clock", "style": "analog", "x": 0.5, "y": 0.40, "fontSize": 144, "color": "#FFE599", "font": "HYLIA.TTF"},
               {"type": "date", "x": 0.5, "y": 0.82, "fontSize": 26, "color": "#FAF7DD", "font": "HYLIA.TTF"},
               {"type": "battery", "style": "pill", "x": 0.5, "y": 0.91, "fontSize": 20, "color": "#FFE599"}],
   "clockLayouts": {"analog": [{"x": 0.5, "y": 0.40, "fontSize": 144}, {"x": 0.5, "y": 0.82, "fontSize": 26},
                               {"x": 0.5, "y": 0.91, "fontSize": 20}],
                    "digital": [{"x": 0.5, "y": 0.42, "fontSize": 112}, {"x": 0.5, "y": 0.62, "fontSize": 28},
                                {"x": 0.5, "y": 0.74, "fontSize": 20}]}}
  ```
- `test_build_has_screensaver`: in the built theme (the existing fake-base build), every top-level `config*.json` and every `options/variants/*/config*.json` has `screensaver == zelda.SCREENSAVER`; each `screensaver-<W>x<H>.png` of `SCREENSAVER_SIZES` is at the top level, byte-equal to the repo file, and in no variant folder; there is no top-level `screensaver.png`.
- `test_screensaver_art_sizes`: each repo file exists and is exactly its size.

`tests/test_zelda_art_page.py`: section ids end with `"screensaver"`, its count is `len(zelda.SCREENSAVER_SIZES)`, each item lists one file `screensaver-<W>x<H>.png` with its size, status `"adds"`.

Run → FAIL.

- [ ] **Step 2: Write `tools/gen_zelda_screensaver.py`**

`uv run python tools/gen_zelda_screensaver.py [--sheet]`: for each size, draw Zonai ring clusters as `tools/gen_zelda_art.swirls` does but natively at the size (supersample 2x then LANCZOS down, ring count scaled by area: 30 at 640x480; seed fixed per size, e.g. `zlib.crc32(f"{w}x{h}")`), rings `(95, 95, 95)`/`(45, 45, 45)` on `(8, 8, 8)`, then blend 60% black; a gold `(255, 229, 153)` Triforce (gen_zelda_art's `triforce`) centred at `(w / 2, 0.40 * h - 0.45 * r)`, `r = 144 * min(w / 640, h / 480)`, side `18 * min(w / 640, h / 480)`. Save RGB PNGs to `src/sync_roms/data/themes/zelda/screensaver/`. `--sheet` writes a contact sheet to the cache (never the repo) and prints its path. Docstring like the other `gen_zelda_*` tools. Import `SCREENSAVER_SIZES` from `zelda` so the two can't drift.

- [ ] **Step 3: Run it and look** — run the tool, open the sheet, crop the 1280x720 and 720x720 ones at 2x: rings round, Triforce centred above the clock's centre (draw a throwaway overlay of the analog clock at that size to check alignment; keep it out of the repo).

- [ ] **Step 4: Wire into `zelda.build`** — in the config loop set `config["screensaver"] = SCREENSAVER` (variants copy the configs, so they get it); copy each `DATA/screensaver/screensaver-<W>x<H>.png` to `dest`. Art page: `_screensaver(img_dir)` section `("screensaver", "Screensaver backgrounds")`, one `_card` per size (path `screensaver-<W>x<H>.png`, status `"adds"`), appended last in `sections`.

- [ ] **Step 5: Pass** — `tests.test_zelda`, `tests.test_zelda_art_page`, `tests.test_custom_themes`.

- [ ] **Step 6: Commit** — `feat(themes): give zelda a gold analog screensaver on zonai swirls`

### Task 6: Sync writes the card's size as `screensaver.*` (`spruce_screensaver.py`)

**Files:**
- Create: `src/sync_roms/spruce_screensaver.py`
- Modify: `src/sync_roms/cli.py` (dry-run path next to `theme_options.write(..., True)`, real path next to `theme_options.write(..., False)`)
- Modify: `src/sync_roms/data/cards.schema.json` (`spruce_screensavers`), `src/sync_roms/install.py` (pop it with `spruce_themes_installed`)
- Test: `tests/test_spruce_screensaver.py`

**Interfaces:**
- Consumes: `inventory.files(prefix)` (`{key: size}`), `s3.get_bytes(key)`, `s3.ERRORS`, `runtime.SPRUCE_THEMES_PREFIX`, `store.saved_card`, `store.update_card`, `store.replace_file`, the sync's `device` dict (`resolution` `"<W>x<H>"`, None for Full).
- Produces:
  - `SIZED = re.compile(r"screensaver-(\d+)x(\d+)\.(png|jpg|jpeg|bmp|gif)$", re.I)`
  - `def pick(sizes: dict[tuple[int, int], str], resolution: tuple[int, int]) -> str | None` — the exact size's key, else the nearest aspect ratio (ties: nearest pixel count), None for no sizes
  - `def write(card, base, names, device, dry_run, keep=False) -> int` — failure count; card field `spruce_screensavers: {theme folder: card file name}` (absent when empty)

- [ ] **Step 1: Failing tests** (`tests/test_spruce_screensaver.py`; mock `inventory.files` and `s3.get_bytes` as `test_spruce_bootlogo.py` does; temp card with `Themes/Zelda/`)

- `test_pick`: exact `(1280, 720)`; `(750, 560)` → the `752x560` key; `(640, 480)` with only 16:9 and 4:3 sizes of several pixel counts → the 640x480 one; `{}` → None.
- `test_writes_card_size_and_records`: storage theme has `screensaver-640x480.png` and `screensaver-1280x720.png`, device `1280x720` → card has `Themes/Zelda/screensaver.png` = the 1280x720 bytes; card field `{"Zelda": "screensaver.png"}`; returns 0.
- `test_unchanged_writes_nothing`: second run → no write (mtime unchanged), no output line.
- `test_device_change_replaces` (Review Focus 2): recorded, device now `640x480` → file becomes the 640x480 bytes.
- `test_never_touches_unrecorded` (Review Focus 1): card already has its own `screensaver.png`, field empty → file unchanged, one dim note naming it, field stays empty.
- `test_theme_without_sizes_removes_recorded`: storage theme has no sized files, recorded → file removed, entry dropped.
- `test_theme_left_removes_recorded` and `test_no_delete_keeps` (Review Focus 3): `names` no longer has Zelda → removed and dropped; with `keep=True` → kept and still recorded.
- `test_dry_run`: prints `would write Themes/Zelda/screensaver.png (1280x720)`, writes and records nothing.
- `test_no_resolution_or_not_spruce`: device None or no `resolution` → returns 0, writes nothing.
- `test_storage_error_counts_failure`: `s3.get_bytes` raises an `s3.ERRORS` member → warning, returns 1, record unchanged.

Run → FAIL.

- [ ] **Step 2: Implement `write`**

For each name in `names` (sync's `theme_plan["names"]`) whose `Themes/<name>/` is on the card: the storage keys directly in `f"{prefix}{name}/"` matching `SIZED` → `pick` by the device resolution → target `screensaver.<ext of the pick>`. Recorded target (from the field) or no file there → write when missing or bytes differ (`store.replace_file`), print `🖥️  Screensaver: <name> → <W>x<H>`; a target that exists and isn't recorded → dim note `Themes/<name>/<file> isn't sync-roms's; left as it is`, nothing written. Recorded entries for themes not in `names` or with no sized files now → remove the file unless `keep` (warn and count on `OSError`). Save the field only when it changed (`store.update_card(card, spruce_screensavers=... or None)`; check how `update_card` drops a key and follow it).

- [ ] **Step 3: Wire into cli** — in both theme blocks call `spruce_screensaver.write(card, base, theme_plan["names"], device, dry_run, keep=args.no_delete)` right after `theme_options.write`; add its count to `failed` in the real path, and set `clean._clean_root = base` when it wrote (like `options_written`). Schema: `"spruce_screensavers": {"description": "The screensaver.* files sync-roms wrote in a spruce card's Themes/<theme>/, by theme folder", "type": "object", "additionalProperties": {"type": "string"}}`. `install.py`: `entry.pop("spruce_screensavers", None)  # Themes/ was deleted`.

- [ ] **Step 4: Pass** — new tests, `tests.test_sync_spruce_themes`, `tests.test_install`, the schema test, then the whole suite: `uv run python tools/run_tests.py < /dev/null`.

- [ ] **Step 5: Commit** — `feat(sync): put the card's screen size of a theme's screensaver in place`

### Task 7: Docs

**Files:**
- Modify: `CLAUDE.md`, `wiki/Layouts.md`

- [ ] **Step 1: CLAUDE.md** — Card fields table: `spruce_screensavers` (sync; `{theme folder: file}`, the `screensaver.*` it wrote from the theme's `screensaver-<W>x<H>.*` for the card's device resolution, nearest aspect ratio otherwise; only those are overwritten or removed). Repo data: `themes/zelda/screensaver/` (made by `tools/gen_zelda_screensaver.py`, run after changing it and commit both). "What sync puts on a card": the `spruce_screensaver.py` bullet. Custom themes paragraph: Pixel's `screensaver/<variant>-<W>x<H>.png` shelves (templates) and per-variant configs; both themes' 300 s timeout. `spruce_fixes/` paragraph: `screensaver_scale.py`, its fixture folder and test, and when to delete it.
- [ ] **Step 2: Wiki** (`wiki/Layouts.md`, the spruce **Custom themes** item): the screensaver of each theme, the 5-minute timeout (PyUI's Screensaver settings change it; a theme update or variant change resets it), Zelda's sizes in Background image, and that spruceOS's "Shutdown while idle in menu" must be Off or 10m for it to show. Run `uv run python -m unittest tests.test_wiki -v < /dev/null` → PASS.
- [ ] **Step 3: Commit** — `docs: describe the themed screensavers`
