# Boot logos in storage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `spruce_bootlogo.install` takes a spruce card's boot logos from storage's `os/spruceos/bootlogos/<W>x<H>/` instead of the data folder's `bootlogos/<W>x<H>/`.

**Architecture:** Only `_wanted` and the content compare/copy change: the wanted set comes from `inventory.files`, bytes from `s3.get_bytes`. Staging, stale removal, `--no-delete`, spruce's own names and the `boot_logos` field keep their current code paths.

**Tech Stack:** Python 3.12+, unittest, `uv run`.

**Spec:** `docs/superpowers/specs/2026-12-02-boot-logos-in-storage-design.md`

## Global Constraints

- Storage prefix exactly `os/spruceos/bootlogos/`; logos are the keys directly in `<prefix><resolution>/` (no deeper `/`), names ending `.png` or `.bmp` (lowercase), not containing `Yes, flash`.
- Never call `s3.list_sizes` from outside `inventory.py`; list with `inventory.files`.
- Catch `s3.ERRORS` (a tuple that already includes `OSError`, so `FileNotFoundError` from `check_root`) around storage access. Storage that can't be listed: one `ui.warn`, count 1 failure, remove nothing, leave `boot_logos` unchanged.
- Dry run reads no file contents from storage.
- Must run on Python 3.12.

## Review Focus

- Unmounted share or unreachable bucket: nothing removed from the card, `boot_logos` unchanged, one warning.
- A key the listing names but storage no longer has (stale cache): that logo warns, counts one failure, the card's copy and its record stay.
- `os/spruceos/bootlogos/src/draw.py` and `os/spruceos/bootlogos/640x480/old/K.png` are never staged.
- A recorded logo whose storage bytes equal the card's is not rewritten (no `wrote` entry, no output).
- Dry run with storage holding a new logo prints the would-copy line without calling `s3.get_bytes`.

---

### Task 1: Read boot logos from storage

