# ES-DE special entries art (Pixel and Zelda ES-DE themes)

## Why

ES-DE's top menu shows entries that aren't ROM systems: All Games, Favorites, Last Played, the grouped Collections entry,
and on Android, Android Apps, Android Games and Emulators. Neither sync-roms ES-DE theme has art for them, so they show as
plain text in the carousel.

## Goal

Art for these seven ES-DE theme names in both themes, at each theme's usual size:

| ES-DE name | Title | Subject |
|---|---|---|
| `auto-allgames` | All Games | a stack of cartridges |
| `auto-favorites` | Favorites | a heart |
| `auto-lastplayed` | Last Played | a clock |
| `custom-collections` | Collections | the collection picture |
| `androidapps` | Android Apps | an app grid |
| `androidgames` | Android Games | a phone held sideways with a d-pad and buttons |
| `emulators` | Emulators | a chip with a small gamepad on it |

## Non-goals

- No fallback picture for custom collections without art: ES-DE's default "Group unthemed custom collections" puts them
  under the Collections entry, since sync writes a collection's `<name>/theme.xml` only when it has art.
- Desktop, Kodi, Steam, Epic, Lutris, Windows and Tools aren't added: they aren't systems sync-roms writes.
- No new systems in `systems.json`.

## Approaches

Only one fits: build the art the way each theme already builds its system art. A separate art pipeline, or reusing the
Spruce menu PNGs as they are, would break each theme's single source of drawings and sizes.

## Design

- **Pixel** (`custom_themes/esde/`): one sprite per entry, the same in the Consoles and Controllers variants, rendered like
  the system sprites (scale 4, `place` into `ICON_SIZE`). Favorites, Last Played, Collections and Android Apps reuse
  `pixel/menu.py`'s `favorite`, `recent`, `collection` and `app` sprites; All Games, Android Games and Emulators are new
  drawings following `docs/pixel-sprites.md` (clean lines: mirrored symmetry, regular pixel steps). A list of special names
  beside `esde_names()` drives the build.
- **Zelda** (`custom_themes/zelda_esde/`): seven 336x480 cards in `data/themes/zelda/esde-systems/<ES-DE name>.png`, gold
  line drawings of the same subjects with the titles above in HYLIA, drawn in `tools/zelda_systems/` per
  `docs/zelda-system-art.md`, made by `tools/gen_zelda_systems.py --esde`, and mapped in `zelda_esde/systems.py`.
- **Checks**: tests that both builds write all seven names; contact sheets and ES-DE screenshots for review (kept out of
  the commit). Docs (CLAUDE.md's ES-DE card count and theme descriptions) updated to match.

## Left to the builder

Exact sprite and card drawings, within the rules above; where the special-name list lives.
