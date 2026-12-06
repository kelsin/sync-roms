# PSP Add-ons Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Copy each picked PSP game's add-ons (storage `os/psp/<title>/<rel>`) into the card's `PSP/<rel>` on non-guest Android `esde` cards, never overwriting or removing a card file.

**Architecture:**
- A new module, `src/sync_roms/psp_addons.py`, turns the card's ROM keys into download jobs.
- `cli.py` handles them the same way as the 3DS SD data (`sd_jobs`): the same gate, the `guests.new_files` filter, the summary row, the dry-run JSON and `run_downloads`.

**Tech Stack:** Python 3.12+, unittest, uv.

**Spec:** `docs/superpowers/specs/2026-12-05-psp-addons-design.md`

## Global Constraints

- Storage layout: `os/psp/<title>/<rel>` is copied to `<card>/PSP/<rel>`.
- Match rule: a `psp/` ROM key's title is its file name up to the first ` (`, or the name without extension when it has no ` (`. A folder applies when the title equals `<title>` or starts with `<title> - `.
- Cards: only cards where `"PSP" in android.card_dirs(device_id, layout_name, guest)`, which means non-guest Android `esde` cards.
- Sync never overwrites a card file (`guests.new_files`) and never removes one. No card field records the files.
- Storage access goes through `inventory.files` only. Catch `s3.ERRORS`, warn with `ui.warn`, and copy nothing.
- Skip litter: keys ending in `/`, `.DS_Store`, `._*` files, and any path with a `__MACOSX` part.
- Run everything with `uv run`. Use Conventional Commits, and end each commit with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Ruling: the spec gave `jobs` a `complete` flag, but nothing prunes these files, so `jobs` returns only the job list.

## Review Focus

1. A title that shares only a prefix with a folder, like `Queen's Blade - Spiral Chaos` against folder `Queen's Gate - Spiral Chaos`, or `God Eater 2` against `God Eater Burst`, must not match. Tested in Task 1.
2. Several ROMs of one game (translations, `[i]` copies) must give each add-on file once, not once per ROM. Tested in Task 1.
3. A PSP ROM in a subfolder (`psp/Sub/Game (Japan).chd`) matches by its file name, not its path. Tested in Task 1.
4. An add-on file the card already has, which may be a save PPSSPP wrote, is never downloaded again. Tested in Task 2.
5. Guest cards, non-Android `esde` cards (`windows-pc`) and other layouts get nothing, and no `PSP add-ons` row is shown. Tested in Task 2.

---

### Task 1: `psp_addons.jobs`

**Files:**
- Create: `src/sync_roms/psp_addons.py`
- Test: `tests/test_psp_addons.py` (the first import is `import helpers  # noqa: F401  (isolate first)`)

**Interfaces:**
- Produces: `PREFIX = "os/psp/"` and `jobs(game_keys, card_base) -> list[tuple[str, str, int | None]]`. These are download jobs `(key, path, size)`, built with `downloads.add_job(out, key, os.path.join(card_base, "PSP"), rel, size)` in sorted key order. Each key appears at most once.

- [ ] **Step 1: Write the failing tests.**
  - Patch `inventory.files` with `lambda prefix, sizes=True: {k: v for k, v in listing.items() if k.startswith(prefix)}`.
  - Use this listing:
    ```python
    {"os/psp/": 0,
     "os/psp/Idolmaster SP, The/GAME/NPXP00100/a.edat": 3,
     "os/psp/God Eater Burst/GAME/NPJH50352/b.sprx": 4,
     "os/psp/Queen's Gate - Spiral Chaos/TEXTURES/ULJS00377/c.png": 5,
     "os/psp/Queen's Gate - Spiral Chaos/.DS_Store": 1,
     "os/psp/Queen's Gate - Spiral Chaos/TEXTURES/._c.png": 1,
     "os/psp/God Eater Burst/__MACOSX/GAME/x": 1}
    ```
  - Each test calls `psp_addons.jobs(keys, "/card")`. "Job for X" below means `(key, os.path.join("/card", "PSP", <rel>), size)`.

  | Test | Keys | Assert |
  |---|---|---|
  | `test_exact_title_matches` | `["psp/God Eater Burst (Japan) [T-En by Yamato Nagasaki v4].chd"]` | `==` the single job for `b.sprx` at `PSP/GAME/NPJH50352/b.sprx`, size 4 |
  | `test_subtitle_matches_the_folder` | `["psp/Idolmaster SP, The - Missing Moon (Japan, Asia) [T-En by TLWiki v0.41] [i].chd"]` | `==` the job for `a.edat` |
  | `test_shared_prefix_does_not_match` | `["psp/Queen's Blade - Spiral Chaos (Japan).chd", "psp/God Eater 2 (Japan).chd"]` | `== []` |
  | `test_several_roms_of_a_folder_give_each_file_once` | the three Idolmaster SP games (Missing Moon, Perfect Sun, Wandering Star) | `==` one job for `a.edat` |
  | `test_subfolder_rom_matches_by_file_name` | `["psp/Sub/God Eater Burst (Japan).chd"]` | one job for `b.sprx` |
  | `test_litter_is_skipped` | `["psp/Queen's Gate - Spiral Chaos (Japan) [T-En by leecherboy v1.3.2].chd", "psp/God Eater Burst (Japan).chd"]` | the keys returned are exactly `c.png` and `b.sprx` |
  | `test_non_psp_keys_list_nothing` | `["gba/God Eater Burst (Japan).gba"]` | `== []`, and the `inventory.files` mock was never called |
  | `test_listing_error_warns_and_returns_nothing` | `inventory.files` raises `OSError("share gone")`; one psp key | `== []`, `sync_roms.ui.warn` called |

