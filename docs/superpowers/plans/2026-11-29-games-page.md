# Games Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `collections publish` also builds `/collections/<user>/games/`, a filterable table of every game in storage.

**Architecture:** A new `games_page.py` builds a compact data block from storage listings, scraped metadata, tags and collections. It fills a static template (`data/games-page/`) whose script draws a windowed table. `pages_site.build` writes the page next to the user's collections page, and the two share `art/games/`.

**Tech Stack:** Python 3.12+ (uv), Pillow (WebP), plain HTML/CSS/JS (no libraries), unittest.

**Spec:** `docs/superpowers/specs/2026-11-29-games-page-design.md`

> **Superseded in part:** the site's pictures moved to the art CDN. Every game gets both the 96 px and 300 px pictures (no `big` flag), the games page writes its own `art/games/` that `pages_site.build` offloads, each row's `img` is `{"s", "l"}` paths, and `write_public(out_dir, home, collections_url)` takes no art folder. Task 2 was dropped. The spec is current; the tasks below are the original record.

## Global Constraints

- Run everything with `uv run`; tests import `helpers`/`isolate` first.
- Code must run on Python 3.12.
- No storage path, file name or ROM hash on the page. Art is named `art/games/<sha1(bucket)[:16]>`, as now.
- The page is self-contained apart from `page.css`, `page.js` and `../art/`: no external URLs.
- The repo's template data block stays `{}`. No real game list goes in the repo, and no notes about storage's contents go in repo files.
- Conventional Commits, lowercase, imperative.
- Storage reads go through `inventory`, `scrape_plan`, `tags` and `collections`. The page is strict: storage that can't be reached raises instead of building a partial page.

## Review Focus

1. A game that is in a collection only through one of its discs (the collection lists the `.m3u`, or a disc in `files`) still shows that collection. Test in Task 3.
2. Genre names and titles with commas, `&`, `#` or `</script>` survive the URL hash and the data block. The hash stores indexes for genres and languages, and `fill` escapes `<`. Tests in Tasks 3 and 4.
3. Filtering stays responsive with tens of thousands of rows while typing. Checked by hand in Task 6 on a real dry-run build.
4. A game with no year, no art, no tags, no languages and no collections renders dashes, never `undefined`. Test in Task 4 (the rendered row script) and checked by hand in Task 6.
5. Every filter combination that matches nothing shows "No games match the filters", never an empty table with spacer rows only. Checked by hand in Task 6.

---

### Task 1: `languages.codes`

**Files:**
- Modify: `src/sync_roms/languages.py`
- Test: `tests/test_languages.py`

**Interfaces:**
- Produces: `languages.REGION_LANGUAGES: dict[str, str]` (region → language code, for non-English regions with one clear language: Japan Ja, Korea Ko, China Zh, Taiwan Zh, Hong Kong Zh, France Fr, Germany De, Austria De, Spain Es, Mexico Es, Argentina Es, Latin America Es, Chile Es, Italy It, Netherlands Nl, Brazil Pt, Portugal Pt, Sweden Sv, Denmark Da, Norway No, Finland Fi, Poland Pl, Russia Ru). Asia, Scandinavia, Switzerland, Belgium and Unknown map to nothing.
- Produces: `languages.codes(key) -> tuple[list[str], bool]`: (codes, from_region). Codes come from the language group in file order, with `-variants` dropped and duplicates removed; else from the region group (English regions give `En`, then `REGION_LANGUAGES`), with from_region True. `[T-En` puts `En` first when it is missing (from_region stays as it was, False when nothing else gave codes). No information gives `([], False)`.

- [ ] **Step 1: Write the failing tests** in a new `class Codes(unittest.TestCase)`:

```python
def test_language_group(self):
    self.assertEqual(languages.codes("snes/Game (Europe) (En,Fr,De).zip"), (["En", "Fr", "De"], False))
def test_variant_dropped_and_deduped(self):
    self.assertEqual(languages.codes("nds/Game (Europe) (En-GB,En-US,Fr).zip"), (["En", "Fr"], False))
def test_english_region(self):
    self.assertEqual(languages.codes("snes/Game (USA).zip"), (["En"], True))
def test_mixed_region(self):
    self.assertEqual(languages.codes("snes/Game (Japan, USA).zip"), (["Ja", "En"], True))
def test_unmapped_region(self):
    self.assertEqual(languages.codes("snes/Game (Asia).zip"), ([], False))
def test_translation_adds_english(self):
    self.assertEqual(languages.codes("gba/Mother 3 (Japan) [T-En by X].zip"), (["En", "Ja"], True))
def test_translation_alone(self):
    self.assertEqual(languages.codes("gba/Hack [T-En by X].zip"), (["En"], False))
def test_nothing(self):
    self.assertEqual(languages.codes("snes/Game.zip"), ([], False))
```

