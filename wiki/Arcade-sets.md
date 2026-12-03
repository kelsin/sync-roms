# Arcade sets

Three storage folders hold arcade ROMs, each a different romset for a different libretro core:

| Folder | Set | Core |
|---|---|---|
| `mame` | MAME 2003-Plus | `mame2003_plus` |
| `arcade` | MAME 0.139 | `mame2010` |
| `fbneo` | FBNeo | `fbneo` |

ROMs from different sets aren't interchangeable: a game zipped for one set usually fails to load, or loads wrongly, in another set's core. Upload each ROM to the folder of the set it was built for.

BIOS zips need the same care. Several share a name across sets (`neogeo.zip`, `pgm.zip`, ...) but differ in content, so each set has its own folder: `BIOS/mame/`, `BIOS/arcade/` and `BIOS/fbneo/`. Sync copies the right ones into each system's ROM folder, where the core looks for them.

Sync prints a note about the set and core for each of these systems it syncs.

`tools/arcade_sets.py plan` lists, from each set's DAT, the real games and the BIOS zips the folders lack, and the files to clean (see [the repo](https://github.com/kelsin/sync-roms/blob/main/tools/arcade_sets.py)), reading the DATs kept in storage (see [DAT files](DAT-files)). To upload, see [Uploading ROMs](Uploading-ROMs).
