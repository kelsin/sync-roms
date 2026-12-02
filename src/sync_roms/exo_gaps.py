"""`exo gaps`: what an eXo pack on a drive has that storage lacks, and what a pack's torrent lists that the drive lacks."""
import os

from . import exo_archive, ignore, inventory, s3, ui


def bdecode(data):
    """Decode bencoded bytes: ints, bytes, lists and dicts (keys as str). Raises ValueError on bad input."""
    try:
        value, end = _decode(data, 0)
    except (IndexError, UnicodeDecodeError, RecursionError) as e:
        raise ValueError(f"bad bencode: {e}") from None
    if end != len(data):
        raise ValueError("bad bencode: trailing data")
    return value


def _decode(data, i):
    c = data[i:i + 1]
    if c == b"i":
        end = data.index(b"e", i)
        return int(data[i + 1:end]), end + 1
    if c in (b"l", b"d"):
        i += 1
        items = []
        while data[i:i + 1] != b"e":
            item, i = _decode(data, i)
            items.append(item)
        if c == b"l":
            return items, i + 1
        if len(items) % 2 or not all(isinstance(k, bytes) for k in items[::2]):
            raise ValueError("bad bencode: dictionary keys")
        return {k.decode("utf-8"): v for k, v in zip(items[::2], items[1::2])}, i + 1
    if c.isdigit():
        colon = data.index(b":", i)
        n = int(data[i:colon])
        if colon + 1 + n > len(data):
            raise ValueError("bad bencode: string runs past the end")
        return data[colon + 1:colon + 1 + n], colon + 1 + n
    raise ValueError(f"bad bencode at byte {i}")


def torrent_files(data):
    """{path under the torrent's top folder ('/'-separated): size} from its info dictionary (BEP 47 padding left out)."""
    try:
        return _torrent_files(bdecode(data))
    except (KeyError, TypeError, AttributeError, UnicodeDecodeError) as e:
        raise ValueError(f"not a torrent: bad {e.__class__.__name__}") from None


def _torrent_files(meta):
    info = meta.get("info") if isinstance(meta, dict) else None
    if not isinstance(info, dict):
        raise ValueError("not a torrent: no info dictionary")
    if "files" not in info:
        if not isinstance(info.get("length"), int) or not isinstance(info.get("name"), bytes):
            raise ValueError("not a torrent: no files")
        return {info["name"].decode("utf-8"): info["length"]}
    if not isinstance(info["files"], list):
        raise ValueError("not a torrent: files isn't a list")
    out = {}
    for f in info["files"]:
        if not isinstance(f, dict) or not isinstance(f.get("length"), int) or not isinstance(f.get("path"), list) \
                or not f["path"] or not all(isinstance(p, bytes) for p in f["path"]):
            raise ValueError("not a torrent: a files entry lacks a path or length")
        if isinstance(f.get("attr"), bytes) and b"p" in f["attr"]:
            continue
        out["/".join(p.decode("utf-8") for p in f["path"])] = f["length"]
    return out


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