`test_mixed_region` keeps file order, where English regions add `En` at the position of their first one. For `(Japan, USA)` that gives Ja, En.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_languages -v`
Expected: FAIL, `AttributeError: ... 'codes'`.

- [ ] **Step 3: Implement `REGION_LANGUAGES` and `codes(key)`** in `languages.py`, reading `stem(key)` with `_deciding` and `_translated`.

- [ ] **Step 4: Run the tests and make sure they pass**

Run: `uv run python -m unittest tests.test_languages -v`
Expected: OK.

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/languages.py tests/test_languages.py
git commit -m "feat(languages): add the languages of a ROM's file name"
```

### Task 2: Game art by size, shared between pages

**Files:**
- Modify: `src/sync_roms/collections_page.py` (`_game_art`, `_game_arts`)
- Test: `tests/test_collections_page.py`

**Interfaces:**
- Produces: `collections_page._game_art(bucket, art_dir, suffixes=("s", "l")) -> str | None`. It writes only the given `GAME_WIDTHS` suffixes and skips a file that already exists. When every wanted file exists, it returns the name without reading the image.
- Produces: `collections_page._game_arts(buckets, art_dir, suffixes=("s", "l")) -> dict[str, str | None]`.
- The existing calls keep the default, so collection games still get both sizes.

- [ ] **Step 1: Write the failing tests** (next to the existing `_game_art` tests, reusing their fixture picture):
  - `test_game_art_small_only`: `_game_art(SMW, art_dir, ("s",))` writes `<hash>-s.webp` only, and no `-l.webp`.
  - `test_game_art_existing_files_not_reread`: after one full call, patch `previews.game_thumb` to raise. A second call returns the same name and leaves the files' bytes unchanged.
  - `test_webp_is_deterministic`: `webp_bytes(path, 96) == webp_bytes(path, 96)` and `webp_bytes(path, 300) == webp_bytes(path, 300)`.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_collections_page -v`
Expected: FAIL, `TypeError` (unexpected argument) in the first two. The determinism test may already pass, which is fine: it guards the history claim.

- [ ] **Step 3: Add the `suffixes` parameter** to both functions.

- [ ] **Step 4: Run the tests and make sure they pass**

Run: `uv run python -m unittest tests.test_collections_page -v`
Expected: OK.

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/collections_page.py tests/test_collections_page.py
git commit -m "refactor(collections): make game art per size and skip files already written"
```

### Task 3: `games_page.page_data`

**Files:**
- Create: `src/sync_roms/games_page.py`
- Test: `tests/test_games_page.py` (setUp like `test_collections_page.PageSetup`: patch `tags.load`, `scrape_plan.load_metadata` and `inventory.files`)

**Interfaces:**
- Consumes: `languages.codes`, `languages.translated`, `listedit.system_rows`, `collections.load_collections`, `tags.all_tags`/`tags.tags_of`, `scrape_plan.load_metadata`, `metafilter.values`, `names.scraped_name`/`names.title`, `store.short_name`, `collections_page._game_arts`.
- Produces: `games_page.page_data(art_dir=None) -> dict`, strict (`s3.check_root()` first; storage errors propagate). Shape:

```
{"systems": [[id, short name], ...],          # sorted by short name; only systems with games
 "tags": [[id, name, emoji], ...],            # sorted by name
 "collections": [[id, name], ...],            # load_collections() order
 "genres": [name, ...],                       # sorted, case-insensitive dedup as metafilter.counts
 "flags": {"En": "🇺🇸", **LANGUAGE_FLAGS},
 "games": [{"t", "s", "y"?, "g"?, "c"?, "l"?, "lr"?, "tr"?, "n"?, "img"?, "big"?}, ...]}  # sorted by store.sort_key(t)
```

Optional keys are left out when empty or false. `s`, `g`, `c` and `n` are indexes into the lists above.

Rows, per `systems.json` system other than `ports`: `listedit.system_rows({**s, "games": []}, set(inventory.files(bucket + "/")))`. Leave out keys whose basename is in that system's `bios.rom_files` basenames, and keys ending in `/`. Title: `names.scraped_name(metadata, key)`, else the saved collection title for that bucket when there is one, else the row's title. Collection membership: a collection game matches the row whose key equals the game's `bucket` or is in its `files`, or whose playlist (`listedit.playlist_groups`) contains it. With `art_dir`, `_game_arts(all keys, art_dir, ("s",))`, and `big` is set when `<art_dir>/games/<name>-l.webp` exists.

