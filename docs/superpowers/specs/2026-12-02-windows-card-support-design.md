# Windows card support: design

## Intent
Windows users who only edit and sync SD cards should be able to name a card, sync it, and eject it safely, as macOS users do. `upload`, `prepare`, `tools/`, `format` and `flash` stay out of scope (`format` and `flash` stay macOS only).

## Goals
- Card lookup by name works on Windows (by volume label) and Linux, not only `/Volumes/<name>`.
- `unmount` and the post-sync eject work on Windows without admin rights.
- `mount` on Windows says to re-insert the card.

## Non-goals / anti-goals
- No admin elevation, no raw disk writes, no formatting.
- No change to macOS behaviour.
- No new dependencies.

## Approaches
- **A. PowerShell JSON + Shell "Eject" verb (chosen).** No dependencies; ~1s startup per call; testable with fixture JSON.
- B. `ctypes` Win32 (`DeviceIoControl`). Faster, more code, harder to test off Windows. Rejected unless label lookup needs it.

## Design
1. `src/sync_roms/winvol.py` (new): `volumes()` runs `Get-Volume`/`Get-Disk` through `powershell -NoProfile` and parses JSON into the existing `flash.Disk` shape (id, size, name, volumes, mounts); only removable/USB/SD volumes, never the system drive or the drive holding `runtime.ROOT`. `folder_for_label(name)` returns the drive root. `eject(path)` uses `Shell.Application` `InvokeVerb("Eject")`, flushing first.
2. `store.card_folder(name)` replaces the hardcoded `/Volumes/<name>` in `settings_apply._mounted`, `saves.py`, `commands.py` (`config import`): macOS `/Volumes`, Windows `winvol.folder_for_label`, Linux `/media/$USER`, `/run/media/$USER`, `/mnt`. A name that is an existing folder or contains a separator is still used as given. Prompt and help text examples gain Windows (`D:\`, `\\nas\roms`) forms.
3. `clean.card_disk` / `clean.eject`: Windows branch (removable check, eject, same messages). The `._` cleanup stays macOS only; the `.metadata_never_index` marker is unchanged.
4. `unmount.run`: on Windows list `winvol.volumes()` instead of `flash.external_disks`, tidy and eject the same way. `mount.run`: on Windows print "re-insert the card" and return 0. `format` and `flash` keep their macOS-only message, pointing Windows users to Raspberry Pi Imager or balenaEtcher.
5. Tests: fixture-based tests for the PowerShell JSON parsing, `card_folder` on each platform (platform patched), `unmount`/`eject` Windows paths with `subprocess` mocked; add a `windows-latest` CI job running the sync/cards/editor tests with the macOS-only ones skipped. Wiki Commands/Cards pages and the `tests/test_wiki.py` tables updated where they mention macOS only.

## Left to the builder
PowerShell command and JSON field details; exact messages; which existing tests need a Windows skip.
