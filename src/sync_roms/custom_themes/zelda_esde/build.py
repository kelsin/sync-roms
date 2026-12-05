"""Writes the ES-DE "Zelda" theme: capabilities, one carousel of the Zelda system cards per ratio (the special entries
with character art when the ToTK theme offers it), the game list in the ToTK theme's gold and white, and its font
(HYLIA from the ToTK theme when given, else Fusion Pixel)."""
import os
import shutil
import xml.etree.ElementTree as ET

from .. import zelda
from ..esde.build import (GAMELIST_LAYOUTS, METADATA, RATIOS, SYSTEM_LAYOUTS, VERTICAL, _num, _pair, _sub,
                          _write_xml, add_font_sizes, add_list_sizes, gamelist_geometry, layout_file,
                          list_size_variable)
from ..esde.systems import theme_names
from ..pixel import build as pixel_build
from . import characters, systems

THEME = "zelda-sync-roms"
CARD_SIZE = (336, 480)
COLORS = {  # theme variable -> zelda.IGM colour (the help bar's dim grey made opaque)
    "zeldaText": zelda.IGM["colors"]["text"],
    "zeldaAccent": zelda.IGM["colors"]["accent"],
    "zeldaSelection": zelda.IGM["colors"]["selection"],
    "zeldaDim": zelda.IGM["colors"]["title_line"][:7] + "FF",
    "zeldaClear": "#00000000",
}
ITEM_SCALE = 1.5  # the selected card over the others
SPACING = 1.4  # between card middles, in unfocused card lengths: the selected card never touches a neighbour
MIN_ITEMS = 2.5  # cards across the carousel, so a neighbour shows on each side
FILL = 0.9  # of the carousel's height (width on a vertical screen) the selected card may take
FONT_FILE = "FONT"  # in font/: which font the build copied


def capabilities():
    root = ET.Element("themeCapabilities")
    _sub(root, "themeName", "Zelda")
    for ratio in RATIOS:
        _sub(root, "aspectRatio", ratio)
    add_font_sizes(root)
    return root


def theme(font_path):
    root = ET.Element("theme")
    variables = _sub(root, "variables")
    for name, color in COLORS.items():
        _sub(variables, name, color.lstrip("#").upper())
    add_list_sizes(root, "zelda")
    root.append(system_config(font_path))
    root.append(gamelist_config(font_path))
    for ratio in RATIOS:
        _sub(_sub(root, "aspectRatio", name=ratio), "include", "./" + layout_file(ratio))
    return root


def system_config(font_path):
    """The system view's ratio-independent part: the cards, dimmed when not selected, and the help bar."""
    view = ET.Element("view", name="system")
    carousel = _sub(view, "carousel", name="systemCarousel")
    _sub(carousel, "staticImage", "./systems/${system.theme}.png")
    _sub(carousel, "imageInterpolation", "linear")
    _sub(carousel, "imageFit", "contain")
    _sub(carousel, "color", "${zeldaClear}")
    _sub(carousel, "unfocusedItemOpacity", "1")
    _sub(carousel, "unfocusedItemSaturation", "0.6")
    _sub(carousel, "unfocusedItemDimming", "0.5")
    _sub(carousel, "textColor", "${zeldaText}")
    _sub(carousel, "textSelectedColor", "${zeldaAccent}")
    _sub(carousel, "fontPath", font_path)
    _sub(carousel, "zIndex", "50")
    help_el = _sub(view, "helpsystem", name="help")
    _sub(help_el, "fontPath", font_path)
    _sub(help_el, "textColor", "${zeldaDim}")
    _sub(help_el, "iconColor", "${zeldaDim}")
    return view


def system_geometry(ratio):
    """The carousel of one ratio in screen pixels: its box (x, y, w, h), the unfocused card size, the spacing
    between card middles and the help bar's bottom left. The selected card fits the carousel and leaves room
    for MIN_ITEMS cards along it."""
    lay = SYSTEM_LAYOUTS[ratio]
    width, height = lay.screen
    margin = lay.help
    carousel = (0, margin, width, height - 3 * margin - lay.help)
    aspect = CARD_SIZE[0] / CARD_SIZE[1]
    if ratio in VERTICAL:
        # Cards stack: the unfocused height is bounded by the count along the carousel, the selected width by the screen.
        h = min(carousel[3] / (MIN_ITEMS * SPACING), FILL * width / aspect / ITEM_SCALE)
        spacing = h * SPACING
    else:
        h = min(FILL * carousel[3] / ITEM_SCALE, width / (MIN_ITEMS * SPACING) / aspect)
        spacing = h * aspect * SPACING
    return {"carousel": carousel, "item": (h * aspect, h), "spacing": spacing, "help": (margin, height - margin)}