- [ ] **Step 1: Write the failing tests:**
  - `test_rows_fold_discs_and_skip_extras`: the listing has `psx/G.m3u`, `psx/G (Disc 1).chd`, `psx/G (Disc 2).chd`, a Vita update key and `ports/p.zip`. There is exactly one `psx` row (the playlist), no Vita extra and no `ports` row.
  - `test_ignored_left_out`: inventory's ignore filtering is relied on. Patch `inventory.files` to return a listing without the ignored key, and assert the row is absent. This pins that nothing re-lists storage.
  - `test_bios_rom_files_left_out`: `fbneo/neogeo.zip` is not a row, and `fbneo/mslug.zip` is.
  - `test_fields`: for `snes/Seiken Densetsu 3 (Japan) [T-En by X].zip`, with metadata `{"releasedate": "1995-09-30", "genre": "Role Playing / Action", "name": "Seiken Densetsu 3"}`, tag `rpg` and collection `jp`, the row equals `{"t": "Seiken Densetsu 3", "s": <snes index>, "y": "1995", "g": [<rpg index>], "c": [<jp index>], "l": ["En", "Ja"], "lr": 1, "tr": 1, "n": <"Role Playing" index>}`.
  - `test_bare_row`: `snes/Game.zip` with nothing known is exactly `{"t": "Game", "s": 0}`.
  - `test_collection_through_disc`: a collection lists `psx/G (Disc 1).chd`, and the `psx/G.m3u` row has `c`.
  - `test_no_paths`: `json.dumps(page_data())` contains no listed key, no file extension from the listing and no `/`-joined storage path.
  - `test_unreachable_raises`: `inventory.files` raises `SystemExit(3)`, and `page_data()` raises it.
  - `test_art_small_and_big`: with `art_dir` and `_game_arts` stubbed to name every game, a key whose `-l.webp` exists in `art_dir/games/` gets `"big": 1`, and the others don't.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_games_page -v`
Expected: FAIL, `ModuleNotFoundError: sync_roms.games_page`.

- [ ] **Step 3: Implement `page_data`** in `games_page.py`. Use one `load_metadata` per system, reused for title, year and genre.

- [ ] **Step 4: Run the tests and make sure they pass**

Run: `uv run python -m unittest tests.test_games_page -v`
Expected: OK.

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/games_page.py tests/test_games_page.py
git commit -m "feat(games): build the games page's data from storage"
```

### Task 4: The page template and `write_public`

**Files:**
- Create: `src/sync_roms/data/games-page/page.html`, `page.css`, `page.js`
- Modify: `src/sync_roms/games_page.py` (add `write_public`)
- Test: `tests/test_games_page.py`

**Interfaces:**
- Consumes: `collections_page.fill`, `collections_page.CREDIT_TEXT`/`CREDIT_URL`, `page_data`.
- Produces: `games_page.write_public(out_dir, art_dir, home="/", collections="../") -> None`. It empties `out_dir`, writes `index.html` (the data plus `"home"`, `"collections"`, `"art": os.path.relpath(art_dir, out_dir)` and `"credit"`), `page.css` and `page.js`.

What the page shows is the published mockup (https://claude.ai/artifact/CUsabLg5BBYgCum6YuNwuE) without its note panel and with real data:
- Header links `← All users` (`home`) and `← Collections` (`collections`), then `Games`.
- Sticky bar: name search, then type-ahead chip boxes for System, Tags (all of them), Collection, Language and Genre. Copy the collections page's `addTag` matching, extended per kind. Then a Translations select (all / only / no), a Collections select (any / in / not in), a year from–to pair and Clear.
- The count line reads `N of M games` (`toLocaleString`).
- Columns: art, Name (with a `T-En` badge when `tr`, and system and year inline on narrow screens), System, Year, Languages (flag plus code, dimmed with a "From the region in the file name" tip when `lr`), Tags (emoji with tooltip), and Collections (pills linking to `collections + "#c=" + id`). Missing values show `—`.
- Thumbnails come from `art + "/games/" + img + "-s.webp"`. The hover picture is `-l.webp` when `big`, else the `-s` file at 2x.
- Windowing: rows are a fixed 69 px tall. Draw the rows in `[first − 20, last + 20]` of the matching list between two spacer `<tr>`s whose height makes up the rest. Redraw on scroll and resize (rAF-throttled) and on every filter change. Filters run over precomputed `normalize("NFD")`, diacritic-stripped lowercase titles.
- Sort on Name, System and Year, as in the collections table (unknown years last).
- The URL hash holds `q`, `system`, `tags`, `coll`, `lang`, `genre`, `tr`, `in`, `y0`, `y1` and `sort`. Lists are comma-joined ids (systems, tags, collections) or indexes (languages, genres). The hash is written with `replaceState` (in try/catch, as in the collections page) and read on load and on `hashchange`.
- Copy the collections page's tokens, dark mode and table styles into `page.css`.

- [ ] **Step 1: Write the failing tests:**
  - `test_template_data_block_empty`: the repo's `page.html` contains `id="page-data">{}<`.
  - `test_write_public_files`: after `write_public(out, art)`, `out` holds exactly `index.html`, `page.css` and `page.js`. The data block parses to a dict whose `art` is the relative path and whose `credit` is set.
  - `test_script_escaped`: a scraped name `A </script> B` appears in `index.html` only as `</script>`.
  - `test_no_external_urls`: no `http` appears in the three files, except the ScreenScraper credit URL inside the data block.
  - `test_page_script_parses`: when `node` is on PATH, `node --check page.js` exits 0 (skip otherwise).

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_games_page -v`
Expected: FAIL (no template, no `write_public`).

