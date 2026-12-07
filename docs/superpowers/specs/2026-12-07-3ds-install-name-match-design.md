# 3DS installs matched by name too

## Why

`azahar.jobs` gives a card an `os/3ds/install/*.cia` only when the CIA's title ID ends in the same 8 hex digits as one of
the card's 3DS games. Fire Emblem If's DLC (`0004008C0017B700`) is shared by all three Fire Emblem If games
(`…0012DC00`, `…0012DD00`, `…0012DE00`), so it matches none of them and never reaches a card.

## Design (approved: "Yes, add name matching")

- A top-level install CIA also belongs to a game when their names match, the way PSP add-ons match (`psp_addons.py`):
  - the CIA's title (its file name before the first ` (`) equals the game's title, or the game's title starts with
    `<CIA title> - `;
  - and both have the same region, the first parenthesized part after the title (`Japan` in
    `Fire Emblem If (Japan) (DLC) [T-En by Team If v4.3].cia`). My call: without it, a Europe update of a game would be
    copied to a card holding the USA release, since regions have different title IDs.
- Title ID matching is unchanged; a CIA matched either way is copied once.
- Name matching works even when a game's title ID can't be read.
- SD data (`os/3ds/sd/<title ID>/`) stays matched by title ID only: its folders are named by title ID.
- Pruning (`azahar_installs`) is unchanged: name-matched CIAs are recorded and removed like the others.

## Approaches

1. **Name fallback in `azahar.jobs` (picked).** No new storage files; works for every shared-DLC case named the
   No-Intro way.
2. A hand-kept map of extra title IDs per CIA. Precise, but one more file to maintain.
3. Rename the DLC per game. Three copies of the same file in storage.

## Docs

The CLAUDE.md "What sync puts on a card" 3DS bullet, the `wiki/Layouts.md` 3DS bullet and `azahar.py`'s docstring.
