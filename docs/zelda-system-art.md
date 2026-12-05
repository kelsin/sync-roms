# Drawing Zelda system art

For whoever adds, redraws or regenerates the Zelda system cards in `src/sync_roms/data/themes/zelda/systems/`.
Each card is a gold glowing line drawing of a system on the Zelda collection card (swirl background, cream frame,
Triforce divider), with the system's title in the theme's HYLIA font at the bottom: the same card as the collection
art (`tools/gen_zelda_art.py`), 336x480. A card is `systems/<icon id>.png`, named exactly like the system's icon in `icons/`.

## Where things are

| Path | Holds |
|---|---|
| `tools/gen_zelda_systems.py` | The renderer: fits a drawing in the card, adds the glow, frame and title, writes `systems/<icon id>.png` |
| `tools/zelda_systems/<group>.py` | The drawings, one function per system, ending with `DRAWINGS = {"<outline id>": func}` |
| `tools/zelda_systems/common.py` | Shared helpers: `dpad`, `pill`, `grille`, plus `arc`, `rounded`, `spline`, `mirror`, `turn`, `star` |
| `tools/zelda_systems/names.py` | `NAMES` (each outline id's card title; `None` for no title), `ALIASES` (ids that reuse another's drawing), `ICON_SYSTEMS` (each icon id and the drawing its card is made from) |
| `tools/gen_theme_art.py` | The `Pen` drawing API and the rough-edge inking the renderer uses |
| `tests/test_zelda_systems.py` | Every outline id has a drawing or alias; every icon has a card and nothing else is there |

The drawings are keyed by Art Book Next's `artwork-outline` ids (ES-DE system names), all 212 of them, and every one is
drawn. Only the cards for the theme's icons are committed as PNGs, under the icons' names, through `ICON_SYSTEMS`.

## Regenerating

```bash
uv run python tools/gen_zelda_systems.py                # every icon's card; removes any other card in the folder
uv run python tools/gen_zelda_systems.py --ref gb gbc   # those icon ids only, plus a review sheet in the cache
```

It reads the HYLIA font from the ToTK theme in storage (`os/spruceos/themes/ToTK/`, `--base` for another folder)
and, for `--ref`, the outlines from the Art Book Next archive in storage's `os/esde/themes/` (unpacked once to
`~/.sync-roms/cache/theme-art/outline/<id>.png`). It never writes to storage. Commit the PNGs with the drawing
change. Run the tests after: `uv run python tools/run_tests.py`.

A new icon in `icons/` needs a card: add it to `ICON_SYSTEMS` with the drawing to use (or, with no outline, a new `NAMES`
entry and a drawing, or a `NAMES` entry and an `ALIASES` entry when it shares another system's drawing, so its card
gets its own title), then regenerate.

## ES-DE-only cards

Systems that only ES-DE has (`ESDE_SYSTEMS` in `tools/zelda_systems/names.py`) have no icon in `icons/`, so their cards
live apart, in `src/sync_roms/data/themes/zelda/esde-systems/<ES-DE name>.png` (336x480, same look). `systems/` is for
the theme's icons only; never put these cards there.

The seven special entries also have templates in `esde-characters/` (same look, no drawing: `--esde` makes them too). The
theme build pastes a ToTK character onto each when ToTK is readable, else it uses the line-art cards above.

```bash
uv run python tools/gen_zelda_systems.py --esde                  # all of them; removes any other card in the folder
uv run python tools/gen_zelda_systems.py --esde --ref gc wii     # those ES-DE names only, plus a review sheet
```

## Drawing a system

1. **Look at the original.** Read `~/.sync-roms/cache/theme-art/outline/<id>.png` (run any `--ref` once to unpack
   them). It shows which subject to draw (console, controller, handheld, computer, logo, mascot). The originals are
   cut off on the right by the theme's slanted band and drawn at an angle, so never trace or mirror them.
2. **Research.** Search the web for photos of the real thing: button layout, proportions, screen position, ports,
   logo shape. Real asymmetry matters (a Game Boy has a D-pad on the left and A/B on the right, not two D-pads).
3. **Draw the whole subject**, straight and front-on (or in its clearest view), in the module for its group: a
   function named after the id (`-` → `_`; a leading digit or underscore gets a word, e.g. `three_do`, `default`)
   with a `# what it is` comment, added to that module's `DRAWINGS`. A system whose outline is another's drawing
   goes in `ALIASES` instead.
4. **Check it.** `uv run python tools/gen_zelda_systems.py --ref <id>` (up to 3 ids per sheet) prints a sheet path
   with the original next to the new card. Read it, then crop and enlarge the drawing 2x to check every join, line
   end and overlap. Compare with the cards around it. Review sheets stay out of the repo.

## Drawing rules

- **Units:** draw in a box of about -50..50, y down. The renderer fits the drawing's bounding box into 268x280 px, so
  size is automatic, but the stroke is a fixed 7 px. In a drawing 100 units wide the stroke is about 2.6 units, so
  keep parallel lines and small details at least about 5 units apart, and simplify what would blob together (a dense
  keypad becomes fewer, bigger keys). Tall, narrow subjects scale up and can carry more detail; very wide or very
  tall ones come out small.
- **Pen:** `p.l(pts)` polyline, `p.pg(pts, r)` rounded closed polygon, `p.c(pts)` open spline, `p.cc(pts)` closed
  spline, `p.o(cx, cy, rx, ry=None, rot=0)` ellipse, `p.rr(x0, y0, x1, y1, r, rot=0)` rounded rect,
  `p.path(pts, closed, opaque)`, `p.fill(pts)` (a small solid shape, sparingly), `with p.inside(shape):` (cuts
  strokes at that outline), `p.dash(...)`.
- **No wobble:** no jitter or varying thickness; the renderer adds the rough edge.
- **Line ends:** every end lands on another stroke, runs into an outline via `p.inside` (draw the detail too long),
  or is an obviously free mark (a cable end, motion dashes). No ends stopping just short of an outline or poking past
  it.
- **Overlaps:** drawn back to front, with `opaque=True` on the front shape; no line runs through a shape in front.
- **Shapes:** prefer `arc`, `rounded` polygons and `mirror` of one half (only for parts that really are symmetric)
  over a closed spline through a few points, which comes out lumpy. Use `spline` for open curves and for outlines
  with about ten evenly spaced points. Close every shape.
- **Subject:** draw it as it really looks. When the outline isn't a device (an engine, a game, an app, a
  collection), draw the same subject as a clean, recognisable simplification, not a detailed copy of a trademarked
  logo or character. Write text only as a few big letters that read clearly ("3DO", "EPIC"); otherwise use a shape.
- **Titles:** HYLIA has only plain letters; the renderer folds accents and `²` (`SAM Coupé` → `SAM Coupe`).