- [ ] **Step 3: Write the template and `write_public`.**

- [ ] **Step 4: Run the tests and make sure they pass**

Run: `uv run python -m unittest tests.test_games_page -v`
Expected: OK.

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/data/games-page src/sync_roms/games_page.py tests/test_games_page.py
git commit -m "feat(games): add the games page template"
```

### Task 5: Publish it, link it, document it

**Files:**
- Modify: `src/sync_roms/pages_site.py` (`build`)
- Modify: `src/sync_roms/data/collections-page/page.js`, `page.html` (an `All games →` header link when `data.games` is set), `src/sync_roms/collections_page.py` (`write_public` sets `data["games"] = "games/"`)
- Modify: `docs/github-pages.md`, `CLAUDE.md` (the Data files bullet for `games-page/`, next to `collections-page/`, and `games_page` in the Personal-data/Pages notes where `collections publish` is described), and the README if `test_readme` or its text lists the site's pages
- Test: `tests/test_pages_site.py`, `tests/test_collections_page.py`

**Interfaces:**
- Consumes: `games_page.write_public(out_dir, art_dir, home, collections)`.
- `build` calls `games_page.write_public(os.path.join(collections_dir, user, "games"), os.path.join(collections_dir, user, "art"), home="/", collections="../")` right after `collections_page.write_public`.

- [ ] **Step 1: Write the failing tests:**
  - `test_pages_site.test_build_layout`: extend it to assert that `collections/<user>/games/index.html` exists.
  - `test_collections_page`: the public page's data has `"games": "games/"`, and the private page (`page_data()`/`render()`) has no `games` key.
  - `test_pages_site.test_unreachable_storage_publishes_nothing` keeps passing unchanged: the games page is strict too.

- [ ] **Step 2: Run them to see them fail**

Run: `uv run python -m unittest tests.test_pages_site tests.test_collections_page -v`
Expected: FAIL on the new assertions.

- [ ] **Step 3: Wire `build`, add the link and update the docs.** In `docs/github-pages.md`, add the URL to the intro and to the step 8 checklist. Say plainly that the games page publishes the whole library's game names, systems and years, and that the first publish takes long because every cover is read once.

- [ ] **Step 4: Run the whole suite**

Run: `uv run python tools/run_tests.py`
Expected: all pass, including `test_readme`.

- [ ] **Step 5: Commit**

```bash
git add src/sync_roms/pages_site.py src/sync_roms/collections_page.py src/sync_roms/data/collections-page docs/github-pages.md CLAUDE.md README.md tests
git commit -m "feat(collections): publish the games page with the collections"
```

### Task 6: Check it on a real build

**Files:** none changed unless the check finds a bug. A fix goes in the task's own code with a test.

- [ ] **Step 1: Build without pushing**

Run: `uv run sync-roms collections publish --dry-run`
Expected: it lists `collections/<user>/games/` and art changes, and nothing is pushed.

- [ ] **Step 2: Serve the clone and open it**

Serve `~/.sync-roms/cache/pages` with `uv run python -m http.server 8790 --directory ~/.sync-roms/cache/pages` in the background, then open `http://localhost:8790/collections/<user>/games/` in the built-in browser.

Expected: the count shows every game. Typing in the name box updates the table without visible lag. Scrolling to the end draws rows with art. Each filter narrows the count. A no-match combination shows the empty row. Reloading with the hash restores the filters. A collection pill opens that collection on `../`. The phone-width preset has no horizontal page scroll.

- [ ] **Step 3: Report sizes**

Run: `du -sh ~/.sync-roms/cache/pages/collections/<user>/art ~/.sync-roms/cache/pages/collections/<user>/games/index.html`
Expected: the art is about 280 MB in all. Put the numbers in the PR description.

- [ ] **Step 4: Stop the server.**
