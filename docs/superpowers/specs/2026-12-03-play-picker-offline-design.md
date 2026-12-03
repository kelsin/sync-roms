# `sync-roms play`: a filterable picker with tags, sizes and reset, and offline play

## Intent

The `play` picker should be where the local library is managed, not just where a game is started. The user wants to
see which games are already copied to this computer and how big games are (to know what a copy costs), narrow the
list like every other sync-roms games list (by system and by tag), and reset a game (delete its local copy and saves)
from the list. Once a game is copied, playing it must not need storage: the files a launch needs are copied with the
game, and the picker falls back to the local library when storage can't be reached.

## Goals

- The picker looks and behaves like the other games lists: Name, System, Year columns (`gamecols.GameColumns`), the
  Tags column, the highlighted game's tag line (`tag_info`), the shared tag filter (`tagui.FILTER`), `c` clearing the
  filters and the `/` search.
- `s` opens a filter menu (decided) with three entries: **System** (pick one system, or all), **Tags** (the shared
  tag filter's own picker, `tagui.FILTER.pick`) and **Local only** (on/off). The filter line shows what is on.
- `R` resets the highlighted game after a confirmation (default No); the list stays open and its row updates.
- `i` installs the highlighted game (copies and unpacks it and writes its launch files) without launching it
  (added by the user).
- `e` opens an installed `dos`/`windows3x` game's local `play.conf` in an editor (added by the user).
- A Size column: 📦 the storage size of a game not copied yet, 💾 the installed size of one that is (see Columns).
- Local only: show only the games unpacked in `<data dir>/play/`. When storage can't be read the picker opens with
  only those, Local only on, and a note that storage can't be reached.
- After the first copy a game launches with storage unreachable.

## Non-goals / anti-goals

- No new command or mode flag; `play check` and `play reset SYSTEM GAME` stay as they are.
- Nothing is written to storage (saves included), except tag edits made with `t` (the same shared `tags.json`
  writes every other list makes).
- A local copy is never refreshed behind the user's back: a changed zip, DOSBox config or ScummVM id in storage is
  picked up only by a reset.
- No multi-select or bulk reset.

## Approaches

1. **Rework `play_picker.py` onto the shared games-list pieces (chosen).** `gamecols` for Name/System/Year and
   sorting, `tagui` for the Tags column, tag line, tag filter and `t`, `picker.filter_list` hotkeys for `s`, `R`,
   `c`. The picker then matches the other lists and gets their fixes.
2. A separate picker with its own columns and filters: rejected, it drifts from the other lists.

Key layout (decided by the user): option (a), `s` opens one filter menu, rather than (b) `s` system / `S` tags /
`l` local as separate keys, because elsewhere `s` is the tag filter and a menu keeps `s` meaning "narrow the list".

Offline launch (decided by the user, folded into this design): copy what a launch reads from storage into the
game's local folder at unpack time, rather than only making the local list show and reset games.

## Design

### Offline launch (`play_unpack.py`, `play_launch.py`, `play_library.py`)

What a launch reads from storage today, and where it moves:

| System | Read at launch today | After |
|---|---|---|
| `dos`, `windows3x` | `shared.read(game.conf)` (the eXo DOSBox conf), turned into `play.conf` on every launch | `play.conf` is written once, when the game is installed (by `i` or by a launch; for a game unpacked before this change, on its first launch or `i` with storage reachable) and never rewritten, so hand edits (`e`) stay until a reset; a launch uses it when it exists and never reads the conf from storage |
| `scummvm` | `games.json` for the game's `engine:gameid` | the id is stored in `play.json` (`"scummvm_id"`) at install (as above); a launch reads it from there |
| `apple2gs` | `BIOS/apple2gs.zip` size compared with `play/mame-roms/apple2gs.zip` on every launch | still compared (and recopied when it differs) while storage is reachable; when it isn't, the local copy is used as it is (builder's-check call: otherwise a fixed BIOS in storage would never arrive, since reset never touches the shared `mame-roms/`) |
| `if`, `dreamm` | nothing | unchanged |

`ensure` already treats an unreadable storage tag as "no change"; it stays that way. A game unpacked before this
change and missing its local files, launched with storage unreachable, fails with a message saying it needs one
launch with storage reachable (or a reset).

`play.json` keeps `tag`, `count`, `played` and gains `scummvm_id` (scummvm only) and `title` (the title shown when it
was unpacked, so the offline list shows the scraped name instead of the zip stem). Both are written by the unpack
and back-filled by a launch with storage reachable.

### Building the list

