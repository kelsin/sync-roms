# RetroArch overlays by resolution

## Intent

Put the overlays of [germantacos/overlays](https://github.com/germantacos/overlays) (MIT, by "tobographic") in storage and copy the ones that fit each card onto it, where its RetroArch finds them. The user then picks one in RetroArch's Quick Menu > On-Screen Overlay. The device's own hand-made RetroArch bezels (today only the MagicX Zero40's, in `os/bezels/magicx-zero40/retroarch/`) move to the same format, so there is one place and one code path for RetroArch overlays.

## Goals

- Storage holds RetroArch overlays as `os/overlays/<W>x<H>/<pack>/<system>/<file>`.
- A repeatable script fills the `germantacos` pack from the upstream repo.
- Sync copies, for `spruce` and `esde` cards, the overlays whose resolution fits the card's device and whose system the card syncs.
- `config apply` on Android keeps pointing RetroArch's overlay folder at the card's overlays.

## Non-goals

- Turning an overlay on for any system or core (no `input_overlay` written anywhere). The user chose "available only".
- Other layouts (`onion`, `knulli`, `muos`, `nextui`, `rocknix`, `allium`, `emudeck`): their overlay paths aren't verified.
- Non-RetroArch backgrounds: `os/bezels/<device id>/<emulator>/` (SeedlessDS's `nds.png`) stays as it is, with `bezels.py`.
- Guest cards and Full cards (no device) get no overlays.

## Anti-goals

- Never touch spruceOS's own overlay folders (`tobographic/`, `Perfect/`, `Jeltron/`, ...): sync writes only inside the pack folders storage has. spruceOS ships an older copy of part of this set (`720x720/tobographic/`, `1280x720/tobographic/`); the pack still syncs at those sizes (user's choice: one consistent place on every device, the duplicates in their own folder).
- Never stretch an overlay made for another screen: an overlay only goes to a device whose resolution matches.

## Approaches

- **A. Regroup by system in storage (picked).** The script writes `os/overlays/<W>x<H>/<pack>/<system>/`, mapping upstream's system codes to our system ids and dropping the `.json` files and unused pictures. Sync only lists storage. Storage doesn't mirror upstream file for file.
- B. Mirror upstream as is (`.json` included); sync reads each overlay's `.json` (or a script-made index) to learn its system. Easy to refresh, but sync reads more and the card gets one flat folder per resolution.
- C. Reuse `os/bezels/<device>/retroarch/`: no esde sync change, but each overlay is copied per device (13 devices are 640x480), new devices need the script rerun, and spruce has no bezels step.

The user picked A, and asked that the existing RetroArch bezels move to it too.

## Storage

`os/overlays/<W>x<H>/<pack>/<system>/<file>` (`.cfg` and `.png`):

- `<W>x<H>`: the screen size the overlays were drawn for, as `devices.json` writes `resolution`.
- `<pack>`: where they come from. `germantacos` (the script's) and `custom` (hand-made).
- `<system>`: a `systems.json` bucket id. Each `.cfg` names its pictures by bare file name, so a `.cfg` and every picture it names sit in the same system folder.

The Zero40's RetroArch bezels move to `os/overlays/480x800/custom/gb/gb.cfg|png` and `os/overlays/480x800/custom/mame/mame-tate.cfg|png` (my call: `mame`, MAME 2003-Plus, is the Zero40's main TATE arcade system; the user can copy it to `fbneo/` or `cps1/` by hand). `os/bezels/magicx-zero40/retroarch/` is then deleted. Both are storage writes done by hand after the code lands, confirmed with the user first.

CLAUDE.md's storage table gets an `os/overlays/` row (written by `tools/overlays.py` for `germantacos`, by hand for others).

## The fetch script: `tools/overlays.py plan|apply [--yes]`

Like `tools/dat_names.py`: `plan` prints what `apply` would do; `apply` asks once (`--yes` without a terminal).

- Downloads the upstream `main` tarball (`https://codeload.github.com/germantacos/overlays/tar.gz/refs/heads/main`) into a temporary folder; reads it as data only.
- Upstream layout: `<W>-<H>/<W>-<H>-<name>.cfg|.png|.json`. Each `.json` has `sys`; the `.cfg` lists `overlayN_overlay = <png>`.
- System map (in the script): `gb`, `gbl`, `gbp` → `gb`; `gbc` → `gbc`; `gba`, `gbasp`, `gbm` → `gba`; `fc`, `nes` → `nes`; `sfc`, `snes` → `snes`; `md` → `genesis`; `n64` → `n64`; `ps1` → `psx`; `poke` → `pokemini`; `pico` → `pico8`; `ngp` → `ngp`. `gcn` is skipped (GameCube runs in Dolphin). An unknown `sys` is reported and its overlay skipped; a `.cfg` with no `.json`, or a `.json` with no `.cfg`, likewise.
- Pairs an overlay's `.cfg` and `.json` by file stem (three upstream `.json` files name another `cfg`). Keeps each `.cfg` and the pictures it names, under the `.cfg`'s system; drops `.json` files and pictures no kept `.cfg` names (today 6). A `.cfg` naming a picture that isn't there (today `1280-960-off-gba-1-bk-pr.cfg`) is reported and skipped. A picture named by `.cfg`s of two systems goes in both. File names keep upstream's `int-`/`off-` marker (Integer Scale on / viewport offset).
- Files are written unchanged, under their upstream names, to `os/overlays/<W>x<H>/germantacos/<system>/`.
- Plan against storage's current `germantacos` files (through `inventory`): new, changed (by size, else by content), and storage files of the pack it no longer makes (deleted by `apply`). Never touches another pack.
- Uploads go through `s3.py`; deletes too; it calls `s3.check_root()` first. Exits 1 when an upload or delete failed.

## Sync

New module `src/sync_roms/overlays.py` (`PREFIX = "os/overlays/"`):

- `resolution(device)`: the storage resolution folder for the device: an exact match of its `resolution`, else one whose width and height each differ by at most 1% (the Mini Flip's 750x560 takes `752x560`), else None. Never a rotated match. Several within 1%: the closest.
- `files(device, systems)`: `{storage key: size}` of `os/overlays/<res>/<pack>/<system>/` for the card's systems, from `inventory.files(PREFIX)` (junk left out as in `bezels._listing`).
- `card_root(layout, base, res)`: `spruce`: `RetroArch/.retroarch/overlay/<res>/`; `esde`: `Bezels/retroarch/`. Other layouts: None.
- `jobs(...)`: download jobs, `<card_root>/<pack>/<system>/<file>`, through `downloads.add_job`, skipping files already there with the same size (as bezels do).

Wired into the sync where bezel jobs are planned (`cli.py`, the `🖼️ Bezels` line, or a new `Overlays` line beside it), not for guest cards. "The card's systems" is the set sync is syncing ROMs for on this card (not `systems_off`).

Pruning: in each `<card_root>/<pack>/` for a pack storage has at any resolution, files sync no longer wants (system dropped from the card, overlay gone from storage) go through the sync's delete prompt, kept with `--no-delete`; empty folders there removed. Folders for packs storage doesn't have at all are never touched (a pack removed from storage entirely stays on cards). A storage listing error removes nothing.

Bezels: `bezels.py` keeps copying `os/bezels/<device id>/` to `Bezels/` on esde cards. Once the Zero40's `retroarch/` folder is gone from storage nothing there names RetroArch. The old flat copies on the ZERO40 card (`Bezels/retroarch/gb.*`, `mame-tate.*`) aren't removed by sync (it can't tell them from the user's files); the user deletes them by hand.

## config apply (Android)

`android_settings` sets `overlay_directory` to `/storage/<volume>/Bezels/retroarch` only when the card gets overlays: `overlays.files(device, systems)` non-empty for the systems the card syncs (not the whole catalogue `settings_apply` passes today; a card lookup is needed), instead of looking for `os/bezels/<device>/retroarch/`. User's choice: this hides RetroArch's built-in overlays (touch gamepads), so only cards that get overlays have it moved. spruceOS's RetroArch already uses `.retroarch/overlay` as its overlay folder, so spruce needs no setting.

## Setup guide and docs

- `bezels-data` lists the devices that have bezels or overlays (`bezels.devices()` plus devices `overlays.resolution` matches with at least one file). The `bezels` filter keeps its name.
- The guide gives the steps to use an overlay (the user asked for them after review: Quick Menu > On-Screen Overlay, scaling by the `int-`/`off-`/no marker, with the `off-` overlays' custom viewport sizes measured from their pictures, then Save Core Overrides) and names where the overlays are: on `esde`, `Bezels/retroarch/<pack>/<system>/`; on `spruce`, `RetroArch/.retroarch/overlay/<W>x<H>/<pack>/<system>/`. The existing Bezels > RetroArch steps (Integer Scale off, custom aspect ratio) are for the `custom` bezels; the guide says so and adds no new steps for the `germantacos` pack.
- Wiki: Layouts (esde and spruce rows, the Bezels bullet), Commands (`config apply`'s overlay folder sentence), and the "Syncing a card" page if it lists what sync copies.
- CLAUDE.md: the storage row, `overlays.py` in What sync puts on a card, the `tools/overlays.py` line under Downloads.

## Tests

- `overlays.resolution`: exact, within 1%, none, rotated not matched.
- `overlays.files`/`jobs`: filtered by resolution and systems, card paths for spruce and esde, none for other layouts, guest and Full cards.
- Pruning: only inside storage's pack folders.
- `android_settings`: overlay folder set when overlays exist, not otherwise.
- The script: system mapping, unknown `sys`, pictures kept by reference, unused dropped, plan of new/changed/removed with a fake storage.
- `tests/test_wiki.py` and `tests/test_setup_guide.py` still pass.

## Left to the builder

- Whether overlays share the Bezels line in the sync summary or get their own.
- How pruning hooks into the existing delete prompt (`downloads.find_extras` or a dedicated list).
- Change detection details in the script (size first, then content).
