"""The Pixel ES-DE theme on `esde` and `emudeck` cards: built from repo code into `cache/themes/esde/` and copied into
ES-DE's `themes/` folder (`esde_theme.py`). Sync never selects it: the user picks it in ES-DE."""
import os

from . import esde_theme, store
from .custom_themes.esde import build
from .esde_theme import MARKER, OWNED, cache_root, wanted  # noqa: F401  (part of this module's interface)

THEME = build.THEME
ART_FOLDERS = ("consoles", "controllers")  # the variants' `systems/` folders, where a collection's art goes
LABEL = "the Pixel ES-DE theme"  # what a skipped step names
_ROOT = esde_theme.ROOT
# What the build reads: its code, the Pixel sprites and palettes, the font and the system list.
SOURCES = (os.path.join(_ROOT, "custom_themes", "esde"), os.path.join(_ROOT, "custom_themes", "pixel"),
           os.path.join(_ROOT, "custom_themes", "palettes.py"), os.path.join(store.REPO_DATA, "themes", "fusion-pixel"),
           os.path.join(store.REPO_DATA, "systems.json"))


def _spec():
    """Read at each call, so SOURCES and build.build can be swapped (tests)."""
    return esde_theme.ThemeSpec(THEME, LABEL, SOURCES, lambda out_dir: build.build(out_dir), "Pixel", ART_FOLDERS)


def key():
    return esde_theme.key(_spec())


def cached():
    return esde_theme.cached(_spec())


def dest(layout_name, base):
    return esde_theme.dest(_spec(), layout_name, base)


def shown(layout_name, base):
    return esde_theme.shown(_spec(), layout_name, base)


def install(layout_name, base):
    return esde_theme.install(_spec(), layout_name, base)


def describe(layout_name, base):
    esde_theme.describe(_spec(), layout_name, base)


def step(layout_name, base, entry, dry_run, problem=None, skipped=None):
    return esde_theme.step(_spec(), layout_name, base, entry, dry_run, problem, skipped)
