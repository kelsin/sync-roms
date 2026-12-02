"""The user's collections: one file per collection in ~/.sync-roms/collections/ (never in the repo or storage)."""
import json
import os

from . import frontend, store, ui

SURPRISE = "surprise"


def collections_dir():
    return os.path.join(store.data_dir(), "collections")


def _clean_games(games):
    """The usable games (dicts with a text system and bucket; files kept only as text keys) and whether any was
    changed or dropped."""
    out = []
    for game in games:
        if store._game_keys(game) is None:
            continue
        game = dict(game)
        if isinstance(game.get("files"), list):
            game["files"] = [k for k in game["files"] if isinstance(k, str) and k]
        else:
            game.pop("files", None)
        out.append(game)
    return out, out != games


def load_collections():
    """Every readable collection as {"id", "name", "description", "games"}, sorted by name (case-insensitive).
    Malformed games are dropped; each problem file is warned about once per run."""
    folder = collections_dir()
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith(".json"):
            continue
        problem = None
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data["name"], str) or not isinstance(data["games"], list):
                raise ValueError("needs a text 'name' and a 'games' list")
            games, dropped = _clean_games(data["games"])
            description = data.get("description", "")
            entry = {"id": name[:-5], "name": data["name"],
                     "description": description if isinstance(description, str) else "", "games": games}
            if isinstance(data.get("art"), str) and data["art"]:
                entry["art"] = data["art"]
            if data.get("esde_main") is True:
                entry["esde_main"] = True
            found.append(entry)
            if dropped:
                problem = f"collections/{name}: some games aren't valid (each needs a system and a bucket), skipped"
        except (OSError, ValueError, AttributeError, KeyError, TypeError) as e:
            problem = f"collections/{name}: couldn't be read ({e}), skipped"
        path = os.path.join(folder, name)
        if problem and path not in store._warned:
            store._warned.add(path)
            ui.warn(problem)
    return sorted(found, key=lambda c: store.sort_key(c["name"]))


def _file_data(collection):
    """A collection as it is written to its file: name, description, art and esde_main (when it has them), games."""
    data = {"name": collection["name"]}
    if collection.get("description"):
        data["description"] = collection["description"]
    if collection.get("art"):
        data["art"] = collection["art"]
    if collection.get("esde_main"):
        data["esde_main"] = True
    data["games"] = collection["games"]
    return data


def save_collection(collection, backup=False):
    """Write collection (a dict with id, name, optional description, art and esde_main, games) to its file, its fields in that
    order; backup keeps the earlier file as <id>.json.bak."""
    os.makedirs(collections_dir(), exist_ok=True)
    store.write_json(os.path.join(collections_dir(), collection["id"] + ".json"), _file_data(collection), backup=backup, **store.PRETTY)


def delete_collection(collection_id):
    """Remove the collection's file, keeping it as <id>.json.bak."""
    path = os.path.join(collections_dir(), collection_id + ".json")
    store.backup(path)
    os.remove(path)


def collection_problem(name, existing_ids, check_file=True):
    """Why name can't be a new collection's name, or None. An unreadable file of its id is a problem unless check_file
    is off (import backs it up first)."""
    sid = store.slug(name)
    if not sid:
        return "A collection needs a name with letters or digits."
    if frontend.safe_name(name).lower() == SURPRISE:
        return "Surprise is used by the Surprise option."
    if sid in existing_ids:
        return f"There is already a collection with the id {sid}."
    if check_file and os.path.exists(os.path.join(collections_dir(), sid + ".json")) and sid not in {c["id"] for c in load_collections()}:
        return f"There is already a file collections/{sid}.json that couldn't be read; fix or remove it first."
    return None


def collection_games(collection):
    """The collection's games that have a bucket key."""
    return [g for g in collection.get("games", []) if g.get("bucket")]


def remove_from_cards(collection_id):
    """Drop collection_id from every card's 'collections'; returns the names of the cards that changed, sorted."""
    cards = store.load_cards()
    changed = []
    for name, card in cards.items():
        ids = card.get("collections") if isinstance(card, dict) else None
        if isinstance(ids, list) and collection_id in ids:
            card["collections"] = [i for i in ids if i != collection_id]
            changed.append(name)
    if changed:
        store.write_cards(cards)
    return sorted(changed)
