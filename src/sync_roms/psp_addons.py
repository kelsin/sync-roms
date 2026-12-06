"""PSP games' add-ons in storage, copied to a card's PSP/ folder (PPSSPP's memory stick): os/psp/<title>/<rel> goes to
PSP/<rel> (GAME/<ID>/, TEXTURES/<ID>/, ...) for each synced psp ROM whose title is <title> or starts with "<title> - ".
Files are only ever added: never overwritten on the card and never removed from it."""
import os

from . import downloads, inventory, s3, ui

PREFIX = "os/psp/"


def _title(key):
    name = os.path.basename(key)
    return name.split(" (", 1)[0] if " (" in name else os.path.splitext(name)[0]


def _listing():
    return {k: v for k, v in inventory.files(PREFIX).items()
            if not k.endswith("/") and not os.path.basename(k).startswith("._") and os.path.basename(k) != ".DS_Store"
            and "__MACOSX" not in k.split("/")}


def jobs(game_keys, card_base):
    """Download jobs (key, path, size) of the add-on files that belong to the games, into card_base/PSP, in key order,
    each key and card path once (the first key in sorted order). A listing that can't be read warns and gives none."""
    titles = {_title(k) for k in game_keys if k.startswith("psp/")}
    if not titles:
        return []
    out, seen = [], set()
    try:
        listing = _listing()
    except s3.ERRORS as e:
        ui.warn(f"Couldn't list the PSP add-ons ({e})")
        return []
    for key, size in sorted(listing.items()):
        folder, _, rel = key[len(PREFIX):].partition("/")
        if rel and rel not in seen and any(t == folder or t.startswith(folder + " - ") for t in titles):
            seen.add(rel)
            downloads.add_job(out, key, os.path.join(card_base, "PSP"), rel, size)
    return out