def system_view(ratio):
    lay = SYSTEM_LAYOUTS[ratio]
    width, height = lay.screen
    vertical = ratio in VERTICAL
    font_ref = width if vertical else height  # fontSize is a fraction of the width on a vertical screen
    geo = system_geometry(ratio)
    view = ET.Element("view", name="system")
    carousel = _sub(view, "carousel", name="systemCarousel")
    x, y, w, h = geo["carousel"]
    _sub(carousel, "pos", _pair(x / width, y / height))
    _sub(carousel, "size", _pair(w / width, h / height))
    _sub(carousel, "origin", "0 0")
    _sub(carousel, "type", "vertical" if vertical else "horizontal")
    item_w, item_h = geo["item"]
    _sub(carousel, "itemSize", _pair(item_w / width, item_h / height))
    _sub(carousel, "itemScale", _num(ITEM_SCALE))
    _sub(carousel, "maxItemCount", _num((h if vertical else w) / geo["spacing"]))
    _sub(carousel, "fontSize", _num(lay.name / font_ref))  # only a system without a card shows its name
    help_el = _sub(view, "helpsystem", name="help")
    x, y = geo["help"]
    _sub(help_el, "pos", _pair(x / width, y / height))
    _sub(help_el, "origin", "0 1")
    _sub(help_el, "fontSize", _num(lay.help / font_ref))
    return view


def gamelist_config(font_path):
    """The game list's ratio-independent part: the list, the miximage, Pixel's metadata rows and the description."""
    view = ET.Element("view", name="gamelist")
    textlist = _sub(view, "textlist", name="zeldaList")
    _sub(textlist, "selectorColor", "${zeldaSelection}")
    _sub(textlist, "primaryColor", "${zeldaText}")
    _sub(textlist, "selectedColor", "${zeldaText}")
    _sub(textlist, "secondaryColor", "${zeldaAccent}")  # folders
    _sub(textlist, "selectedSecondaryColor", "${zeldaAccent}")
    _sub(textlist, "fontPath", font_path)
    _sub(textlist, "lineSpacing", "1.5")
    art = _sub(view, "image", name="zeldaArt")
    _sub(art, "imageType", "miximage,cover,screenshot")
    _sub(art, "interpolation", "linear")
    for field, kind, metadata in METADATA:
        text = _sub(view, "text", name=f"zelda{field}Label")
        _sub(text, "text", field)
        _sub(text, "metadataElement", "true")
        _sub(text, "fontPath", font_path)
        _sub(text, "color", "${zeldaAccent}")
        value = _sub(view, kind, name=f"zelda{field}")
        _sub(value, "metadata", metadata)
        _sub(value, "fontPath", font_path)
        _sub(value, "color", "${zeldaText}")
    desc = _sub(view, "text", name="zeldaDescription")
    _sub(desc, "metadata", "description")
    _sub(desc, "fontPath", font_path)
    _sub(desc, "color", "${zeldaText}")
    help_el = _sub(view, "helpsystem", name="help")
    _sub(help_el, "fontPath", font_path)
    _sub(help_el, "textColor", "${zeldaDim}")
    _sub(help_el, "iconColor", "${zeldaDim}")
    return view


