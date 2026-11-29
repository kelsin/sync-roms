# Zelda app icons (short design)

**Why:** The Zelda theme's Apps menu shows ToTK's stock glossy icons, which clash with the gold line-art system icons. Pixel already draws its own app icons (`pixel/app_icons.py`).

**Goals:** Zelda-style icons for the same 34 apps as Pixel's `app_icons.ICONS`, 70x70 at `icons/app/<name>.png`, present in every variant.
**Non-goals:** system icons, titles on the icons, Pixel changes.

**Approaches:** (1) one generator reusing `gen_zelda_icons.py`'s card, glow and shape helpers, data PNGs committed and copied by `zelda.py` (chosen); (2) draw at build time from code (rejected: heavier, other Zelda art is committed PNGs); (3) trace the base's icons (rejected: the base style is glossy).

**Design:** gold glowing line drawing on the swirl card with cream frame, no text. `tools/gen_zelda_apps.py` writes `data/themes/zelda/apps/<name>.png`. `zelda.build` copies them to `icons/app/` (creating it where missing) and into every variant's `options/`, Outline included (my call). Tests: every Pixel app has a 70x70 PNG, none extra. CLAUDE.md data-files note.
**Check:** contact sheet of all 34 at 1x and 2x.
