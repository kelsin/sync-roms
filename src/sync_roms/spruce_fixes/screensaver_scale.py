"""PyUI scales every key ending in `Size` when it makes a theme's `config_<W>x<H>.json`, a `screensaver` block's
`fontSize` included, and the screensaver multiplies by `Theme._default_multiplier` again when it draws, so a theme with
a `screensaver` block shows its clock too large on a screen that isn't 640x480. From
https://github.com/spruceUI/spruceOS/pull/2109, which isn't released yet: the block is copied as it is.

One file, App/PyUI/main-ui/themes/default_theme_patcher.py (spruceOS 4.5.6 and later), else, when the card's PyUI has
none, main-ui/themes/theme_patcher.py (4.3.0 to 4.5.4 keep the same code there), is edited by replacing one line that
must appear once, in 4.3.0 to 4.5.4, 4.6.0 and the Development code alike (never a whole file); a file that lacks it
or already has the change is left as it is (no change: the line reads "the card's PyUI already has it"; another
version: a warning). A card's PyUI with neither file is skipped. Every other byte is kept, and the new lines take the
replaced line's line end (CRLF on spruce cards; 4.3's theme_patcher.py mixes CRLF and LF).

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
OLD_REL = "main-ui/themes/theme_patcher.py"  # before 4.5.6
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
    for rel in (REL, OLD_REL):
        path = os.path.join(root, *rel.split("/"))
        if cardfs.exists(path):
            break
    else:
        return [], "the card's PyUI doesn't scale theme configs"
    try:
        data = cardfs.read(path)
        text = data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return [], _mismatch(path)
    if text.count("\r") != text.count("\r\n"):
        return [], _mismatch(path)
    if MARKER in text:
        return [], "the card's PyUI already has it"
    if text.replace("\r\n", "\n").count(OLD) != 1:
        return [], _mismatch(path)
    eol = "\r\n" if OLD.replace("\n", "\r\n") in text else "\n"  # the replaced line's own (4.3's file mixes them)
    text = text.replace(OLD.replace("\n", eol), NEW.replace("\n", eol))
    return [(path, text.encode("utf-8"))], None


def _mismatch(path):
    from . import Mismatch
    return Mismatch(f"{os.path.basename(path)} isn't as expected")


def keeps(path):
    """Never: this fix patches PyUI's own file, which no theme copy writes."""
    return False
