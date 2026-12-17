#!/usr/bin/env python3
"""Fetch the germantacos RetroArch overlays into storage.

Downloads github.com/germantacos/overlays, pairs each overlay's `.json` (its system), `.cfg` and the pictures the `.cfg`
names, and writes them to storage as `os/overlays/<W>x<H>/germantacos/<system>/<file>`, where sync copies them to cards by
the device's resolution. Files that differ are replaced and germantacos files the repo no longer has are deleted; other
packs in `os/overlays/` are never touched. `plan` only lists; `apply` asks once (`--yes` without a terminal).
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from sync_roms import __version__, inventory, runtime, s3, ui, usersettings  # noqa: E402
from sync_roms.overlays import PREFIX  # noqa: E402

URL = "https://codeload.github.com/germantacos/overlays/tar.gz/refs/heads/main"
PACK = "germantacos"
MAX_BYTES = 512 << 20
SYSTEMS = {
    "gb": "gb", "gbl": "gb", "gbp": "gb", "gbc": "gbc", "gba": "gba", "gbasp": "gba", "gbm": "gba",
    "fc": "nes", "nes": "nes", "sfc": "snes", "snes": "snes", "md": "genesis", "n64": "n64", "ps1": "psx",
    "poke": "pokemini", "pico": "pico8", "ngp": "ngp",
}
SKIPPED = {"gcn"}
FOLDER = re.compile(r"(\d+)-(\d+)")
OVERLAY_LINE = re.compile(r'^\s*overlay\d+(?:_desc\d+)?_overlay\s*=\s*"?([^"\r\n]*?)"?\s*$', re.M)
BAD_DOWNLOAD = (ValueError, tarfile.TarError, urllib.error.URLError, OSError)


def download(dest):
    """Fetch the repo's tarball, extract it into the empty folder dest and return the single top folder in it."""
    request = urllib.request.Request(URL, headers={"User-Agent": f"sync-roms/{__version__}"})
    with urllib.request.urlopen(request, timeout=120) as r, tempfile.TemporaryFile() as f:
        size = 0
        while chunk := r.read(1 << 20):
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError(f"the download is larger than {MAX_BYTES >> 20} MiB")
            f.write(chunk)
        f.seek(0)
        with tarfile.open(fileobj=f, mode="r:gz") as tar:
            tar.extractall(dest, filter="data")
    tops = [n for n in os.listdir(dest) if os.path.isdir(os.path.join(dest, n))]
    if len(tops) != 1:
        raise ValueError(f"expected one top folder in the download, found {len(tops)}")
    return os.path.join(dest, tops[0])


def _pictures(path, cfg):
    """The picture names a `.cfg` lists, [] when it can't be read."""
    try:
        with open(os.path.join(path, cfg), encoding="utf-8", errors="replace") as f:
            return OVERLAY_LINE.findall(f.read())
    except OSError:
        return []


def collect(src):
    """({storage key: local file}, problem lines) for the overlays under src: each `.json` with a known `sys` and the
    `.cfg` of its own stem, with the pictures that `.cfg` names. An overlay with a problem is skipped and reported."""
    wanted, problems, _ = _collect(src)
    return wanted, problems


