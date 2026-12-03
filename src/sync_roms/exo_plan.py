"""What a stored eXo torrent says storage lacks, no longer has a file for, or renamed (pure: storage is passed in)."""
import json
import re
from typing import NamedTuple

from . import exo_torrent, inventory, s3, shared


class Plan(NamedTuple):
    games: list  # (index, rel, size, key): game zips storage lacks or holds at another size
    files: list  # the same for archive files
    changed: set  # keys present at another size
    deletions: list  # storage keys the torrent dropped since the manifest
    renames: list  # (old game key, new game key) candidates
    manifest: dict  # the old manifest


def _key(torrent, rel, is_game):
    """The storage key of a manifest entry; None for a game of a pack whose games aren't imported (eXoDREAMM, eXoIF)."""
    if is_game:
        bucket = exo_torrent.GAME_BUCKETS.get(torrent.pack)
        return f"{bucket}/{rel.rsplit('/', 1)[-1]}" if bucket else None
    return exo_torrent.archive_prefix(torrent) + rel


def title_key(file_name):
    stem = file_name.rsplit(".", 1)[0] if "." in file_name else file_name
    stem = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", stem)
    return " ".join(stem.split()).casefold()


def match_renames(deleted, new):
    def title(key):
        return title_key(key.rsplit("/", 1)[-1])
    old_by, new_by = {}, {}
    for k in deleted:
        old_by.setdefault(title(k), []).append(k)
    for k in new:
        new_by.setdefault(title(k), []).append(k)
    return [(o[0], new_by[t][0]) for t, o in old_by.items() if t and len(o) == 1 and len(new_by.get(t, ())) == 1]


def collisions(torrent):
    """[(first rel, later rel)] of game zips mapping to one storage key (the same file name in two year folders of a
    NESTED pack): only the first, in torrent order, is planned or recorded."""
    first, out = {}, []
    for _, rel, _ in torrent.files:
        if exo_torrent.game_zip(torrent.pack, rel):
            key = exo_torrent.storage_key(torrent, rel).casefold()  # one file on a case-insensitive share
            if key in first:
                out.append((first[key], rel))
            else:
                first[key] = rel
    return out


def held(listing):
    """size(key) of the listing's file at key, or at the same key in another case (one file on a case-insensitive
    share, as upload matches a ROM to storage's spelling); None when it holds neither."""
    folded = {}
    for k, v in listing.items():
        folded.setdefault(k.casefold(), v)
    return lambda key: listing[key] if key in listing else folded.get(key.casefold())


def _shadowed(torrent):
    return {later for _, later in collisions(torrent)}


def plan(torrent, listing, manifest, others, ignored):
    games, files, changed = [], [], set()
    shadowed = _shadowed(torrent)
    size_of = held(listing)
    for index, rel, size in torrent.files:
        key = exo_torrent.storage_key(torrent, rel)
        if key is None or rel in shadowed:
            continue
        is_game = exo_torrent.game_zip(torrent.pack, rel)
        if is_game and key in ignored:
            continue
        stored = size_of(key)
        if stored == size:
            continue
        if stored is not None:
            changed.add(key)
        (games if is_game else files).append((index, rel, size, key))
    in_torrent = {rel for _, rel, _ in torrent.files}
    mapped = {k.casefold() for rel in in_torrent if (k := exo_torrent.storage_key(torrent, rel))}
    others = {k.casefold() for k in others}
    deletions = []
    for section, is_game in (("games", True), ("files", False)):
        for rel in (manifest or {}).get(section, {}):
            if rel in in_torrent:
                continue
            key = _key(torrent, rel, is_game)
            if key is None:
                continue
            folded = key.casefold()  # a key the torrent still maps in another case is the same file, never deleted
            if key in listing and folded not in others and folded not in mapped and key not in deletions:
                deletions.append(key)
    renames = []
    bucket = exo_torrent.GAME_BUCKETS.get(torrent.pack)
    if bucket:
        gone = [k for k in deletions if k.startswith(bucket + "/")]
        renames = match_renames(gone, [g[3] for g in games if size_of(g[3]) is None])
    return Plan(games, files, changed, deletions, renames, manifest or {"files": {}, "games": {}})


