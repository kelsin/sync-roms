"""Emulator save stashes in storage: `saves/<user>/<system>/<game>/<card>/`, holding `stash.json` and one `<stamp>/` folder
of the stashed files (`<emulator>/<rel>`). A card's new stash replaces only its own: the files go up first and
`stash.json`, which names them, last, so a failed upload leaves the old stash whole."""
import contextlib
import datetime
import getpass
import json
import os
import re
import shutil

from . import inventory, pages_site, s3, store, ui
from .saves_emulators import EMULATORS

ROOT = "saves"
RULE = "use lowercase letters, digits, '-' and '_', starting with a letter or digit, at most 39 (pick one with --user NAME)"
Entry = dict  # path (local file), emulator, rel (path under <emulator>/), kind; optional core, pickles_rel, ids
EXTRA = ("core", "pickles_rel", "ids")  # Entry keys kept in stash.json when present
STAMP = re.compile(r"\d{8}-\d{6}")
KNOWN = ("retroarch", "pickles", *EMULATORS)  # the emulator ids a stash's files may name


def user(args):
    """The user name saves are kept under: --user, else the login name."""
    try:
        name = args.user or getpass.getuser()
    except (OSError, KeyError, ImportError):  # what getpass.getuser raises without a login name, by Python version
        ui.fail(f"Couldn't find your login name to use as the user name for saves: {RULE}", 2)
    if not pages_site.valid_user(name):
        ui.fail(f"{name!r} can't be a user name for saves: {RULE}", 2)
    return name


def safe_name(text):
    """text as a folder name in storage: characters a share can't hold become _, trailing dots and spaces go."""
    return re.sub(r'[/\\:*?"<>|\x00-\x1f]', "_", text).rstrip(". ") or "_"


def card_dir(user, system, game, card):
    return f"{ROOT}/{user}/{system}/{safe_name(game)}/{safe_name(card)}/"


def _text(meta):
    return json.dumps(meta, indent=2, ensure_ascii=False) + "\n"


def write(user, system, game, card, layout, entries, now, dry_run=False, rom=None):
    """Stash entries as the card's stash of the game (rom: the storage ROM key it matched, kept for its name),
    replacing the card's earlier one. Returns the card folder key."""
    folder = card_dir(user, system, game, card)
    if dry_run:
        return folder
    s3.check_root()
    inventory.relist(folder)
    old = set(inventory.files(folder, sizes=False))
    stamp, later = now.strftime("%Y%m%d-%H%M%S"), now
    while any(k.startswith(f"{folder}{stamp}/") for k in old):  # a stash of this second already: never write into it
        later += datetime.timedelta(seconds=1)
        stamp = later.strftime("%Y%m%d-%H%M%S")
    files, uploads = [], []
    for e in entries:
        files.append({**{k: e[k] for k in ("emulator", "rel", "kind")}, **{k: e[k] for k in EXTRA if k in e}})
        uploads.append((f"{folder}{stamp}/{e['emulator']}/{e['rel']}", e["path"]))
    meta = {"system": system, "game": game, "card": card, "layout": layout, "stashed": now.isoformat(timespec="seconds"),
            "stamp": stamp, "files": files}
    if rom:
        meta["rom"] = rom
    done = []
    try:
        for key, path in uploads:
            s3.put_file(key, path)
            done.append(key)
    except BaseException:
        with contextlib.suppress(*s3.ERRORS):
            s3.delete_keys([k for k in done if k not in old])  # the new stamp's partial files; the old stash is whole
        raise
    # a failed stash.json write leaves the new files: it may have landed, and then it names them
    s3.put_text(folder + "stash.json", _text(meta))
    stale = sorted(old - {k for k, _ in uploads} - {folder + "stash.json"})
    if stale:
        for e in s3.delete_keys(stale):
            ui.warn(f"couldn't delete {e.get('Key')}: {e.get('Message')}")
    return folder


def safe_segment(name):
    """Whether name is one folder or file name that stays where it is joined."""
    return isinstance(name, str) and name not in ("", ".", "..") and not any(c in name for c in "/\\\0")


def safe_rel(path):
    """Whether a `/`-separated relative path stays inside the folder it is joined to."""
    return isinstance(path, str) and all(safe_segment(p) for p in path.split("/"))


def _valid_file(f, game):
    if not isinstance(f, dict) or f.get("emulator") not in KNOWN or not safe_rel(f.get("rel")) \
            or not isinstance(f.get("kind"), str):
        return False
    core = f.get("core")
    if core is not None and not safe_segment(core):
        return False
    if f["emulator"] == "pickles":  # its core, ROM dir and game name folders on the card
        rel = f.get("pickles_rel", "")
        return core is not None and safe_segment(game) and (rel == "" or safe_rel(rel))
    return True


def _valid(data):
    """Whether data is a stash.json whose paths (stamp, each file's emulator, rel, core, Pickles ROM dir and game)
    all stay inside their folders, locally and on a card."""
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("system", "game", "card", "stamp")) \
            or not safe_segment(data["system"]):
        return False
    files = data.get("files")
    return STAMP.fullmatch(data["stamp"]) is not None and isinstance(files, list) \
        and all(_valid_file(f, data["game"]) for f in files)


