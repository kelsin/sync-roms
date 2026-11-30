"""Which Zelda card each ES-DE system shows: its Pixel icon id's card in `systems/`, else its own in `esde-systems/`."""
import os

from ... import store
from ..esde import systems as esde_systems

ZELDA_DIR = os.path.join(store.REPO_DATA, "themes", "zelda")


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
