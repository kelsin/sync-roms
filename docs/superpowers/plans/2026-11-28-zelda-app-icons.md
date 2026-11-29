# Zelda app icons Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development.

**Goal:** Zelda-style 70x70 icons for the 34 apps Pixel draws, shipped in every Zelda variant.
**Architecture:** `tools/gen_zelda_apps.py` reuses `gen_zelda_icons.py`'s shapes (`Art`, `circ`, `rr`, `rpoly`, ...), swirl card, glow and palette quantizing, drawn at 70x70 without title; drawings live in `tools/zelda_apps/*.py` as `DRAWINGS = {app: draw(a)}` like `tools/zelda_systems`. PNGs go to `src/sync_roms/data/themes/zelda/apps/<name>.png`; `zelda.build` copies them to `icons/app/` and every variant's `options/`.
**Spec:** docs/superpowers/specs/2026-11-28-zelda-app-icons-design.md

## Global Constraints
- App names = keys of `pixel.app_icons.ICONS` minus `icons/app/` and `.png` (case kept, e.g. `SSH`): ssh backup bootlogo cheevos emufresh ereader expertappswitch file firmwareupdate fnkey gallery gamelist iconfresh led menuswitch moonlight pico8 portmaster ppsspp random recents restore retroarch retroexpert rtc scraper songo sftpgo syncthing themegallery updater usb zitch.
- 70x70 PNG, 128-colour palette (`z.palette_image`), gold glowing line art on the swirl card with cream frame, no text.
- Follow CLAUDE.md "Theme art" rules (no wobble, closed shapes, line ends land on strokes, 5-unit spacing, subject drawn as the app is, one picture per meaning), and the `uv`-only rules. Must run on Python 3.12.
- Look at the result: enlarge a contact sheet before finishing each batch.

## Review Focus
- An app missing from the base theme (cheevos, gallery, moonlight, ppsspp, songo, zitch): `icons/app/` still gets its PNG.
- Base without `icons/app/` at all: folder is created.
- An app drawn but not in Pixel's list, or vice versa: test fails.
- Outline variant carries the app icons too.
- Rebuild is idempotent (custom-themes.json hashes unchanged).

### Task 1: Generator, wiring, tests
**Files:** Create `tools/gen_zelda_apps.py`, `tools/zelda_apps/__init__.py` (`DRAWINGS` merged from batch modules, may be empty initially), `tests/test_zelda_apps.py`; Modify `src/sync_roms/custom_themes/zelda.py`.
**Interfaces:** Produces `gen_zelda_apps.render(name, look="n") -> PIL RGBA 70x70`; `gen_zelda_apps.APPS` (tuple of the names above); `zelda.APPS` (same tuple, defined in zelda.py, imported by the tool); CLI `uv run python tools/gen_zelda_apps.py [--sheet] [name ...]` writing `data/themes/zelda/apps/<name>.png` and, with `--sheet`, a contact sheet (1x and 2x) in the cache printing its path. Batch modules `tools/zelda_apps/batch_a.py`, `batch_b.py`, `batch_c.py` each export `DRAWINGS`.
- [ ] Test (`tests/test_zelda_apps.py`, imports `isolate` first): `zelda.APPS` equals the names from `app_icons.ICONS`; every name has a `data/themes/zelda/apps/<name>.png` of size (70, 70) with non-empty alpha bbox; `zelda.build` on a fake base (reuse the helpers of `tests/test_zelda.py`) puts every app in `icons/app/` and in every variant's `options/variants/<id>/icons/app/`, including a base with no `icons/app/`.
- [ ] Run it, expect FAIL.
- [ ] Implement the tool (scale drawings 0.5 into 70x70, thinner lines, same look "n"/"s" handling, only "n" is written) and `zelda.APPS` plus the copy in `build` (before `_write_options`) and `_write_options` (every variant gets the apps; extend `sources` so both icon sets include them).
- [ ] Draw `ssh` in batch_a as the first app to prove the pipeline; generate it.
- [ ] Commit. (The data-file test passes fully only after tasks 2-4; mark the data-presence test skipped-until-complete is NOT allowed: write it now, it stays red until Task 4, the task 2-4 commits are fine with it red.)

### Tasks 2, 3, 4: Draw the apps (one file each, three batches)
Batch A (`batch_a.py`): ssh backup bootlogo cheevos emufresh ereader expertappswitch file firmwareupdate fnkey gallery.
Batch B (`batch_b.py`): gamelist iconfresh led menuswitch moonlight pico8 portmaster ppsspp random recents restore.
Batch C (`batch_c.py`): retroarch retroexpert rtc scraper songo sftpgo syncthing themegallery updater usb zitch.
For each: `draw(a)` with `a.out(...)`/`a.det(...)` shapes, a Zelda-flavoured motif of the app (e.g. Sheikah-slate scraper, Triforce themegallery, hourglass rtc, Master Sword updater), generated with the CLI, contact sheet inspected at 1x and 2x, fixed until clean. Commit per batch.

### Task 5: Docs and final check
Add a CLAUDE.md `themes/zelda/apps/` entry (data-files list) and a mention in the Zelda custom-themes paragraph; run `uv run python tools/run_tests.py`; inspect the full 34-icon sheet; commit.