def scan(user):
    """(stashes, broken) of the user's folders in storage, from one listing and one read of each stash.json: see
    stashes and broken."""
    prefix = f"{ROOT}/{user}/"
    s3.check_root()
    inventory.relist(prefix)
    listing = inventory.files(prefix, sizes=False)
    folders, stray = {}, {}
    for key in sorted(listing):
        parts = key.split("/")
        if len(parts) >= 6:  # saves/<user>/<system>/<game>/<card>/...
            folders.setdefault("/".join(parts[:5]) + "/", []).append(key)
        else:  # a file above a card folder
            stray.setdefault("/".join(parts[:-1]) + "/", []).append(key)
    good, bad = [], [{"key": k, "files": v, "stray": True} for k, v in stray.items()]
    for folder, keys in folders.items():
        data = None
        if folder + "stash.json" in listing and all(safe_segment(p) for p in folder.split("/")[2:5]):
            try:
                data = json.loads(s3.get_bytes(folder + "stash.json").decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                pass
            except s3.ERRORS as e:
                s3.check_root()  # a share that dropped fails the listing: its stashes are no broken rows
                ui.warn(f"Couldn't read {folder}stash.json ({e}); listed as a folder without a valid stash.json")
        if _valid(data) and data["system"] == folder.split("/")[2] \
                and all(f"{folder}{data['stamp']}/{f['emulator']}/{f['rel']}" in listing for f in data["files"]):
            rom = data.pop("rom", None)
            if isinstance(rom, str) and rom.startswith(f"{data['system']}/") and safe_rel(rom):
                data["rom"] = rom  # else ignored: the lists show <game>
            good.append({**data, "key": folder})
        else:
            bad.append({"key": folder, "files": keys})
    return sorted(good, key=lambda d: (store.sort_key(d["game"]), d["system"], d["card"])), \
        sorted(bad, key=lambda b: b["key"])


def stashes(user):
    """Every stash of the user in storage, as its stash.json plus "key" (the card folder), sorted by game, system, card."""
    return scan(user)[0]


def broken(user):
    """The user's card folders in storage that hold files but no valid stash.json (unreadable, invalid, naming a file
    that's missing, or a move cut short), as {"key": card folder, "files": [keys]}, and the files above a card folder,
    as {"key": their folder, "files": [keys], "stray": True}; sorted by folder."""
    return scan(user)[1]


def file_key(stash, f):
    return f"{stash['key']}{stash['stamp']}/{f['emulator']}/{f['rel']}"


def _tags_path():
    return os.path.join(store.cache_dir(), ROOT, ".tags.json")


def fetch(stash):
    """The stash's files in a local folder (`cache/saves/<card folder key>/<stamp>/`), downloading those missing or whose
    storage tag changed. Returns the folder."""
    base = os.path.normpath(os.path.join(store.cache_dir(), ROOT))
    folder = os.path.join(base, *stash["key"].rstrip("/").split("/")[1:], stash["stamp"])
    if not os.path.normpath(folder).startswith(base + os.sep):
        raise ValueError(f"{stash['key']} would be saved outside {base}")
    try:
        with open(_tags_path(), encoding="utf-8") as f:
            tags = json.load(f)
    except (OSError, ValueError):
        tags = {}
    changed = False
    for f in stash["files"]:
        key = file_key(stash, f)
        path = os.path.normpath(os.path.join(folder, f["emulator"], *f["rel"].split("/")))
        if not path.startswith(os.path.normpath(folder) + os.sep):
            raise ValueError(f"{key} would be saved outside {folder}")
        tag = inventory.tag(key)
        if not os.path.isfile(path) or tags.get(key) != tag:
            s3.download((key, path, 0))
            tags[key] = tag
            changed = True
    if changed:
        store.write_json(_tags_path(), tags)
    return folder


def delete(stash, dry_run=False):
    """Delete the stash's card folder from storage (a stray row: only its files)."""
    if dry_run:
        return
    if stash.get("stray"):  # only those files: the folder holds stashes too
        keys = sorted(stash["files"])
    else:
        inventory.relist(stash["key"])
        keys = sorted(inventory.files(stash["key"], sizes=False))
    errors = s3.delete_keys(keys)
    if errors:
        raise OSError(f"couldn't delete {len(errors)} file(s): {errors[0].get('Message')}")


def move(stash, system, dry_run=False):
    """Move the stash to another system's folder; only RetroArch stashes (the system is part of their layout)."""
    if any(f["emulator"] != "retroarch" for f in stash["files"]):
        raise ValueError("only RetroArch stashes can move to another system")
    user, _, rest = stash["key"][len(ROOT) + 1:].partition("/")
    new = f"{ROOT}/{user}/{system}/{rest.partition('/')[2]}"
    if dry_run:
        return new
    inventory.relist(new)
    if inventory.files(new, sizes=False):
        raise ValueError(f"{new} already holds files")
    inventory.relist(stash["key"])
    old = sorted(inventory.files(stash["key"], sizes=False))
    tmp = os.path.join(store.cache_dir(), ROOT, ".move")
    meta = {k: v for k, v in stash.items() if k != "key"}
    meta["system"] = system
    copied = []
    try:
        for key in old:
            if not key.endswith("/stash.json"):
                path = os.path.join(tmp, *key.split("/"))
                s3.download((key, path, 0))
                copied.append(new + key[len(stash["key"]):])  # before the upload: a failed one may have landed
                s3.put_file(copied[-1], path)
    except BaseException:
        _delete_warn(copied)  # the new folder's partial copy; the stash is whole where it was
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    s3.put_text(new + "stash.json", _text(meta))
    _delete_warn(old)
    return new


def _delete_warn(keys):
    """Delete keys from storage, warning about each one that stays."""
    if not keys:
        return
    try:
        errors = s3.delete_keys(keys)
    except s3.ERRORS as e:
        ui.warn(f"couldn't delete {len(keys)} file(s): {e}")
        return
    for e in errors:
        ui.warn(f"couldn't delete {e.get('Key')}: {e.get('Message')}")
