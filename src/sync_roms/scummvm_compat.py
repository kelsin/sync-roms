"""Which games a layout's ScummVM release runs (`scummvm-compat.json`, made by tools/update_scummvm_compat.py)."""
from . import store


def data():
    return store.repo_json("scummvm-compat")


def release(layout_name: str) -> str | None:
    """The ScummVM release a layout ships, or None (`full` and layouts with no version)."""
    for s in store.repo_json("systems"):
        if s["bucket"] == "scummvm":
            return s.get("versions", {}).get(layout_name)
    return None


def runs(layout_name: str, game_id: str) -> bool:
    """False when the layout's release doesn't list the game or lists it Broken; True with no version."""
    v = release(layout_name)
    if v is None:
        return True
    return data().get(v, {}).get(game_id, "Broken") != "Broken"
