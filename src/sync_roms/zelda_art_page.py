"""The Zelda art page: every picture of the Zelda spruceOS theme and where its files go, and its writer."""
import os
import re
import shutil

from PIL import Image

from . import collections_page, store
from .custom_themes import zelda
from .pixel_art_page import _section, _Writer

TEMPLATE_DIR = os.path.join(store.REPO_DATA, "zelda-page")
BASE_URL = "https://github.com/spruceUI/PyUI-Themes"
SHRINK = 3  # card previews are a third of their size
COLLECTION_DIRS = (("Imgs", [336, 480]), ("Imgs_med", [210, 300]), ("Imgs_small", [140, 200]))


def _credit():
    """The Credits paragraph of the theme's README, as one line."""
    with open(os.path.join(zelda.DATA, "README.md"), encoding="utf-8") as f:
        text = f.read()
    lines = text.split("## Credits", 1)[1].splitlines()
    parts = (re.sub(r"^\s*-\s*", "", ln).strip().rstrip(".:") for ln in lines if ln.strip() and "http" not in ln)
    return ". ".join(parts) + "."


def _pngs(*parts):
    folder = os.path.join(zelda.DATA, *parts)
    return sorted(f[:-4] for f in os.listdir(folder) if f.endswith(".png"))


def _open(*parts):
    with Image.open(os.path.join(zelda.DATA, *parts)) as im:
        return im.convert("RGBA")


def _card(w, label, name, img, files, status, note=None):
    """An item shown at a third of its size, the full-size picture saved beside it."""
    full_name = f"{w.stem(name)}-full.png"
    img.save(os.path.join(w.dir, full_name))
    small = img.resize((max(1, img.width // SHRINK), max(1, img.height // SHRINK)), Image.LANCZOS)
    item = w.image_item(label, name, small, files, note=note, status=status)
    item["full"] = f"img/{w.section}/{full_name}"
    return item


def _icons(img_dir):
    w = _Writer(img_dir, "icons")
    items = []
    for icon in _pngs("icons"):
        img, sel = _open("icons", f"{icon}.png"), _open("icons", "sel", f"{icon}.png")
        sel_item = w.image_item(icon, f"{icon}-sel", sel, [])
        paths = [f"icons/{icon}.png", f"icons/sel/{icon}.png"] + [
            f"options/variants/{v[0]}/icons/{d}{icon}.png" for v in zelda.variants() if not v[4] for d in ("", "sel/")]
        files = [{"path": p, "size": [img.width, img.height]} for p in paths]
        items.append(w.image_item(icon, icon, img, files, sel=sel_item["img"],
                                  status="added" if icon in zelda.EXTRA_ICONS else "replaces"))
    return _section("icons", "System icons", items)


def _systems(img_dir):
    w = _Writer(img_dir, "systems")
    large = [v for v in zelda.variants() if v[4]]
    items = []
    for sid in _pngs("systems"):
        files = [{"path": f"options/variants/{v[0]}/{d}{sid}.png", "size": [336, 480]}
                 for v in large for d in ("icons/", "icons/sel/") if d == "icons/" or v[3] != "TEXT_AND_IMAGE"]
        items.append(_card(w, sid, sid, _open("systems", f"{sid}.png"), files, "added"))
    return _section("systems", "System cards", items)


def _menu(img_dir):
    w = _Writer(img_dir, "menu")
    items = []
    for character in zelda.CHARACTERS:
        for state in ("f", "n"):
            files = [{"path": f"skin/ic-collection-{character}-{state}.png", "size": [156, 328]}]
            if character == zelda.COLLECTIONS:
                files.append({"path": f"skin/ic-collection-{state}.png", "size": [156, 328]})
            items.append(_card(w, f"{character}-{state}", f"{character}-{state}", _open("cards", f"{character}-{state}.png"),
                               files, "added"))
    return _section("menu", "Character art", items)


def _collections(img_dir):
    w = _Writer(img_dir, "collections")
    items = []
    for cid in _pngs("collections", "Imgs"):
        files = [{"path": f"Collections/Zelda/{d}/{cid}.png", "size": s} for d, s in COLLECTION_DIRS]
        items.append(_card(w, cid, cid, _open("collections", "Imgs", f"{cid}.png"), files, "added"))
    return _section("collections", "Collection art", items)


def _apps(img_dir):
    w = _Writer(img_dir, "apps")
    items = []
    for app in zelda.APPS:
        img = _open("apps", f"{app}.png")
        items.append(w.image_item(app, app, img, [{"path": f"icons/app/{app}.png", "size": [img.width, img.height]}],
                                  status="either"))
    return _section("apps", "App icons", items)


def _titles(img_dir):
    w = _Writer(img_dir, "titles")
    items = []
    for pid, name, file in zelda.PEOPLE:
        img = _open(file)
        paths = ["skin/bg-title.png"] if pid == zelda.DEFAULT_VARIANT else []
        paths += [f"options/variants/{v[0]}/skin/bg-title.png" for v in zelda.variants() if v[2] == pid]
        items.append(w.image_item(name, pid, img, [{"path": p, "size": [img.width, img.height]} for p in paths],
                                  status="replaces"))
    return _section("titles", "Title pictures", items)


def _screensaver(img_dir):
    w = _Writer(img_dir, "screensaver")
    items = []
    for width, height in zelda.SCREENSAVER_SIZES:
        name = f"screensaver-{width}x{height}.png"
        items.append(_card(w, f"{width}x{height}", f"{width}x{height}", _open("screensaver", name),
                           [{"path": name, "size": [width, height]}], "added"))
    return _section("screensaver", "Screensaver backgrounds", items)


def sections(img_dir):
    """Write the PNGs under img_dir (one folder per section) and describe them for the page."""
    return [_icons(img_dir), _systems(img_dir), _menu(img_dir), _collections(img_dir), _apps(img_dir),
            _titles(img_dir), _screensaver(img_dir)]


def write(out_dir):
    """Build the page in out_dir, emptied first: index.html (page.html with its data), page.css, page.js and img/."""
    shutil.rmtree(out_dir, ignore_errors=True)
    img_dir = os.path.join(out_dir, "img")
    os.makedirs(img_dir)
    secs = sections(img_dir)
    files = {}
    for name in ("page.html", "page.css", "page.js"):
        with open(os.path.join(TEMPLATE_DIR, name), encoding="utf-8") as f:
            files[name] = f.read()
    data = {"variants": [{"id": v[0], "name": v[1]} for v in zelda.variants()],
            "base": {"name": zelda.BASE, "url": BASE_URL, "credit": _credit()}, "sections": secs}
    store.write_text(os.path.join(out_dir, "index.html"), collections_page.fill(files["page.html"], data))
    for name in ("page.css", "page.js"):
        store.write_text(os.path.join(out_dir, name), files[name])
