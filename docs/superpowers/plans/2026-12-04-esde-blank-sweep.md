# ES-DE Blank Picture Sweep Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** ES-DE cards stop showing the black miximages that storage no longer has, and show the cover instead.

**Architecture:** A pure planner function in `scrape_plan.py` lists blank card pictures that storage lacks. The ES-DE sync path deletes them next to the stale media. Both ES-DE theme builders get an `imageType` fallback.

**Tech Stack:** Python 3.12, unittest.

**Spec:** `docs/superpowers/specs/2026-12-04-blank-art-design.md` (Addendum: ES-DE cards)

## Global Constraints
- Use `uv run`. Code runs on Python 3.12. Test modules import `isolate` first (directly or through `helpers`).
- Card files are read through `cardfs` where the surrounding code does. Never delete a picture that isn't blank, or one that storage still has.
- Guest cards get no sweep.
- Conventional Commits ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus
- A card picture storage still has for that type, even a blank one, is never deleted (sync would only copy it again). Test: `test_blank_that_storage_has_is_kept`.
- A non-blank picture storage lacks (the user's own) is kept. Test: `test_real_picture_storage_lacks_is_kept`.
- An unreadable card file is kept. Test: `test_unreadable_card_picture_is_kept`.
- A ROM in a subfolder: the stem is the path relative to the type folder, matching how `plan_scrapes` names ES-DE media (`<mtype>/<rel>`). Test: `test_subfolder_blank_is_swept`.
- `--no-delete` and `--dry-run` delete nothing. Covered in the cli test.

---

### Task 1: The sweep

**Files:** Modify `src/sync_roms/scrape_plan.py` and `src/sync_roms/cli.py` (the non-guest branch near `stale = scrape_plan.stale_media(...)`, about line 2413, and the dry-run listing near line 2250). Add tests to `tests/test_scrape_plan.py` (or the module that tests `stale_media`) and `tests/test_cli_sync.py`.

**Interfaces:** Produces `scrape_plan.blank_media(layout_name, systems, data, base, es_dir) -> list[str]`. `systems` are the synced system dicts and `data` is `{bucket: (listing, meta)}`, as `build_scrape_plan` gets them. It returns sorted card paths, and `[]` for any layout not in `frontend.ESDE_LAYOUTS`.

Rule: for each system, `root = media_root_of(layout_name, system, base, es_dir)` and `index = scrape_index(listing)`. For each `mtype` in `BLANK_TYPES = ("covers", "miximages", "titlescreens", "screenshots")` (reuse `scrape_online.BLANK_TYPES` if importing it causes no cycle; otherwise define it in `scrape_plan` and have `scrape_online` use that), walk `<root>/<mtype>` with `walk_files`. A file is swept when `mtype not in index.get(stem, {})` (stem = the path relative to the type folder, without its extension) and `blank_art.is_blank(bytes)`. A read error means keep.

In cli: for a non-guest sync of an ES-DE layout, compute `blank_media` after the scrape plan is applied. With `--no-delete`, list it as kept ("blank picture(s) storage no longer has"). Otherwise remove it with a message of its own: `🧹 Removing N blank picture(s) storage no longer has`, then `🧹 Removed …`, with failures reported like `remove_stale_media`. The dry run lists what it would remove.

- [ ] Write failing tests: the five Review Focus tests, plus `test_blank_media_other_layouts_empty` (spruce returns `[]`) and a cli test where an esde sync removes a blank `miximages/<ROM>.png` that storage lacks, and `--no-delete` keeps it.
- [ ] Run them and confirm they fail.
- [ ] Implement.
- [ ] Run the focused modules, then `uv run python tools/run_tests.py`.
- [ ] Commit: `feat(sync): remove blank pictures storage no longer has from es-de cards`.
- [ ] Docs: in CLAUDE.md, add one sentence under "What sync puts on a card" (the ES-DE gamelist/media bullets) describing the sweep. Add a matching sentence to the wiki page that describes ES-DE media on sync, if there is one (`grep -rl "downloaded_media" wiki/`). Fold this into the same commit.

### Task 2: Theme image fallback

**Files:** Modify `src/sync_roms/custom_themes/esde/build.py:269` and `src/sync_roms/custom_themes/zelda_esde/build.py:133`. Update the tests that assert the theme XML (`grep -rn "miximage" tests/`).

- [ ] Write a failing test: the built Pixel and Zelda `theme.xml` game picture element has `<imageType>miximage,cover,screenshot</imageType>`.
- [ ] Run it and confirm it fails.
- [ ] Change both builders.
- [ ] Run the theme tests and the full suite.
- [ ] Commit: `feat(themes): fall back to the cover when es-de games have no miximage`.
