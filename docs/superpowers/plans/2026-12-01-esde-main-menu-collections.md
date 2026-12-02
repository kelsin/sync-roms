# ES-DE main menu collections Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A per-collection `esde_main` flag: on ES-DE cards only flagged collections (and Surprise) get theme art, so ES-DE groups the rest under its Collections entry.

**Architecture:** The flag lives in `collections/<id>.json` (`collections.py`). Sync's art map in `cli.py` drops unflagged collections on `frontend.ESDE_LAYOUTS`; the existing stale-art cleanup removes their earlier art. The collection editor's settings menu toggles it.

**Tech Stack:** Python 3.12+, unittest, `uv`.

**Spec:** `docs/superpowers/specs/2026-12-01-esde-main-menu-collections-design.md`

## Global Constraints

- Field name `esde_main`, stored only as `true`; absent means grouped (the default for all collections).
- Surprise keeps its art whenever it is enabled, on every layout.
- Only `frontend.ESDE_LAYOUTS` (`esde`, `emudeck`) change; Knulli, ROCKNIX, muOS, Spruce, NextUI unchanged.
- Sync never writes ES-DE's "Group custom collections" setting.
- Run tests with `uv run python -m unittest ...` (stdin closed: `</dev/null`). Conventional Commits; end commit messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A malformed `esde_main` (e.g. `"yes"`, `1`) in a file is treated as absent, not as true.
- A collection that had art on the main menu and is now unflagged loses its ES-DE art on the next sync (stale cleanup still runs with the shrunken `arts`).
- A flagged collection with no `art` still gets no art (the flag never invents art).
- Dry run reports the same filtered `arts` as the real run.
- Export (`_file_data`) and import carry the flag.

---

### Task 1: The `esde_main` field in collection files

**Files:**
- Modify: `src/sync_roms/collections.py` (`load_collections`, `_file_data`, docstrings)
- Modify: `src/sync_roms/data/collections.schema.json`
- Test: `tests/test_collections.py` (next to the art round-trip test near line 116)

**Interfaces:**
- Produces: loaded collection dicts carry `"esde_main": True` only when the file has a JSON `true`; `_file_data` writes `"esde_main": true` after `art` and before `games` only when truthy.

- [ ] **Step 1: Write the failing test** `test_esde_main_round_trips_and_is_only_stored_when_true`: save `{"id": "favs", "esde_main": True, **FAVS}` → loaded `["esde_main"] is True` and the file's JSON has `"esde_main": true` with keys in order `name, esde_main?…` (assert `list(data) == ["name", "esde_main", "games"]` for a collection with no description/art); save with `esde_main` False → key absent from file and loaded dict; a file with `"esde_main": "yes"` or `1` → not in the loaded dict.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_collections -v </dev/null` → new test FAILS.
- [ ] **Step 3: Implement**: in `load_collections`, `if data.get("esde_main") is True: entry["esde_main"] = True`; in `_file_data`, `if collection.get("esde_main"): data["esde_main"] = True`. Schema: `"esde_main": {"type": "boolean", "description": "ES-DE: its own entry on the main menu (theme art); absent groups it under Collections"}`.
- [ ] **Step 4: Run** the module again → PASS. Also `uv run python -m unittest tests.test_collections_page tests.test_collection_import -v </dev/null` (export/import) → PASS.
- [ ] **Step 5: Commit** `feat(collections): add the esde_main collection field`

### Task 2: Sync gives ES-DE art only to main-menu collections

**Files:**
- Modify: `src/sync_roms/cli.py:1742-1747` (the `arts` map)
- Test: `tests/test_sync_flow.py`

**Interfaces:**
- Consumes: `esde_main` on loaded collections (Task 1).

- [ ] **Step 1: Update existing ES-DE art tests** that expect a collection's art (`test_a_first_sync_gives_the_new_es_de_themes_the_collection_art` ~line 890, `test_surprise_and_collections_with_art_get_theme_art` ~1147, and any other `run_sync` with the default `esde` setup expecting `"Favs": "rpg"` in `arts`) to use `{**FAVS, "art": "rpg", "esde_main": True}`.
- [ ] **Step 2: Write failing tests**:
  - `test_an_es_de_collection_off_the_main_menu_gets_no_art_but_surprise_does`: cards `{"surprises": saved, "collections": ["favs"]}`, colls `[{**FAVS, "art": "rpg"}]` → installed `[("esde", {"Surprise": "surprise"})]`, and the dry run's described the same; the collection file `custom-Favs.cfg` is still written.
  - `test_other_layouts_keep_every_collection_s_art`: same collection without `esde_main` on a Knulli setup (follow the existing knulli manifest/setup near line 743) → installed arts include `"Favs": "rpg"`.
- [ ] **Step 3: Run** `uv run python -m unittest tests.test_sync_flow -v </dev/null` → new tests FAIL.
- [ ] **Step 4: Implement**: when building `arts`, on `layout_name in frontend.ESDE_LAYOUTS` skip collections without `c.get("esde_main")`; Surprise is added after, unchanged. One-line comment saying unthemed collections are grouped by ES-DE.
- [ ] **Step 5: Run** the module → PASS; then `uv run python tools/run_tests.py </dev/null` → all PASS.
- [ ] **Step 6: Commit** `feat(esde): give theme art only to main menu collections`

### Task 3: Editor toggle and docs

**Files:**
- Modify: `src/sync_roms/collectionedit.py` (`settings_menu`, row 3 after Theme art)
- Modify: `CLAUDE.md` (collection file shape in "Tags and collections"; ES-DE collection art notes in "What sync puts on a card")
- Test: `tests/test_collectionedit.py`

**Interfaces:**
- Consumes: `esde_main` (Task 1).

- [ ] **Step 1: Write the failing test** `test_settings_menu_toggles_the_es_de_main_menu_row`: patch `picker.filter_list` to return 3, 3, None (Enter on the row twice, then Esc) and record row labels: the 4th row reads `🏠 ES-DE main menu: no`, then `yes` after the first Enter; after one Enter `collection["esde_main"] is True`, after the second the key is gone.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_collectionedit -v </dev/null` → FAIL.
- [ ] **Step 3: Implement**: append row `f"🏠 ES-DE main menu: {'yes' if collection.get('esde_main') else 'no'}"`; change the art branch from `else` to `elif i == 2`; `i == 3` toggles (`collection["esde_main"] = True` / `pop`). Update the docstring. Keep the preview lambda as is.
- [ ] **Step 4: Run** the module → PASS.
- [ ] **Step 5: Docs**: CLAUDE.md collection file shape becomes `{"name", "description"?, "art"?, "esde_main"?, "games"}` with one sentence: on `esde`/`emudeck`, only collections with `esde_main` (and Surprise) get theme art, so ES-DE's "Group custom collections: If unthemed" puts the rest under Collections; the editor's settings menu toggles it. Mention the same in the Pixel/Zelda collection-art paragraph of "What sync puts on a card".
- [ ] **Step 6: Run** `uv run python tools/run_tests.py </dev/null` → all PASS.
- [ ] **Step 7: Commit** `feat(collections): toggle the es-de main menu in the collection editor`
