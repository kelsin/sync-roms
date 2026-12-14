# Collection mode: which of your collections reach the frontend

## Why

A card's 💖 Collections switch is on or off. On, sync writes every collection with a game on the card, even a
collection the card never chose in the collections menu (`l`). The user wants a middle setting: only the collections
chosen for the card.

## What

A card setting with three values, replacing the `custom_collections` bool:

| Value | Sync writes to the frontend |
|---|---|
| `any` (default, today's behaviour) | the card's chosen collections, plus every other collection with a game being synced to the card |
| `chosen` | only the card's chosen collections (`collections` field) |
| `off` | none of the user's collections |

Each written collection still holds only its games that are on the card, and one with none is not written.

Surprise is a separate feature, not governed by this setting: when Surprise is on (🎁) and the card has surprise picks,
the Surprise collection is written whatever `collection_mode` says, and the Onion Surprise app (`onion_surprise.py`)
depends only on Surprise being on. (Today both also need `custom_collections` on.)

## Approaches

1. **New field `collection_mode`** (picked): `"off"` or `"chosen"`, absent for `any`. An old `custom_collections: false`
   reads as `off` and is replaced by the new field when the card's setting is next saved. Clear values; one small
   legacy-read rule.
2. Reuse `custom_collections` with `false`, `"chosen"` or absent: no migration, but a field that is bool or string.
3. Keep the bool and add `collections_chosen_only`: two switches with a meaningless combination.

## Design

- `store.collection_mode(entry)`: `entry["collection_mode"]` when it is `"off"` or `"chosen"`; else `"off"` when
  `custom_collections` is `false`; else `"any"`. `store.set_collection_mode(entry, mode)` pops `custom_collections`
  and stores `collection_mode` only when not `any`.
- `cli.frontend_step`: `card_colls` is empty for `off`, the chosen ids for `chosen`, today's list for `any`. The Surprise
  collection is appended when `surprise.enabled(entry)` and there are surprises, independent of the mode.
- `onion_surprise.install` / `write_list`: drop the `custom_collections` condition.
- Card editor settings menu (S): the 💖 row shows the mode (`any game` / `chosen only` / `off`); Enter cycles
  any → chosen → off → any and saves at once. `toggle_flag` no longer handles collections.
- `cards list`: the 💖 badge shows unless the mode is `off`; `--json`'s `collections` becomes the mode string.
- `sync-roms check`: `collection_mode` must be `off` or `chosen`; a legacy `custom_collections` must still be a bool.
- `cards.schema.json`: add `collection_mode` (enum), keep `custom_collections` (bool, legacy).
- Docs: `wiki/Cards.md` field table, CLAUDE.md's Card fields table and its "While `custom_collections` is on" line.
- Tests: the existing ones touching `custom_collections` (test_edit, test_commands, test_cardedit, test_sync_flow,
  test_onion_surprise) updated; new ones for each mode in `frontend_step`, Surprise written with mode `off`, the legacy
  read and the migration on save.

## Non-goals

- No global default; the setting stays per card.
- No bulk migration of `cards.json`.
- Collection art rules (`theme`, `esde_main`) are unchanged.

## Calls made (not discussed)

- The editor cycle order and labels, the `cards list` badge and JSON value.
