"""DuckStation (PS1 memory cards per game, save states by serial)."""
import os
import re

from .. import serials

ID = "duckstation"
NAME = "DuckStation"
PACKAGE = "com.github.stenzek.duckstation"
SYSTEMS = ("psx",)
PULL = ("memcards", "savestates")
CARD = re.compile(r"(?P<name>.+)_\d\.mcd$", re.IGNORECASE)
SHARED = re.compile(r"shared_card_\d+\.mcd$", re.IGNORECASE)
STATE = re.compile(r"(?P<serial>.+)_(?:\d+|resume)\.sav$", re.IGNORECASE)
GLOBAL_STATE = re.compile(r"savestate_\d+\.sav$", re.IGNORECASE)
SERIAL = re.compile(r"[A-Z]{4}-\d{5}$", re.IGNORECASE)


def root(volume):
    return "/storage/emulated/0/Android/data/com.github.stenzek.duckstation/files"


def _names(local_root, folder):
    path = os.path.join(local_root, folder)
    return sorted(os.listdir(path)) if os.path.isdir(path) else ()


def scan(local_root):
    from . import Found
    cards, states = {}, {}
    for name in _names(local_root, "memcards"):
        m = CARD.match(name)
        if m and not SHARED.match(name):
            cards.setdefault(m["name"], []).append((f"memcards/{name}", "save"))
    for name in _names(local_root, "savestates"):
        m = STATE.match(name)
        if m and not GLOBAL_STATE.match(name):
            states.setdefault(serials.normalize(m["serial"]), []).append((f"savestates/{name}", "state"))
    found = []
    for name, files in cards.items():
        if SERIAL.match(name):
            found.append(Found(ID, SYSTEMS, (serials.normalize(name),), None, None, files))
        else:
            found.append(Found(ID, SYSTEMS, (), name, name, files))
    found.extend(Found(ID, SYSTEMS, (serial,), None, None, files) for serial, files in states.items())
    return found


def place(rel, found_ids, local_root):
    return rel
