"""The pixel art page: every picture sync-roms draws for its spruceOS pixel themes and the systems only its ES-DE
Pixel theme draws, and its writer."""
import json
import os
import re
import shutil
import tempfile

from PIL import Image

from . import collections_page, custom_themes, store, ui
from .custom_themes import palettes, pixel_options
from .custom_themes.pixel import app_icons, build, frames, ids, menu, ui_settings, ui_status, variants
from .custom_themes.pixel.sprite import COLORS, INK, render

PALETTE = "SNES"
TEMPLATE_DIR = os.path.join(store.REPO_DATA, "pixel-art-page")


def _size(theme_dir, rel, fixed=None):
    """A file's size in the built theme, else `fixed`, else None."""
    if theme_dir:
        path = os.path.join(theme_dir, *rel.split("/"))
        if os.path.isfile(path):
            with Image.open(path) as im:
                return list(im.size)
    return list(fixed) if fixed else None


class _Writer:
    """Writes one section's PNGs (one pixel per art pixel) and describes each as an item."""

    def __init__(self, img_dir, section):
        self.dir = os.path.join(img_dir, section)
        self.section = section
        self.used = set()
        os.makedirs(self.dir, exist_ok=True)

    def stem(self, name):
        stem = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
        base, n = stem, 2
        while stem in self.used:
            stem, n = f"{base}_{n}", n + 1
        self.used.add(stem)
        return stem

    def image_item(self, label, name, img, files, note=None, **extra):
        """An item whose picture is a ready PIL image, saved as it is."""
        stem = self.stem(name)
        img.save(os.path.join(self.dir, f"{stem}.png"))
        item = {"label": label, "img": f"img/{self.section}/{stem}.png", "w": img.width, "h": img.height,
                "files": files, **extra}
        if note:
            item["note"] = note
        return item

    def item(self, label, name, draw, files, dim=True, note=None):
        stem = self.stem(name)
        sprite = draw()
        sel = render(sprite, 1, "sel")
        sel.save(os.path.join(self.dir, f"{stem}.png"))
        item = {"label": label, "img": f"img/{self.section}/{stem}.png", "w": sel.width, "h": sel.height, "files": files}
        if dim:
            render(sprite, 1, "n").save(os.path.join(self.dir, f"{stem}-n.png"))
            item["dim"] = f"img/{self.section}/{stem}-n.png"
        if note:
            item["note"] = note
        return item


def _section(sid, title, items):
    return {"id": sid, "title": title, "items": items}


def _file_stem(rel):
    name = rel.rsplit("/", 1)[-1]
    return name[:-4] if name.endswith(".png") else name


def _variant_files(theme_dir, rels, variant=None, fixed=None):
    """The files of pictures every variant shares (variant None: the top-level paths), or of one variant's own:
    Consoles is the top-level theme and also sits in options/variants/consoles/, Controllers only there. Sizes
    come from the top-level file."""
    sizes = {rel: _size(theme_dir, rel, fixed) for rel in rels}
    if variant is None:
        return [{"path": rel, "size": sizes[rel]} for rel in rels]
    label = f"{variant.capitalize()} variant"
    paths = [(rel, rel) for rel in rels] if variant == "consoles" else []
    paths += [(f"options/variants/{variant}/{rel}", rel) for rel in rels]
    return [{"path": path, "size": sizes[rel], "theme": label} for path, rel in paths]


def _menu(img_dir, theme_dir):
    from .custom_themes.esde import systems as esde_systems
    esde = {key: name for name, key in esde_systems.MENU.items()}  # the sprites the ES-DE Pixel theme reuses
    w = _Writer(img_dir, "menu")
    entries = [(key, key, draw, key.capitalize(), None) for key, draw in menu.SPRITES.items()]
    entries += [("game-consoles", "game", menu.handheld, "Games (Consoles variant)", "consoles"),
                ("game-controllers", "game", menu.controller, "Games (Controllers variant)", "controllers")]
    items = []
    for name, key, draw, label, variant in entries:
        rels = [f"skin/ic-{key}-{s}.png" for s in ("n", "f")]
        files = _variant_files(theme_dir, rels, variant, build.MENU_SIZE)
        if name in esde:
            files += [{"path": f"systems/{d}/{esde[name]}.png", "size": list(build.ICON_SIZE), "theme": "Pixel ES-DE"}
                      for d in ("consoles", "controllers")]
        items.append(w.item(label, name, draw, files))
    return _section("menu", "Menu icons", items)


