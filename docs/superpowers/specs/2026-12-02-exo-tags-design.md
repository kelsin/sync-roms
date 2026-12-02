# `sync-roms exo tags`: tags and collection picks from eXo's own metadata

## Why

`dos/` (7,666 eXoDOS zips) and `scummvm/` (eXoScummVM zips) are in storage, but none of them is tagged, and ScreenScraper
knows few of them: 452 of the DOS zips have a scraped genre, the ScummVM zips none. So `tags suggest` can't tag them and
the tag filter can't find them. eXo's LaunchBox XML already says, for every game, its series, themes and genres. The user
wants a repeatable command that turns that into tags (and picks for their existing collections), reviewed before saving,
instead of a model hand-tagging thousands of games. It must rerun cleanly after eXo updates.

## Goals

- One command, `sync-roms exo tags PATH [PATH ...]`, for eXoDOS and eXoScummVM packs (the same pack roots `exo import`
  takes).
- Tags from eXo's `Series` field, through a reviewed repo mapping onto existing tags, plus a small set of new tags.
- Genre tags from eXo's `Genre` field, only for games ScreenScraper gave no genre.
- Adding eXo games to the user's existing collections whose name matches an eXo series.
- Everything shown in one review list before anything is saved, like `tags suggest`; declined suggestions are never made
  again.
- Deterministic: same pack, same storage, same `tags.json` → same suggestions.

## Non-goals

- No new collections. eXo's playlists are skipped: the ten hardware playlists (MT-32, Sound Canvas, Gravis, PCjr, ...),
  Quality Freeware and Installed.
- No new genre tags: the genre mapping targets existing tags only.
- No tags for clone families (Snake, Pong, Boulder Dash, Frogger, QIX variants...), eXo-internal groups (Tommy's Games,
  World Builder games, Enhanced remakes), or oddities (BBS door games, Advergames, Fangames).
- No change to `exo import`, `tags suggest` or scrape metadata.

## Anti-goals

- A real game list in the repo. The mapping file holds eXo series and genre *names* and tag definitions, never game names
  or storage keys.
- Personal data in the repo: collection ids/names are never in the mapping; collections are matched at run time.
- Writing to the eXo pack, or writing tags/collections without the user's review.
- Stretching a tag: a mapping is only kept when the tag means the same thing or a clear superset the user would accept.

## Constraints (from CLAUDE.md)

- `tags.json` is written only through `tags.py` (`shared.update`), so machines merge. New tags need `name` and an emoji
  unique among tags.
- Collections go through `collections.py` (`load_collections`, `save_collection`).
- Storage reads go through `inventory.py`; catch `s3.ERRORS`; `s3.check_root()` before treating a missing file as absent.
- Ignored ROMs are left out (inventory already does this).
- Tag rules: every version of a game gets the tags that apply; file-level tags (`translations`, `compilations`...) are
  never added here.
- Command wiring: subparser under `exo` in `commands.build_parser`, help in `cli.TOPICS`, `cli.SUBCOMMANDS`,
  `commands.second_words`; the README's command tables (checked by `tests/test_readme.py`).
- Runs on Python 3.12.

## Approaches considered

- **A. A new `exo tags` command reading the packs' XML and a repo mapping file (chosen).** Reads eXo straight from the
  pack, so no storage data changes until the review; needs the pack drive mounted.
- B. Store eXo's Series/Genre in `scrapes/<system>/metadata.json` at import and teach `tags suggest` to read them. One
  review command and no pack needed later, but it adds fields to ~8,000 metadata entries (7,000 of them new), mixes eXo
  data into scrape files, needs a backfill of imports already done, and ties `tags suggest` to eXo. Rejected.
- C. A one-off `tools/` script. Not repeatable. Rejected.

## Design

### Reading the packs

- eXoDOS: `Content/XODOSMetadata.zip`, `xml/all/MS-DOS.xml`. eXoScummVM: `Content/XOScummVMMetadata.zip`,
  `xml/all/ScummVM.xml` and `xml/all/ScummVM SVN.xml` (already read by `scummvm_exo_meta`).
- Reuse/extend `scummvm_exo_meta.games` (or a shared LaunchBox parser beside it) so it also returns `Series` and `Genre`,
  each split on `;` and stripped. A game is keyed by the `.bat` stem of `ApplicationPath`, as today.
