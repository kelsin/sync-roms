"""Which Zelda card each ES-DE system shows: its Pixel icon id's card in `systems/`, else its own in `esde-systems/`; and
the character art the special entries show instead when the ToTK theme offers it."""
import os

from PIL import Image

from ... import store
from ..esde import systems as esde_systems

ZELDA_DIR = os.path.join(store.REPO_DATA, "themes", "zelda")
TEMPLATES = os.path.join(ZELDA_DIR, "esde-characters")  # <ES-DE name>.png: the card without its art
# special entry -> its art: ("totk", n) is the ToTK theme's skin/ic-<n>-f.png, ("repo", n) the repo's cards/<n>-f.png
CHARACTERS = {
    "auto-allgames": ("totk", "game"),
    "auto-lastplayed": ("totk", "recent"),
    "auto-favorites": ("totk", "favorite"),
    "androidapps": ("totk", "app"),
    "emulators": ("totk", "retroarch"),
    "custom-collections": ("repo", "rauru"),
    "androidgames": ("repo", "riju"),
}
TOP = {"mineru": 25, "riju": 40}  # art name -> source px its card's crop starts below the art's top, so the face clears the bottom fade; Mineru is kept so switching back to her is a one-line mapping change
SOURCE_SIZE = (156, 328)


def _find(folder, stem):
    """The path of `<stem>.png` in `folder`, the file name's case ignored, or None."""
    folder = os.path.join(ZELDA_DIR, folder)
    wanted = f"{stem}.png".lower()
    for file in os.listdir(folder):
        if file.lower() == wanted:
            return os.path.join(folder, file)
    return None


def card_path(es_name):
    """The absolute path of an ES-DE system's 336x480 card; KeyError naming the system when it has none."""
    icon = esde_systems.ICONS.get(es_name)
    path = (icon and _find("systems", icon)) or _find("esde-systems", es_name)
    if path is None:
        raise KeyError(f"no Zelda card for the ES-DE system {es_name}")
    return path


def character_sources(base_dir):
    """{ES-DE name: absolute path of its art} when base_dir (the ToTK theme folder) is given and every source is there
    at SOURCE_SIZE, else None (then every special entry keeps its line-art card)."""
    if not base_dir:
        return None
    sources = {}
    for name, (kind, art) in CHARACTERS.items():
        path = (os.path.join(base_dir, "skin", f"ic-{art}-f.png") if kind == "totk"
                else os.path.join(ZELDA_DIR, "cards", f"{art}-f.png"))
        try:
            with Image.open(path) as img:
                if img.size != SOURCE_SIZE:
                    return None
                img.load()
        except OSError:
            return None
        sources[name] = os.path.abspath(path)
    return sources
