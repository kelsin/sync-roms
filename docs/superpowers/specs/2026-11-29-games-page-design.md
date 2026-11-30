# Games page on the Pages site — design

## Intent

`collections publish` puts each user's collections on sync-roms.games. The collections only show the games someone picked. The games page shows every game in that user's storage in one big table, so the whole library can be browsed and filtered the way a collection's table can. It reuses the collections page's look, columns and art so the two pages feel like one site. Each game links to the collections that hold it.

## Goals

- One page per user at `/collections/<user>/games/`, rebuilt by every `collections publish`.
- Every game in storage appears once: the rows the editors list for a system (`listedit.system_rows`: a multi-disc game's playlist stands for its discs, and a Vita game's DLC and updates stay out), with ignored ROMs left out (as `inventory` does), the `ports` system left out, and BIOS files that sit in a ROM folder (`bios.rom_files` basenames) left out.
- Columns: box art, Name, System, Year, Languages, Tags, Collections. Name, System and Year sort the table, as in a collection's table. The translated marker sits next to the name.
- Filters, all combined (AND), all kept in the URL hash so a filtered view can be shared:
  - **Name**: a search box that matches any part of the title, ignoring case and accents.
  - **System**: type-ahead chips; a game matches any picked system.
  - **Tags**: type-ahead chips; a game must carry every picked tag, as on the collections page.
  - **Collections**: type-ahead chips; a game matches any picked collection. There is also an In a collection / Not in one toggle.
  - **Language**: type-ahead chips over the languages that file names carry; a game matches any picked language.
  - **Translated**: All / Translations only / No translations.
  - **Year**: a from–to range.
  - **Genre**: type-ahead chips over the scraped genres (`metafilter`'s first segment).
  - **Clear** resets all of them.
- Collections column: a small pill per collection that holds the game, linking to `../#c=<collection id>`, the collections page with that collection open.
- The collections page header gets an **All games →** link, and the games page gets **← Collections** and **← All users** links.

## Non-goals

- No size column (not asked for). No copy-path button: the page is public and has no paths, like the public collections page.
- No local or private version of the page: `collections page` and `collections share` don't change. `collections publish --dry-run` builds it into the clone in the cache, and you can open it there.
- No new storage files and no new settings.

## Anti-goals

- Never put a storage path, file name or ROM hash on the page. Titles come from the scraped name, then the saved title, then `names.title` (as now). Art names are the existing SHA-1 of the bucket key.
- The page must stay smooth with tens of thousands of rows. A table that puts every row in the DOM and stalls typing is a failure, even if it is correct.
- The site must stay well under GitHub Pages' 1 GB published-site limit.

## Data per game

Each row is kept compact in the page's `page-data` block. Systems, tags, collections, languages and genres are lists at the top, and rows refer to them by index:

```
{"t": title, "s": system index, "y": "1994"?, "g": [tag indexes]?, "c": [collection indexes]?,
 "l": ["En", "Fr"]?, "lr": 1?, "tr": 1?, "n": genre index?, "img": "<hash>"?, "big": 1?}
```

- `l`: the game's languages, from a new `languages.codes(key)`. It returns the codes of the file name's language group (`(En,Fr,De)`) when `_deciding` finds one. Otherwise it derives them from the region group: English regions give `En`, and other regions give their language (Japan `Ja`, France `Fr`, Brazil `Pt`, and so on, through a new `REGION_LANGUAGES` map; a region with no clear language gives none). A `[T-En` translation always includes `En`. `lr` marks codes that came from the region, which the page shows dimmed. The Language filter uses both kinds, so picking `En` finds `(USA)` releases too.
- The Languages column shows each code with its flag (`LANGUAGE_FLAGS` plus `En` as the US flag, sent with the data). The title gets no flag of its own, which differs from the collections page: the column already shows it.
- `tr`: `languages.translated(key)`. The page shows a **T-En** badge after the title.
- `c`: the collections that list the game, its playlist or one of its discs.

## Art

The games page shares the collections page's art folder, `collections/<user>/art/games/`. Pictures are named by the hash of the bucket key, so a game that is in a collection already has both files, and nothing is written twice.

- Every game with a scraped picture gets the 96 px thumbnail (`<hash>-s.webp`).
- The 300 px hover picture (`-l.webp`) is made only for games in a collection, as it is now. For other games the hover shows the thumbnail at 2x (`big` is absent). Making the 300 px picture for every game would almost fill the 1 GB limit by itself.
- `collections_page._game_art` gets a way to write only the small size. `_game_arts` runs once for the union of collection games and storage games, so the files are written once.
- History: the Pages repo's history keeps every picture ever published. Pillow's WebP output is byte-identical from run to run, and past publishes rewrote only new or rescraped art, so after the first big commit the history grows only with new or rescraped games. A test checks that encoding the same picture twice gives the same bytes.
- The first publish is slow. Every cover has to be read from storage once to fill `preview-cache/`, and later runs read from that cache.

## Page

- Template in `src/sync_roms/data/games-page/` (`page.html`, `page.css`, `page.js`), built like the collections page. The CSS reuses the collections page's tokens and table styles, copied rather than shared so each page stays self-contained.
- The header shows `Games`, a count line (`1,204 of N games`), and a sticky filter bar with the same look as the collections bar.
- The table is windowed. Rows have a fixed height (the 56 px thumbnail row), and only the rows near the viewport, plus a buffer, are in the DOM, with spacer rows above and below. Thumbnails load lazily.
- Filtering runs on each keystroke against precomputed lowercase, accent-free titles. With tens of thousands of rows this is a few milliseconds, so it needs no debounce beyond `requestAnimationFrame`.
- On narrow screens the System column folds under the name, as in the collections table, and the filter controls wrap.

## Code

- `games_page.py`: `page_data(art_dir, collection_art)` builds the block above from `inventory`, `listedit.system_rows`, `scrape_plan.load_metadata` (title, year, genre), `tags` and `collections.load_collections`. It is strict like the public collections page: it raises when storage can't be reached. `write_public(out_dir, art_dir)` writes `index.html`, `page.css` and `page.js`.
- `collections_page.write_public` returns, or lets `pages_site.build` reach, what the games page needs. The simplest version: `pages_site.build` calls `games_page.write_public(<user dir>/games, <user dir>/art)` right after `collections_page.write_public`, and the art step skips files that already exist.
- `pages_site.build` gains that one call. The commit message stays the same.
- Tests: `tests/test_games_page.py` covers which rows are included (discs folded, Vita extras out, ignored out, BIOS zips out, ports out), the fields, language codes, collection indexes, the empty template data block and the strict failure. `tests/test_pages_site.py` checks that the page and its link are built. Add `languages.codes` tests to the languages tests.
- Docs: `docs/github-pages.md` (the page, its URL, what it exposes: the whole library), the CLAUDE.md Data files entry for `games-page/`, and the README if it lists the site's pages.

## Approaches considered

1. **Static page with all data inline, windowed table** (chosen). It matches how the collections page works: one file plus art, no build tools, no requests after load. The data block is a few MB, which GitHub Pages gzips to about a fifth of that.
2. **Data in a separate `games.json` fetched at load.** Browsers can cache the data apart from the page. Not chosen: it adds a request and a loading state, and the inline page is consistent with the collections page.
3. **One page per system.** Small pages, but filters across systems (a tag across the whole library) wouldn't work, and that is the point of the page.

## Calls made without asking (check these)

- The URL is `/collections/<user>/games/` (per user, next to that user's collections), not a site-wide `/games/`.
- 300 px hover art only for collection games. Everything else gets the 96 px thumbnail.
- Extra filters: year range, genre, the in/not-in-a-collection toggle. No developer or publisher filters.
- Languages come from the file name's language group, else from its region, shown dimmed. The title carries no flag.
- Tags require all picked tags. Systems, collections, languages and genres match any.
- No local version of the page.