- [ ] **Step 2: Run the tests and see them fail.** Run `uv run python -m unittest tests.test_psp_addons -v`. Expected: an ImportError on `psp_addons`.
- [ ] **Step 3: Write `psp_addons.py`.**
  - Its docstring names the layout and the never-overwritten, never-removed rule.
  - `jobs` returns `[]` with no listing when no key starts with `psp/`.
  - Each title is the basename split at the first ` (`, else `os.path.splitext(basename)[0]`.
  - Folder names are the first path part after `PREFIX`.
  - Skip any key whose basename is `.DS_Store` or starts with `._`, or whose path parts include `__MACOSX`.
- [ ] **Step 4: Run the tests and see them pass.** Run the same command. Expected: 8 tests OK.
- [ ] **Step 5: Commit** `feat(psp): list psp add-ons for a card's games`.

### Task 2: Sync wiring and docs

**Files:**
- Modify: `src/sync_roms/cli.py`, next to each `sd_jobs` and `sd_todo` use, around lines 1829, 1869, 1986, 2003, 2239, 2371, 2402 and 2493.
- Modify: `CLAUDE.md`. Add an `os/psp/` storage table row after `os/3ds/`, add `PSP add-ons (`os/psp/`, own row)` to the `os/` row's list, and add a "What sync puts on a card" bullet after the 3DS one.
- Modify: `wiki/Layouts.md`. Add a **PSP add-ons** bullet after the 3DS bullet on line 39.
- Test: `tests/test_cli_sync.py`, a new helper and tests next to `azahar_sync`, around line 715.

**Interfaces:**
- Consumes `psp_addons.jobs(game_keys, card_base)` from Task 1.
- Produces these names in `cli.py`:
  - `psp_dir = os.path.join(base, "PSP")`
  - `psp_jobs`
  - `psp_todo = guests.new_files(downloads.plan_downloads(psp_jobs))`
  - summary row `("💾", "PSP add-ons", psp_todo, psp_jobs, False)`, placed after the 3DS SD row
  - dry-run JSON kind `"psp_addon"`
  - `downloads.run_downloads(psp_todo, "PSP add-ons", "💾", psp_dir, failures)`, run only when `psp_jobs` is non-empty
  - `psp_todo` added to every `todo_all` and `got` sum that holds `sd_todo`

- [ ] **Step 1: Write the failing tests.**
  - Add a helper, `psp_sync(layout="esde", device_id="rp5", prepare=None, dry_run=False, args=())`, modelled on `azahar_sync`:
    - the system is `{"name": "Sony PSP", "bucket": "psp", "folders": {layout: "psp"}, ...}` with game `psp/Game (Japan).chd`
    - the device's systems are `["psp"]`
    - `list_sizes` returns `{"psp/Game (Japan).chd": 5}` for prefix `psp/`
    - `cli.psp_addons.jobs` is patched to record its keys and return `[("os/psp/Game/GAME/X/a.bin", os.path.join(base, "PSP", "GAME", "X", "a.bin"), 3)]` when the game is among them
  - Add these tests:

    | Test | Assert |
    |---|---|
    | `test_psp_addons_are_copied_on_android_esde_cards` | `got["PSP add-ons"] == [("os/psp/Game/GAME/X/a.bin", os.path.join("PSP", "GAME", "X", "a.bin"))]` and `"💾 PSP add-ons:"` is in the output |
    | `test_psp_addons_skip_guest_and_non_android_cards` | subtests for `("onion","rp5",())`, `("esde","windows-pc",())`, `("esde","rp5",("--guest",))`: nothing copied, `jobs` never called, and `"PSP add-ons"` not in the output |
    | `test_psp_addons_never_overwrite_a_card_file` | with `prepare` touching `PSP/GAME/X/a.bin`: `got["PSP add-ons"] == []` |
    | `test_psp_dry_run_lists_addons_in_json` | `--json` dry run: the plan's downloads include `{"kind": "psp_addon", "key": "os/psp/Game/GAME/X/a.bin", ...}` |

  - Default to `rp5`, as `azahar_sync` does. The helper's own device dict lists `psp`.
- [ ] **Step 2: Run the tests and see them fail.** Run `uv run python -m unittest tests.test_cli_sync -k psp -v`. Expected: an AttributeError on `cli.psp_addons`, or empty results.
- [ ] **Step 3: Wire `psp_addons` into `cli.py`.**
  - Import it with the other modules.
  - Build `psp_jobs` right after the azahar block: `downloads.with_sizes(psp_addons.jobs([k for k, _, _ in rom_jobs], base))` when `"PSP" in android.card_dirs(...)`, the same call the azahar block uses, else `[]`.
  - Add the uses listed under Interfaces.
- [ ] **Step 4: Update the docs.**
  - CLAUDE.md storage row: `` | `os/psp/` | `<title>/<path>`: a PSP game's add-ons (DLC in `GAME/<id>/`, texture packs in `TEXTURES/<id>/`, quest packs in `SAVEDATA/<id>/`), for PPSSPP's memory stick; `<title>` is the ROM name before ` (`, and a folder also serves titles starting `<title> - ` | by hand | ``
  - CLAUDE.md bullet: non-guest Android `esde` cards (`"PSP"` in `android.card_dirs`) get, for each `psp` game they sync (`psp_addons.py`), the files of `os/psp/<title>/` in `PSP/<path>`, only where the card has no file there. Sync never overwrites or removes them, since PPSSPP writes there.
  - Wiki bullet: the same, in the page's wording.
- [ ] **Step 5: Run the full test suite.** Run `uv run python tools/run_tests.py`. Expected: all pass, `tests/test_wiki.py` included.
- [ ] **Step 6: Commit** `feat(psp): copy psp add-ons to android cards`.
