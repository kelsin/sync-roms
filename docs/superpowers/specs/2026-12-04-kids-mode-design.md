# Kids Mode

## Intent

A card meant for a child must never carry adult games. Kids Mode is a per-card switch: on that card, games with the
`adult` tag (tags.json in storage) don't exist. The card editor doesn't show them, counts and sizes (ROMs and scraped
media) leave them out, full systems, collections and Surprise don't bring them, and a sync removes any already on the
card, as it removes any other game no longer in the selection.

The `adult` tag was audited first (2026-12-04): every game ScreenScraper calls "Adults", every other version of a
tagged game, and the strip, eroge and porn games found by title and description now carry it (896 records).

## Goals

- `kids_mode: true` on a card (absent when off), toggled in the card editor's S menu ("🧒 Kids mode"); the card
  editor's system-list title shows ` · 🧒 kids mode` while it is on.
- While the editor or a sync of that card runs, every storage key of an adult game (the record's key and its `files`:
  discs) is hidden exactly like an ignored ROM: listings, sizes, full systems, picks, collections' games, surprises.
  Vita DLC and updates of a hidden game follow it (they sync only with their base game, and are tagged when present as
  their own files).
- Sync deletes adult ROMs already on the card through the usual "Local ROMs no longer in the selection" prompt
  (`--no-delete` keeps them), and their media as stale media.
- Adult picks, exclusions and collection memberships stay saved in cards.json, so turning Kids Mode off restores them.
- `sync-roms check` notes games whose scraped genre is ScreenScraper's "Adults" (or contains "Adult") that lack the
  `adult` tag, so tagging doesn't drift.

## Non-goals

- No other ratings (violence, M-rated) and no configurable tag list: the one tag is `adult`.
- Guest cards hide adult games but never delete them: a guest sync deletes only what the editor deselected.
- Multi-card commands (mirror, scrape, `scrape clean`, collections page) never apply it.

## Anti-goals

- Hidden adult games must never look deleted to code that writes storage or shared state (splore re-adding a cart,
  scrape state pruned, tags records rebuilt without their discs). Anything that writes storage keeps seeing them.
- No adult game may reach a Kids Mode card by any path (full system, collection, Surprise, variant, Vita extra).

## Approaches

1. **Per-card hidden set, beside the ignore list (chosen).** A module holds the hidden keys for the card being edited
   or synced; `inventory._unignored` and `store.listed` leave them out like ignored ROMs, so everything above them
   (sizes, full systems, the editor's rows, sync's wanted keys and so its extras) follows. It is set when that card's
   editor or sync starts and is never set by multi-card commands. Small and complete by construction; the risk is
   code that writes storage from a listing, which gets audited and reads storage unfiltered.
2. **Filter the card's manifest.** Drop adult games from the card's lists in `load_manifest` and give full systems an
   exception set. Needs every consumer (editor rows, sizes, Surprise, collections, full-system listings) changed one
   by one; easy to miss a path.
3. **Write adult games into the card's `excluded`.** Reuses exclusions but changes saved picks, doesn't cover full
   systems or Surprise, and wouldn't restore cleanly when turned off.

## Left to the builder

The exact hook points (from the code map), how the hidden set is computed from tags.json (records with `adult`, plus
`files`), the S menu row's place, and the check note's wording.
