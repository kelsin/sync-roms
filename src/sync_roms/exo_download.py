"""Download the files of an eXo torrent that storage lacks, in batches that fit the disk, with aria2c."""
import os
import shutil
import subprocess
import tempfile

from . import exo_torrent, external, store, ui

MARGIN = 10 * 2**30  # disk space left free while a batch downloads


def batches(files, free, first=frozenset()):
    """Split (index, rel, size, key) files into batches of at most free - MARGIN bytes, those whose rel is in first leading."""
    room = free - MARGIN
    ordered = [f for f in files if f[1] in first] + [f for f in files if f[1] not in first]
    out, total = [], 0
    for f in ordered:
        if f[2] > room:
            raise ValueError(f"{f[1]} needs {f[2]} bytes, {room} free")
        if not out or total + f[2] > room:
            out.append([])
            total = 0
        out[-1].append(f)
        total += f[2]
    return out


def staging(stem):
    return os.path.join(store.cache_dir(), "exo-staging", stem)


def free_space(path):
    while not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return shutil.disk_usage(path).free


def prune(root, keep):
    """Delete every file under root whose relative path isn't in keep, then the empty folders."""
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            if os.path.relpath(path, root).replace(os.sep, "/") not in keep:
                os.remove(path)
    for folder, _, _ in os.walk(root, topdown=False):
        if folder != root and not os.listdir(folder):
            os.rmdir(folder)


def _landing(torrent, rel):
    """Where rel lands under the download folder, '/'-separated."""
    if torrent.pack in exo_torrent.NESTED and exo_torrent.game_zip(torrent.pack, rel):
        return f"{torrent.name}/eXo/{torrent.pack}/{rel.rsplit('/', 1)[-1]}"
    return f"{torrent.name}/{rel}"


def fetch(torrent, batch, root):
    """Download the batch's files into the emptied root; raises RuntimeError when aria2c fails or a file is missing."""
    aria2c = external.find_tool("aria2c")
    if not aria2c:
        ui.fail("aria2c isn't installed: run sync-roms install", 2)
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root)
    nested = torrent.pack in exo_torrent.NESTED
    landed = {rel: _landing(torrent, rel) for _, rel, _, _ in batch}
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "pack.torrent")
        with open(path, "wb") as f:
            f.write(torrent.data)
        cmd = [aria2c, f"--select-file={','.join(str(i) for i, _, _, _ in batch)}", f"--dir={root}", "--seed-time=0",
               "--file-allocation=none", "--auto-file-renaming=false", "--allow-overwrite=true",
               "--bt-remove-unselected-file=true", "--console-log-level=warn", "--summary-interval=0"]
        if nested:
            cmd += [f"--index-out={i}={landed[rel]}" for i, rel, _, _ in batch]
        cmd.append(path)
        if subprocess.run(cmd, stdin=subprocess.DEVNULL).returncode:
            raise RuntimeError("aria2c failed")
    prune(root, set(landed.values()))
    for _, rel, size, _ in batch:
        target = os.path.join(root, *landed[rel].split("/"))
        if not os.path.isfile(target) or os.path.getsize(target) != size:
            raise RuntimeError(f"{rel} wasn't downloaded in full")