def gamelist_view(ratio):
    """The game list's `<view>` in one ratio's layout file, placed as the Pixel theme's (`gamelist_geometry`)."""
    width, height = SYSTEM_LAYOUTS[ratio].screen
    lay = GAMELIST_LAYOUTS[ratio]
    font_ref = width if ratio in VERTICAL else height
    geo = gamelist_geometry(ratio)
    view = ET.Element("view", name="gamelist")

    def place(el, box, px=None):
        x, y, w, h = box
        _sub(el, "pos", _pair(x / width, y / height))
        _sub(el, "size", _pair(w / width, h / height))
        _sub(el, "origin", "0 0")
        if px is not None:
            _sub(el, "fontSize", _num(px / font_ref))

    textlist = _sub(view, "textlist", name="zeldaList")
    place(textlist, geo["list"])
    _sub(textlist, "fontSize", "${" + list_size_variable(ratio, "zelda") + "}")
    _sub(textlist, "horizontalMargin", _num(lay.list / 2 / width))
    art = _sub(view, "image", name="zeldaArt")
    x, y, w, h = geo["art"]
    _sub(art, "pos", _pair((x + w / 2) / width, (y + h / 2) / height))
    _sub(art, "maxSize", _pair(w / width, h / height))
    _sub(art, "origin", "0.5 0.5")
    for field, kind, _metadata in METADATA:
        place(_sub(view, "text", name=f"zelda{field}Label"), geo[field + "Label"], lay.meta)
        place(_sub(view, kind, name=f"zelda{field}"), geo[field], lay.meta)
    desc = _sub(view, "text", name="zeldaDescription")
    if "description" in geo:
        place(desc, geo["description"], lay.desc)
    else:
        _sub(desc, "visible", "false")
    help_el = _sub(view, "helpsystem", name="help")
    x, y = geo["help"]
    _sub(help_el, "pos", _pair(x / width, y / height))
    _sub(help_el, "origin", "0 1")
    _sub(help_el, "fontSize", _num(SYSTEM_LAYOUTS[ratio].help / font_ref))
    return view


def layout(ratio):
    root = ET.Element("theme")
    root.append(system_view(ratio))
    root.append(gamelist_view(ratio))
    return root


def _copy_font(font_dest, font_dir):
    """Copy HYLIA and its license files from font_dir (any file whose name has "license" or starts with "ofl" or
    "readme": the ToTK theme ships no license, its README.md credits the font's author), or without font_dir the bundled Fusion Pixel and its OFL; record which in font/FONT. Returns the font file."""
    os.makedirs(font_dest)
    if font_dir:
        kind, font = "hylia", zelda.IGM_FONT
        files = [font] + sorted(f for f in os.listdir(font_dir)
                                if "license" in f.lower() or f.lower().startswith(("ofl", "readme")))
    else:
        kind, font, font_dir = "fusion-pixel", pixel_build.FONT, pixel_build.FONT_DIR
        files = [font, "OFL.txt"]
    for file in files:
        shutil.copyfile(os.path.join(font_dir, file), os.path.join(font_dest, file))
    with open(os.path.join(font_dest, FONT_FILE), "w", encoding="utf-8", newline="\n") as f:
        f.write(kind + "\n")
    return font


def font_used(path):
    """Which font the theme at path was built with: "hylia" or "fusion-pixel"."""
    with open(os.path.join(path, "font", FONT_FILE), encoding="utf-8") as f:
        return f.read().strip()


def build(out_dir, base_dir=None):
    """Write `<out_dir>/zelda-sync-roms/` (replacing it) and return its path. base_dir is the ToTK theme folder: its
    HYLIA.TTF and license are the font (else the bundled Fusion Pixel), and when it has every special entry's art
    (`systems.character_sources`) those entries get character cards instead of their line art."""
    dest = os.path.join(out_dir, THEME)
    shutil.rmtree(dest, ignore_errors=True)
    font_dir = base_dir if base_dir and os.path.isfile(os.path.join(base_dir, zelda.IGM_FONT)) else None
    font = _copy_font(os.path.join(dest, "font"), font_dir)
    _write_xml(capabilities(), os.path.join(dest, "capabilities.xml"))
    _write_xml(theme("./font/" + font), os.path.join(dest, "theme.xml"))
    for ratio in RATIOS:
        _write_xml(layout(ratio), os.path.join(dest, *layout_file(ratio).split("/")))
    os.makedirs(os.path.join(dest, "systems"))
    sources = systems.character_sources(base_dir) or {}
    for name in theme_names():
        path = os.path.join(dest, "systems", f"{name}.png")
        if name in sources:
            top = systems.TOP.get(systems.CHARACTERS[name][1], 0)
            characters.card(os.path.join(systems.TEMPLATES, f"{name}.png"), sources[name], top=top).save(path)
        else:
            shutil.copyfile(systems.card_path(name), path)
    with open(os.path.join(dest, "README.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("Generated by sync-roms, from the Zelda theme's system cards"
                + (" and, on the special entries, the ToTK theme's character art" if sources else "") + ".\n")
    return dest
