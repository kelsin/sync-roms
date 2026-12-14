# Collection Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace a card's `custom_collections` bool with `collection_mode` (`any` / `chosen` / `off`), and make the Surprise collection independent of it.

**Architecture:** Two helpers in `store.py` read and write the mode (reading a legacy `custom_collections: false` as `off`). Sync's `frontend_step` picks the collections to write from the mode; Surprise follows only `surprise.enabled`. The card editor cycles the mode; `cards list` and `check` report it.

**Tech Stack:** Python 3.12+, unittest, `uv`.

**Spec:** `docs/superpowers/specs/2026-12-14-collection-mode-design.md`

## Global Constraints

- Values: `"off"`, `"chosen"`; `any` is the field's absence. Never store `"any"`.
- `collection_mode`, when a valid value, wins over a legacy `custom_collections`.
- Writing the mode always pops `custom_collections`.
- Surprise (collection and Onion app) depends only on `surprise.enabled(entry)`, never on the mode.
- Test modules import `isolate` first (`sys.path.insert(...)`, `import isolate`, `import helpers`), as `tests/test_onion_surprise.py` does.
- Run tests with `uv run python -m unittest discover -s tests -p '<module>.py'`; the full suite with `uv run python tools/run_tests.py`.
- Conventional Commits; end each commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Code must run on Python 3.12.

## Review Focus

1. A garbage `collection_mode` (`"all"`, `1`, `true`) must read as `any` and be reported by `sync-roms check`, never crash sync. → Task 1 tests.
2. Switching a card from `any` to `chosen` must delete, on the next sync, the matched-only collection files sync wrote before (they are in `frontend_collections`). → Task 2 test.
3. `off` with Surprise on must still write Surprise and remove the user's collections written earlier. → Task 2 test.
4. `chosen` with a chosen id whose file is gone must write the others and not crash. → Task 2 test.
5. A card with both `custom_collections: false` and `collection_mode: "chosen"` reads as `chosen`. → Task 1 test.

---

### Task 1: Store helpers, check and schema

