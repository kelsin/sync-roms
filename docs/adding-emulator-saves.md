# Adding an emulator saves module

1. Set its data folder on the SD card (so adb can reach it; adb sees `/storage/<volume>/` and
   `<data>`, not private app storage).
2. On a device, make a save and a state in a game.
3. Read them over adb (`adb shell find`, `adb pull`) and note the folders, file names and where the game's id and title
   are.
4. Add `src/sync_roms/saves_emulators/<name>.py` with `ID`, `NAME`, `PACKAGE`, `SYSTEMS`, `root(volume)`, `PULL`,
   `scan(local_root)` (a `Found` per game) and `place(rel, found_ids, local_root)` (where a stashed path goes on the
   target), and list it in `EMULATORS` in `saves_emulators/__init__.py`. If its ids need a ROM match, add it to
   `saves_match.py` (and `rom_ids.py` for a header id, `serials.py` for a serial list).
5. Add a test in `tests/test_saves_emulators.py` using real files from the device (small ones; made-up stand-ins for
   large states), and add the emulator to `wiki/Emulator-saves.md` and `wiki/Saves.md`.
