# config apply: show every step and its result

## Why

`config apply` prints only what it changed. A step with nothing to do prints nothing, and a failure is one `⚠️` line in the scroll plus exit code 1. The user wants to see every step it tried and whether each changed something, had nothing to do, was skipped or failed.

## Goals

- Every step of `config apply` (spruce, Knulli, EmuDeck, Android; real runs and dry runs) prints a header as it starts and one result line when it ends.
- A summary table at the end lists every step and its result, then a totals line.
- Results: ✅ changed (a count when known; `would change` in a dry run), · already set (a count when known, else "nothing to do"), ⏭ skipped (with the reason), ❌ failed (with the reason).

## Non-goals

- No live, redrawn checklist: steps ask questions and wait (`ui.confirm`, `android.wait_for`), which a redraw would break.
- A real run doesn't list the settings that were already set; the step's result line counts them ("· 12 already set"). Dry runs keep listing every setting.
- Sync's own output doesn't change, even where it calls the same installers.

## Approaches

1. **Step headers + result lines + end summary (picked).** Works with prompts, keeps each step's own output under its header, and the summary puts failures where they can't be missed.
2. Summary table only: smaller change, but a long Android run's output still can't be tied to a step while it scrolls.
3. Live redrawn checklist: rejected, it fights the interactive prompts.

## Design

- New module `report.py`, a process-wide current step (like `tagui.FILTER`) so deep functions record results without new parameters:
  - `report.start()` begins a run; `with report.step(title):` prints the header, collects, prints the result line, adds the row; `report.summary()` prints the table and totals.
  - Inside a step: `report.changed(n=1)`, `report.unchanged(n=1)`, `report.skipped(reason)`, `report.failed(reason)`. Each is a no-op outside a step, so sync, which shares the installers, is unaffected.
  - The result is failed > changed > skipped > unchanged. A step that recorded nothing is "nothing to do".
  - An exception in a step marks it failed and propagates (adb errors still stop the run).
  - The wrapper also marks a step failed when the code it wraps returns a failure count above 0 or grows the `failed` list. The reason comes from the step's own `ui.warn` text, captured while the step runs, else "failed".
- `applied.show` reports its entries' changed and unchanged counts to the current step, so steps using it need no other change.
- Steps that print their own lines (WiFi, hotkeys, RetroArch configs, DOSBox Pure, APKs, Obtainium, mDNS, Quests, PS2, N64, emulators, Syncthing, Quests history, release refresh) call `report.*` where they decide what happened. The dim "isn't installed" and "open it once" messages become `report.skipped(...)`.
- `settings_apply.py`, `android_settings.apply` and `steamos_settings.apply` wrap each step in `report.step`, then call `report.summary()` before they return. The exit code is unchanged.

## Left to the builder

The exact step titles and how many steps there are. Column layout of the summary (use `ui.table`). Where in each module a skip or change is recorded.
