"""The "ToTK - James" spruceOS theme: the ToTK theme with the Triforce and "James" as its title picture (in its preview
too), a Collections card for the main menu, collections shown and no main menu title. Its options/ (docs/theme-options-format.md) offer a "Vertical" variant: the
system list as text with the system's picture beside it, like Collections. It has no palette, so it is built once."""
import json
import os
import shutil

from PIL import Image

STYLE = "ToTK - James"
BASE = "ToTK"
PALETTES = False
CHARACTERS = ("sidon", "riju", "mineru", "rauru")
COLLECTIONS = "rauru"  # the character whose cards are the main menu's Collections card
IGM = {  # the in-game menu's igm.json (spruceOS 4.5.0+), in the ToTK base theme's own colours
    "colors": {
        "dim_bg": "#000000D9",
        "panel_bg": "#00000000",
        "selection": "#E1E1E14D",  # ToTK's see-through white list highlight (skin/bg-list-s.png)
        "accent": "#FFA800FF",  # the base's total.color gold
        "title_line": "#AAAAAA66",  # the base's grid.color
        "text": "#FFFFFFFF",
        "text_selected": "#FFFFFFFF",
        "text_title": "#FFA800FF",
        "battery": "#FFFFFFFF",
    },
}
IGM_FONT = "HYLIA.TTF"  # at the base theme's root, its title and grid font
VARIANTS = (("grid", "Grid"), ("vertical", "Vertical"))  # the first is the default, the top-level files
VERTICAL = {"systemSelectViewType": "TEXT_AND_IMAGE"}  # PyUI's system list view, a GRID_VIEW when unset
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "themes", "totk-james")


def build(base_dir, out_dir, palette=None):
    """Write <out_dir>/ToTK - James/ (replacing it): the base with the art laid over it. Returns that path."""
    return build_named(base_dir, out_dir, STYLE, "bg-title.png")


def put_system_icons(dest):
    """Replace the theme's system icons (icons/<id>.png and icons/sel/<id>.png) with DATA's, for the ids it has."""
    for folder in ("", "sel"):
        icons = os.path.join(dest, "icons", folder)
        if not os.path.isdir(icons):
            continue
        for name in sorted(os.listdir(icons)):
            art = os.path.join(DATA, "icons", folder, name)
            if name.endswith(".png") and os.path.isfile(art):
                shutil.copyfile(art, os.path.join(icons, name))


def build_named(base_dir, out_dir, style, title):
    """Write <out_dir>/<style>/ (replacing it): the base with the cards and DATA's title picture `title` laid over it,
    named style. Returns that path."""
    dest = os.path.join(out_dir, style)
    if os.path.lexists(dest):
        shutil.rmtree(dest)
    shutil.copytree(base_dir, dest)
    skin = os.path.join(dest, "skin")
    os.makedirs(skin, exist_ok=True)
    shutil.copyfile(os.path.join(DATA, title), os.path.join(skin, "bg-title.png"))
    preview = os.path.join(dest, "preview.png")
    if os.path.isfile(preview):  # the base's preview is a screenshot with its bg-title.png drawn at the top left
        with Image.open(preview) as shot, Image.open(os.path.join(DATA, title)) as title:
            mode, shot = shot.mode, shot.convert("RGBA")
            shot.paste(title.convert("RGBA"), (0, 0))
            shot.convert(mode).save(preview)
    for character in CHARACTERS:
        for state in ("f", "n"):
            card = os.path.join(DATA, "cards", f"{character}-{state}.png")
            shutil.copyfile(card, os.path.join(skin, f"ic-collection-{character}-{state}.png"))
            if character == COLLECTIONS:
                shutil.copyfile(card, os.path.join(skin, f"ic-collection-{state}.png"))
    put_system_icons(dest)
    for name in sorted(os.listdir(dest)):
        path = os.path.join(dest, name)
        if name.startswith("config") and name.endswith(".json") and os.path.isfile(path):
            with open(path, encoding="utf-8-sig") as f:
                config = json.load(f)
            config["name"] = style
            config["mainMenuTitle"] = ""
            config["collectionsEnabled"] = True  # PyUI's Show Collections, off when the theme doesn't set it
            with open(path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=4, ensure_ascii=False)
    _write_options(dest)
    igm = {"name": style, **IGM}
    if os.path.isfile(os.path.join(dest, IGM_FONT)):  # a missing font would only fall back to stock
        igm["font"] = {"path": IGM_FONT}
    with open(os.path.join(dest, "igm.json"), "w", encoding="utf-8") as f:
        json.dump(igm, f, indent=4)
        f.write("\n")
    return dest


def _write_options(dest):
    """Write dest's options/: the manifest and applied.json, and each variant's config*.json (docs/theme-options-format.md)."""
    options = os.path.join(dest, "options")
    for name in sorted(os.listdir(dest)):
        path = os.path.join(dest, name)
        if not (name.startswith("config") and name.endswith(".json") and os.path.isfile(path)):
            continue
        with open(path, encoding="utf-8") as f:
            config = json.load(f)
        for variant, _ in VARIANTS:
            folder = os.path.join(options, "variants", variant)
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                json.dump({**config, **(VERTICAL if variant == "vertical" else {})}, f, indent=4, ensure_ascii=False)
    default = VARIANTS[0][0]
    manifest = {"formatVersion": 1, "variants": {"default": default, "list": [{"id": v, "name": n} for v, n in VARIANTS]}}
    for name, data in (("manifest.json", manifest), ("applied.json", {"variant": default})):
        with open(os.path.join(options, name), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
