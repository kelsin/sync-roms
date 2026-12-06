# PSP add-ons on Android cards

## Why

Some PSP games come with extra files that PPSSPP reads from its memory stick:
- DLC in `PSP/GAME/<id>/`
- texture packs in `PSP/TEXTURES/<id>/`
- quest packs in `PSP/SAVEDATA/<id>/`

Fan translations often rely on these. For example, Queen's Gate's English text is in a texture pack, and the God Eater Burst translation has translated DLC.

Today sync-roms can't keep these files with their game, the way it does for 3DS updates and DLC (`azahar.py`). An Android card's `PSP/` folder is PPSSPP's memory stick, and sync currently puts nothing in it.

## Goals

- Storage holds each game's add-ons in a folder named after the game. Sync copies them into the card's `PSP/` whenever the card syncs that game.
- Only non-guest Android `esde` cards get them, the same cards that get `PSP/` (`android.card_dirs`).

## Non-goals and limits

- No other layouts. spruce, Knulli and the rest have no single PPSSPP memory stick on the card.
- No removal. The files are PPSSPP's data on the card: DLC may be installed, and SAVEDATA sits next to real saves. The 3DS SD files work the same way: sync copies a file only where the card has none, never overwrites a file and never deletes one. A game later dropped from the card keeps its add-ons there.
- No serial or ID lookups. The PSP serial list isn't in storage, and the add-ons' folder IDs don't match the ROMs' serials (`NPXP00100` is shared by three games, and `ULJM05800QST` isn't a serial).

## Approaches

1. **A folder per game title (picked).**
   - Layout: `os/psp/<title>/<rel>` goes to `PSP/<rel>` on the card.
   - Matching: a picked `psp` ROM matches when its title (the name before ` (`, as in `serials._title`) equals `<title>` or starts with `<title> - `.
   - Example: `Idolmaster SP, The` covers all three Idolmaster SP games, and every translation of a game shares the same folder.
   - Renaming a ROM keeps the match as long as its title stays the same.
2. **A folder per exact ROM file stem.** This is the most precise, but it breaks on every rename (`dat_names`, a new translation version). Each version would also need its own copy.
3. **Folders by ID plus a hand-edited `os/psp/addons.json` mapping to ROMs.** This is the most flexible, but it means a second file to maintain, and it goes stale on renames.

## Design

- A new module, `psp_addons.py`, with a function `jobs(game_keys, card_base) -> (jobs, complete)`:
  - It lists `os/psp/` through `inventory.files` and skips litter, `__MACOSX` and folder keys.
  - It returns `downloads.add_job` jobs into `card_base/PSP/` for each folder that a key in `game_keys` (only `psp/` keys) matches.
  - When several matching ROMs share one folder, its files are copied once.
  - If storage errors, it warns, returns `([], False)` and copies nothing.
- `cli.py` wires it in next to `azahar.jobs`:
  - Same gate: `"PSP" in android.card_dirs(...)`.
  - Jobs are filtered with `guests.new_files(downloads.plan_downloads(...))`, so card files are never overwritten.
  - The download summary gets a `💾 PSP add-ons` row.
  - A dry run lists them.
- Docs: add an `os/psp/` row to CLAUDE.md's storage table, and a sentence next to the 3DS one in "What sync puts on a card". Update the wiki page that lists storage's `os/` folders, if one does.
- Tests, in `tests/test_psp_addons.py`, cover:
  - an exact title match
  - a ` - ` subtitle match
  - no match on a title that only shares a prefix (`Queen's Blade` vs `Queen's Gate - Spiral Chaos`)
  - two ROMs sharing a folder, with files copied once
  - non-`psp` keys ignored
  - litter skipped
  - a storage error returning `complete=False`
  - a card file never overwritten

## Left to the builder

- The exact wording of the summary row and the dry-run line, matching the 3DS ones.
- Whether `psp_addons.jobs` reuses `serials._title` or has its own one-line helper.

## After merge

I'll put the five add-ons I already downloaded into storage under `os/psp/<title>/`:
- `God Eater Burst/GAME/NPJH50352/`
- `Idolmaster SP, The/GAME/NPXP00100/`
- `Monster Hunter Portable 3rd/SAVEDATA/ULJM05800QST/`
- `Queen's Gate - Spiral Chaos/TEXTURES/ULJS00377/`
- `Frontier Gate Boost+/TEXTURES/NPJH50721/`

The Frontier Gate pack waits for its game, which storage doesn't have.