VARIANT_OF_PART = {"console": "consoles", "pad": "controllers"}  # the Pixel theme's variants


def _system_files(theme_dir, icon, variant=None):
    return _variant_files(theme_dir, [f"icons/{icon}.png", f"icons/sel/{icon}.png"], variant, build.ICON_SIZE)


def _systems(img_dir, theme_dir):
    consoles, controllers = build.systems("CONSOLES"), build.systems("CONTROLLERS")
    sections = []
    for sid, title, source, shared_only, variant in (
            ("systems-shared", "System icons (both variants)", consoles, True, None),
            ("systems-consoles", "System icons (Consoles variant)", consoles, False, "consoles"),
            ("systems-controllers", "System icons (Controllers variant)", controllers, False, "controllers")):
        w = _Writer(img_dir, sid)
        items = [w.item(ids.IDS.get(icon, icon), icon, draw, _system_files(theme_dir, icon, variant))
                 for icon, draw in source.items() if (consoles[icon] is controllers[icon]) == shared_only]
        sections.append(_section(sid, title, items))
    return sections


def _esde_systems(img_dir):
    """The systems only the ES-DE Pixel theme draws, as in its systems/consoles|controllers/<ES-DE name>.png."""
    from .custom_themes.esde import systems as esde_systems
    with open(os.path.join(store.REPO_DATA, "systems.json"), encoding="utf-8") as f:
        names = {}
        for entry in json.load(f):
            names.setdefault(entry["folders"].get("esde"), entry["name"])
    sections = []
    for sid, title, kind, folders in (
            ("esde-shared", "ES-DE system icons (both variants)", "CONSOLES", ("consoles", "controllers")),
            ("esde-consoles", "ES-DE system icons (Consoles variant)", "CONSOLES", ("consoles",)),
            ("esde-controllers", "ES-DE system icons (Controllers variant)", "CONTROLLERS", ("controllers",))):
        w = _Writer(img_dir, sid)
        items = []
        for name, draws in esde_systems.EXTRA.items():
            if (draws["CONSOLES"] is draws["CONTROLLERS"]) == (sid == "esde-shared"):
                files = [{"path": f"systems/{d}/{name}.png", "size": list(build.ICON_SIZE), "theme": "Pixel ES-DE"}
                         for d in folders]
                label = names.get(name) or esde_systems.SPECIAL_TITLES.get(name, name)
                items.append(w.item(label, name, draws[kind], files))
        sections.append(_section(sid, title, items))
    return sections


def _regions(img_dir, theme_dir):
    w = _Writer(img_dir, "regions")
    items = []
    for icon, regions in variants.VARIANTS.items():
        for region, parts in regions.items():
            for part, draw in parts.items():
                used = region == variants.REGION.get(icon, variants.DEFAULT[icon])
                label = f"{ids.IDS.get(icon, icon)} — {region.upper()} {part}"
                items.append(w.item(label, f"{icon}-{region}-{part}", draw,
                                    _system_files(theme_dir, icon, VARIANT_OF_PART[part]) if used else [],
                                    note="used by the themes" if used else "not used by the themes"))
    return _section("regions", "Regional variants", items)


def _ui(img_dir, theme_dir, sid, title, module, always=False):
    """Icons build draws only over a file the base theme has (apps: always, at APP_SIZE), in the selected state."""
    w = _Writer(img_dir, sid)
    items = []
    for rel, draw in module.ICONS.items():
        size = _size(theme_dir, rel, app_icons.APP_SIZE if always else getattr(module, "CREATE", {}).get(rel))
        items.append(w.item(_file_stem(rel), _file_stem(rel), draw, [{"path": rel, "size": size}], dim=False,
                            note="not in the SPRUCE base" if size is None else None))
    return _section(sid, title, items)


