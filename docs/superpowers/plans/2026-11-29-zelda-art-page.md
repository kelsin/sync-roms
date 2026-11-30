# Zelda art page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Publish `https://sync-roms.games/zelda/`, a gallery of all the Zelda theme's custom art, built like `pixel-art/`.

**Architecture:** `zelda_art_page.write(out_dir)` copies/downsizes committed PNGs from `data/themes/zelda/` into `img/<section>/`, builds sections with `pixel_art_page._Writer`, and fills a template folder `data/zelda-page/` through `collections_page.fill`. `pages_site.build` calls it and the root page links it.

**Tech Stack:** Python 3.12, Pillow, vanilla HTML/CSS/JS, unittest.

**Spec:** `docs/superpowers/specs/2026-11-29-zelda-art-page-design.md`

## Global Constraints

- Run everything with `uv run`; tests import `helpers` (or `isolate`) first; code must run on Python 3.12.
- No external URLs, scripts or fonts on the page. The repo never holds the built page.
- Images are smooth: no `image-rendering: pixelated`, no pixel grid, no artist brief.
- Need no storage and no base theme: only committed files under `data/themes/zelda/`.
- Conventional Commits, lowercase imperative; end commits with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Never hand-edit version files or CHANGELOG.

## Review Focus

- Zelda art folder gains or loses a PNG: section counts come from the folders, never hard-coded in code (test counts derive from `os.listdir`).
- `write` called twice or on a non-empty `out_dir`: the folder is emptied first.
- Palette (`P`-mode) PNGs: previews must keep transparency/colours (convert to RGBA before resizing).
- Page opened at `#<hash>` for an item: it selects that item; unknown hash is ignored.
- Light and dark colour schemes both readable.

---

### Task 1: `zelda_art_page.py` (data and images)

**Files:**
- Create: `src/sync_roms/zelda_art_page.py`
- Test: `tests/test_zelda_art_page.py`

**Interfaces:**
- Consumes: `pixel_art_page._Writer(img_dir, section)` with `.image_item(label, name, img, files, note=None, **extra) -> item dict` and `pixel_art_page._section(sid, title, items)`; `custom_themes.zelda` (`DATA`, `CHARACTERS`, `PEOPLE`, `APPS`, `variants()`); `collections_page.fill(html, data)`; `store.write_text`, `store.REPO_DATA`.
- Produces: `TEMPLATE_DIR`; `sections(img_dir) -> list[dict]`; `write(out_dir)`. Section ids, in order: `icons`, `systems`, `menu` ("Character art"), `collections`, `apps`, `titles`. Item: `{"label","img","w","h","files":[{"path","size"}]}`; `img` is a preview path `img/<section>/<stem>.png`, plus `"full"` (path of the full-size PNG, same folder, `<stem>-full.png`) when the preview was shrunk. Data block: `{"home": "/", "variants": [{"id","name"}], "sections": [...]}`.

