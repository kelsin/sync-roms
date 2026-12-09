"""The "Zelda" spruceOS theme: the ToTK theme with a Collections card for the main menu, collections shown and no
main menu title, carrying as data in options/ (docs/theme-options-format.md) the variants Kelsin or James (the title
picture: the Triforce and the name), each with the Grid list or, with the system cards at box art size, a Fullscreen Grid, a Carousel or a Text & Image list, so the device switches them without another theme. The system icons are always the
Zelda-style ones drawn here (data/themes/zelda/icons/), never the ToTK theme's own."""
import io
import json
import os
import shutil

from PIL import Image, ImageChops

from .pixel import frames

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
EXTRA_ICONS = (  # system icons the base theme lacks: drawn here like the others, and added to the theme
    "3ds", "atomiswave", "coco", "dsi", "fake08", "fbneo", "gamate", "gametank", "j2me", "jaguar", "loopy", "mkxp-z", "pc98",
    "pcfx", "saturn", "vic20")
APPS = (  # the apps whose icons (icons/app/<name>.png, 70x70) are drawn here, the ones the Pixel theme draws
    "SSH", "accentcolor", "backup", "bootlogo", "buttonreader", "cheevos", "emufresh", "ereader", "expertappswitch", "file", "firmwareupdate", "fnkey",
    "gallery", "gamelist", "iconfresh", "led", "menuswitch", "moonlight", "netplay", "pico8", "portmaster", "ppsspp", "quests", "random",
    "recents", "restore", "retroarch", "retroexpert", "rtc", "scraper", "songo", "sftpgo", "syncthing", "themegallery",
    "updater", "usb", "zitch")
GRID = {"systemSelectShowTextGridMode": False}  # the Grid list's pictures carry the system names, so no text under them
LOADING_ART = (0.30, 0.72)  # the band, as fractions of a frame's height, the loading frames' art is fitted into: below PyUI's title line (centred at 25%) and above its count line (80%), spruceOS#2090
LOADING = {"percent": {"x": 0.5, "y": 0.9}}  # the OTA screen's percent, centred under the count line (the shrunk art leaves no room beside it)
SCREENSAVER_SIZES = ((640, 480), (720, 480), (720, 720), (752, 560), (480, 800), (960, 720), (1024, 768), (1280, 720))
# the idle screen (spruceOS PyUI): a gold analog clock on dark Zonai swirls, bgImage the card's size of them (sync copies
# the top-level screensaver-<W>x<H>.png to screensaver.png), widget values in 640x480 units
SCREENSAVER = {
    "bgImage": "screensaver.png", "bgColor": "#000000", "overlayOpacity": 0, "blur": 0, "screensaverTimeoutSec": 300,
    "widgets": [{"type": "clock", "style": "analog", "x": 0.5, "y": 0.40, "fontSize": 144, "color": "#FFE599", "font": "HYLIA.TTF"},
                {"type": "date", "x": 0.5, "y": 0.82, "fontSize": 26, "color": "#FAF7DD", "font": "HYLIA.TTF"},
                {"type": "battery", "style": "pill", "x": 0.5, "y": 0.91, "fontSize": 20, "color": "#FFE599"}],
    "clockLayouts": {"analog": [{"x": 0.5, "y": 0.40, "fontSize": 144}, {"x": 0.5, "y": 0.82, "fontSize": 26},
                                {"x": 0.5, "y": 0.91, "fontSize": 20}],
                     "digital": [{"x": 0.5, "y": 0.42, "fontSize": 112}, {"x": 0.5, "y": 0.62, "fontSize": 28},
                                 {"x": 0.5, "y": 0.74, "fontSize": 20}]},
}
DEFAULT_VARIANT = "kelsin"  # the top-level files
DEFAULT_TITLE = "bg-title-kelsin.png"  # its title picture


