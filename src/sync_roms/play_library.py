"""The local library of unpacked `play` games: `<data dir>/play/<system>/<stem>/` (`play.json` plus `game/`)."""
import datetime
import json
import os
import shutil

from . import store

FILE = "play.json"


def folder(system: str, stem: str) -> str:
    return os.path.join(store.data_dir(), "play", system, stem)


def game_dir(system: str, stem: str) -> str:
    return os.path.join(folder(system, stem), "game")


def played(system: str, stem: str) -> dict | None:
    try:
        with open(os.path.join(folder(system, stem), FILE), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def mark(system: str, stem: str, tag: str):
    old = played(system, stem) or {}
    count = old.get("count", 0)
    count = (count if isinstance(count, int) else 0) + 1
    os.makedirs(folder(system, stem), exist_ok=True)
    store.write_json(os.path.join(folder(system, stem), FILE),
                     {"tag": tag, "count": count, "played": datetime.date.today().isoformat()})


def _size(path: str) -> int:
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def local() -> list[tuple[str, str, int]]:
    base = os.path.join(store.data_dir(), "play")
    out = []
    if not os.path.isdir(base):
        return out
    for system in sorted(os.listdir(base)):
        sdir = os.path.join(base, system)
        if not os.path.isdir(sdir):
            continue
        for stem in sorted(os.listdir(sdir)):
            if os.path.isfile(os.path.join(sdir, stem, FILE)):
                out.append((system, stem, _size(os.path.join(sdir, stem))))
    return out


def reset(system: str, stem: str):
    shutil.rmtree(folder(system, stem), ignore_errors=True)