def sprite_sections(img_dir, theme_dir=None):
    """Write the sprite PNGs under img_dir (one folder per section) and describe them for the page."""
    return [_menu(img_dir, theme_dir), *_systems(img_dir, theme_dir), _regions(img_dir, theme_dir),
            *_esde_systems(img_dir),
            _ui(img_dir, theme_dir, "apps", "App icons", app_icons, always=True),
            _ui(img_dir, theme_dir, "settings", "Settings icons", ui_settings),
            _ui(img_dir, theme_dir, "status", "Status and buttons", ui_status)]


# The frames that are pictures: the hint pills of PyUI's contextual bottom bar (it shows only A, B and X today; the
# others are ready for when it does). The A/B icons are copies of the A and B pills, and the bars, panels and boxes,
# and the frames nothing (or only one device) loads, stay off the page.
ICON_FRAMES = tuple(f"context-{name}" for name in ("a", "b", "x", "y", "menu", "select", "start"))


def build_frames_theme(base_dir, out_dir):
    """Build the Consoles theme in the page's palette from base_dir; returns (theme_dir, {"skin/<file>": Canvas})."""
    canvases = {}
    theme = build.build_theme(base_dir, out_dir, pixel_options.STYLE, "CONSOLES",
                              palettes.get(PALETTE), canvases=canvases)
    return theme, {k: v for k, v in canvases.items() if k.startswith("skin/")}


def frame_section(img_dir, canvases):
    """One item per ICON_FRAMES frame the theme drew (its cell grid, one pixel per cell)."""
    w = _Writer(img_dir, "palette-icons")
    for key in sorted(frames.FRAMES):
        if _file_stem(key) in ICON_FRAMES and key not in canvases:
            ui.warn(f"The frame {key} has no canvas in the base theme, so it won't show on the pixel art page")
    items = [w.image_item(_file_stem(key), _file_stem(key), canvas.cell_image(),
                          [{"path": key, "size": list(canvas.size)}], cell=canvas.cell)
             for key, canvas in sorted(canvases.items(), key=lambda kv: kv[0].rsplit("/", 1)[-1])
             if _file_stem(key) in ICON_FRAMES]
    return _section("palette-icons", "Palette icons", items)


def box_section(img_dir):
    """One item per collection box picture, shown at a quarter of its 336x480."""
    folder = os.path.join(store.REPO_DATA, "themes", "art-book-next", "art-box", "Imgs")
    w = _Writer(img_dir, "boxes")
    items = []
    for name in sorted(f[:-4] for f in os.listdir(folder) if f.endswith(".png")):
        file = f"{name}.png"
        with Image.open(os.path.join(folder, file)) as im:
            small = im.convert("RGB").resize((im.width // 4, im.height // 4), Image.NEAREST)
        files = [{"path": f"Collections/{d}/<collection name>.png", "size": s}
                 for d, s in (("Imgs", [336, 480]), ("Imgs_med", [210, 300]), ("Imgs_small", [140, 200]))]
        items.append(w.image_item(name, name, small, files))
    return _section("boxes", "Collection box art", items)


def write(out_dir, base_dir=None):
    """Build the page in out_dir, emptied first: index.html (page.html with its data), page.css, page.js and img/.
    base_dir defaults to the Consoles theme's base from storage (custom_themes.fetch_base raises BaseMissing or
    DownloadFailed)."""
    if base_dir is None:
        base_dir = custom_themes.fetch_base(pixel_options.BASE)
    shutil.rmtree(out_dir, ignore_errors=True)
    img_dir = os.path.join(out_dir, "img")
    os.makedirs(img_dir)
    with tempfile.TemporaryDirectory() as tmp:
        theme, canvases = build_frames_theme(base_dir, tmp)
        sections = [*sprite_sections(img_dir, theme), frame_section(img_dir, canvases), box_section(img_dir)]
    files = {}
    for name in ("page.html", "page.css", "page.js"):
        with open(os.path.join(TEMPLATE_DIR, name), encoding="utf-8") as f:
            files[name] = f.read()
    data = {"palette": PALETTE, "sections": sections, "colors": {**COLORS, "ink": INK}}  # colors: the brief's
    store.write_text(os.path.join(out_dir, "index.html"), collections_page.fill(files["page.html"], data))
    for name in ("page.css", "page.js"):
        store.write_text(os.path.join(out_dir, name), files[name])
