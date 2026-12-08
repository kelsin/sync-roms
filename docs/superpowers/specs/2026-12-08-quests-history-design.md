# Quests history: import and site page

## Intent
The user's Quests app (spruce handhelds, Android) logs completed quests to append-only JSONL files
(spec: https://github.com/kelsin/quests/blob/main/docs/history-export.md). sync-roms merges every
device's file into one local file and shows all of it, with game covers, on a new Quests page of the
local (Tailscale) share and of the published site (`/quests/<user>/`).

## Goals
- Import on every sync and `config apply` where the layout has a source; merging is idempotent.
- A Quests page showing everything: summary, feed, per-game totals, per-device and per-type stats.
- Same look, art pipeline (CDN on the public site) and nav as the games page.

## Non-goals / anti-goals
- Never write history to storage (personal data); never modify device files.
- No other layouts than spruce (SD card) and Android (adb).
- No guessing: unknown quest `type` values are ignored, not fatal.

## Data
- `store.data_dir()/quests-history.jsonl` (new `quests_history.py`). Merge per the spec: v2 dedupe on
  `id`; v1 on `(assigned_at, completed_at, type, game, system)`; skip blank/corrupt lines, read UTF-8
  with `errors="replace"`; sort by `completed_at`; write atomically (`store.write_text`) only when
  the merged content differs. Records are kept as read (all fields).
- Sources: a mounted spruce card's `Saves/quests-history.jsonl` (sync and `config apply`, non-guest
  cards only, skipped when absent); Android: `adb pull /sdcard/Android/data/io.github.kelsin.quests/files/history.jsonl`
  into a temp file inside `config apply` (a missing file or failed pull is a dim note / warning, not a
  failure of the whole run). Dry runs read and report counts, write nothing.
- Output: one line, e.g. `Quests history: +12 new (340 total)`.

## Page
- `quests_page.py`: `page_data(art_dir, local)` + `write_public(out_dir)` / `write_local` /
  `update_local`, mirroring `games_page.py` (template dir `data/quests-page/` with page.html/css/js,
  `collections_page.fill`, same `art/games/` 96/300 px webp pairs via `collections_page._game_arts`,
  credit to ScreenScraper on the public page). Raises like the games page when storage can't be reached;
  with no history file the page is not built (and public publish skips it with a note).
- Game mapping: `game` is `Roms/<SYS>/<file>`; the folder maps to a system through the layouts' `folders`
  (spruce folder to system `bucket`), then to the storage key `<bucket>/<file>`. Android `game` paths go
  through the same mapping with the esde layout. Unmapped or missing-in-storage games show the title card
  fallback; title is the scraped name, else `title`, else derived from the file name.
- Content (all of it): summary strip (quests done, play time credited, by type, by device, first/last
  date); filters (type, system, device); reverse-chronological feed (cover, title, type, system, device,
  completed date, target, credited games and times); per-game totals view (quests done, total credited
  time, last completed); per-device and per-type breakdown. Device name = latest `device` per `card`.
- Wiring: `pages_site.build` writes `quests/<user>/` after games, `_with_nav(..., "quests", user)`,
  offloads its `art`; nav.js/nav.css gain a "Quests" item (user pages' localStorage logic as for Games);
  root index and the redirect template unchanged except `quests/` redirect. Local share: `tailshare.share`
  and `site page` build `quests/index.html` beside `games/`, linked from the collections and games pages
  like they link each other.
- Wiki: document the import, the file and the page (`wiki/Syncing-a-card.md`, `Publishing-to-GitHub-Pages.md`);
  CLAUDE.md data-file entries (`quests-history.jsonl`, `data/quests-page/`).

## Approaches
1. **Local file + page built from it (chosen).** Matches the spec's merge model and the existing
   personal-data/pages pattern; publish needs only this machine.
2. Keep history in storage so any machine can publish: rejected, personal data never goes to storage.
3. Separate `quests import` command only: rejected, the user wants it automatic on sync/config apply
   (a manual command can be added later; not now).

## Left to the builder
Exact page layout and styling (follow the games page), file names inside `data/quests-page/`, test
fixtures (synthetic history, no real game list in the repo).
