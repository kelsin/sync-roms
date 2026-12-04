# Themed PyUI screensaver for the Pixel and Zelda spruce themes, with a 5-minute timeout

## Intent

When a spruceOS device sits idle, PyUI shows its screensaver: a clock, the date and the battery. Today the Pixel and
Zelda custom themes don't set it, so it is PyUI's default (black, white Nunito clock, green battery) after 60 seconds.
The user wants each theme's idle screen to look like the theme, and to wait 5 minutes (300 s) before it starts.

## How PyUI's screensaver works (spruceOS 4.3.0+, analog clock 4.5.4+; read in the spruceOS checkout)

- Everything comes from a `screensaver` block in the loaded theme config (`config_<W>x<H>.json` when it exists,
  else `config.json`; `themes/theme.py` `get_screensaver_*`). Keys: `widgets` (list of `{type, x, y, fontSize,
  color, font?, style?, value?, enabled?}`, `type` one of `clock` (`style` `analog` or digital), `date`, `battery`
  (`style` `percent`, `bar`, `pill`, `segments`, `blocks`), `text`), `bgColor`, `bgImage`, `overlayColor`,
  `overlayOpacity` (default 0.3), `blur`, `screensaverTimeoutSec` (default 60), `showClock`, `showDate`,
  `showBattery`, `dimBacklight`, `lowPowerWhileIdle`, `clockLayouts` (`{digital|analog: [{x, y, fontSize} per
  widget]}`, kept by the menu's Clock style toggle).
- `x`/`y` are fractions of the screen; `fontSize` is in 640x480 units, multiplied at runtime by
  `min(W/640, H/480)` (`int(fontSize)` first). An analog clock's `fontSize` is its radius. A widget's `font` is a path,
  or a file in the theme folder; without it the theme's list font. A battery at 10% or less draws red, 30% or less
  amber, whatever its colour.
- `bgImage` is a path or a file in the theme folder; missing or empty, PyUI tries the theme's `screensaver.gif` then
  `screensaver.png`, and with none draws only `bgColor`. The picture is stretched to the whole screen.
- PyUI's Screensaver settings menu changes these on the device and saves them into the loaded config. Its Background
  image list is: Random boxart, Default, then every file in the theme folder's top level whose name starts with
  `screensaver` (`.png`, `.jpg`, `.jpeg`, `.bmp`, `.gif`). PyUI's own `py-ui-config.json` `screensaverTimeoutSec`
  is read by nothing.
- PyUI's ThemePatcher, making `config_<W>x<H>.json` for a size the theme doesn't ship, scales every key ending in
  `size`/`Size` (`default_theme_patcher.py` `_should_scale_key`), the screensaver's `fontSize` values included, and
  the screensaver multiplies them again when it draws: on 1024x768 a widget comes out 2.56x instead of 1.6x. True in
  4.6.0 and Development. Pixel never meets it (it ships a config for every size a spruce device uses); Zelda does.
- PyUI draws the Miyoo Mini Flip (and Mini V4) at 752x560; `devices.json` says `miyoo-mini-flip` is 750x560 and a V4
  card is a `miyoo-mini` card (640x480).
- spruceOS ships `"Battery Settings".idlemonInMenu` (Shutdown while idle in menu) as `Off`; a device set to `5m`
  powers off when a 300 s screensaver would start, so it never shows.

## Goals

- **Pixel** (decided: "P2" with shelf "S4"): black screen; a large digital clock, the date and a 5-segment battery in
  Fusion Pixel; below them, a wall shelf in the palette's bar colour with five of the variant's sprites standing on
  it. The shelf follows the palette chosen on the device; the sprites are the Consoles variant's consoles or the
  Controllers variant's controllers.
- **Zelda** (decided: "Z3"): a gold analog clock with the date (HYLIA, cream) and a gold pill battery below it, on a
  dark Zonai swirl background with a small gold Triforce in the clock face above the centre.
- Zelda's background ships at every spruce screen size as `screensaver-<W>x<H>.png` in the theme's top level, so any
  user can pick their size in PyUI's Background image list (decided by the user). Sync writes the card's own size as
  the theme's `screensaver.png`, which the config uses (decided by the user).
- `screensaverTimeoutSec: 300` in every config both themes ship.
- Every picture is drawn natively at its size: no stretched or resampled art.

## Non-goals / anti-goals

- No other theme changes; the released `ToTK` and Art Book themes, and any theme sync-roms doesn't build, keep
  PyUI's defaults and timeout.
- No sync step patching theme configs on the card (see Approaches): it would rewrite a config sync then sees as
  changed, recopy it and delete PyUI's `config_<W>x<H>.json`, losing the device's own settings every sync.
- No theme options format change. The one spruceOS change is the ThemePatcher fix below (decided by the user).
- No alternative Pixel backgrounds beyond the one shelf picture; the menu's Random boxart already covers that idea.
- Anti-goal: a stretched picture on any spruce device (ovals instead of rings, fat sprites).
- Anti-goal: overwriting or deleting a `screensaver.*` file sync-roms didn't write.

## Approaches

**Timeout**
- *Chosen (my call, recommended to the user, not objected to):* in the themes' build, in every config.
  An on-device change lasts until a theme update or a variant change.
- Rejected: a sync step setting it in every theme on the card (churn and lost settings, above).

**Pixel: a picture that depends on both the variant and the palette**
- The theme options format renders templates (palette) after copying variant files, and a template output always
  wins over a variant file at the same path, so one path can't be both. `pixel_options.build` today excludes
  `config*.json` from variant files.
- *Chosen (my call):* two shelf templates per size, one per variant, at different paths, and every `config*.json`
  becomes a variant file whose `bgImage` points at its variant's shelf. A variant change then copies that variant's
  configs (every shipped size), and the palette step recolours both shelves and patches the configs' colours.
- Rejected: changing the format (spruceOS and sync-roms both, formatVersion bump); one mixed shelf for both variants
  (changes the approved look).

**Zelda: PyUI scales the screensaver twice at sizes the theme doesn't ship**
- *Chosen (by the user):* fix PyUI upstream, and carry the fix to cards as a temporary `spruce_fixes/` module until a
  spruceOS release has it.
- Rejected: Zelda shipping a config for every spruce size in all 8 variants (reproducing PyUI's scaling in
  sync-roms); Pixel only, Zelda later.

**Zelda: one theme config, many screen sizes**
- Zelda ships only `config.json`; PyUI scales it for every other size, so a `bgImage` can't name a size.
- *Chosen (by the user):* ship every size as `screensaver-<W>x<H>.png`; the configs say `"bgImage":
  "screensaver.png"`; sync writes the card's size there. Without sync-roms the file is missing and the screensaver is
  black with the clock until the user picks a size in the menu.
- Rejected: black with no swirls; accepting the stretch.

## Design

### Pixel (`custom_themes/pixel/`, `pixel_options.py`)

- **Widgets**, in every Pixel config (top level and every shipped size, both variants), 640x480 units:
  clock digital at (0.5, 0.25) `fontSize` 120; date (0.5, 0.44) 24; battery `segments` (0.5, 0.535) 24.
  No `font` (the list font is already Fusion Pixel). Colours come from `recolor.CONFIG_KEYS`, which already maps
  clock to `selected`, date to `text`, battery to `accent`: today they find no block, so nothing changes; with the
  block they apply in the build and on the device. `bgColor` `#000000`, `overlayOpacity` 0, `blur` 0,
  `screensaverTimeoutSec` 300, `bgImage` the variant's shelf for that config's size (below). The existing
  `if "screensaver" in config: bgColor = "#000000"` in `build.py` stays harmless.
- **Shelf picture** (mockup "S4"): black, transparent nowhere; drawn on the sprites' own art-pixel grid at an integer
  scale per size (3 screen px per art px at 640x480; builder picks each size's scale so the shelf and sprites fit the
  bottom ~40% and stay crisp). The sprites are the theme's icons (art pixel = 4 icon px), cropped to what they draw,
  feet on the board's top. Five sprites, evenly spaced: `fc`, `sfc`, `md`, `n64`, `ps` (my call: the mockup's
  set) from that variant's selected icons, in full colour (the user's pick over the dimmed list icons). Board: a top highlight `hi`, a face in `bar`, a `dark` underside, inset a few art
  px from both screen edges; two right-triangle brackets under it at 1/4 and 3/4 width in `mid` with an `sh` wall
  edge, stepping 1:1. Shades as the format's Pixel shades (`hi` bar→white .35, `sh` →black .4, `mid` →black .45,
  `dark` →black .7). Sprite pixels are fixed colours in the template.
