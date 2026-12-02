# `storage clean` — plan

**Goal:** a `sync-roms storage clean` command that removes macOS litter (`._*` AppleDouble files and `.DS_Store`) from storage — the bucket or the storage folder, whichever the settings use — efficiently, and `._*` files are treated as junk everywhere so nothing lists, caches, syncs or scrapes them.

**Spec:** this plan (asked for in conversation: "a command that cleans up the storage (bucket or NAS depending on the settings) and does an efficient removal of all mac files").

## Global constraints

- Code runs on Python 3.12+. Use `uv run` (`uv run python tools/run_tests.py </dev/null` for the suite). Test modules importing `sync_roms` import `isolate` (or `helpers`) first; tests never touch real storage, `~/.sync-roms` or `/Volumes/roms`.
- Storage rules from CLAUDE.md: storage code works for a bucket and a folder (`runtime.ROOT`); only `inventory.py` calls `s3.list_*`/`stat_sizes`/`list_with_etags`/`list_folders`; catch `s3.ERRORS`; call `s3.check_root()` before treating a missing file as absent (an unmounted share must never read as empty).
- What counts as macOS litter (exact): a file whose name starts with `._`, or is `.DS_Store`. Never anything inside the folders `clean.SKIPPED_FOLDERS` (`.Spotlight-V100`, `.fseventsd`, `.Trashes`) of a storage folder. Never `.part` files (another machine's write in flight).
- Every CLI rule in CLAUDE.md's CLI section: the command is a subparser in `commands.build_parser`, listed in `commands.COMMANDS`, with help in `cli.TOPICS`, its place in `cli.SUBCOMMANDS`, its second word in `commands.second_words` (check how other grouped commands like `cache`/`site` do it), completion picks it up; README's Commands table (checked by `tests/test_readme.py`) gets the row.
- Conventional Commits, each message ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Task 1: junk rule, raw litter listing, deletion and the command

1. `s3.junk(key)`: also true for a name starting with `._` (keep `.DS_Store` and `.part`). Update the `JUNK_NAMES` comment/docstring. This makes listings, the storage cache and sync ignore AppleDouble files.
2. A raw lister of the litter that ignores the cache and the junk filter: `s3.list_litter()` → sorted keys of litter files in all of storage.
   - Folder: walk `runtime.ROOT` in parallel (a thread pool of `os.scandir` calls, e.g. `STAT_WORKERS` threads fed by a queue of folders, since each listing is a network round trip on a share), skipping symlinked dirs and `clean.SKIPPED_FOLDERS`; call `s3.check_root()` first.
   - Bucket: one paginated `list_objects_v2` over the whole bucket (no prefix), keeping keys whose last path part is litter.
   - `inventory.litter()` is the only caller (per the rule), returning that list.
3. Deleting: `s3.delete_keys(keys)` already batches 1000 per bucket request and runs parallel removes on a folder; use it (it needs the write profile for a bucket: check how other deleting commands get write access, e.g. `scrape clean`, and do the same).
4. Command `sync-roms storage clean [--dry-run] [--yes]` (new top-level `storage` with action `clean`): lists the litter (progress feedback while walking a big folder, like `clean.delete_appledouble` does with `ui.POLL`/`ui.PLAIN_INTERVAL`), prints the count and the total size if cheaply known (not required), a few sample keys (`ui.print_head`), then asks `Delete N macOS file(s) from <location>?` (default yes; `--yes` goes ahead; no terminal without `--yes` exits 2, like `upload`). `--dry-run` lists them all and deletes nothing. Reports deleted/failed counts; exits 1 when any delete failed, 3 on a storage error.
5. Docs: README Commands table row and a short section; CLAUDE.md where it describes junk (if anywhere) and the CLI/command lists as needed.
6. Tests: `s3.junk` on `._x.3ds`; `list_litter` on a temp storage folder (nested `._` files and `.DS_Store` found, a `._` inside `.Trashes` skipped, `.part` and normal files left); the bucket path with a mocked paginator; the command's dry run, confirm/decline, `--yes`, no terminal; deleting through `delete_keys` on a temp folder.
