## Cleaning macOS files from storage (`storage clean`)

`sync-roms storage clean` deletes the files macOS leaves in storage (a share mounted on a Mac, or files copied from one): `._` AppleDouble files and `.DS_Store`. sync-roms never lists, caches or syncs them, so it reads storage itself: one listing of a bucket, or a walk of a folder that lists many folders at once (a network share answers each listing slowly), skipping `.Trashes`, `.Spotlight-V100` and `.fseventsd`. `.part` files (another machine's upload in flight) are never touched. It shows how many there are and a few of them, then asks `Delete N macOS file(s) from <storage>?` (default yes; `--yes` deletes without asking, and without a terminal it exits 2 unless `--yes`). `--dry-run` lists them all and deletes nothing. It exits 1 when any delete failed and 3 when storage can't be read.

## Storage cache (`cache`)

Every command reads what storage holds (each file's name and size, and for a bucket its ETag) from `cache/storage-cache.json` in the data folder; only the files themselves are downloaded from storage. On a network share this turns minutes of listing and stat calls into an instant read. Nothing refreshes the cache on its own and it never expires: sync-roms's own uploads, moves and deletes keep it up to date, so run `sync-roms cache update` after changing storage any other way.

- `sync-roms cache` shows where the cache was read from, when it was last updated, and its files and size per folder.
- `sync-roms cache update` reads storage again: one listing of a bucket, or a walk of a storage folder that lists only the folders whose modification time changed since the last update and stats only the files the cache doesn't have: new files are added, missing ones dropped, and every other file keeps its cached size. This relies on storage changing a folder's modification time whenever a file is added to, removed from or renamed in it. A folder changed in the last few minutes is listed again on the following update, so a change made just before an update is picked up by the next one at the latest.
- `sync-roms cache update --full` lists every folder and stats every file in a storage folder. Use it for files replaced under the same name (the default keeps their cached size) and for anything a folder's modification time didn't show (say, a tool that sets it back). A bucket listing already has every size, so it's the same as `cache update` there.
- With no cache for the storage in use (none yet, or built from another bucket or folder), the first command that reads storage offers to build it. Saying no is remembered (`storage_cache_declined` in `settings.json`), and commands then list storage on every run as before; `sync-roms cache update` builds it any time.
- `scrape review` and `scrape clean` check storage itself for a ROM the cache doesn't list before they remove its review marks or scraped metadata: one that another machine added since the cache was built is kept, with a note to run `sync-roms cache update`.

## Flashing an SD card (`flash`)

`sync-roms flash [--dry-run]` writes a Knulli image (`os/knulli/knulli-*.img.gz`), a BaseOS image (`os/baseos/baseos-*.img.zip`), a muOS image (`os/muos/muos-*.img.gz`), a ROCKNIX image (`os/rocknix/ROCKNIX-<SoC>.aarch64-<date>[-variant].img.gz`) or an OakMoss image (`os/oakmoss/oakmoss-<device>-v<version>.img.xz`) from storage to an SD card. macOS only.

- You pick a kind of image (asked only when `os/` holds more than one; Knulli and BaseOS count as one), then a device (for Knulli or BaseOS, one that runs Knulli or has a BaseOS image; for muOS or ROCKNIX, one that runs it; for OakMoss, one an image is named after), then an image (the ones matching the device first, newest first), then an external SD card, shown with its volume names.
- Knulli, BaseOS and OakMoss images match a device by its name in theirs. muOS image names aren't documented, so none is marked as matching. A ROCKNIX image matches through the device's `rocknix_image` in `devices.json` (the image's SoC, plus the variant when the device belongs to one), and flash stops when none does; the Allwinner H700 devices match both the DDR3 and DDR4 images, so pick by the device's RAM. ROCKNIX's `.tar` update bundle and OakMoss's `.omupd` update files aren't flashable and aren't listed.
- The boot disk and the disks holding the temp folder or storage are never offered, and flash stops if it can't tell which disks those are.
- You confirm by typing the disk id (`disk4`). `--yes` never skips this. `--dry-run` stops here.
- The image is copied to a local temp folder (free space is checked first). Right before writing, the card must still be the same disk (id, size and name).
- `sudo dd` writes it decompressed (gz, xz or zip) on the fly with 4 MiB blocks. sudo may ask for your password before downloading and writing.
- The temp folder is removed, writes are flushed and the card is ejected. After a failure the card is unmounted instead, so you can retry.

## Formatting an SD card (`format`)

`sync-roms format [--dry-run]` erases an SD card as exFAT or FAT32 with a label you pick. macOS only.

- You pick an external SD card (shown with its volume names), then a filesystem, then a label: your card names, then the layout names uppercased, or type your own. Labels are at most 11 characters, and FAT32 labels are uppercase. Longer ones are left out of the list, and a typed one with characters the filesystem doesn't allow is asked again.
- The boot disk and the disk holding storage are never offered.
- You confirm by typing the disk id (`disk4`). `--yes` never skips this. `--dry-run` stops here and shows the command.
- Right before erasing, the card must still be the same disk (id, size and name).
- `sudo diskutil eraseDisk <FS> <LABEL> MBR <disk>` erases it. sudo may ask for your password. The card is left mounted.

## Unmounting an SD card (`unmount`, `mount`)

`sync-roms unmount` lists the SD cards, tidies the one you pick as a sync does (`.metadata_never_index`, `.fseventsd`; `._` files are deleted on macOS only) and then takes the card offline: unmounted on macOS, ejected on Windows (removable USB/SD volumes only, and the drive holding storage is left out of the list, through the Shell's Eject verb, so no admin rights). `sync-roms mount` mounts a card `unmount` took offline but that is still plugged in again with `diskutil mountDisk` (macOS); on Windows an ejected card has to be taken out and re-inserted, and `mount` says so. `flash` and `format` stay macOS only: on Windows or Linux use Raspberry Pi Imager or balenaEtcher.

A card is found by its name: `/Volumes/<name>` on macOS, the drive with that volume label on Windows, and `/media/$USER/<name>`, `/run/media/$USER/<name>` or `/mnt/<name>` on Linux.