**Files:**
- Modify: `src/sync_roms/store.py` (beside `card_flag`, ~line 302; fix `card_flag`'s docstring to drop `custom_collections`)
- Modify: `src/sync_roms/commands.py:1193` (check)
- Modify: `src/sync_roms/data/cards.schema.json` (add `collection_mode`)
- Create: `tests/test_collection_mode.py`
- Modify: `tests/test_commands.py` (check test)

**Interfaces:**
- Produces: `store.COLLECTION_MODES = ("any", "chosen", "off")` (the editor's cycle order); `store.collection_mode(entry) -> str` (`"any"`, `"chosen"` or `"off"`; a non-dict entry is `"any"`); `store.set_collection_mode(entry: dict, mode: str) -> None` (mutates entry: pops `custom_collections` and `collection_mode`, then sets `collection_mode` only when mode is not `"any"`; raises `ValueError` for a mode not in `COLLECTION_MODES`).

- [ ] **Step 1: Write the failing tests** in `tests/test_collection_mode.py`, class `CollectionModeTest`:
  - `test_absent_is_any`: `collection_mode({}) == "any"`; `collection_mode(None) == "any"`.
  - `test_legacy_false_is_off`: `collection_mode({"custom_collections": False}) == "off"`; `{"custom_collections": True}` → `"any"`.
  - `test_valid_values`: `"chosen"` → `"chosen"`, `"off"` → `"off"`.
  - `test_new_field_wins_over_legacy`: `{"custom_collections": False, "collection_mode": "chosen"}` → `"chosen"`.
  - `test_garbage_is_any`: `"all"`, `1`, `True` each → `"any"`; `{"collection_mode": "bad", "custom_collections": False}` → `"off"`.
  - `test_set_migrates_and_stores_only_non_default`: start `{"custom_collections": False, "games": {}}`; `set_collection_mode(e, "chosen")` → `e == {"games": {}, "collection_mode": "chosen"}`; then `"any"` → `e == {"games": {}}`; `"nope"` raises `ValueError`.
- [ ] **Step 2: Add a check test** in `tests/test_commands.py` beside the other `cards.json` check tests: a card with `collection_mode: "all"` makes `check` report `cards.json: <name>: 'collection_mode' must be off or chosen`; `"chosen"` reports nothing about it.
- [ ] **Step 3: Run them and see them fail.** `uv run python -m unittest discover -s tests -p 'test_collection_mode.py'` → AttributeError on `collection_mode`.
- [ ] **Step 4: Implement** the helpers; in `check`, add the `collection_mode` rule (keep `custom_collections` in the bool loop as legacy); in the schema add `"collection_mode": {"enum": ["off", "chosen"], "description": "Which of your collections sync writes to the frontend: chosen (only the card's collections) or off; absent: also any collection with a game on the card. Surprise is separate."}`.
- [ ] **Step 5: Run both modules; expect PASS.**
- [ ] **Step 6: Commit** `feat(cards): add collection_mode to card settings`.

### Task 2: Sync writes collections by mode; Surprise independent

**Files:**
- Modify: `src/sync_roms/cli.py:2040-2051` (`frontend_step`)
- Modify: `src/sync_roms/onion_surprise.py:86,196` (and the `install` docstring)
- Modify: `tests/test_sync_flow.py` (~1323-1366), `tests/test_onion_surprise.py:215`

**Interfaces:**
- Consumes: `store.collection_mode(entry)` from Task 1.

- [ ] **Step 1: Update and add tests in `tests/test_sync_flow.py`** (same class and `run_sync` helper as `test_collections_off_writes_no_matched_collection`; use `"collection_mode": "off"` / `"chosen"` in `cards`):
  - `test_collections_off_writes_no_collection_files_and_no_art` → rename `test_collections_off_still_writes_surprise`: with Surprise saved, `self.after == (None, "%ROMPATH%/gba/Game.zip\n")`; no installed art call carries `"Favs"`.
  - `test_collections_off_writes_no_matched_collection`: switch to `collection_mode: "off"`; same assertions.
  - `test_legacy_custom_collections_false_is_off`: keep one case with `custom_collections: False`, Favs not written.
  - `test_chosen_writes_a_chosen_collection`: `collections: ["favs"]`, `games` holds GAME, mode chosen → Favs written.
  - `test_chosen_skips_a_collection_matched_only_by_a_game`: `games` holds GAME, no `collections`, mode chosen → `custom-Favs.cfg` is None, no `frontend_collections` update naming Favs.
  - `test_chosen_removes_a_matched_collection_written_before` (Review Focus 2): card has `frontend_collections: ["Favs"]` and an existing `ES-DE/collections/custom-Favs.cfg` (pre-create it in the card folder the helper uses), mode chosen, not in `collections` → the file is gone after sync.
  - `test_off_removes_written_collections_but_keeps_surprise` (Review Focus 3): as above with mode off and Surprise picks → Favs file gone, Surprise file written.
  - `test_chosen_with_a_missing_collection_id` (Review Focus 4): `collections: ["gone", "favs"]`, mode chosen → Favs written, no exception.
  - `test_any_still_writes_a_matched_collection`: the existing `test_a_collection_with_a_game_on_the_card_is_written_without_being_listed` covers it; leave it.
- [ ] **Step 2: Update `tests/test_onion_surprise.py`**: `test_collections_off_installs_no_app` → `test_collection_mode_off_still_installs_the_app` (`store.update_card("c", collection_mode="off")`, the app is installed like the default case). Add a `write_list` test: mode off with Surprise on still writes `Roms/surprise.json`.
- [ ] **Step 3: Run both modules; the new/changed tests fail.**
- [ ] **Step 4: Implement.** In `frontend_step` replace `collections_on` with `mode = store.collection_mode(entry)`: `off` → `[]`; `chosen` → the loaded chosen ids in order; `any` → today's expression. Append the Surprise collection when `surprise.enabled(entry) and surprises`, without the mode. In `onion_surprise.py` drop the `card_flag(entry, "custom_collections")` conditions.
- [ ] **Step 5: Run both modules; expect PASS.**
- [ ] **Step 6: Commit** `feat(sync): write collections by the card's collection mode`.

### Task 3: Card editor, cards list and docs

**Files:**
- Modify: `src/sync_roms/cardedit.py:478,494,590` (settings row, its handler, `toggle_flag` docstring)
- Modify: `src/sync_roms/commands.py:475,507`
- Modify: `wiki/Cards.md:35`, `CLAUDE.md:186,218,273`
- Modify: `tests/test_cardedit.py:325-334`, `tests/test_commands.py:915-925`

**Interfaces:**
- Consumes: `store.COLLECTION_MODES`, `store.collection_mode`, `store.set_collection_mode` from Task 1.
- Produces: `cardedit.cycle_collection_mode(name: str) -> str`: loads cards, sets the next mode in `COLLECTION_MODES` (after `off` comes `any`), writes with `store.write_cards`, returns the new mode; a missing card returns `"any"` and writes nothing. `cardedit.MODE_LABELS = {"any": "any game", "chosen": "chosen only", "off": "off"}`.

- [ ] **Step 1: Update tests.**
  - `test_cardedit.py`: rename `test_s_menu_turns_theme_and_collections_off_and_on` → `test_s_menu_toggles_theme_and_cycles_collections`; the run picks row 2 once → `cards.json["c"]["collection_mode"] == "chosen"` and no `custom_collections` key; theme assertions unchanged. Add `test_cycle_collection_mode`: three calls return `"chosen"`, `"off"`, `"any"`; after the last, the card has neither field. Add `test_the_collections_row_shows_the_mode`: the row text ends with `chosen only` when the card's mode is chosen.
  - `test_commands.py` `test_list_shows_theme_and_collections_off`: use `store.set_collection_mode(cards["SD"], "off")`; expect `row["collections"] == "off"`; the plain list still ends with `🎁`. Add a case: mode `"chosen"` → JSON `"chosen"` and the 💖 badge shown.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** Settings row: `f"💖 Collections in the frontend (yours; Surprise is separate): {MODE_LABELS[store.collection_mode(entry)]}"`; row index 2 calls `cycle_collection_mode(name)`; `toggle_flag` handles only `theme` (row 1) and `raofflineproxy` (row 3). `cards list`: `"collections": store.collection_mode(...)`, badge on when `!= "off"`.
- [ ] **Step 4: Docs.** `wiki/Cards.md` row: replace `custom_collections` with `collection_mode` (absent: a collection is written when it is chosen for the card or any of its games is on it; `chosen`: only the chosen ones; `off`: none; Surprise's collection and Onion's Surprise app follow only Surprise; an old `custom_collections: false` reads as `off`). CLAUDE.md: the Card fields row becomes `theme`, `raofflineproxy` plus a new `collection_mode` row; line 218 becomes "Sync writes the card's collections by its `collection_mode` ...; Surprise's collection whenever Surprise is on"; line 273 drops "and `custom_collections`".
- [ ] **Step 5: Run `uv run python -m unittest discover -s tests -p 'test_cardedit.py'`, `-p 'test_commands.py'`, `-p 'test_wiki.py'`; expect PASS.**
- [ ] **Step 6: Commit** `feat(cards): pick the collection mode in the card editor`.

### Task 4: Full suite

- [ ] **Step 1:** `uv run python tools/run_tests.py` → all pass. Grep `custom_collections` in `src/` and `tests/`: only the legacy read in `store.py`, the check's bool loop and the legacy tests remain.