- Storage key: `dos/<stem>.zip`, `scummvm/<stem>.zip`, matched case-insensitively against what `inventory` lists for that
  bucket (keys in storage spelling). Games not in storage are skipped silently; a count is printed.
- `Series` values starting with `Playlist:` are ignored (hardware playlists).
- `find_pack` already tells eXoDOS from eXoScummVM; the eXoDOS `Pack` needs the `XODOSMetadata.zip` path added (today it
  only knows `!DOSmetadata.zip`). A pack without its LaunchBox XML zip fails with a clear message.

### The mapping: `src/sync_roms/data/exo-tags.json`

```json
{
  "note": "...why, one line",
  "tags": {"<new tag id>": {"name": "...", "emoji": "...", "description": "..."}},
  "series": {"<eXo series value>": ["tag id", ...]},
  "genres": {"<eXo genre value>": ["tag id", ...]}
}
```

- `series` and `genres` list **every** value eXo has today. `[]` means "known, maps to nothing" (skipped values, the
  unsure mappings, clone families...). A value not in the file is *unknown*: the command lists unknown values (with game
  counts) at the end, so the mapping can be updated after an eXo release. Unknown values suggest nothing.
- `tags` holds the definitions of the new tags. Before saving, the command creates (through `tags.define_tag`) each new
  tag used by an accepted suggestion that `tags.json` lacks. An id already in `tags.json` keeps the user's definition.
- Tests check: every id in `series`/`genres` is an existing tag in the test fixture or in `tags`; new tag emojis are
  unique among themselves; shape. (Real storage tags can't be checked by tests; the command warns about a mapped id that
  is neither in `tags.json` nor in `tags`, and skips it.)

#### Series content

Starting point: the draft classification of all 849 eXo series values (in the shared notes folder,
`exo-tags-draft/exo-series-map.json`, built by `classify.py` there; its `U` set is the unsure list).