def _collect(src):
    """collect, plus the protected files: {(<W>x<H> storage folder prefix, file name)} of every overlay skipped for a
    problem (its `.cfg`, its same-stem picture and the pictures the `.cfg` names), which plan never deletes."""
    wanted, problems, protected = {}, [], set()
    for folder in sorted(os.listdir(src)):
        m = FOLDER.fullmatch(folder)
        path = os.path.join(src, folder)
        if not m or not os.path.isdir(path):
            continue
        prefix = f"{PREFIX}{m.group(1)}x{m.group(2)}/{PACK}/"
        names = set(os.listdir(path))

        def skip(stem, line):
            problems.append(line)
            protected.update((prefix, n) for n in (stem + ".cfg", stem + ".png", *_pictures(path, stem + ".cfg")))

        stems = {os.path.splitext(n)[0] for n in names if n.endswith((".json", ".cfg"))}
        for stem in sorted(stems):
            cfg, js = stem + ".cfg", stem + ".json"
            if js not in names:
                skip(stem, f"{folder}/{cfg}: no {js}")
                continue
            try:
                with open(os.path.join(path, js), encoding="utf-8") as f:
                    sys_id = json.load(f)["sys"]
            except (OSError, ValueError, KeyError, TypeError) as e:
                skip(stem, f"{folder}/{js}: can't read its sys ({e})")
                continue
            if sys_id in SKIPPED:
                continue
            system = SYSTEMS.get(sys_id) if isinstance(sys_id, str) else None
            if not system:
                skip(stem, f"{folder}/{js}: unknown sys {sys_id!r}")
                continue
            if cfg not in names:
                skip(stem, f"{folder}/{js}: no {cfg}")
                continue
            pictures = _pictures(path, cfg)
            missing = [p for p in pictures if not p or "/" in p or "\\" in p or p not in names]
            if missing:
                skip(stem, f"{folder}/{cfg}: missing picture {missing[0]}")
                continue
            for file in dict.fromkeys([cfg, *pictures]):
                wanted[f"{prefix}{system}/{file}"] = os.path.join(path, file)
    return wanted, problems, protected


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def plan(wanted, protected=()):
    """{"upload": [keys], "delete": [keys], "same": count} against the germantacos files in storage's os/overlays/.
    Nothing is deleted when wanted is empty, nor a file named in protected ((folder prefix, file name) pairs: overlays
    skipped for a problem)."""
    ours = re.compile(re.escape(PREFIX) + r"[^/]+/" + re.escape(PACK) + "/")
    have = {k: size for k, size in inventory.files(PREFIX).items() if ours.match(k)}
    upload, same = [], 0
    for key in sorted(wanted):
        size = os.path.getsize(wanted[key])
        if key in have and have[key] == size:
            with open(wanted[key], "rb") as f:
                if _digest(f.read()) == _digest(s3.get_bytes(key)):
                    same += 1
                    continue
        upload.append(key)
    stale = set(have) - set(wanted) if wanted else set()
    stale = {k for k in stale if (k.rpartition("/")[0].rpartition("/")[0] + "/", k.rpartition("/")[2]) not in protected}
    return {"upload": upload, "delete": sorted(stale), "same": same}


def main(argv=None):
    try:
        return _main(argv)
    finally:
        inventory.flush()  # its storage writes patched the storage cache in memory only


def _main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan", help="list the overlays to upload and delete")
    sub.add_parser("apply", help="upload and delete after asking once").add_argument(
        "--yes", action="store_true", help="don't ask (needed without a terminal)")
    args = parser.parse_args(argv)
    usersettings.apply_settings()
    if not (runtime.ROOT or runtime.BUCKET):
        parser.error("no storage set (the root or bucket setting)")
    problem = s3.root_problem()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    applying = args.command == "apply"
    if applying and not args.yes and not ui.has_terminal():
        ui.fail("Pass --yes to apply without a terminal to confirm on", 2)
    with tempfile.TemporaryDirectory() as tmp:
        try:
            wanted, problems, protected = _collect(download(tmp))
            found = plan(wanted, protected)
        except (*BAD_DOWNLOAD, *s3.ERRORS) as e:
            ui.fail(f"Can't read the overlays: {e}", 1)
        for line in problems:
            ui.warn(line)
        if not wanted:
            print(ui.red("The download has no usable overlays; nothing was changed"), file=sys.stderr)
            return 1
        print(ui.bold(f"{PACK}: {len(found['upload'])} to upload, {len(found['delete'])} to delete, "
                      f"{found['same']} unchanged"))
        for key in found["upload"]:
            print(f"  + {key}")
        for key in found["delete"]:
            print(f"  - {key}")
        if not applying:
            return 0
        if not found["upload"] and not found["delete"]:
            print("Nothing to do")
            return 0
        question = f"Upload {len(found['upload'])} and delete {len(found['delete'])} overlay file(s) in storage?"
        if not args.yes and not ui.confirm(question, default=False):
            return 0
        failed = 0
        for key in found["upload"]:
            try:
                s3.put_file(key, wanted[key])
            except s3.ERRORS as e:
                ui.warn(f"couldn't upload {key}: {e}")
                failed += 1
        if found["delete"]:
            errors = s3.delete_keys(found["delete"])
            for e in errors:
                ui.warn(f"couldn't delete: {e}")
            failed += len(errors)
        print(f"Uploaded {len(found['upload'])}, deleted {len(found['delete'])}, {failed} failed")
        return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
