# Generation pseudo-tags Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** games act as if tagged `gen-N` ("Generation N", keycap emoji) from their system's `generation`, in filters, the list tag column and both site pages.
**Architecture:** read-only views in `tags.py`; readers switch to them, writers stay on stored tags.
**Tech Stack:** Python, unittest (`uv run python -m unittest ...`; tests import `isolate`/`helpers` first, tags via `helpers.storage_tags`).
**Spec:** docs/superpowers/specs/2026-12-08-generation-tags-design.md

## Global Constraints
- Run everything with `uv`; Conventional Commits; Python 3.12 compatible.
- Never write generation tags to `tags.json`; systems without `generation` get none.
- Wiki must stay consistent (`tests/test_wiki.py`): document the feature in `wiki/` (the Tags page) in Task 3.

## Review Focus
- Stored tag with id `gen-3` exists: virtual one wins (test in Task 1).
- "No tags at all" filter must not count generation tags (Task 2 test).
- Multi-disc file keys inherit their system's generation (key's folder) (Task 1 test).
- Page with no generation systems lists no generation tag (Task 3 test).

### Task 1: tags.py views
**Files:** Modify `src/sync_roms/tags.py`; Test `tests/test_tags.py`
**Produces:** `GENERATION_PREFIX = "gen-"`; `generation_tags() -> {"gen-N": {"name": "Generation N", "emoji": "N️⃣"}}` for each generation in systems.json; `generation_of(key) -> int | None` (from the key's system folder); `view_tags() -> dict` (`all_tags()` overlaid by `generation_tags()`); `view_tags_of(key) -> list` (`tags_of(key)` plus the game's `gen-N`, sorted).
- [ ] Failing tests: `generation_tags()` has `gen-1`..`gen-9` with name "Generation 3" and emoji "3️⃣"; `view_tags_of("snes/x.sfc")` ends with the SNES generation's id; `view_tags_of("mame/x.zip")` has none; a stored `gen-3` definition is overridden by `view_tags()`; `games_with({"gen-4"}, ())` is true for a key in a gen-4 system, for a record's file key, and respects excluded; `emoji_of`/`defs_of` include the generation tag (name order); `tags_of`, `all_tags`, `load()` and a written `tags.json` never contain generation ids.
- [ ] Implement. `games_with` must also cover games with no record (iterate storage keys it can know: for a generation-only filter return a predicate-friendly result — change `tagui.TagFilter.keep` in Task 2 to use a new `tags.matches(key, required, excluded)` and keep `games_with` for stored tags plus Surprise). Add `matches(key, required, excluded)` using `view_tags_of(owner(key))`-style lookup (a file key uses its record's tags, the generation from its own system). Make `emoji_of`/`defs_of` include generation tags.
- [ ] Run `uv run python -m unittest tests.test_tags -v`; commit `feat(tags): generation pseudo-tags`.

### Task 2: filter, list column, Surprise
**Files:** Modify `src/sync_roms/tagui.py` (`TagFilter.active/prune/keep/describe/pick`), `src/sync_roms/surprise.py:67,360`, `src/sync_roms/cardedit.py:662`; Test `tests/test_tagui.py`, `tests/test_surprise.py`
- [ ] Failing tests: requiring `gen-3` shows only gen-3 games, excluding hides them; `prune` keeps `gen-` ids; `pick` lists generation tags with counts among the rows; "No tags at all" still counts only stored tags; `surprise_tags=["gen-3"]` limits picks to that generation; the card editor's S menu offers generation tags.
- [ ] Implement: filter uses `tags.view_tags()` for defs and `tags.matches` for `keep` (cache stays keyed on the loaded data); Surprise and `cardedit` use `view_tags()` / `matches`. `untagged` checks stay on `tags_of`.
- [ ] Run `uv run python tools/run_tests.py`; commit `feat(tags): filter and surprise by generation`.

### Task 3: site pages and docs
**Files:** Modify `src/sync_roms/games_page.py:39,53,84`, `src/sync_roms/collections_page.py:179,291,314`, `wiki/` Tags page; Test `tests/test_games_page.py`, `tests/test_collections_page.py`
- [ ] Failing tests: games page `tags` includes `["gen-3", "Generation 3", "3️⃣"]` and a gen-3 game's `g` indexes it, only for generations of games present; collections page `tags` and each game's `tags` include it (public and local); no generation systems → no generation tag.
- [ ] Implement with `tags.view_tags()` / `tags.view_tags_of()`; the collections page emits only generation tags a listed game carries.
- [ ] Wiki: describe generation pseudo-tags (read-only, systems without a generation have none). Run `uv run python tools/run_tests.py` (all pass); commit `feat(site): show generation tags on the pages`.
