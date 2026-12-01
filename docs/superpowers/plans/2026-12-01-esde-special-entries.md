# ES-DE Special Entries Art Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pixel and Zelda ES-DE themes ship art for ES-DE's seven special top-menu entries.

**Architecture:** One list of special ES-DE theme names in `custom_themes/esde/systems.py`, plus `theme_names()` (the systems.json names followed by the specials). Both theme builds iterate `theme_names()` instead of `esde_names()`. Pixel maps each special to a sprite: the existing `pixel/menu.py` sprites or three new drawings in `pixel/esde_extra.py`. Zelda gets seven new cards in `data/themes/zelda/esde-systems/`, drawn in `tools/zelda_systems/`.

**Tech Stack:** Python 3.12+, Pillow, unittest; everything is run through `uv run`.

**Spec:** `docs/superpowers/specs/2026-12-01-esde-special-entries-design.md`

## Global Constraints

- The special ES-DE names, in this order: `auto-allgames`, `auto-favorites`, `auto-lastplayed`, `custom-collections`, `androidapps`, `androidgames`, `emulators`.
- Titles (Zelda cards): All Games, Favorites, Last Played, Collections, Android Apps, Android Games, Emulators.
- Subjects: All Games = a stack of cartridges lying flat (not the upright shelf that `menu.collection` already draws); Favorites = a heart; Last Played = a clock; Collections = the shelf of cartridges; Android Apps = an app window (Pixel: reuses `menu.apps`) or an app grid (Zelda); Android Games = a phone held sideways with a d-pad and buttons; Emulators = a chip with a small gamepad on it.
- No fallback picture for custom collections without art. No new systems in `systems.json`. No Desktop/Kodi/Steam/Epic/Lutris/Windows/Tools.
- Pixel sprites follow `docs/pixel-sprites.md`: clean lines, exactly mirrored symmetry, regular 1:1, 2:1 or 1:2 steps, no stray pixels.
- Zelda cards follow `docs/zelda-system-art.md` and the "Theme art" rules in CLAUDE.md, and are 336x480 mode-P PNGs like the existing `esde-systems/` cards.
- Run everything with `uv run`; run tests with stdin closed (`< /dev/null`). Review images go in the session scratchpad, never in the commit.
- Conventional Commits; end each commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. A long title ("Android Games") must fit the card without being cut. → Task 2 Step 6: look at the generated card.
2. The Pixel art page must show the three new drawings. It already lists `esde_systems.EXTRA`, so they belong in `EXTRA`; the reused menu sprites must not appear on it twice. → Task 1 test `test_specials_on_pixel_page_only_new`.
3. `esde_names()` keeps meaning the systems.json folders: other callers (the Zelda "card-less systems" test, `tools/esde_sprite_sheet.py`) must not suddenly see the specials. → Task 1 test `test_esde_names_has_no_specials`.
4. Installed themes must rebuild after upgrading. Both `esde_pixel.SOURCES` and `esde_zelda.SOURCES` already cover the changed files, so no task changes them; the reviewer confirms nothing is added outside them.
5. Each special appears exactly once in each built theme, with no duplicate names in `theme_names()`. → Task 1 test `test_theme_names_order_and_unique`.

---

### Task 1: Pixel special sprites

**Files:**
- Modify: `src/sync_roms/custom_themes/esde/systems.py`
- Modify: `src/sync_roms/custom_themes/pixel/esde_extra.py` (three new drawings, added to `CONSOLES` and `CONTROLLERS` as the same function)
- Modify: `src/sync_roms/custom_themes/esde/build.py:367-385` (iterate `systems.theme_names()`)
- Test: `tests/test_esde_pixel.py`

**Interfaces:**
- Produces: `systems.SPECIAL: tuple[str, ...]` (the seven names, in the order under Global Constraints); `systems.theme_names() -> list[str]`, which is `esde_names()` followed by `SPECIAL`; `systems.MENU: dict[str, str]`, which is `{"auto-favorites": "favorite", "auto-lastplayed": "recent", "custom-collections": "collection", "androidapps": "app"}` (keys of `pixel.menu.SPRITES`). `sprites(kind)` also returns every special: the `MENU` ones from `menu.SPRITES` and `auto-allgames`, `androidgames` and `emulators` through `EXTRA` (from `esde_extra`, with the same function under both `CONSOLES` and `CONTROLLERS`).

