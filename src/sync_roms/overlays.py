"""RetroArch overlays in storage: os/overlays/<W>x<H>/<pack>/<system>/<file>, copied to a card by its device's resolution.

Card paths: `spruce` RetroArch/.retroarch/overlay/<W>x<H>/<pack>/<system>/<file>, `esde` Bezels/retroarch/<pack>/<system>/<file>;
other layouts get none."""
import os
import re

from . import collections as colls
from . import downloads, inventory, s3, store

PREFIX = "os/overlays/"
_RES = re.compile(r"^(\d+)x(\d+)$")


def _parse(res):
    m = _RES.match(res) if isinstance(res, str) else None
    w, h = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    return (w, h) if w and h else None


def match(device_res, available):
    """The storage resolution folder for a device resolution: the exact one, else the closest whose width and height are
    each within 1% (never rotated); None when there is none."""
    want = _parse(device_res)
    if not want:
        return None
    W, H = want
    best = None
    for res in available:
        got = _parse(res)
        if not got:
            continue
        w, h = got
        if abs(w - W) > W / 100 or abs(h - H) > H / 100:
            continue
        score = abs(w - W) / W + abs(h - H) / H
        if best is None or score < best[0]:
            best = (score, res)
    return best[1] if best else None


def listing():
    """{storage key: size} of the files under os/overlays/."""
    return {k: v for k, v in inventory.files(PREFIX).items() if not k.endswith("/") and not s3.junk(k)}


def resolution(device):
    """The storage resolution folder for the device, or None (no device, no resolution, no match)."""
    if not device:
        return None
    return match(device.get("resolution"), {k[len(PREFIX):].split("/", 1)[0] for k in listing()})


def files(device, systems):
    """{storage key: size} of the device's resolution folder's files for the system buckets."""
    res = resolution(device)
    if not res:
        return {}
    systems = set(systems)
    folder = f"{PREFIX}{res}/"
    out = {}
    for k, size in listing().items():
        parts = k[len(folder):].split("/") if k.startswith(folder) else []
        if len(parts) >= 3 and parts[1] in systems:
            out[k] = size
    return out


def packs():
    """Every pack folder name in storage, at any resolution."""
    out = set()
    for k in listing():
        parts = k[len(PREFIX):].split("/")
        if len(parts) >= 3:
            out.add(parts[1])
    return out


def card_root(layout_name, base, res):
    """The card folder holding the packs, or None for a layout that gets no overlays."""
    if layout_name == "spruce":
        return os.path.join(base, "RetroArch", ".retroarch", "overlay", res)
    if layout_name == "esde":
        return os.path.join(base, "Bezels", "retroarch")
    return None


def jobs(device, systems, layout_name, base):
    """Download jobs (key, path, size) of the device's overlays for the systems."""
    res = resolution(device)
    root = card_root(layout_name, base, res) if res else None
    if not root:
        return []
    out = []
    folder = f"{PREFIX}{res}/"
    for k, size in sorted(files(device, systems).items()):
        downloads.add_job(out, k, root, k[len(folder):], size)
    return out


def prune(root, wanted, packs, dry_run, keep):
    """Card paths under root/<pack>/ (for the packs) that aren't in wanted. Removes them, then the emptied folders under
    root/<pack>/ (and the pack folder), unless dry_run or keep."""
    wanted = set(wanted)
    found = []
    for pack in sorted(packs):
        for dirpath, _, names in os.walk(os.path.join(root, pack)):
            for n in sorted(names):
                p = os.path.join(dirpath, n)
                if p not in wanted:
                    found.append(p)
    if dry_run or keep:
        return found
    for p in found:
        os.remove(p)
    for pack in packs:
        top = os.path.join(root, pack)
        for dirpath, _, _ in os.walk(top, topdown=False):
            if not os.listdir(dirpath):
                os.rmdir(dirpath)
    return found


def card_systems(card, systems):
    """The system buckets the card has games in (picks, full systems, its collections' games), minus those turned off."""
    merged = store.merge_lists([{"bucket": s["bucket"]} for s in systems], [card.get("games") or {}])
    have = {s["bucket"] for s in merged if s["games"] or s["full_system"]}
    locked = store.card_locked_games(card, {c["id"]: c for c in colls.load_collections()}, card.get("excluded") or {})
    have |= {b for b, g in locked.items() if g}
    return have - store.systems_off(card)