VIEWS = (  # id suffix, name suffix, systemSelectViewType (None: the theme's default Grid list), box art cards instead of icons
    ("", "", None, False),
    ("-grid", " Fullscreen Grid", "FULLSCREEN_GRID", True),
    ("-carousel", " Carousel", "CAROUSEL", True),
    ("-text", " Text & Image", "TEXT_AND_IMAGE", True),
)
VIEW_SETTINGS = {
    "FULLSCREEN_GRID": {"systemSelectFullScreenGridTextOverlay": False,  # the card carries the system's name
                        "fullScreenGridSystemSelectMenuResizeType": "FIT"},  # PyUI's ZOOM crops the portrait card to a landscape slice
    "CAROUSEL": {"carouselSystemSelectPrimaryImgWidth": 30},  # PyUI's 40 (% of the screen) makes the selected card tower over its neighbours
}


def variants():
    """[(id, name, person id, view type, large)], the standard Kelsin and James first, then each view's."""
    return [(person + suffix, person_name + name, person, view, large)
            for suffix, name, view, large in VIEWS for person, person_name, _ in PEOPLE]
SHUTDOWN = "shutdown.png"  # PyUI's power-off picture, in every skin folder
SHUTDOWN_HEIGHT = 0.33  # PyUI scales the picture to fill this share of the screen height, so the file only sets the aspect and the sharpness of the source; sizes stay within the band so nothing is cropped or needlessly upscaled
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "themes", "zelda")


def _fit_loading(dest):
    """Shrink the art of each skin folder's five app_loading_0N.png frames into LOADING_ART's band, centred on where it
    was horizontally, so PyUI's title and count text lines stay clear of it. Frames already in the band are left alone."""
    names = [f"app_loading_0{n}.png" for n in range(1, 6)]
    for folder in sorted(os.listdir(dest)):
        path = os.path.join(dest, folder)
        if not (folder == "skin" or folder.startswith("skin_")) or not all(os.path.isfile(os.path.join(path, n)) for n in names):
            continue
        loaded = []
        for name in names:
            with Image.open(os.path.join(path, name)) as im:
                loaded.append((im.mode, im.convert("RGBA")))
        background = loaded[0][1].getpixel((0, 0))
        boxes = [b for b in (ImageChops.difference(im, Image.new("RGBA", im.size, background)).getbbox(alpha_only=False) for _, im in loaded) if b]
        if not boxes:
            continue
        left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
        right, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
        height = loaded[0][1].height
        band = round(LOADING_ART[0] * height), round(LOADING_ART[1] * height)
        if band[0] <= top and bottom <= band[1]:
            continue
        scale = min(1, (band[1] - band[0]) / (bottom - top))
        size = (max(1, round((right - left) * scale)), max(1, round((bottom - top) * scale)))
        at = (round((left + right - size[0]) / 2), round((band[0] + band[1] - size[1]) / 2))
        for name, (mode, im) in zip(names, loaded):
            out = Image.new("RGBA", im.size, background)
            out.paste(im.crop((left, top, right, bottom)).resize(size, Image.LANCZOS), at)
            out.convert(mode).save(os.path.join(path, name))


def _place_shutdown(dest):
    """Put SHUTDOWN, the picture PyUI draws at the top centre while the device powers off, in dest's skin/ and every
    skin_<W>x<H>/, resized by how the base scales that folder's art. PyUI scales the picture to fill a third of the screen height, so the file only sets the aspect and the source sharpness; its size is kept within that band so nothing is cropped or needlessly upscaled."""
    with Image.open(os.path.join(DATA, SHUTDOWN)) as source:
        source = source.convert("RGBA")
    for folder in sorted(os.listdir(dest)):
        if not (folder == "skin" or folder.startswith("skin_")) or not os.path.isdir(os.path.join(dest, folder)):
            continue
        k = 1 if folder == "skin" else frames.scale(dest, folder)
        width, height = source.width * k, source.height * k
        w, h = frames.screen(folder)
        k = min(1, w / width, SHUTDOWN_HEIGHT * h / height)
        size = (max(1, int(width * k + 0.5)), max(1, int(height * k + 0.5)))
        out = source if size == source.size else source.resize(size, Image.LANCZOS)
        out.save(os.path.join(dest, folder, SHUTDOWN))


