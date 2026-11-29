"""The Zelda system drawings: every module here but names and common holds DRAWINGS, {system id: draw(pen)}."""
import importlib
import json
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


def spruce():
    """The outline ids of the systems a spruce card syncs (systems.json entries with a spruce folder), in that order,
    then the fallback card."""
    path = os.path.join(os.path.dirname(__file__), "..", "..", "src", "sync_roms", "data", "systems.json")
    with open(path, encoding="utf-8") as f:
        systems = json.load(f)
    return [names.OUTLINE_IDS.get(s["bucket"], s["bucket"]) for s in systems if s["folders"].get("spruce")] + [
        names.DEFAULT]


def draw_for(system, found=None):
    """The draw function of system, through ALIASES, or None."""
    found = drawings() if found is None else found
    return found.get(names.ALIASES.get(system, system))
