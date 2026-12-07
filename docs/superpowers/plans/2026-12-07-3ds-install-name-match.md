# 3DS Install Name Matching Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `azahar.jobs` also gives a card the top-level install CIAs whose file name matches one of its 3DS games by title and region, so DLC shared by several games (Fire Emblem If's) syncs.

**Architecture:** One change in `src/sync_roms/azahar.py` `jobs`: a CIA is taken when its title ID's last 8 digits are wanted (as today) or when its name matches a game's. Tests in `tests/test_azahar.py`. Docs in CLAUDE.md and `wiki/Layouts.md`.

**Tech Stack:** Python 3.12+, unittest, uv.

**Spec:** `docs/superpowers/specs/2026-12-07-3ds-install-name-match-design.md`

## Global Constraints

- Title: a file name's part before the first ` (` (for a name without ` (`, the name without its extension).
- Region: the text inside the first parenthesized part after the title (`Japan` in `Fire Emblem If (Japan) (DLC) [T-En by Team If v4.3].cia`); None when there is none.
- A CIA name-matches a game when `region(cia) == region(game)` and (`title(game) == title(cia)` or `title(game).startswith(title(cia) + " - ")`). Names are file basenames (a game in a subfolder matches by its file name).
- Title ID matching, SD data matching (title ID only), nested-CIA exclusion, the `complete` flag and `prune` stay as they are.
- Each CIA appears at most once in the install jobs, in sorted key order.
- Run everything with `uv run`. Conventional Commits, each commit ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. `Fire Emblem If (Japan) (DLC) [...].cia` reaches `Fire Emblem If - Anya Oukoku (Japan) [T-En ...].3ds` although the title IDs differ.
2. A shared prefix without ` - ` doesn't match: `Puyo Puyo (Japan) (Update).cia` must not go to `Puyo Puyo Tetris (Japan).3ds`.
3. Another region doesn't match: `Fire Emblem If (Europe) (DLC).cia` must not go to a `(Japan)` game.
4. A game whose title ID can't be read (or whose title ID matches nothing) still gets its name-matched CIA; today's early return when no title ID is wanted must not skip the CIA listing.
5. A CIA that matches by both title ID and name is listed once.

---

### Task 1: Name matching in `azahar.jobs`, with docs

**Files:**
- Modify: `src/sync_roms/azahar.py` (`jobs`, module docstring; small private helpers allowed)
- Test: `tests/test_azahar.py` (class `Jobs`)
- Modify: `CLAUDE.md` (the "What sync puts on a card" bullet starting "Non-guest Android `esde` cards (`\"3DS\"` in `android.card_dirs`)"), `wiki/Layouts.md` (the **3DS installs and SD data** bullet)

**Interfaces:**
- `azahar.jobs(game_keys, card_base) -> (install_jobs, sd_jobs, complete)` keeps its signature and return shape.

- [ ] **Step 1: Write the failing tests** in `Jobs`. Add to `self.data` in each test as needed (e.g. `self.data[k] = ...; self.listing[k] = len(...)`), with the game header `ncsd(0x000400000012DC00)` and the DLC `cia(0x0004008C0017B700)`:

  | Test | Setup | Assert |
  |---|---|---|
  | `test_name_matches_a_shared_dlc` | game `3ds/Fire Emblem If - Anya Oukoku (Japan) [T-En by Team If v4.3].3ds`, CIA `os/3ds/install/Fire Emblem If (Japan) (DLC) [T-En by Team If v4.3].cia` | the CIA's job is in `install`; `complete` is True |
  | `test_name_match_needs_the_subtitle_separator` | game `3ds/Puyo Puyo Tetris (Japan).3ds` (TID unmatched), CIA `os/3ds/install/Puyo Puyo (Japan) (Update).cia` (another TID) | CIA not in `install` |
  | `test_name_match_needs_the_same_region` | the FE If game above, CIA `os/3ds/install/Fire Emblem If (Europe) (DLC).cia` | CIA not in `install` |
  | `test_name_match_works_when_the_game_title_id_cant_be_read` | the FE If game's data is `b"junk"` (title ID None) | the FE If DLC is in `install` |
  | `test_a_cia_matching_by_id_and_name_is_listed_once` | game `3ds/Game (Japan).3ds` = `ncsd(GAME)`, CIA `os/3ds/install/Game (Japan) (Update).cia` = `cia(0x0004000E00197100)` | that key appears exactly once in `install` |

  Exact-title matching (`Game (Japan)` vs `Game (Japan) (Update)`) is covered by the last test's name half.

- [ ] **Step 2: Run them and see them fail.** `uv run python -m unittest discover -s tests -p test_azahar.py -v`. Expected: the match tests fail (CIA missing), the negative ones may pass.
- [ ] **Step 3: Implement.** In `jobs`: collect the games' (title, region) pairs from the basenames; drop the `if not wanted: return` early return (keep reading CIAs when only names could match); take a CIA when its title-ID tail is in `wanted` or its (title, region) name-matches any game's per Global Constraints. SD matching unchanged. Update the docstring: files belong to a game by title ID, and install CIAs also by name.
- [ ] **Step 4: Run the tests and see them pass.** Same command; all `test_azahar` tests OK.
- [ ] **Step 5: Docs.** CLAUDE.md bullet: after "whose title ID's last 8 hex digits match the game's (read from the headers, cached in `cache/3ds-titles.json`)" add "or whose file name has the game's title (before ` (`), or the start of it followed by ` - `, and the same region (the first parenthesized part), for DLC shared by several games such as Fire Emblem If's". Wiki bullet: replace "with the same title ID" with "with the same title ID, or the same title and region (`Fire Emblem If (Japan) (DLC)` goes with each `Fire Emblem If - … (Japan)` game, whose DLC is shared)", and keep "Title IDs match on their last 8 hex digits."
- [ ] **Step 6: Full suite.** `uv run python tools/run_tests.py`. Expected: all pass.
- [ ] **Step 7: Commit** `feat(3ds): match install cias to games by name too`.
