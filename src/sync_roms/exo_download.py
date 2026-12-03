"""Download the files of an eXo torrent that storage lacks, in batches that fit the disk, with aria2c. The staging folder
keeps aria2c's partial files and control files across failures, Ctrl-C and reruns, so a batch resumes."""
import os
import shutil
import subprocess
import tempfile

from . import exo_torrent, external, store, ui

MARGIN = 10 * 2**30  # disk space left free while a batch downloads
BATCH_CAP = 100 * 1024**3  # most bytes in one batch, so uploads and the manifest happen at least this often


def batches(files, free, first=frozenset(), staged=frozenset()):
    """Split (index, rel, size, key) files into batches of at most free - MARGIN and BATCH_CAP bytes (a file larger than
    the cap is a batch of its own), those whose rel is in first leading, then those in staged (partly downloaded).
    free counts the bytes already staged for these files. Raises ValueError when a file doesn't fit."""
    room = free - MARGIN
    cap = min(room, BATCH_CAP)
    ordered = sorted(files, key=lambda f: 0 if f[1] in first else 1 if f[1] in staged else 2)
    out, total = [], 0
    for f in ordered:
        if f[2] > room:
            raise ValueError(f"{f[1]} needs {ui.human_size(f[2])}, and {ui.human_size(max(room, 0))} is free once "
                             f"{ui.human_size(MARGIN)} is kept free")
        if not out or total + f[2] > cap:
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
    _remove_empty(root)


def _remove_empty(root):
    for folder, _, _ in os.walk(root, topdown=False):
        if folder != root and not os.listdir(folder):
            os.rmdir(folder)


def landing(torrent, rel):
    """Where rel lands under the download folder, '/'-separated."""
    if torrent.pack in exo_torrent.NESTED and exo_torrent.game_zip(torrent.pack, rel):
        return f"{torrent.name}/eXo/{torrent.pack}/{rel.rsplit('/', 1)[-1]}"
    return f"{torrent.name}/{rel}"


def _on_disk(path):
    """Bytes a file takes on the disk (a partial download's holes take none), 0 when it is missing."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return 0
    blocks = getattr(st, "st_blocks", None)
    return min(st.st_size, blocks * 512) if blocks is not None else st.st_size


def staged_files(torrent, files, root):
    """(bytes on the disk, rels) of the (index, rel, size, key) files already partly or wholly staged under root."""
    found = {f[1]: _on_disk(os.path.join(root, *landing(torrent, f[1]).split("/"))) for f in files}
    found = {rel: n for rel, n in found.items() if n}
    return sum(found.values()), set(found)


def fetch(torrent, batch, root):
    """Download the batch's files into root, resuming from what an earlier run staged there (the other files are
    deleted first; aria2c checks the staged pieces' hashes, so a stale control file or a cut-off file is redone);
    raises RuntimeError when aria2c fails or a file is missing."""
    aria2c = external.find_tool("aria2c")
    if not aria2c:
        ui.fail("aria2c isn't installed: run sync-roms install", 2)
    os.makedirs(root, exist_ok=True)
    landed = {rel: landing(torrent, rel) for _, rel, _, _ in batch}
    keep = set(landed.values()) | {f"{torrent.name}.aria2"}  # aria2c's control file of the download
    prune(root, keep)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "pack.torrent")
        with open(path, "wb") as f:
            f.write(torrent.data)
        cmd = [aria2c, f"--select-file={','.join(str(i) for i, _, _, _ in batch)}", f"--dir={root}", "--seed-time=0",
               "--continue=true", "--check-integrity=true", "--file-allocation=none", "--auto-file-renaming=false",
               "--allow-overwrite=true", "--console-log-level=warn", "--summary-interval=0"]
        if torrent.pack in exo_torrent.NESTED:
            cmd += [f"--index-out={i}={landed[rel]}" for i, rel, _, _ in batch]
        cmd.append(path)
        if subprocess.run(cmd, stdin=subprocess.DEVNULL).returncode:
            raise RuntimeError("aria2c failed")
    prune(root, keep)  # the other files aria2c wrote parts of
    for _, rel, size, _ in batch:
        if not _whole(root, landed[rel], size):
            raise RuntimeError(f"{rel} wasn't downloaded in full")


def _whole(root, landed, size):
    path = os.path.join(root, *landed.split("/"))
    return os.path.isfile(path) and os.path.getsize(path) == size


def remove_staged(torrent, rels, root):
    """Delete the staged copies of rels (uploaded), then the empty folders."""
    for rel in rels:
        try:
            os.remove(os.path.join(root, *landing(torrent, rel).split("/")))
        except FileNotFoundError:
            pass
    _remove_empty(root)
