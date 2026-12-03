"""`os/scummvm/games.json`: `{zip file name: {"version", "id", "size"}}`, written only by `exo import`.

`version` is the folder (under the zip's top folder, '/'-separated) a card gets, `id` the `engine:gameid` ScummVM
runs it as, `size` the unpacked bytes of that version.
"""
import json

from . import shared

KEY = "os/scummvm/games.json"
BUCKET = "scummvm"


def _parse(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"{KEY} isn't a JSON object")
    return data


def _dump(data):
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def load():
    return shared.load(KEY, _parse, {})


def update(changes):
    """Merge {zip name: entry} into the storage file (read fresh), keys sorted."""
    def change(data):
        data.update(changes)
        return dict(sorted(data.items()))
    return shared.update(KEY, _parse, {}, change, _dump)


def remove(names):
    """Drop the entries of the zip names from the storage file (read fresh), in one write."""
    names = set(names)

    def change(data):
        for name in names:
            data.pop(name, None)
    return shared.update(KEY, _parse, {}, change, _dump)
