"""`exo gaps`: what an eXo pack on a drive has that storage lacks, and what a pack's torrent lists that the drive lacks."""
import os

from . import exo_archive, ignore, inventory, s3, ui
from .exo_torrent import torrent_files


def _walk(root):
    stack = [("", root)]
    while stack:
        rel_dir, path = stack.pop()
        with os.scandir(path) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    stack.append((f"{rel_dir}{e.name}/", e.path))
                elif e.is_file() and not s3.junk(e.name):
                    yield f"{rel_dir}{e.name}", e.stat().st_size


def drive_gaps(expected, root):
    """{"missing", "short", "extra"}: expected paths the drive lacks, has at another size, and the drive's others."""
    have = dict(_walk(root))
    return {"missing": sorted(r for r in expected if r not in have),
            "short": sorted(r for r in expected if r in have and have[r] != expected[r]),
            "extra": sorted(r for r in have if r not in expected)}


def storage_gaps(pack, root, listing, bucket_listing=None):
    """Paths of the pack's archivable files storage's os/exo/<pack>/ (listing, keys relative to it) lacks at the same
    size, then its game zips that bucket_listing ({key: size} of the system's bucket) lacks, as `<bucket>/<file>`."""
    files, games = exo_archive.scan(root, pack)
    out = sorted(rel for rel, (_, size) in files.items() if listing.get(rel) != size)
    if bucket_listing is not None and pack in exo_archive.GAME_BUCKETS:
        bucket = exo_archive.GAME_BUCKETS[pack]
        keys = (f"{bucket}/{rel.rsplit('/', 1)[-1]}" for rel in games)
        out += sorted(k for k in keys if k not in bucket_listing and not ignore.is_ignored(k))
    return out


def _section(title, items):
    print(f"\n{title}: {ui.bold(str(len(items)))}")
    ui.print_head(items, 10, indent=5, paint=ui.yellow)


def gaps_command(args):
    root = os.path.abspath(args.path)
    pack = exo_archive.pack_name(root)
    prefix = f"os/exo/{pack}/"
    found = 0
    if args.torrent:
        try:
            with open(args.torrent, "rb") as f:
                expected = torrent_files(f.read())
        except (OSError, ValueError) as e:
            ui.fail(f"Couldn't read {args.torrent}: {e}", 2)
        g = drive_gaps(expected, root)
        for title, key in (("Missing from the drive", "missing"), ("Different size on the drive", "short"),
                           ("On the drive, not in the torrent", "extra")):
            _section(title, g[key])
            found += len(g[key])
    try:
        s3.check_root()
        held = inventory.files(prefix)
        bucket = exo_archive.GAME_BUCKETS.get(pack)
        bucket_listing = inventory.files(f"{bucket}/") if bucket else None
    except s3.ERRORS as e:
        ui.fail(f"{e}", 3)
    missing = storage_gaps(pack, root, {k[len(prefix):]: v for k, v in held.items()}, bucket_listing)
    _section(f"Not in storage ({s3.location()})", missing)
    found += len(missing)
    if not found:
        print(ui.green("\nNo gaps ✨"))
    return 1 if found else 0