- [ ] **Step 1: Write the failing tests** in `tests/test_esde_pixel.py` (new class `Specials`):

```python
def test_theme_names_order_and_unique(self):
    names = esde_systems.theme_names()
    self.assertEqual(names[-7:], ["auto-allgames", "auto-favorites", "auto-lastplayed", "custom-collections",
                                  "androidapps", "androidgames", "emulators"])
    self.assertEqual(len(names), len(set(names)))

def test_esde_names_has_no_specials(self):
    self.assertFalse(set(esde_systems.SPECIAL) & set(esde_systems.esde_names()))

def test_every_special_has_one_sprite_for_both_kinds(self):
    for name in esde_systems.SPECIAL:
        a, b = esde_systems.sprites("CONSOLES")[name], esde_systems.sprites("CONTROLLERS")[name]
        self.assertIs(a, b, name)
        self.assertIsInstance(a(), Sprite, name)

def test_specials_on_pixel_page_only_new(self):
    self.assertEqual(set(esde_systems.SPECIAL) & set(esde_systems.EXTRA), {"auto-allgames", "androidgames", "emulators"})
    self.assertEqual(set(esde_systems.MENU) | {"auto-allgames", "androidgames", "emulators"}, set(esde_systems.SPECIAL))
```

Plus in the existing build test class (where the theme is built into a temp folder): `test_build_writes_specials`, which asserts `systems/consoles/<name>.png` and `systems/controllers/<name>.png` exist for every name in `SPECIAL`, and that each is `pixel_build.ICON_SIZE`.

- [ ] **Step 2: Run them and check they fail**

Run: `uv run python -m unittest tests.test_esde_pixel -v < /dev/null`
Expected: the new tests fail with an `AttributeError` for `theme_names` / `SPECIAL`.

- [ ] **Step 3: Implement.** Add `SPECIAL`, `MENU` and `theme_names()` to `esde/systems.py`, and merge `MENU` into `sprites()` through `pixel.menu.SPRITES`. Draw `allgames()`, `android_games()` and `emulators()` in `esde_extra.py`, each with a docstring saying what it shows, sized like the menu sprites (about 20-24 x 17-20). Add them to `CONSOLES` and `CONTROLLERS` under their ES-DE names. Make `esde/build.py`'s `build()` loop over `systems.theme_names()`. Also check the existing `test_every_esde_system_is_mapped_or_pending` still passes: it uses `esde_names()`, so the specials in `EXTRA` are fine. `pixel_art_page.py` (around line 129) labels the `EXTRA` items from `systems.json`. The three new specials aren't in it, so give them their titles from Global Constraints (a `SPECIAL_TITLES` dict in `esde/systems.py`) and don't let the lookup fail.

- [ ] **Step 4: Run the Pixel tests and check they pass**

Run: `uv run python -m unittest tests.test_esde_pixel tests.test_pixel_art_page -v < /dev/null`
Expected: everything passes.

- [ ] **Step 5: Look at the sprites.** Render each of the seven at scale 4 in the "sel" state, enlarged 2x on black, into one contact sheet in the scratchpad next to four reference sprites (`gb`, `snes`, `psx`, `n64`). Read the PNG and check it against `docs/pixel-sprites.md`'s clean-line rules. Redraw anything crooked and check again.

- [ ] **Step 6: Commit**

```bash
git add src/sync_roms/custom_themes/esde/systems.py src/sync_roms/custom_themes/esde/build.py src/sync_roms/custom_themes/pixel/esde_extra.py tests/test_esde_pixel.py
git commit -m "feat(esde): add pixel art for es-de special entries"
```

### Task 2: Zelda special cards

