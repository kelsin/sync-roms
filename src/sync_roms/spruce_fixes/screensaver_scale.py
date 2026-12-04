"""PyUI scales every key ending in `Size` when it makes a theme's `config_<W>x<H>.json`, a `screensaver` block's
`fontSize` included, and the screensaver multiplies by `Theme._default_multiplier` again when it draws, so a theme with
a `screensaver` block shows its clock too large on a screen that isn't 640x480. From
https://github.com/spruceUI/spruceOS/pull/2109, which isn't released yet: the block is copied as it is.

One file, App/PyUI/main-ui/themes/default_theme_patcher.py, is edited by replacing one line that must appear once,
in spruceOS 4.6.0 and the Development code alike (never a whole file); a file that already has the change is left as it
is (the line reads "the card's PyUI already has it"), any other version is a warning. Every other byte is kept, and the
new lines are written back with the file's own line ends (CRLF on spruce cards).

A theme's config_<W>x<H>.json that PyUI made while its patcher lacked the change (a version this fix doesn't recognise,
say) keeps its doubled sizes after the fix lands, since PyUI never remakes one: it goes, and is made again right, the
next time sync copies the theme's config.json (a theme update or a variant change). This fix writes only PyUI's own
file, never a theme's.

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
    try:
        text, eol = _decode(cardfs.read(path))
    except (OSError, ValueError):
        return [], _mismatch(path)
    if MARKER in text:
        return [], "the card's PyUI already has it"
    if text.count(OLD) != 1:
        return [], _mismatch(path)
    text = text.replace(OLD, NEW).replace("\n", eol)
    return [(path, text.encode("utf-8"))], None


def _decode(data):
    """(text with LF line ends, the file's line end); ValueError for mixed line ends or text that isn't UTF-8."""
    text = data.decode("utf-8")
    crlf = text.count("\r\n")
    if crlf and crlf != text.count("\n") or text.count("\r") != crlf:
        raise ValueError("has mixed line ends")
    return text.replace("\r\n", "\n"), "\r\n" if crlf else "\n"


def _mismatch(path):
    from . import Mismatch
    return Mismatch(f"{os.path.basename(path)} isn't as expected")


def keeps(path):
    """Never: this fix patches PyUI's own file, which no theme copy writes."""
    return False
