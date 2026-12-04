"""PyUI scales every key ending in `Size` when it makes a theme's `config_<W>x<H>.json`, a `screensaver` block's
`fontSize` included, and the screensaver multiplies by `Theme._default_multiplier` again when it draws, so a theme with
a `screensaver` block shows its clock too large on a screen that isn't 640x480. From
https://github.com/spruceUI/spruceOS/pull/2109, which isn't released yet: the block is copied as it is.

One file, App/PyUI/main-ui/themes/default_theme_patcher.py, is edited by replacing one line that must appear once, in
the 4.6.0 and the Development code alike (never a whole file); a file that lacks it or already has the change is left
as it is (no change: the line reads "the card's PyUI already has it"; another version: a warning). Line ends (CRLF on
spruce cards) are kept.

Delete this fix (the module, its FIXES entry, its spruce-fixes.json entry, its test and its fixtures) once a spruceOS
release with that PR is on every spruce card."""
import os

from .. import cardfs

ID = "screensaver_scale"
MISSING = "PyUI isn't on the card"
ROOT = os.path.join("App", "PyUI")
REL = "main-ui/themes/default_theme_patcher.py"
OLD = ("            scaled_config = cls._scale_json_values(config, scale, width_multiplier, height_multiplier, "
       "aspect_ratio_reset)\n")
NEW = """\
            # The screensaver scales its own sizes when it draws (Theme._default_multiplier), so its block is copied as is
            screensaver = config.pop("screensaver", None)
""" + OLD + """\
            if screensaver is not None:
                scaled_config["screensaver"] = screensaver
"""
MARKER = 'config.pop("screensaver", None)'


def plan(base):
    root = os.path.join(base, ROOT)
    if not cardfs.is_dir(os.path.join(root, "main-ui")):
        return [], None
    path = os.path.join(root, *REL.split("/"))
    if not cardfs.exists(path):
        return [], "the card's PyUI doesn't scale theme configs"  # before 4.5.6 PyUI has no theme patcher
    try:
        data = cardfs.read(path)
        text = data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return [], _mismatch()
    crlf = text.count("\r\n")
    if crlf and crlf != text.count("\n") or text.count("\r") != crlf:
        return [], _mismatch()
    text = text.replace("\r\n", "\n")
    if MARKER in text:
        return [], "the card's PyUI already has it"
    if text.count(OLD) != 1:
        return [], _mismatch()
    text = text.replace(OLD, NEW)
    if crlf:
        text = text.replace("\n", "\r\n")
    return [(path, text.encode("utf-8"))], None


def _mismatch():
    from . import Mismatch
    return Mismatch("default_theme_patcher.py isn't as expected")


def keeps(path):
    """Never: this fix patches PyUI's own file, which no theme copy writes."""
    return False
