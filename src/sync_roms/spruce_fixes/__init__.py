"""Temporary fixes for bugs in spruceOS's Art Book themes (PyUI-Themes) and for unreleased spruceOS PyUI changes,
applied to `spruce` cards on every sync.

A fix is a module here with `ID` (a key of data/spruce-fixes.json, which holds its `title` and `upstream` PR URL) and `plan(base)`, which returns
`(writes, skip)`: `writes` is `[(path, bytes)]` to write on the card; with none, `skip` says why: `ABSENT` (what it
fixes isn't on the card: the theme, or the module's `MISSING`), a `Mismatch` (the card isn't as expected, so it is left
alone: a warning) or a short reason the card is already right, and `keeps(path)`, whether a card file is one the fix
already made right (so a theme copy doesn't overwrite it). To add a fix, write its module and list it in FIXES and add it to spruce-fixes.json;
to remove one, delete its module, its list entry, its json entry, its test and its data. `pyui` finds PyUI's resized
copies of a theme (`icons_<W>x<H>/`, `bg_<W>x<H>/`), which the fixes patch too."""
import os

from . import fds, highlight_last_collection, pokemini, pyui, screensaver_scale
from .. import cardfs, store, ui

ABSENT = None
FIXES = (pokemini, fds, highlight_last_collection, screensaver_scale)


class Mismatch(str):
    """A skip reason that is a warning: the card isn't as the fix expects, so nothing was written."""


def keeps(path):
    """Whether the card file at path is one a fix already made right, so a theme copy must not overwrite it."""
    return any(fix.keeps(path) for fix in FIXES)


def write_all(writes):
    """Write a fix's files, all or none: on an OSError the ones already written go back to their earlier bytes (or are
    removed when they weren't there). None on success, else the error."""
    done = []
    for path, data in writes:
        try:
            try:
                with open(path, "rb") as f:
                    before = f.read()
            except FileNotFoundError:
                before = None
            cardfs.write_bytes(path, data)
        except OSError as e:
            for old_path, old in reversed(done):
                try:
                    if old is None:
                        os.remove(old_path)
                    else:
                        cardfs.write_bytes(old_path, old)
                except OSError:
                    pass
            return e
        done.append((path, before))
    return None


def run(layout_name, base, dry_run):
    """Print one line per fix and write what each plans (nothing with dry_run). Returns the number of files written,
    or, with dry_run, that would be."""
    if layout_name != "spruce":
        return 0
    info = store.repo_json("spruce-fixes")
    print(ui.bold("🎨 Spruce fixes"))
    total = 0
    for fix in FIXES:
        title, url = info[fix.ID]["title"], info[fix.ID]["upstream"]
        writes, skip = fix.plan(base)
        if writes:
            if not dry_run:
                error = write_all(writes)
                if error:
                    ui.warn(f"{title}: not applied, {error} ({url})")
                    continue
            verb = "would apply to" if dry_run else "applied to"
            print(ui.green(f"   ✅ {title}: {verb} {len(writes)} file(s) ({url})"))
            total += len(writes)
            sizes = {f"{m[2]}x{m[3]}" for path, _ in writes for m in map(pyui.VARIANT.match,
                     os.path.relpath(path, base).split(os.sep)) if m}
            for size in sorted(sizes):
                print(ui.dim(f"      ↳ Fixing {size} theme variation"))
        elif skip is ABSENT:
            missing = getattr(fix, "MISSING", "the theme isn't on the card")
            print(ui.dim(f"   ⏭️  {title}: skipped, {missing} ({url})"))
        elif isinstance(skip, Mismatch):
            ui.warn(f"{title}: skipped, {skip} ({url})")
        else:
            print(ui.dim(f"   ⏭️  {title}: skipped, {skip} ({url}); remove this fix once every card shows this"))
    return total
