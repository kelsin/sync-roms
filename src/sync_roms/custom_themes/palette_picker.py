"""The palette picker of the card editor's theme options: every palette with a bar of its six colors (and, where the
terminal draws images, a preview panel).

A swatch is two blanks styled `"<hex> on <hex>"`, not just `"on <hex>"`: the list draws its highlighted row reversed,
which shows a part's foreground as its background, so a background-only swatch turns the default color there (and a
`██` block in `<hex>` would show the default background). With both colors the same, it looks alike either way.
"""
import os

from .. import picker, store
from . import palette_sheet


def swatches(palette):
    """The palette's six colors as list parts (one column each): text, list, selected, accent, dim, bar."""
    return [("  ", f"{c} on {c}") for c in (palette.text, palette.list, palette.selected, palette.accent, palette.dim,
                                              palette.bar)]


def _preview(palette):
    """Path of the palette's preview panel, drawn into the cache."""
    path = os.path.join(store.cache_dir(), "themes", "palette-previews", f"{palette.name}.png")
    palette_sheet.save_image(palette_sheet.render_panel(palette, palette_sheet.font_path()), path)
    return path


def pick_one(title, names, palettes_by_name, current):
    """Single pick of one of names ({name: Palette} in palettes_by_name), the highlight starting on current. Returns
    the name, None when there are no names, False on Esc."""
    if not names:
        return None
    drawn = {}

    def preview(i):
        if names[i] not in drawn:
            drawn[names[i]] = _preview(palettes_by_name[names[i]])
        return drawn[names[i]]
    i = picker.filter_list(title, names, cursor=names.index(current) if current in names else 0,
                           extras=[swatches(palettes_by_name[n]) for n in names], preview=preview,
                           hint="Enter pick · / filter · Esc cancel")
    return False if i is None else names[i]