- **Paths:** `screensaver/<variant>-<W>x<H>.png` from templates `options/templates/screensaver/<variant>-<W>x<H>.png.tpl`
  for every shipped size (640x480, 480x800, 720x480, 720x720, 752x560, 960x720, 1024x768, 1280x720). A subfolder (my
  call) keeps 16 files out of PyUI's Background image list; each config already gets its own size. The top level
  also carries the default palette's render of each (so PyUI without theme options shows them).
- **Variant configs:** `pixel_options.build` stops excluding `config*.json` from variant files; each variant's configs
  differ only in `bgImage`. Check the format doc's rules on configs a variant copies (shipped sizes, step 4) still
  hold, and that sync's `spruce_themes.generated` treats them as variant targets.
- Drawn with the existing recipe/canvas machinery (`templates.from_canvas`, as the frames do).

### Zelda (`custom_themes/zelda.py`, `data/themes/zelda/`)

- **Widgets**, in the top-level `config.json` and each of the 8 variants' `config.json`, 640x480 units:
  clock `analog` at (0.5, 0.40) `fontSize` 144 (radius = 0.3 x 480, as PyUI's own analog layout), colour `#FFE599`;
  date (0.5, 0.82) 26, `#FAF7DD`, `font` `HYLIA.TTF`; battery `pill` (0.5, 0.91) 20, `#FFE599`. `clockLayouts`:
  `analog` as above and `digital` with clock (0.5, 0.42) 112, date (0.5, 0.62) 28, battery (0.5, 0.74) 20, so the
  menu's Clock style toggle gives the "Z1" layout; the digital clock gets `font` `HYLIA.TTF` too. `bgImage`
  `screensaver.png`, `bgColor` `#000000`, `overlayOpacity` 0 (the dimming is in the picture), `blur` 0,
  `screensaverTimeoutSec` 300.
- **Background:** `screensaver-<W>x<H>.png` at the theme's top level, one per screen size PyUI draws spruce devices
  at: 640x480, 720x480, 720x720, 752x560, 480x800, 960x720, 1024x768, 1280x720 (Pixel's shipped sizes, which cover
  every spruce device's PyUI size). Zonai ring clusters like `tools/gen_zelda_art.swirls`, drawn at the size (rings round, density
  scaled to the area), then darkened as in the mockup (about 60% black over grey rings), and a gold Triforce centred
  at (W/2, 0.40H - 0.45r) with r = 144 x min(W/640, H/480), size about 18 x that factor, under the hands.
- **Where they're made** (my call, following the repo's Zelda art): `tools/gen_zelda_screensaver.py` writes
  `src/sync_roms/data/themes/zelda/screensaver/screensaver-<W>x<H>.png`, committed; `zelda.build` copies them to the
  theme's top level. They are the same for every variant (not variant files).