- Storage reachable: `play_games.listing()` as today, plus a row for each local game no longer in storage (so it
  can still be reset; launching it works when its local files are complete).
- "Storage unreachable" is decided before listing, not from a listing error, because with a storage cache
  `inventory.files` answers from the cache without touching storage: for folder storage, `s3.root_problem()` is not
  None (the folder is missing or an unmounted share); for a bucket, any `s3.ERRORS` from the listing or from
  `games.json`. With storage reachable and a cache present the cached rows are used as today. (Builder's-check
  call.)
- Storage unreachable: rows from `play_library.local()` only, Local only forced on
  (the menu says it can't be turned off), and the filter line says `storage unreachable: local games only`.
  Titles come from `play.json`'s `title`, else the folder name. No tags, years or storage sizes (tags come only from
  storage; the Tags column is empty, and the `s` menu's Tags entry and `t` say storage can't be reached).
- A local game is matched to its storage row by `(system, stem)`; its key is `FOLDERS[system] + stem + ".zip"`
  (`play_games.FOLDERS`), which is also how an offline row gets the `Game` it launches with (`conf` set when
  `play.conf` exists).

### Columns

Name · System · Year (`gamecols`) · Size · status (✓ played and unchanged, ⟳ zip changed since, or the
blocked reason in red, as today) · Tags.

- **Size** (one column, decided by the user): a game not copied to this computer shows 📦 and its storage size, the
  zip plus the other files a copy takes from storage (the DOSBox conf for `dos`/`windows3x`), read from the listing;
  an unpacked game shows 💾 and its folder's size on disk (`play_library.local()`), the uncompressed installed size.
  Nothing opens a zip for this and there is no background worker. The listing is read with sizes (free from the
  storage cache; a stat per file without one). Unknown shows `—`. Sortable, descending first.
- Sizes use the same formatting as the card editor's Size column.

### Keys

- `Enter` plays (as today; a blocked row does nothing).
- `s` opens the filter menu: `System: <all|name>` (Enter opens a list of the systems with games in the current rows,
  plus "All systems"), `Tags: <summary>` (Enter opens `tagui.FILTER.pick` over the rows' keys), `Local only: on|off`
  (Enter toggles). Esc goes back to the games.
- `c` clears the system, the tag filter, Local only (unless forced) and the `/` search (`tagui.handle_key`).
- `t` edits the highlighted game's tags (`tagui.tag_key`), storage reachable only. `if` and `dreamm` rows have no
  tags: their keys are under `os/exo/`, not `<system>/<file>`, so a `tags.json` record for one would fail
  `sync-roms check`. Their Tags cell is empty, `t` on them says they can't be tagged, and a required tag hides them.
  (Builder's-check call.)
- `R` resets the highlighted game: only on a row that has a local copy (else a note "not copied to this computer");
  asks `Delete the local copy and saves of <title>?` (default No), then `play_library.reset`. The list stays open,
  the row loses ✓ and its Size goes back to 📦 storage size; with Local only on, the row leaves the list.
- `i` installs: a blocked row gets its reason; an installed one gets any missing launch files written (a game
  unpacked before this change gets its `play.conf`) and a note that it is installed; otherwise the game is probed, unpacked
  (`play_unpack.ensure`, with its space check and messages) and its launch files written, exactly what a launch
  does before running the emulator, which isn't needed. Offline it says installing needs storage. The list reopens
  on the row, now 💾.
- `e` edits the config: only on an installed `dos`/`windows3x` row with a `play.conf` (else a note: "no config to
  edit" for other systems, "install it first (i)" when not installed). Opens `play.conf` in `$VISUAL`, else
  `$EDITOR` (split with `shlex`, run in the terminal, the list suspended until it exits), else the system's text
  editor (`open -t` on macOS, `notepad` on Windows, `xdg-open` elsewhere). Storage's conf is never edited.
- `?` lists these keys; the hint line names them: `Enter play · i install · e edit config · s filter · R reset · t tags · c clear · / search`.

### Unchanged

`play check`, `play reset SYSTEM GAME`, `play SYSTEM QUERY` with one match (launches without the picker), the non-tty
behaviour (prints matches). The non-tty and `play SYSTEM QUERY` paths fall back to the local library the same way when
storage can't be read.

## Left to the builder

- How the `s` menu is drawn (a small `filter_list` of three rows is fine).
- Test layout: extend `tests/test_play_picker.py`, `test_play_launch.py`, `test_play_unpack.py`,
  `test_play_library.py`; the help text in `cli.TOPICS` and `wiki/` pages mentioning the picker are updated to
  match (`tests/test_play_docs.py`).
