"""The "Zelda" spruceOS theme: the ToTK theme with a Collections card for the main menu, collections shown and no
main menu title, carrying as data in options/ (docs/theme-options-format.md) the variants Kelsin or James (the title
picture: the Triforce and the name), Outline or Original (the system icons: the ToTK theme's own, or the Zelda-style ones
drawn here) and, for each of those, a Vertical system list (the system's picture beside its text, like Collections), so the
device switches them without another theme."""
import json
import os
import shutil

from PIL import Image

STYLE = "Zelda"
BASE = "ToTK"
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
PEOPLE = (("kelsin", "Kelsin", "bg-title-kelsin.png"), ("james", "James", "bg-title-james.png"))  # id, name, title picture
ICONS = (("outline", "Outline"), ("original", "Original"))  # the ToTK theme's own icons, or the ones drawn here
VERTICAL = {"systemSelectViewType": "TEXT_AND_IMAGE"}  # PyUI's system list view, a GRID_VIEW when unset
EXTRA_ICONS = ("atomiswave", "jaguar", "pc98", "saturn")  # system icons the base theme lacks: drawn here and added to every variant, Outline too
GRID = {"systemSelectShowTextGridMode": False}  # the Grid list's pictures carry the system names, so no text under them
DEFAULT_VARIANT = "kelsin-outline"  # the top-level files
DEFAULT_TITLE = "bg-title-kelsin.png"  # its title picture


def variants():
    """[(id, name, person id, icons id, vertical)]: Grid lists first (the default is the first), then Vertical."""
    out = []
    for vertical in (False, True):
        for icons, icons_name in ICONS:
            for person, person_name, _ in PEOPLE:
                out.append((f"{person}-{icons}" + ("-vertical" if vertical else ""),
                            f"{person_name} - {icons_name}" + (" - Vertical" if vertical else ""), person, icons, vertical))
    return out
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "themes", "zelda")


def build(base_dir, out_dir):
    """Write <out_dir>/Zelda/ (replacing it): the base with the art laid over it, the default variant's files
    at the top level and every variant's own files in options/. Returns that path."""
    dest = os.path.join(out_dir, STYLE)
    if os.path.lexists(dest):
        shutil.rmtree(dest)
    shutil.copytree(base_dir, dest)
    skin = os.path.join(dest, "skin")
    os.makedirs(skin, exist_ok=True)
    title = DEFAULT_TITLE
    shutil.copyfile(os.path.join(DATA, title), os.path.join(skin, "bg-title.png"))
    preview = os.path.join(dest, "preview.png")
    if os.path.isfile(preview):  # the base's preview is a screenshot with its bg-title.png drawn at the top left
        with Image.open(preview) as shot, Image.open(os.path.join(DATA, title)) as pic:
            mode, shot = shot.mode, shot.convert("RGBA")
            shot.paste(pic.convert("RGBA"), (0, 0))
            shot.convert(mode).save(preview)
    for character in CHARACTERS:
        for state in ("f", "n"):
            card = os.path.join(DATA, "cards", f"{character}-{state}.png")
            shutil.copyfile(card, os.path.join(skin, f"ic-collection-{character}-{state}.png"))
            if character == COLLECTIONS:
                shutil.copyfile(card, os.path.join(skin, f"ic-collection-{state}.png"))
    for name in sorted(os.listdir(dest)):
        path = os.path.join(dest, name)
        if name.startswith("config") and name.endswith(".json") and os.path.isfile(path):
            with open(path, encoding="utf-8-sig") as f:
                config = json.load(f)
            config["name"] = STYLE
            config["mainMenuTitle"] = ""
            config["collectionsEnabled"] = True  # PyUI's Show Collections, off when the theme doesn't set it
            config.update(GRID)  # the default variant is a Grid list
            with open(path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=4, ensure_ascii=False)
    for folder in ("", "sel"):
        for name in EXTRA_ICONS:
            icons = os.path.join(dest, "icons", folder)
            os.makedirs(icons, exist_ok=True)
            shutil.copyfile(os.path.join(DATA, "icons", folder, f"{name}.png"), os.path.join(icons, f"{name}.png"))
    _write_options(dest)
    igm = {"name": STYLE, **IGM}
    if os.path.isfile(os.path.join(dest, IGM_FONT)):  # a missing font would only fall back to stock
        igm["font"] = {"path": IGM_FONT}
    with open(os.path.join(dest, "igm.json"), "w", encoding="utf-8") as f:
        json.dump(igm, f, indent=4)
        f.write("\n")
    return dest


def _icons(dest, source):
    """{path under the theme: file} of the system icons (icons/<id>.png and icons/sel/<id>.png) the theme at dest has
    and DATA's icons/ also draws, from source's folder (dest itself or DATA)."""
    out = {}
    for folder in ("", "sel"):
        icons = os.path.join(dest, "icons", folder)
        if not os.path.isdir(icons):
            continue
        for name in sorted(os.listdir(icons)):
            if name.endswith(".png") and os.path.isfile(os.path.join(DATA, "icons", folder, name)):
                out["/".join(filter(None, ("icons", folder, name)))] = os.path.join(source, *filter(None, (folder, name)))
    return out


def _write_options(dest):
    """Write dest's options/: the manifest and applied.json, and each variant's own files: the config*.json (the system list's view type and
    whether Grid shows names), skin/bg-title.png (the person) and the system icons (Outline: the base's, from dest itself; Original: DATA's)
    (docs/theme-options-format.md)."""
    options = os.path.join(dest, "options")
    configs = [n for n in sorted(os.listdir(dest)) if n.startswith("config") and n.endswith(".json")
               and os.path.isfile(os.path.join(dest, n))]
    titles = {person: title for person, _, title in PEOPLE}
    sources = {"outline": _icons(dest, os.path.join(dest, "icons")), "original": _icons(dest, os.path.join(DATA, "icons"))}
    for variant, _, person, icons, vertical in variants():
        folder = os.path.join(options, "variants", variant)
        for name in configs:
            with open(os.path.join(dest, name), encoding="utf-8") as f:
                config = json.load(f)
            _put(os.path.join(folder, name), json.dumps({**config, **(VERTICAL if vertical else GRID)}, indent=4,
                                                         ensure_ascii=False).encode("utf-8"))
        with open(os.path.join(DATA, titles[person]), "rb") as f:
            _put(os.path.join(folder, "skin", "bg-title.png"), f.read())
        for rel, path in sources[icons].items():
            with open(path, "rb") as f:
                _put(os.path.join(folder, *rel.split("/")), f.read())
    manifest = {"formatVersion": 1, "variants": {"default": DEFAULT_VARIANT,
                                                "list": [{"id": v, "name": n} for v, n, *_ in variants()]}}
    for name, data in (("manifest.json", manifest), ("applied.json", {"variant": DEFAULT_VARIANT})):
        with open(os.path.join(options, name), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")


def _put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