- **Art page:** the Zelda page lists every picture of the theme, so add these (one item each, with its path).

### PyUI fix (spruceOS PR, then `spruce_fixes/`)

- **Upstream:** in `App/PyUI/main-ui/themes/default_theme_patcher.py` `scale_config_json`, take the config's
  top-level `screensaver` value out before `_scale_json_values` and put it back unchanged (the screensaver scales by
  `Theme._default_multiplier` when it draws; `fontSize` is the only key in the block the patcher scales). A PR against
  spruceOS `Development`, titled in that repo's own style (`PyUI: ...`), from a worktree of `~/src/spruceOS`.
- **Carried by sync-roms:** `spruce_fixes/screensaver_scale.py` (my name), registered like the other fixes (`FIXES`,
  `data/spruce-fixes.json` with the PR URL, a test with copies of the real 4.6.0 and Development files and the PR's
  result on each, which the output must equal byte for byte, line ends kept). Same rules as
  `highlight_last_collection.py`: replace one block that must appear once, all or nothing, `Mismatch` when the file
  is neither the known original nor already fixed, skipped once the card has the fix. Delete it once a release
  with the PR is on every card.
- It only helps configs PyUI makes after it: Zelda's `config.json` changes in this work, so sync's existing rule
  (deleting the non-shipped `config_<W>x<H>.json` when it copies a changed `config.json`) makes PyUI remake them.
  Check the order inside a sync doesn't matter (both happen before the device next boots).