**Files:**
- Modify: `src/sync_roms/spruce_bootlogo.py`
- Modify: `tests/test_spruce_bootlogo.py`
- Modify: `CLAUDE.md` (the Data files intro sentence "Repo data and personal data are never read from or written to storage, except saves", the Storage table's `os/` row, the Personal data `bootlogos/` bullet, the `spruce_bootlogo.py` bullet under What sync puts on a card)

**Interfaces:**
- Produces: `spruce_bootlogo.PREFIX = "os/spruceos/bootlogos/"`; `_wanted(resolution) -> dict[str, str]` returning `{card file name: storage key}`, raising `s3.ERRORS`/`FileNotFoundError` from the listing to its caller. `install(...)` keeps its signature and return (failure count).
- Consumes: `inventory.files(prefix)`, `s3.get_bytes(key)`, `s3.ERRORS`, `store.replace_file(path, data)`.

- [ ] **Step 1: Point the tests at storage**

In `Install`: `setUp` adds `inventory.reset()` and `self.addCleanup(inventory.reset)`. `logo(name, data=b"x", res="640x480")` becomes `self.put(f"os/spruceos/bootlogos/{res}/{name}", data)` (plus `inventory.reset()` so the next run lists again). Every `shutil.rmtree(os.path.join(store.data_dir(), "bootlogos"))` becomes `shutil.rmtree(os.path.join(self.root, "os", "spruceos", "bootlogos"))` followed by `inventory.reset()`. All existing tests keep their assertions.

- [ ] **Step 2: Add the new tests**

```python
def test_subfolders_and_scripts_are_ignored(self):
    self.put("os/spruceos/bootlogos/640x480/old/K.png", b"k")
    self.put("os/spruceos/bootlogos/src/draw.py", b"p")
    self.run_install()
    self.assertEqual(os.listdir(self.imgs), [])
    self.assertIsNone(self.recorded())

def test_unreadable_storage_removes_nothing(self):
    self.logo("K.png")
    self.run_install()
    with mock.patch("sync_roms.inventory.files", side_effect=FileNotFoundError("/Volumes/roms is missing")):
        self.run_install()
    self.assertEqual((os.listdir(self.imgs), self.recorded(), self.failures), (["K.png"], ["K.png"], 1))
    self.assertIn("boot logo", self.err.getvalue().lower())

def test_logo_gone_from_storage_after_listing_keeps_card_copy(self):
    self.logo("K.png", b"old")
    self.run_install()
    self.logo("K.png", b"new")
    with mock.patch("sync_roms.s3.get_bytes", side_effect=FileNotFoundError("gone")):
        self.run_install()
    self.assertEqual((self.read("K.png"), self.recorded(), self.failures), (b"old", ["K.png"], 1))

def test_unchanged_logo_is_not_rewritten(self):
    self.logo("K.png", b"k")
    self.run_install()
    wrote = []
    with mock.patch("sync_roms.store.replace_file") as rep:
        out = self.run_install(wrote=wrote)
    rep.assert_not_called()
    self.assertEqual((out, wrote), ("", []))

def test_dry_run_reads_no_contents(self):
    self.logo("New.png")
    with mock.patch("sync_roms.s3.get_bytes") as get:
        out = self.run_install(dry_run=True)
    get.assert_not_called()
    self.assertIn("Dry run", out)
```

- [ ] **Step 3: Run the tests to see them fail**

Run: `uv run python -m unittest tests.test_spruce_bootlogo -v </dev/null`
Expected: FAIL (logos are still read from the data folder).

- [ ] **Step 4: Implement**

`_wanted(resolution)`: `folder = PREFIX + resolution + "/"`; from `inventory.files(folder)` keep keys whose rest after `folder` has no `/`, ends `.png`/`.bmp`, lacks `CONFIRM[:-1]`; return `{basename: key}` sorted by name. In `install`, wrap `_wanted` in `try/except s3.ERRORS`, warn `Couldn't read boot logos from storage: <e>` and return 1. In `plan()`, replace `filecmp.cmp` with: read the card file's bytes (if it exists) and `s3.get_bytes(key)`; a storage read error warns `Couldn't read boot logo <name> from storage: <e>`, counts a failure, and the name stays in `ours` when recorded (so it isn't dropped from `boot_logos`). Cache the storage bytes read in `plan()` so the copy loop writes them with `store.replace_file(target, data)` without reading again. The dry-run path must not call `plan()`'s content compare: in a dry run, `todo` is the wanted names not on the card (by `name.lower()` against `os.listdir(imgs)`), skipping spruce's own names as before. Drop the now-unused `filecmp` import. Update the module docstring to name storage.

- [ ] **Step 5: Run the module's tests and the whole suite**

Run: `uv run python -m unittest tests.test_spruce_bootlogo -v </dev/null` → all PASS.
Run: `uv run python tools/run_tests.py </dev/null` → all PASS.

- [ ] **Step 6: Update CLAUDE.md**

- Data files intro: "Repo data and personal data are never read from or written to storage, except saves (`saves/<user>/`) and boot logos (`os/spruceos/bootlogos/`)."
- Storage table, `os/` row: add "`os/spruceos/bootlogos/<W>x<H>/` (your own boot logos, `.png`/`.bmp`, one folder per device `resolution`; the scripts that draw them in `os/spruceos/bootlogos/src/`, never read) by hand".
- Personal data: delete the `bootlogos/<W>x<H>/` bullet.
- `spruce_bootlogo.py` bullet: `bootlogos/<resolution>/*.png|*.bmp` → `os/spruceos/bootlogos/<resolution>/*.png|*.bmp` in storage; "A logo that goes from the data folder" → "A logo that goes from storage"; add "Storage that can't be read skips the step and removes nothing."

- [ ] **Step 7: Commit**

```bash
git add src/sync_roms/spruce_bootlogo.py tests/test_spruce_bootlogo.py CLAUDE.md docs/superpowers/specs/2026-12-02-boot-logos-in-storage-design.md docs/superpowers/plans/2026-12-02-boot-logos-in-storage.md
git commit -m "feat(spruce): read boot logos from storage"
```