**Files:**
- Create: `tools/zelda_systems/esde_menu.py` (`DRAWINGS` for the seven subjects, keyed by the ES-DE name)
- Modify: `tools/zelda_systems/names.py` (`NAMES` titles for the seven; `ESDE_SYSTEMS` gains the seven as `name: name`)
- Create: `src/sync_roms/data/themes/zelda/esde-systems/<name>.png` × 7 (generated)
- Modify: `src/sync_roms/custom_themes/zelda_esde/build.py:235` (loop over `esde_systems.theme_names()`)
- Test: `tests/test_zelda_systems.py`, `tests/test_zelda_esde.py`

**Interfaces:**
- Consumes: `esde_systems.SPECIAL`, `esde_systems.theme_names()` from Task 1.
- Produces: `card_path(name)` (unchanged) resolves every special through `esde-systems/<name>.png`.

- [ ] **Step 1: Write the failing tests.** In `tests/test_zelda_esde.py`, extend `test_every_esde_system_has_a_card` and `test_build_writes_layout_per_ratio` (the loop at line 62) to use `esde_systems.theme_names()`. In `tests/test_zelda_systems.py`, change `test_esde_systems_cover_every_card_less_system` so its expected set is `set(ESDE_SYSTEMS) - set(esde_systems.SPECIAL)`, and add:

```python
def test_specials_have_cards(self):
    self.assertTrue(set(esde_systems.SPECIAL) <= set(ESDE_SYSTEMS))
```

- [ ] **Step 2: Run them and check they fail**

Run: `uv run python -m unittest tests.test_zelda_esde tests.test_zelda_systems -v < /dev/null`
Expected: failures name the missing specials.

- [ ] **Step 3: Draw.** Write `tools/zelda_systems/esde_menu.py`'s seven drawings in the existing modules' pen style (see `software.py` and `sony.py`, and `common.py` for `arc`, `rounded` and `spline`), following `docs/zelda-system-art.md`. Add the `NAMES` titles and `ESDE_SYSTEMS` entries, and switch `zelda_esde/build.py` to `theme_names()`.

- [ ] **Step 4: Generate the cards**

Run: `uv run python tools/gen_zelda_systems.py --esde --sheet auto-allgames auto-favorites auto-lastplayed custom-collections androidapps androidgames emulators < /dev/null`
Expected: seven PNGs written to `esde-systems/`, and the sheet's path printed. Pass the names so the other 30 cards aren't redrawn (needs `/Volumes/roms` mounted for HYLIA).

- [ ] **Step 5: Run the tests and check they pass**

Run: `uv run python -m unittest tests.test_zelda_esde tests.test_zelda_systems -v < /dev/null`
Expected: everything passes.

- [ ] **Step 6: Look at the cards.** Read the contact sheet, then crop and enlarge each drawing 2x. Check the joins, line ends and overlaps against the Theme art rules, and check that every title fits, "Android Games" especially. Fix and regenerate as needed.

- [ ] **Step 7: Commit**

```bash
git add tools/zelda_systems/esde_menu.py tools/zelda_systems/names.py src/sync_roms/data/themes/zelda/esde-systems src/sync_roms/custom_themes/zelda_esde/build.py tests/test_zelda_systems.py tests/test_zelda_esde.py
git commit -m "feat(esde): add zelda cards for es-de special entries"
```

### Task 3: Docs and full check

**Files:**
- Modify: `CLAUDE.md`: the `themes/zelda/esde-systems/` line ("the cards of the systems only ES-DE has (30, ...)") becomes 30 systems plus the seven special entries (All Games, Favorites, Last Played, Collections, Android Apps, Android Games, Emulators). In the Custom themes paragraph, say that the ES-DE Pixel build also writes `systems/consoles|controllers/<name>.png` for those special entries (`esde.systems.SPECIAL`).

- [ ] **Step 1: Edit CLAUDE.md as above** (only those two places).
- [ ] **Step 2: Run the full suite**

Run: `uv run python tools/run_tests.py < /dev/null`
Expected: all modules pass.

- [ ] **Step 3: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: note the es-de special entries art"
```

After the tasks, the controller rebuilds both themes into the scratch ES-DE home, turns on the All Games, Favorites and Last Played collections and a grouped custom collection, and screenshots each theme's carousel for the user.