### Sync (`spruce_themes.py`, `spruce` cards)

- After the themes are copied: for each theme on the card that sync installs or updates, when storage's theme has
  top-level files `screensaver-<W>x<H>.<ext>` (`ext` one PyUI lists), take the one matching the card's device
  `resolution` (exact, else the file with the nearest aspect ratio, ties to the nearest size: 750x560 takes
  752x560) and write it as `screensaver.<ext>` when that file is missing or differs.
- Runs on every sync for every theme the card syncs (not only those installed or updated that run). Ownership is
  recorded, like `boot_logos`: a new card field (my name `spruce_screensavers`, `{theme folder: file name}`, absent
  when empty) lists the files sync wrote. Sync overwrites or removes only a recorded file; a `screensaver.*` it
  didn't write is never touched (and sync then writes nothing for that theme, with one note). A theme that no
  longer has sized files, or leaves the card, loses its recorded file and entry (`--no-delete` keeps them).
- Generic: any theme with sized files gets it, not only Zelda. Never on guest cards (they get no themes). Dry runs
  print what they would write or remove. `screensaver.png` is a card-only file: sync's theme copy never sees it as a
  storage file, so it neither recopies it nor deletes PyUI's `config_<W>x<H>.json` because of it.
- A card with no `device` resolution: write nothing.

### Docs

- `CLAUDE.md`: the new data folder, the Pixel variant configs and shelf templates, the sync step, the new card field
  (Card fields table), the new spruce fix. Wiki: the spruce themes page (the screensaver, the 5-minute timeout,
  picking a Zelda size in the menu, and that "Shutdown while idle in menu" must be Off or 10m for it to show).
  No sync-roms change to `idlemonInMenu` (my call).

## Constraints

- Code runs on Python 3.12. Tests import `isolate` first. Storage code goes through `s3.py`/`inventory.py`.
- Theme art rules (CLAUDE.md "Sprites"): clean, symmetric, regular pixel steps. Look at every generated picture
  before finishing.
- The theme options format is shared with spruceOS: Pixel must stay valid under it.

## Left to the builder

- Each Pixel size's art-pixel scale and the shelf's exact y, as long as nothing overlaps the battery and sprites
  never cross a board or bracket line.
- Whether Pixel's per-size `fontSize` values are tuned so the runtime-scaled clock lands on a multiple of 12.
- The Zelda swirl seed and ring counts per size; whether the Pixel art page lists the shelf (one item per variant is
  enough).
- Test shape, following the existing `custom_themes` and `spruce_themes` tests.