- `clean` values (370) map to their existing tags, **except the 53 marked unsure, which map to `[]`**.
- `collection` values (Double Dragon, Ninja Gaiden, Golden Axe, Ghost 'N Goblins series) map to `[]` in `series`; they
  reach collections by name matching (below), not through the file.
- `skip` values map to `[]`.
- `new` values map to a new tag only for these:
  - Themes: `sci-fi` (Theme: Sci-Fi), `fantasy` (Theme: Fantasy), `horror` (Theme: Horror), and one `war` tag for every
    `Historical Conflict: ...` value (WWII, WWI, American Civil War, Vietnam, Gulf, Cold War, Napoleonic, Korean, ...)
    and the war-game series the draft merged into those.
  - Franchises with 10+ games: `humongous` (Putt-Putt, Freddi Fish, Pajama Sam, Spy Fox, Fatty Bear, Backyard Sports,
    Junior Adventure/Field Trips), `zork` (incl. Enchanter), `scott-adams`, `kings-quest`, `ultima`, `lemmings`,
    `might-and-magic` (incl. Heroes), `space-quest`, `dragons-lair` (Dragon's Lair, Space Ace, Don Bluth/Readysoft),
    `leisure-suit-larry`, `reality-on-the-norm`, `carol-reed`, `sid-meier` (incl. Pirates!, Railroad Tycoon,
    Civilization), `brian-howarths-mysterious-adventures`, `carmen-sandiego`, `maxis`, `sherlock-holmes`,
    `commander-keen`, `police-quest`, `quest-for-glory`, `super-solvers`, `freescape`.
  - Every other `new` value maps to `[]`.
- Ids are lowercase slugs; final names and emojis are the builder's to propose, unique and not used by any existing tag
  (the real `tags.json` emojis are checked once by hand when writing the file, and the command refuses to create a tag
  whose emoji another tag already uses, warning instead).

#### Genre content

All 91 eXo genre values, mapped to existing tags only (e.g. `Platform` → `platformers`, `Adventure / Point & Click` →
`adventure`, `point-and-click`, `Role-Playing` → `rpg`, `First Person Shooter` → `fps`, `Pinball` → `pinball`,
`Puzzle / Falling block puzzle` → `falling-block`, `Sports / Soccer` → `soccer`, `Shooter / Scrolling shoot'em up` →
`shmups`). Values with no fitting tag (`Action`, `Demo`, `Application / Screensaver`, `Reference`...) map to `[]`. Same
strictness as series. `genre-tags.json` is a guide for consistency.

### What gets suggested

For each game in storage that the pack's XML names:

1. Series tags: union of `series[value]` over its series values.
2. Genre tags: union of `genres[value]` over its genre values, **only when its scraped entry in
   `scrapes/<system>/metadata.json` has no ScreenScraper genre** (read like `tagsuggest._entry`). `exo import` already
   copies eXo's own `Genre` text into the `genre` of ScummVM entries ScreenScraper didn't know
   (`scummvm_exo_meta.fill`), so a `genre` equal to the game's raw eXo `Genre` string (stripped) counts as no
   ScreenScraper genre. (Decided in review: otherwise the ScummVM games that most need genre tags would get none.)
3. Minus tags it already has (`tags.tags_of`) and tags declined for it (`tags.json` `declined`).

"Every version of a game" is satisfied by eXo itself tagging each zip; the DOS and ScummVM copies of one game each get
their own suggestions.

Collection picks: **every** user collection whose name matches an eXo series value (the user chose this over a fixed
list; today that is about 21 collections, e.g. Double Dragon, Star Trek, Marvel, Mario, Pinball, Wizardry, Mortal
Kombat). Matching, both sides: casefold, drop a trailing "series"/"universe"/"games"/"licensees"/"variants" word on the
eXo side, split into words on anything not a letter or digit, drop a trailing "s" from each word, join. This makes eXo's
"Ghost 'N Goblins series" match the collection "Ghosts'n Goblins". On a match, each game of that series in storage that
the collection doesn't hold yet is a suggestion "add to <collection>"; the user unchecks what doesn't belong (e.g. Mario
Teaches Typing). Declined collection picks are remembered so they aren't offered again, in the data folder:
`exo-declined.json` (`{collection id: [keys]}`, personal, written with `store.write_json`), since collections are
personal and `tags.json` `declined` holds only tag ids (my call).

### Review and saving

- Before the list, print per pack: games read, games in storage, suggestions by kind; then unknown series/genre values.
- One toggle list (as `tagsuggest.suggest_command`, `edit.toggle_games`, `tag_filter=False`), one row per (game,
  tag) and per (game, collection), all checked, sorted by tag/collection name then title, with a column naming the tag
  (emoji + name, "(new)" for a tag to be created) or "📚 <collection>".
- After the list, confirm "Add N tag(s) (creating M new tag(s)), add K game(s) to collections and turn down D?".
- Save: create the new tags used by accepted rows, then `tags.add_tags(accepted)`, `tags.decline(declined tag rows)`,
  then each changed collection through `collections.save_collection`, then the declined collection picks. Errors:
  `s3.ERRORS`/`ValueError` fail with a message, as in `tagsuggest`.
- `--dry-run` (via `common`) prints the summary and counts and writes nothing. No terminal and no `--yes`: refuse like
  `exo import`. `--yes` accepts every suggestion without the list.

### Rerunning

Nothing is cached. A rerun after eXo updates reads the new XML, suggests only what is neither present nor declined, and
lists values the mapping doesn't know; updating `exo-tags.json` is a repo change.

## Docs and tests

- README: the command in the Commands table and its description; CLAUDE.md: `exo-tags.json` under Repo data, `exo-
  declined.json` under Personal data, a line in Tags and collections.
- Tests (isolated, no real pack): a tiny fabricated LaunchBox XML zip per kind; key matching (case, missing games,
  ignored ROMs); series/genre mapping including `[]`, unknown values and `Playlist:`; genre only when no scraped genre;
  existing and declined tags left out; new tag created only when used and absent; collection name matching and declined
  picks; dry run writes nothing; the shape of `exo-tags.json` and that every id is in the fixture tags or `tags`.

## Left to the builder

- Exact names, emojis and descriptions of the new tags (in the PR for the user to check).
- The genre mapping's exact lists, within the rules above.
- Whether the LaunchBox parser stays in `scummvm_exo_meta` or moves to a small shared module.
- Module name for the command (e.g. `exo_tags.py`).
