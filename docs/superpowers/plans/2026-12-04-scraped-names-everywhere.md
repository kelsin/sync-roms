# Scraped names in every game list, with live file-name and extension keys

## Goal

Every game list shows a game's **scraped name** (`scrapes/<system>/metadata.json` `name`), for every system, not only
`mame`, `arcade`, `fbneo`, `pico8` and `ports` as today. Two process-wide keys switch it live in any game list:

- `N`: show **file names** instead of scraped names (again to go back). Sticky for the whole run, every list.
- `E`: show **file extensions** on file names (off by default; again to turn off). Sticky for the whole run. It matters
  for any row showing a file name: in file-name mode, and for games with no scraped name in scraped mode.

Pressing either redraws the open list at once (labels, the Name sort, column widths), keeping the cursor on its row.

Why: today the collection editor's gb list shows `For the Frog the Bell Tolls.zip` though the game has a scraped name.

## Spec (binding)

1. `names.title(key)` (the stored/canonical title used for new picks, Surprise, collections, sort) returns the scraped
   `name` for **every** system, else the file name fallback it gives today (`store.key_title`, and for `pico8` also
   without `.p8`). The `_load` per-system cache (`cache/names.json`, tag-checked once per system per run) is unchanged
   and is now used for every system. `names.SYSTEMS` stays as it is (other modules use it to mean "systems whose
   file names are codes": `saves.py`, `languages.py` via ARCADE).
2. Display state lives in `names.py`, process-wide, like `tagui.FILTER`: `names.SHOW_FILES = False`,
   `names.SHOW_EXT = False`; `names.toggle_files()`, `names.toggle_ext()` flip them.
3. `names.file_name(key)`: the key's path under its system folder (subfolders kept), without its extension unless
   `SHOW_EXT`. "Extension" = what `os.path.splitext` takes off; for `pico8` keys ending `.p8.png` the extension is
   `.p8.png` (so off shows `celeste`, on shows `celeste.p8.png`).
4. `names.display(key)`: `file_name(key)` when `SHOW_FILES` or the key has no scraped name; else the scraped name.
5. `names.search_text(key)`: the scraped name (if any) and the file name with extension, joined by `\n`, so `/` finds a
   game by either whatever the mode (searching "Frog" finds `Kaeru No Tame Ni Kane Wa Naru` by its file name).
6. `picker.filter_list` gains two optional arguments:
   - `relabel`: callable() -> the new list of labels (same length, same order). When given, `N` and `E` are list keys:
     they call `names.toggle_files()` / `names.toggle_ext()`, then replace the labels with `relabel()`, recompute
     everything derived from labels (search text, label width, name sort keys, the sorted order) and redraw, the
     highlighted row staying highlighted and the `/` filter kept. `?` help lists both keys
     (`("N", "file names / scraped names")`, `("E", "file extensions on / off")`) after the caller's key_help. The hint
     line is not changed. Without `relabel`, N and E do nothing new (a caller's own hotkeys of those letters, if any,
     keep working: check none exists in game lists).
   - `search`: optional per-label extra text the `/` filter also matches (like a searchable column, not shown).
7. Game lists (every list whose rows are storage game keys) show `names.display(key)` as the label (plus whatever
   suffix they add today, such as `  ⚠️ not in storage`), pass `relabel` rebuilding exactly those labels from the
   current mode, and pass `search=[names.search_text(key) ...]`. The old `"title — path"` label form goes: the
   `N` key replaces it. The Name column sorts by what is shown (`GameColumns` name sort follows `names.display`).
   Row notes that name other games (`edit.variant_line`, the card editor's variants list at `cardedit.py:~913`) use
   `names.display` so they follow the mode on redraw.
8. A collection's own games list (`edit.list_rows`) shows `names.display(key)` too, not the stored `title`, so it
   follows the mode like every other list. Stored titles are not rewritten by this change.
9. Python 3.12-compatible. Tests import `isolate` first (directly or via `helpers`).

## Global constraints

- Keys exactly `N` and `E`. Defaults: scraped names on, extensions off.
- Never parse `ls`; use `uv run` for everything; tests: `uv run python tools/run_tests.py`.
- Conventional Commits, lowercase imperative (`feat(editors): ...`).
- Surgical: don't refactor unrelated code. Match the repo's docstring style (plain prose, the why).

## Tasks

### Task 1: names.py — scraped names for every system, display mode

Files: `src/sync_roms/names.py`, tests in `tests/test_names.py` (create or extend; look for existing tests of
`names.title` first: `grep -rln "names.title\|import names\|from sync_roms import.*names" tests`).

- `title(key)`: drop the `if system not in SYSTEMS: return store.key_title(key)` early return so every system loads
  its scraped names through `_load`. Keep the `pico8` `.p8` fallback. Update the module and function docstrings
  (no longer only MAME/FBNeo/PICO-8).
- Add `SHOW_FILES`, `SHOW_EXT`, `toggle_files()`, `toggle_ext()`, `file_name(key)`, `scraped(key)` (the scraped name
  or None, same cache as `title`), `display(key)`, `search_text(key)` per the spec. `title` and `scraped` share the
  locked loader.
- Tests: title uses a gb scraped name; falls back to the stem; `display` in both modes; `file_name` with and without
  extension, including a subfolder key and a `pico8/x.p8.png` key; `search_text` contains both; toggles flip and the
  tests restore the defaults (tearDown).
- Run the whole suite: existing tests may assert `names.title` returns a file stem for a system whose test metadata
  has a name; fix the expectation only where the new behavior is the intended one, and say which in the report.

### Task 2: picker — `relabel` and `search`, the N and E keys

Files: `src/sync_roms/picker.py`, tests in the picker's existing test module (find it: `grep -rln "filter_list\|_ListModel" tests`).

- `_ListModel`: store `relabel` and `search`; factor the label-derived state (`lowered`, `label_width`, `name_keys`,
  `sorted`, `laid_out`) into one method called from `__init__` and after a relabel; include `search[i]` in `lowered`.
- Handle `N`/`E` in normal mode only when `relabel` is set (and the key is not in the caller's `hotkeys`), per spec 6.
  Find where other model-level keys (`V`, `o`, `O`, `z`) are handled and do it the same way; keep the highlighted row.
- `?` help adds the two pairs when `relabel` is set.
- Thread both arguments through `filter_list` and its docstring.
- Tests at the model level (as the existing picker tests drive keys): N calls relabel and shows the new labels; E too;
  the highlighted row index stays; `/` matches `search` text that is not in the label; without relabel, N is ignored.

### Task 3: game lists use the display names

Files: `src/sync_roms/edit.py` (`system_rows`, `list_rows`, `_toggle_games`, `variant_line`), `gamecols.py`,
`listedit.py`, `cardedit.py` (its own games `filter_list` near line 1019, rows near 1114 and 1146, variants near 913),
`cardpicks.py`, `tageditor.py` (~188, 197), `tagsuggest.py`, `exo_tags.py`, `collectionedit.py`, and any other
`filter_list`/`toggle_games` call whose rows are storage game keys (grep for `toggle_games`, `system_rows`,
`list_rows`, `key_title`, `names.title` used as a label). `play_picker.py` lists local installed games: include it
only if its rows carry storage keys.

- Labels: `names.display(key)` plus each list's existing suffix. Keep `title` (row[2]) as `names.title(key)` / the
  stored title where it is stored into picks (reconcile writes `g["title"]`).
- Pass `relabel` (rebuilding the labels from the same rows) and `search` through `_toggle_games` and the card
  editor's own list to `filter_list`.
- `GameColumns`: the name sort value follows `names.display(key)` (rows carry the key) computed per mode (cache by
  `(SHOW_FILES, SHOW_EXT)`), so the Name sort re-sorts after N/E; a row without a key keeps its title.
- `variant_line` and the variants picker show `names.display`.
- Tests: `edit.system_rows` label is the scraped name and, after `names.toggle_files()`, the relabel gives the file
  name; `list_rows` shows the display name rather than a stored title; existing label assertions of the
  `"title — path"` form updated.

### Task 4: docs

Files: `CLAUDE.md` (the "Scraped names and metadata" first bullet; any line saying editors name only MAME/Arcade/FBNeo/
PICO-8 by scraped name), `wiki/Editing-games.md` (its keys table or list: add N and E), `src/sync_roms/cli.py`
`TOPICS` help text if it lists game-list keys. Run `tests/test_wiki.py` and the full suite.
