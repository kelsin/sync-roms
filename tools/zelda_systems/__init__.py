"""The Zelda system drawings: every module here but names and common holds DRAWINGS, {system id: draw(pen)}."""
import importlib
import os
import pkgutil
import sys

from . import names

SKIP = {"names", "common"}


def drawings(strict=False):
    """{system id: draw(pen)} from every drawing module. A module that fails to import is skipped with a warning
    (several are drawn at once), or raises with strict."""
    out = {}
    for mod in sorted(m.name for m in pkgutil.iter_modules([os.path.dirname(__file__)])):
        if mod in SKIP:
            continue
        try:
            module = importlib.import_module(f"{__name__}.{mod}")
        except Exception as e:
            if strict:
                raise
            print(f"warning: {mod} skipped: {e}", file=sys.stderr)
            continue
        for system, draw in module.DRAWINGS.items():
            if system in out:
                raise ValueError(f"{system} is drawn twice ({mod})")
            out[system] = draw
    return out


def cards():
    """The icon ids that have a card (systems/<icon id>.png), sorted."""
    return sorted(names.ICON_SYSTEMS)


def draw_for(system, found=None):
    """The draw function of system, through ALIASES, or None."""
    found = drawings() if found is None else found
    return found.get(names.ALIASES.get(system, system))