- [ ] **Step 1: Write failing tests** in `tests/test_zelda_art_page.py` (`import helpers` first): `test_section_ids_and_counts` (ids in the order of Produces; counts equal the number of `.png` in `zelda.DATA/icons`, `/systems`, `/collections/Imgs`, `len(zelda.APPS)` for apps, `len(CHARACTERS)*2` for menu, `len(PEOPLE)` for titles); `test_icon_item_lists_both_files` (the `gba` item's files are `icons/gba.png` and `icons/sel/gba.png`, size `[132, 143]`); `test_collection_item_lists_three_sizes` (paths `Collections/Zelda/Imgs/<id>.png`, `Imgs_med`, `Imgs_small`, sizes `[336,480]`, `[210,300]`, `[140,200]`); `test_card_previews_are_shrunk_and_full_kept` (a `systems` item has `w` ≈ 112, a `full` file of 336x480 exists in `out`); `test_write_empties_folder_and_writes_page` (stale file removed; `index.html`, `page.css`, `page.js`, `img/` exist; the data block in `index.html` parses and has the 6 sections and 8 variants; no `http` URL in `index.html`).
- [ ] **Step 1b: More tests.** `test_every_item_has_a_status` (each item has `"status"` in `"added"`, `"replaces"`, `"either"`); `test_extra_icons_are_added_others_replace` (the four `zelda.EXTRA_ICONS` icon items are `added`, `gba` is `replaces`); `test_cards_collections_systems_added` (menu, systems, collections items `added`); `test_title_replaces` (titles `replaces`); `test_apps_either`; `test_menu_is_character_art` (menu items cover all four `zelda.CHARACTERS` in both `f` and `n`, the section titled "Character art"); the data block has `"base": {"name","url","credit"}` with `url == "https://github.com/spruceUI/PyUI-Themes"`.
- [ ] **Step 2: Run** `uv run python -m unittest tests.test_zelda_art_page` (from `tests/` if discover needs it): expect FAIL (module missing).
- [ ] **Step 3: Implement** `zelda_art_page.py`. System icons: `image_item` of the normal icon at full size, extra key `sel` = path of the saved selected icon. Systems/collections/menu cards: preview at a third of the size (`Image.LANCZOS`, from `convert("RGBA")`), full file saved as `<stem>-full.png` and named in `full`. Labels: icon/system ids through `names`-free title-casing is not needed; use the file stem (the id), apps the stem. Menu items: `<character>-f/-n` with files `skin/ic-collection-<character>-<f|n>.png` (rauru's also `skin/ic-collection-<f|n>.png`), size `[156, 328]`. Titles: label person name, file `skin/bg-title.png` (the default, kelsin, plus `options/variants/<person>-*/skin/bg-title.png` mentioned in a note). System cards' files: `options/variants/<id>/icons/<sys>.png` and `icons/sel/` for the three large views (use `zelda.variants()` entries with `large`, one file per variant id), size `[336, 480]`. Section `menu` is titled "Character art" (order: after `systems`, before `collections` is fine; keep the id order stated in Produces, change that list to `icons, systems, menu, collections, apps, titles` and the test to match). Each item carries `"status"` (`added`/`replaces`/`either`, per the spec) and the section's title says so in a one-line `note`. Data block adds `"base": {"name": "ToTK", "url": "https://github.com/spruceUI/PyUI-Themes", "credit": "..."}` (credit text from `data/themes/zelda/README.md`'s Credits). Fill the template exactly as `pixel_art_page.write` does.
- [ ] **Step 4: Run tests**; expect PASS. (Task 2 creates the template files; if the test needs them, create empty placeholders there first — order Task 2 before the write test.)
- [ ] **Step 5: Commit** `feat(pages): add the zelda art page builder`.

### Task 2: Template (`data/zelda-page/`)

**Files:**
- Create: `src/sync_roms/data/zelda-page/page.html`, `page.css`, `page.js`

**Interfaces:**
- Consumes: the data block of Task 1 (same inline-JSON mechanism as `data/pixel-art-page/page.html`; copy its `<!-- data -->` placeholder convention).
- Produces: a page with a header (title "Zelda art", link `#home`, intro, variants list), a section nav, one `<h2>` per section with a tile grid, and a detail row for the picked item (full image, files and sizes); URL hash selects an item.

- [ ] **Step 1:** Start from `data/pixel-art-page/` (read all three files). `page.html`: drop the "For pixel artists" guide and palette paragraph; title/h1 "Zelda art"; intro: gold line art on a Zonai-swirl card, with the theme file each picture goes in.
- [ ] **Step 1b:** Render each tile's `status` as a badge (Added in gold, Replaces in muted outline, "Adds or replaces" for `either`), repeat it in the detail row, add a legend under the intro, and a `<footer>` filled from `base` linking the base theme (`rel="noopener"`) with the credit text.
- [ ] **Step 2:** `page.css`: dark with gold accent (`--accent: #d9a441`), light and dark schemes, 16px gutters, works at phone width; remove `.g-*` guide styles and any `image-rendering: pixelated`.
- [ ] **Step 3:** `page.js`: keep nav, sticky headings, hash select, detail row; drop the pixel-grid canvas and zoom; the detail shows `full || img` plain `<img>`, plus the `sel` image when present. Item ids for hashes: `<section>-<stem>`.
- [ ] **Step 4:** Load the built page in the browser pane (write via `zelda_art_page.write` to the scratchpad) at desktop and `mobile` widths in light and dark; check tiles, sticky nav, hash selection (`#systems-gba`), and no console errors. Take a screenshot of each size.
- [ ] **Step 5: Commit** `feat(pages): add the zelda art page template`.

### Task 3: Site wiring, docs

**Files:**
- Modify: `src/sync_roms/pages_site.py` (call `zelda_art_page.write(os.path.join(site_dir, "zelda"))` after the pixel call, update the docstring), `src/sync_roms/data/pages-site/index.html` (a "Zelda art" `<li>` and one-line `more` text beside the Pixel one), `tests/test_pages_site.py` (stub `zelda_art_page.write` like `stub_pixel_art`; assert `zelda/index.html` and `href="zelda/"`; a test that the real writer output lands under `zelda/`), `README.md`, `docs/github-pages.md`, `CLAUDE.md` (Repo data: add a `zelda-page/` bullet beside `pixel-art-page/`, and mention `zelda/` in `pages-site/`), `src/sync_roms/cli.py` help for `collections publish` (add "and the Zelda art page in zelda/").
- Consumes: `zelda_art_page.write(out_dir)` from Task 1.

- [ ] **Step 1:** Update `tests/test_pages_site.py` as above; run `uv run python -m unittest tests.test_pages_site`: expect FAIL.
- [ ] **Step 2:** Implement the wiring and docs; check `tests/test_readme.py` still passes.
- [ ] **Step 3:** Run `uv run python tools/run_tests.py`: expect all pass.
- [ ] **Step 4: Commit** `feat(pages): publish the zelda art page`.

## Self-review
Spec coverage: sections/variants intro (T1, T2), publish and root link (T3), docs and tests (T1, T3). Names consistent: `zelda_art_page.write`, `sections`, `TEMPLATE_DIR`.
