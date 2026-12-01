"""Android APKs (and the Obtainium emulation pack) kept at their newest release in storage's os/android/APKs/."""
import http.client
import json
import os
import re
import shutil
import tempfile
import zipfile

from . import drivers, github, inventory, runtime, s3, store, ui


def load():
    return store.repo_json("android-apks")["releases"]


def stored_name(source, tag, asset_name):
    return source["file"].format(asset=asset_name, tag=re.sub(r"[^A-Za-z0-9._-]", "_", tag))


def _latest(source):
    if "feed" in source:
        releases = [github.json(source["feed"])]
    else:
        releases = github.json(f"https://api.github.com/repos/{source['repo']}/releases?per_page=100")
    return drivers.pick_release({**source, "repo": source.get("repo") or source["feed"]}, releases)


def _validate(path, name):
    if name.endswith(".apk"):
        with zipfile.ZipFile(path) as z:
            if "AndroidManifest.xml" not in z.namelist():
                raise ValueError(f"{name} isn't an APK")
    elif name.endswith(".json"):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("apps"), list):
            raise ValueError(f"{name} has no apps list")
    else:
        raise ValueError(f"don't know how to check {name}")


def _mirror(name, path, old):
    root = runtime._mirror_root
    target = s3.safe_join(root, runtime.APKS_PREFIX + name)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(path, target)
    for n in old:
        try:
            os.remove(s3.safe_join(root, runtime.APKS_PREFIX + n))
        except FileNotFoundError:
            pass


def _update(source, listed, dry_run):
    tag, asset = _latest(source)
    name = stored_name(source, tag, asset["name"])
    if runtime.APKS_PREFIX + name in listed:
        return
    if dry_run:
        print(ui.dim(f"🧪 Dry run: would store {source['name']} {tag}"))
        return
    owns = re.compile(source["owns"])
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, name)
        with github.get(asset["browser_download_url"]) as r, open(path, "wb") as f:
            shutil.copyfileobj(r, f)
        _validate(path, name)
        s3.put_file(runtime.APKS_PREFIX + name, path)  # the new file first, so a failure never leaves storage without one
        old = sorted(k[len(runtime.APKS_PREFIX):] for k in listed
                     if k.startswith(runtime.APKS_PREFIX) and owns.fullmatch(k[len(runtime.APKS_PREFIX):]))
        errors = s3.delete_keys([runtime.APKS_PREFIX + n for n in old]) if old else []
        for e in errors:
            ui.warn(f"Couldn't delete {e.get('Key')} from storage: {e.get('Message')}")
        if runtime._mirror_root:
            _mirror(name, path, old)
    print(f"📦 {source['name']}: {', '.join(old) or 'none in storage'} → {name}")


def refresh(dry_run):
    """Keep the newest release of each source in storage, deleting the older files it owns. A failure warns and moves on."""
    try:
        listed = inventory.files(runtime.APKS_PREFIX, sizes=False)
    except s3.ERRORS as e:
        ui.warn(f"Couldn't list the APKs in storage: {e}")
        return
    for source in load():
        try:
            _update(source, listed, dry_run)
        except (OSError, http.client.HTTPException, drivers.NoAsset, ValueError, KeyError, TypeError,
                zipfile.BadZipFile, *s3.ERRORS) as e:
            ui.warn(f"Couldn't update {source['name']}: {e}")


def update(dry_run):
    """Refresh the tracked APKs when storage can be written, else say the ones it has are used."""
    if drivers.can_write():
        refresh(dry_run)
    else:
        print(ui.dim("📦 no write access to storage: using the APKs it has"))
