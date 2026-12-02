# Azahar installs and SD data — plan

**Goal:** 3DS updates and DLC (`.cia`) and a game's SD-card files reach Android cards next to the games they belong to, matched by title ID; multi-file 3DS zips are split into that layout.

**Spec:** this plan (agreed in conversation). Facts it rests on:

- Azahar plays `.3ds`/`.cci` and `.cxi` directly; a `.cia` must be installed from Azahar's menu (Install CIA), after which Azahar applies an update or DLC to the game with the same title ID.
- On Android cards Azahar's user folder is the card's `3DS/` folder (PR #781, `android.CARD_DIRS`), so its emulated SD card is `3DS/sdmc/`.
- A fan translation can be a decrypted game CIA whose code reads its own files from the SD card root, so those files must sit at the same path under `3DS/sdmc/`.

## Global constraints

- Code must run on Python 3.12. Use `uv run` for everything (`uv run python tools/run_tests.py` runs the suite).
- A test module importing `sync_roms` imports `isolate` first (directly or through `helpers`). Tests never touch real storage, `~/.sync-roms` or `/Volumes/roms`.
- Storage access goes through `inventory.py` (what storage holds), `s3.py` (reads/writes, `s3.read_range`, `s3.write_file`) and catches `s3.ERRORS`. Never call `s3.list_sizes`/`stat_sizes`/`list_with_etags`/`list_folders` outside `inventory.py`.
- Storage layout (exact):
  - `os/3ds/install/<file>.cia`: updates and DLC to install in Azahar.
  - `os/3ds/sd/<game title ID, 16 uppercase hex>/<path>`: files copied into Azahar's emulated SD card, at `<path>`.
- Card layout (exact): `3DS/Install/<file>.cia` and `3DS/sdmc/<path>`, only on cards where `android.card_dirs(device_id, layout_name, guest)` includes `"3DS"` (non-guest Android `esde` cards).
- Title IDs are 16 uppercase hex digits. Two title IDs belong to the same game when their last 8 hex digits are equal. High halves: `00040000` game, `0004000E` update, `0004008C` DLC.
- Header formats (all offsets from the start of the file):
  - NCSD (`.3ds`, `.cci`): `b"NCSD"` at 0x100; title ID = u64 little-endian at 0x108.
  - NCCH (`.cxi`): `b"NCCH"` at 0x100; title ID (program ID) = u64 little-endian at 0x118.
  - CIA: u32 LE header size at 0x00, certificate chain size at 0x08, ticket size at 0x0C, TMD size at 0x10; u64 LE content size at 0x18. Sections are each aligned up to 64 bytes: TMD offset = a(header) + a(cert) + a(ticket); content offset = TMD offset + a(TMD). The TMD starts with a u32 big-endian signature type: 0x10003 → signature block 0x23C bytes, 0x10004 → 0x13C, 0x10005 → 0x7C; the TMD header follows it. Title ID = u64 big-endian at TMD header + 0x4C. Content chunk records start at TMD header + 0xC4 + 0x900, 0x30 bytes each: u32 BE id, u16 BE index, u16 BE type (bit 0x0001 = encrypted), u64 BE size. Content 0 is the first `size` bytes at the content offset.
- Never overwrite a file under `3DS/sdmc/` on the card and never remove one (the game may write there). Files under `3DS/Install/` are removed only when sync-roms put them there (recorded in the card field `azahar_installs`, like `drivers`), and kept with `--no-delete`.
- Conventional Commits; each commit message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Match existing style; touch only what each task needs. Update `CLAUDE.md` and `README.md` where they describe what changes (storage table, card fields, "What sync puts on a card"); `tests/test_readme.py` must keep passing.

## Task 1: `azahar.py` — title IDs and the card's install and SD jobs

Create `src/sync_roms/azahar.py` and `tests/test_azahar.py`.

- `title_id(header: bytes, ext: str) -> str | None` for `.3ds`/`.cci` (NCSD), `.cxi` (NCCH): parse the bytes of the file's first 0x200 bytes; None when the magic doesn't match. `cia_title_id(read)`: `read(start, end) -> bytes` reads ranges of a CIA; returns the TMD title ID (None when the data doesn't parse). Keep the parsing pure so tests use fabricated headers.
- `PREFIX_INSTALL = "os/3ds/install/"`, `PREFIX_SD = "os/3ds/sd/"`.
- Title IDs read from storage are cached in `cache/3ds-titles.json` under the data folder (`{storage key: [size, title ID or null]}`; a key is reread when its size differs from the listing's), written with `store.write_json`. Reads use `s3.read_range`; a read error warns once and skips that file.
- `jobs(game_keys, card_base) -> (install_jobs, sd_jobs)`: `game_keys` are the storage keys of the 3DS games going on the card (first path part `3ds` or `n3ds`, extension `.3ds`, `.cci` or `.cxi`). Install jobs `(key, path, size)` put each `os/3ds/install/*.cia` whose title ID matches one of the games' (last 8 hex digits) at `card_base/3DS/Install/<file name>`; SD jobs put each `os/3ds/sd/<TID>/<rel>` whose TID matches at `card_base/3DS/sdmc/<rel>`. Use `inventory.files` for listings and `downloads.add_job` to build jobs. `.DS_Store` and folder keys are skipped.
- `prune(card, install_dir, current, dry_run, keep=False)`: same contract as `drivers.prune`, with card field `azahar_installs`.
- Tests: each header parser (good and bad magic), CIA parsing with a fabricated CIA (signature type 0x10004, title ID `0004000E00197100`), matching on the last 8 digits (an update and an SD folder of game `0004000000197100` match; another game's don't), the cache (a second call reads nothing; a size change rereads), prune (removes only recorded files, keep, dry run).

## Task 2: sync wiring, schema and docs

In `cli.py`'s sync, next to the bezel step: when `"3DS"` is in `android.card_dirs(...)` for the card, build the jobs with `azahar.jobs` from the 3DS game keys among `rom_jobs`. Install jobs are planned with `downloads.plan_downloads`, shown as their own summary row (`🎮` is taken: use `📥`, label `3DS installs`), included everywhere `bezel_todo`/`bezel_jobs` are (the totals, the space check, `todo_all`, the dry-run JSON with kind `"3ds_install"`, the downloads run into `3DS/Install`, the `got` list), and pruned like drivers (dry run and real run, `--no-delete` kept). SD jobs are planned the same way but then limited to paths that don't exist on the card (never overwrite), summary row `💾`, label `3DS SD data`, kind `"3ds_sd"`; never pruned.

- `cards.schema.json`: `azahar_installs` (array of strings), like `drivers`.
- `CLAUDE.md`: storage table row for `os/3ds/` (`install/`, `sd/<title id>/`, written by hand and by `tools/unzip_storage_roms.py`), the card field row, and a "What sync puts on a card" bullet. `README.md`: the matching user-facing text where bezels and drivers are described.
- Tests for the sync wiring in the style of the existing bezel/driver sync tests (find them with `grep -rn bezel tests/`): an Android esde card with a 3DS game gets its update CIA and SD file, a non-Android card gets neither, an existing SD file isn't overwritten, a stale recorded install is removed.

## Task 3: split the multi-file 3DS zips in `tools/unzip_storage_roms.py`

Extend the one-off script (it already unzips single-ROM zips and moves references with `upload.move_references`). A zip that holds more than one file and exactly one game member is split, all through `s3.write_file`:

- the game member, a `.3ds`/`.cci` (NCSD) → `3ds/<zip stem><its extension>`; or a `.cia` whose title ID type is `00040000` → `3ds/<zip stem>.cxi` (named after the zip, so a translation's tags stay), holding exactly content 0 (refuse when content 0 is marked encrypted or doesn't start with `b"NCCH"` at 0x100);
- `.cia` members of type update or DLC → `os/3ds/install/<file name>`;
- every other file → `os/3ds/sd/<game title ID>/<its path in the zip>`.

The zip's references move to the game file, then the zip is deleted. A zip with no game member or more than one is left and listed. Targets already present at the right size count as done (rerun-safe). The dry run lists each split (member → target). Add `tests/test_unzip_storage_roms.py` covering classification and the CXI cut with fabricated files in a temp storage folder (see how other `tools/` scripts are tested, if any; otherwise import the script by path).
