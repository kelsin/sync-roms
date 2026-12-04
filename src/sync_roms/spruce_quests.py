"""The Quests app (a spruceOS app) kept at its newest GitHub release in storage's os/spruceos/apps/."""
import http.client
import json
import os
import re
import shutil
import tempfile
import urllib.error
import zipfile
from pathlib import PurePosixPath

from . import drivers, github, inventory, runtime, s3, store, ui

REPO = "kelsin/spruce-quests"
ASSET = "quests.zip"
ROOT = "App/Quests"
PATTERN = r"Quests-v\d+(\.\d+)*\.zip"


def stored_name(tag):
    if not re.fullmatch(r"v\d+(\.\d+)*", tag):
        raise ValueError(f"unexpected release tag {tag!r}")
    return f"Quests-{tag}.zip"


def check(z):
    """Raise ValueError unless every member is a plain path under App/Quests/ and config.json names a pyuiEntry."""
    for info in z.infolist():
        path = PurePosixPath(info.filename)
        if (path.is_absolute() or ".." in path.parts or path.parts[:2] != ("App", "Quests")
                or any(":" in part or "\\" in part for part in path.parts)
                or (not info.is_dir() and len(path.parts) <= 2)):
            raise ValueError(f"unexpected path {info.filename!r}")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError(f"{info.filename!r} is a symlink")
    try:
        config = json.loads(z.read(f"{ROOT}/config.json"))
    except KeyError:
        raise ValueError(f"{ROOT}/config.json is missing") from None
    except json.JSONDecodeError as e:
        raise ValueError(f"{ROOT}/config.json isn't JSON: {e}") from None
    if not isinstance(config, dict) or not isinstance(config.get("pyuiEntry"), str):
        raise ValueError(f"{ROOT}/config.json has no pyuiEntry")


def _update(dry_run):
    listed = inventory.files(runtime.SPRUCE_APPS_PREFIX, sizes=False)
    try:
        release = github.json(f"https://api.github.com/repos/{REPO}/releases/latest")
    except urllib.error.HTTPError as e:
        if e.code == 404:  # no release yet
            return
        raise
    tag = release["tag_name"]
    asset = next((a for a in release["assets"] if a["name"] == ASSET), None)
    if asset is None:
        raise ValueError(f"release {tag} has no {ASSET}")
    name = stored_name(tag)
    if runtime.SPRUCE_APPS_PREFIX + name in listed:
        return
    if dry_run:
        print(ui.dim(f"🧪 Dry run: would store the Quests app {tag}"))
        return
    owns = re.compile(PATTERN)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, name)
        with github.get(asset["browser_download_url"]) as r, open(path, "wb") as f:
            shutil.copyfileobj(r, f)
        with zipfile.ZipFile(path) as z:
            check(z)
        s3.put_file(runtime.SPRUCE_APPS_PREFIX + name, path)  # the new file first, so a failure never leaves storage without one
        old = sorted(k[len(runtime.SPRUCE_APPS_PREFIX):] for k in listed
                     if k.startswith(runtime.SPRUCE_APPS_PREFIX) and owns.fullmatch(k[len(runtime.SPRUCE_APPS_PREFIX):]))
        try:
            errors = s3.delete_keys([runtime.SPRUCE_APPS_PREFIX + n for n in old]) if old else []
        except (OSError, *s3.ERRORS) as e:
            ui.warn(f"Couldn't delete the old Quests zip(s) {', '.join(old)} from storage: {e}")
            errors = []
        for e in errors:
            ui.warn(f"Couldn't delete {e.get('Key')} from storage: {e.get('Message')}")
    print(f"🧭 Quests app: {', '.join(old) or 'none in storage'} → {name}")


def refresh(dry_run):
    """Keep the newest release in storage, deleting the older files it owns. A failure warns and moves on."""
    try:
        _update(dry_run)
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, zipfile.BadZipFile, *s3.ERRORS) as e:
        ui.warn(f"Couldn't update the Quests app in storage: {e}")


def _extract(z, folder):
    for info in z.infolist():
        if info.is_dir():
            continue
        rel = PurePosixPath(info.filename).relative_to(ROOT)
        target = os.path.join(folder, *rel.parts)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with z.open(info) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)


def install(card, layout_name, base, dry_run):
    """Keep the newest release in storage (with write access), then put it on a spruce card as App/Quests/, once per
    zip. The failure count."""
    if layout_name != "spruce":
        return 0
    if drivers.can_write():
        refresh(dry_run)
    listing = inventory.files(runtime.SPRUCE_APPS_PREFIX, sizes=False)
    key = inventory.newest(listing, runtime.SPRUCE_APPS_PREFIX, PATTERN)
    if not key:
        return 0
    name = key[len(runtime.SPRUCE_APPS_PREFIX):]
    app = os.path.join(base, "App", "Quests")
    if store.saved_card(card).get("quests_app") == name and os.path.isfile(os.path.join(app, "config.json")):
        return 0
    if dry_run:
        print(ui.dim(f"🧪 Dry run: would install the Quests app {name} at {ROOT}"))
        return 0
    new = os.path.join(base, "App", ".Quests.new")
    old = os.path.join(base, "App", ".Quests.old")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "quests.zip")
            s3.download((key, path, listing[key]))
            with zipfile.ZipFile(path) as z:
                check(z)
                shutil.rmtree(new, ignore_errors=True)
                _extract(z, new)
        shutil.rmtree(old, ignore_errors=True)
        had = os.path.isdir(app)
        if had:
            os.replace(app, old)
        try:
            os.replace(new, app)
        except OSError:
            if had:
                os.replace(old, app)
            raise
        shutil.rmtree(old, ignore_errors=True)
    except (OSError, zipfile.BadZipFile, ValueError, *s3.ERRORS) as e:
        ui.warn(f"Couldn't install the Quests app {name} on the card: {e}")
        shutil.rmtree(new, ignore_errors=True)
        return 1
    store.update_card(card, quests_app=name)
    print(f"🧭 Quests app {ui.green(name)} → {ROOT}")
    return 0
