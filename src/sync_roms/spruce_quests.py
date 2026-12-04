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

from . import github, inventory, runtime, s3, ui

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
        if path.is_absolute() or ".." in path.parts or path.parts[:2] != ("App", "Quests"):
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
        errors = s3.delete_keys([runtime.SPRUCE_APPS_PREFIX + n for n in old]) if old else []
        for e in errors:
            ui.warn(f"Couldn't delete {e.get('Key')} from storage: {e.get('Message')}")
    print(f"🧭 Quests app: {', '.join(old) or 'none in storage'} → {name}")


def refresh(dry_run):
    """Keep the newest release in storage, deleting the older files it owns. A failure warns and moves on."""
    try:
        _update(dry_run)
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, zipfile.BadZipFile, *s3.ERRORS) as e:
        ui.warn(f"Couldn't update the Quests app in storage: {e}")
