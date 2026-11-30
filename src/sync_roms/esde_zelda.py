"""The Zelda ES-DE theme on `esde` and `emudeck` cards, installed like Pixel (`esde_theme.py`). Its font is HYLIA from
the ToTK base theme in storage, else the bundled Fusion Pixel: the key ends with the font, so a fallback build is
redone once storage has ToTK."""
import os

from . import custom_themes, esde_theme, inventory, runtime, s3, store, ui
from .custom_themes import zelda
from .custom_themes.zelda_esde import build
from .esde_theme import MARKER, OWNED, cache_root, wanted  # noqa: F401  (part of this module's interface)

THEME = build.THEME
ART_FOLDERS = ("",)  # collection art goes in the copy's `systems/` itself
LABEL = "the Zelda ES-DE theme"  # what a skipped step names
HYLIA, FALLBACK = "hylia", "fusion-pixel"  # build.font_used's answers
FALLBACK_NOTE = "Zelda ES-DE theme built with the fallback font: ToTK isn't in storage"
_PREFIX = f"{runtime.SPRUCE_THEMES_PREFIX}{zelda.BASE}/"
_ROOT = esde_theme.ROOT
# What the build reads besides the font: its code, the shared ES-DE builder, the Zelda cards and the system list.
SOURCES = (os.path.join(_ROOT, "custom_themes", "zelda_esde"), os.path.join(_ROOT, "custom_themes", "esde", "build.py"),
           os.path.join(store.REPO_DATA, "themes", "zelda"), os.path.join(store.REPO_DATA, "systems.json"))


def _font(path=None):
    """The font the build at path used, or without path the one storage offers now (HYLIA when it lists ToTK's
    HYLIA.TTF). When storage can't be read, the cached build's font, so nothing is rebuilt for it."""
    if path:
        return build.font_used(path)
    try:
        s3.check_root()  # an unmounted share isn't a storage without ToTK
        listing = inventory.files(_PREFIX, sizes=False)
    except s3.ERRORS:
        try:
            return build.font_used(os.path.join(esde_theme.cache_root(), THEME))
        except OSError:
            return FALLBACK
    return HYLIA if _PREFIX + zelda.IGM_FONT in listing else FALLBACK


def _build(out_dir):
    """Build with HYLIA from the ToTK base theme (fetched from storage, never written to it) when its folder has the
    font, else with the fallback font."""
    try:
        folder = custom_themes.fetch_base(zelda.BASE)
    except (custom_themes.BaseMissing,) + s3.ERRORS:
        folder = None
    font_dir = folder if folder and os.path.isfile(os.path.join(folder, zelda.IGM_FONT)) else None
    return build.build(out_dir, font_dir)


SPEC = esde_theme.ThemeSpec(THEME, LABEL, SOURCES, _build, "Zelda", ART_FOLDERS, _font)


def key():
    return esde_theme.key(SPEC)


def cached():
    return esde_theme.cached(SPEC)


def dest(layout_name, base):
    return esde_theme.dest(SPEC, layout_name, base)


def shown(layout_name, base):
    return esde_theme.shown(SPEC, layout_name, base)


def install(layout_name, base):
    return esde_theme.install(SPEC, layout_name, base)


def describe(layout_name, base):
    esde_theme.describe(SPEC, layout_name, base)


def step(layout_name, base, entry, dry_run, problem=None, skipped=None):
    """esde_theme.step, then the fallback note when it installed a copy with the fallback font."""
    changed = esde_theme.step(SPEC, layout_name, base, entry, dry_run, problem, skipped)
    if changed and build.font_used(dest(layout_name, base)) == FALLBACK:
        ui.warn(FALLBACK_NOTE)
    return changed