def manifest_after(torrent, listing, old, deleted):
    out = {"files": {}, "games": {}}
    in_torrent = set()
    mapped = set()
    shadowed = _shadowed(torrent)
    size_of = held(listing)
    for _, rel, size in torrent.files:
        key = exo_torrent.storage_key(torrent, rel)
        if key is None:
            continue
        in_torrent.add(rel)
        mapped.add(key.casefold())
        if rel not in shadowed and size_of(key) == size:
            out["games" if exo_torrent.game_zip(torrent.pack, rel) else "files"][rel] = size
    for section in out:
        for rel, size in (old or {}).get(section, {}).items():
            key = _key(torrent, rel, section == "games")
            if key is not None and rel not in in_torrent and key.casefold() not in mapped and key not in deleted:
                out[section][rel] = size
    return {s: dict(sorted(v.items())) for s, v in out.items()}


def _manifest(torrent):
    """The stored os/exo/<stem>/manifest.json, None when missing or not a manifest."""
    return _read_manifest(exo_torrent.archive_prefix(torrent) + "manifest.json")


def _read_manifest(key):
    try:
        data = json.loads(shared.read(key))
    except s3.ERRORS as e:
        if s3.missing(e):
            return None
        raise
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict) or not isinstance(data.get("games"), dict):
        return None
    return data


def storage(torrent, manifest=None):
    """{key: size} of storage's game folder and archive folder for the torrent, ignored ROMs included: the torrent
    owns those files too (an ignored game is never a gap, but it is recorded, and deleted when the torrent drops it).
    The manifest's files the storage cache lacks are checked in storage itself and added at their recorded size, so a
    stale cache can't make held files look like gaps."""
    listing = {}
    bucket = exo_torrent.GAME_BUCKETS.get(torrent.pack)
    if bucket:
        listing.update(inventory.files(bucket + "/", ignored=True))
    listing.update(inventory.files(exo_torrent.archive_prefix(torrent), ignored=True))
    if manifest:
        size_of = held(listing)
        recorded = {}
        for section in ("games", "files"):
            for rel, size in manifest[section].items():
                key = _key(torrent, rel, section == "games")
                if key is not None and size_of(key) is None:
                    recorded[key] = size
        for key in inventory.uncached(recorded):
            listing[key] = recorded[key]
    return listing


def _game_key(rel):
    """The storage key of a manifest's game entry, from the pack named in its own path (eXo/<pack>/...); None for a
    pack whose games aren't imported."""
    parts = rel.split("/")
    bucket = exo_torrent.GAME_BUCKETS.get(parts[1]) if len(parts) > 2 and parts[0] == "eXo" else None
    return f"{bucket}/{parts[-1]}" if bucket else None


def others(torrent):
    """The storage keys every other manifest in os/exo/<stem>/ lists: never deleted for this torrent. The folders and
    manifests are read from storage itself, so a manifest the storage cache doesn't know about still protects its files."""
    out = set()
    for stem in sorted(inventory.subfolders("os/exo/")):
        if stem == torrent.stem:
            continue
        manifest = _read_manifest(f"os/exo/{stem}/manifest.json")
        if not manifest:
            continue
        out.update(k for rel in manifest["games"] if (k := _game_key(rel)))
        out.update(f"os/exo/{stem}/{rel}" for rel in manifest["files"])
    return out


def load_state(torrent):
    """(listing, manifest, others): {key: size} of storage's bucket and archive folder for the torrent (see storage),
    its stored manifest (None when missing or invalid) and the storage keys of every other manifest's entries."""
    s3.check_root()
    manifest = _manifest(torrent)
    return storage(torrent, manifest), manifest, others(torrent)