def build(base_dir, out_dir):
    """Write <out_dir>/Zelda/ (replacing it): the base with the art laid over it, the default variant's files
    at the top level and every variant's own files in options/. Returns that path."""
    dest = os.path.join(out_dir, STYLE)
    if os.path.lexists(dest):
        shutil.rmtree(dest)
    shutil.copytree(base_dir, dest)
    skin = os.path.join(dest, "skin")
    os.makedirs(skin, exist_ok=True)
    _fit_loading(dest)
    _place_shutdown(dest)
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
            config.update(GRID)
            config["loadingScreens"] = LOADING
            config["screensaver"] = SCREENSAVER
            config.setdefault("hint", {})["contextbuttons"] = True  # PyUI's contextual bottom bar (the X Theme settings hint), with the stock theme's pills
            with open(path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=4, ensure_ascii=False)
    for folder in ("", "sel"):  # every icon drawn here replaces the base's, and adds the ones it lacks
        icons = os.path.join(dest, "icons", folder)
        os.makedirs(icons, exist_ok=True)
        for name in sorted(os.listdir(os.path.join(DATA, "icons", folder))):
            if name.endswith(".png"):
                shutil.copyfile(os.path.join(DATA, "icons", folder, name), os.path.join(icons, name))
    apps = os.path.join(dest, "icons", "app")
    os.makedirs(apps, exist_ok=True)
    for name in APPS:
        shutil.copyfile(os.path.join(DATA, "apps", f"{name}.png"), os.path.join(apps, f"{name}.png"))
    for w, h in SCREENSAVER_SIZES:
        name = f"screensaver-{w}x{h}.png"
        shutil.copyfile(os.path.join(DATA, "screensaver", name), os.path.join(dest, name))
    _write_options(dest)
    igm = {"name": STYLE, **IGM}
    if os.path.isfile(os.path.join(dest, IGM_FONT)):  # a missing font would only fall back to stock
        igm["font"] = {"path": IGM_FONT}
    with open(os.path.join(dest, "igm.json"), "w", encoding="utf-8") as f:
        json.dump(igm, f, indent=4)
        f.write("\n")
    return dest


def _write_options(dest):
    """Write dest's options/: the manifest and applied.json, and each variant's own files: the config*.json (with its
    system select view), skin/bg-title.png (the person) and the system icons (the small ones, or for a large variant the
    336x480 box art cards of systems/, which the view has room for) (docs/theme-options-format.md)."""
    options = os.path.join(dest, "options")
    configs = [n for n in sorted(os.listdir(dest)) if n.startswith("config") and n.endswith(".json")
               and os.path.isfile(os.path.join(dest, n))]
    titles = {person: title for person, _, title in PEOPLE}
    for variant, _, person, view, large in variants():
        folder = os.path.join(options, "variants", variant)
        for name in configs:
            with open(os.path.join(dest, name), encoding="utf-8") as f:
                config = json.load(f)
            if view:
                config["systemSelectViewType"] = view
                config.update(VIEW_SETTINGS.get(view, {}))
            _put(os.path.join(folder, name), json.dumps(config, indent=4, ensure_ascii=False).encode("utf-8"))
        with open(os.path.join(DATA, titles[person]), "rb") as f:
            _put(os.path.join(folder, "skin", "bg-title.png"), f.read())
        for sub in ("", "sel"):  # a card is both the icon and its selected one
            source = os.path.join(DATA, "systems") if large else os.path.join(DATA, "icons", sub)
            for name in sorted(os.listdir(source)):
                if name.endswith(".png"):
                    with open(os.path.join(source, name), "rb") as f:
                        data = f.read()
                    if view == "TEXT_AND_IMAGE" and sub == "sel":
                        data = _blank()  # PyUI draws a row's selected icon beside its text: the card is the picture on the right only
                    _put(os.path.join(folder, "icons", sub, name), data)
    manifest = {"formatVersion": 1, "variants": {"default": DEFAULT_VARIANT,
                                                "list": [{"id": v, "name": n} for v, n, *_ in variants()]}}
    for name, data in (("manifest.json", manifest), ("applied.json", {"variant": DEFAULT_VARIANT})):
        with open(os.path.join(options, name), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")


def _blank():
    """A 1x1 transparent PNG."""
    out = io.BytesIO()
    Image.new("RGBA", (1, 1)).save(out, "PNG")
    return out.getvalue()


def _put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
