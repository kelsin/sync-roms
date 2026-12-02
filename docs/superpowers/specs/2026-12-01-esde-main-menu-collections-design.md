# ES-DE main menu collections

## Why

With every collection on its own slot of ES-DE's main menu, ES-DE is hard to use. All collections should stay reachable, but only the ones the user picks should sit on the main menu; the rest go inside ES-DE's one Collections entry.

## How ES-DE decides

ES-DE's "Group custom collections" setting (default "If unthemed") moves a custom collection into the Collections entry unless the theme supports it. Sync gives a collection with theme art a `<name>/theme.xml` in the Pixel, Zelda and Art Book Next copies, which is what gives it its own slot. With "Always", ES-DE shows a random game for each grouped collection and never its own art (`GamelistView::updateView`), so "If unthemed" plus selective art is the only way to keep art on the main menu.

## Approaches

- **Selective ES-DE art (picked):** a per-collection flag; on `esde`/`emudeck` cards, only flagged collections (and Surprise) get theme art. Unflagged ones are unthemed, so ES-DE groups them. Uses ES-DE's default setting; no ES-DE changes.
- **Disable unpinned collections in `CollectionSystemsCustom`:** rejected, they'd be gone from the device entirely.
- **"Always" grouping:** rejected, no art on the main menu at all.
- **Patch ES-DE to use folder art for grouped collections:** out of this repo's control.

## Design

- Collection file (`collections/<id>.json`) gets an optional `"esde_main": true`, stored only when true (schema, `load_collections`, `_file_data`). Absent means grouped: the default for every existing and new collection.
- Sync (`cli.py`, where `arts` is built): on ES-DE layouts (`frontend.ESDE_LAYOUTS`), a collection's art is kept only when it has `esde_main`. Surprise keeps its art whenever it is enabled. Other layouts are unchanged. Art sync gave earlier to a now-grouped collection is removed by the existing stale-art cleanup.
- Collection editor settings menu (`collectionedit.settings_menu`): a new row `🏠 ES-DE main menu: yes|no`; Enter toggles it.
- Export/import carries the field through `_file_data` like `art`.
- CLAUDE.md's collection file shape and the "What sync puts on a card" ES-DE notes mention the flag; the setup guide is not touched.

## Non-goals

- No per-card override; no change for Knulli, ROCKNIX, muOS, Spruce or NextUI.
- Sync never writes ES-DE's "Group custom collections" setting.

## Limits

- A collection named like an ES-DE system or special entry (`Arcade`, `Favorites`) is themed by the theme itself, so it stays on the main menu without the flag.
- With ES-DE on Pixel or Zelda, the Art Book Next copy keeps a grouped collection's old art until a sync runs while Art Book Next is selected.

## Left to verify

On a device: with "If unthemed", a collection with no `<name>/theme.xml` lands in Collections and a flagged one keeps its own slot with its art.
