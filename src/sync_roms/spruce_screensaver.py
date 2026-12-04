"""A synced theme's screensaver background at the card's screen size: storage's theme ships screensaver-<W>x<H>.<ext>
files in its top folder, and the card gets the one for its device as Themes/<theme>/screensaver.<ext>, the file the
theme's PyUI config points at. Only files sync-roms wrote and that still hold what it wrote (spruce_screensavers: each
file's name and sha256) are ever overwritten or removed."""
import hashlib
import os
import re
from fractions import Fraction

from . import inventory, runtime, s3, store, ui

FIELD = "spruce_screensavers"
SIZED = re.compile(r"screensaver-(\d+)x(\d+)\.(png|jpg|jpeg|bmp|gif)$", re.I)
TARGET = re.compile(r"screensaver\.(png|jpg|jpeg|bmp|gif)$")  # the only card file names a record may name
SHA256 = re.compile(r"[0-9a-f]{64}")


def pick(sizes, resolution):
    """The key of sizes ({(w, h): key}) for a screen of resolution (w, h): the exact size, else the nearest aspect
    ratio, ties to the nearest pixel count. None for no sizes."""
    if not sizes:
        return None
    w, h = resolution
    if (w, h) in sizes:
        return sizes[(w, h)]
    aspect = Fraction(w, h)
    best = min(sizes, key=lambda s: (abs(Fraction(*s) - aspect), abs(s[0] * s[1] - w * h), s))
    return sizes[best]


def _resolution(device):
    m = re.fullmatch(r"(\d+)x(\d+)", str((device or {}).get("resolution") or ""))
    return (int(m[1]), int(m[2])) if m and int(m[1]) and int(m[2]) else None


def _sized(name):
    """{(w, h): key} of the sized screensaver files directly in storage's theme folder. Raises s3.ERRORS."""
    s3.check_root()  # an unmounted share, not an empty one
    folder = f"{runtime.SPRUCE_THEMES_PREFIX}{name}/"
    found = {}
    for key in sorted(inventory.files(folder, sizes=False)):
        m = SIZED.fullmatch(key[len(folder):])
        if m and int(m[1]) and int(m[2]):
            found.setdefault((int(m[1]), int(m[2])), key)
    return found


def _plain(name):
    return isinstance(name, str) and name not in ("", ".", "..") and "/" not in name and os.sep not in name


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _record(file, data):
    return {"file": file, "sha256": _sha256(data)}


def _valid(record):
    return (isinstance(record, dict) and isinstance(record.get("file"), str) and bool(TARGET.fullmatch(record["file"]))
            and isinstance(record.get("sha256"), str) and bool(SHA256.fullmatch(record["sha256"])))


def _not_ours(name, file):
    print(ui.dim(f"   ⏭️  Screensaver: Themes/{name}/{file} isn't sync-roms's; left as it is"))


def write(card, base, names, device, dry_run, keep=False, wrote=None):
    """Put the card's size of each synced theme's (names) screensaver in Themes/<theme>/screensaver.<ext> when it is
    missing or differs, and remove the ones sync-roms wrote for synced themes that no longer ship sizes (keep,
    --no-delete: leave them). A theme no longer synced keeps its file as it is while Themes/<theme>/ is on the card
    (selected on the device, or not installed by sync-roms); its record goes with the folder. A screensaver.*
    sync-roms didn't write is never touched, nor is one it wrote that now holds other bytes (put there by hand): its
    record is dropped. device: the card's device dict
    (None for Full: nothing is done). wrote, a list, gets the card paths written. A dry run prints what it would do and
    records nothing. The failure count."""
    resolution = _resolution(device)
    if not resolution:
        return 0
    saved = store.saved_card(card).get(FIELD)
    recorded = {k: v for k, v in (saved.items() if isinstance(saved, dict) else ()) if _plain(k) and _valid(v)}
    result, failures, empty = dict(recorded), 0, set()  # empty: synced themes storage has no sizes for
    themes = os.path.join(base, "Themes")

    def remove(name, record):
        """Take a recorded file off the card while it holds what sync-roms wrote (other bytes are the user's: left as
        they are). Whether the record can go."""
        file = record["file"]
        path = os.path.join(themes, name, file)
        try:
            with open(path, "rb") as f:
                data = f.read()
        except FileNotFoundError:
            return True
        except OSError as e:
            ui.warn(f"Couldn't read Themes/{name}/{file}: {e}")
            return False
        if _sha256(data) != record["sha256"]:
            _not_ours(name, file)
            return True
        if dry_run:
            print(ui.dim(f"🧪 Dry run: would remove Themes/{name}/{file}"))
            return False
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            ui.warn(f"Couldn't remove Themes/{name}/{file}: {e}")
            return False
        return True

    for name in names:
        if not _plain(name) or (not dry_run and not os.path.isdir(os.path.join(themes, name))):
            continue
        try:
            sized = _sized(name)
        except s3.ERRORS as e:
            ui.warn(f"Couldn't list the {name} theme's screensavers in storage: {e}")
            failures += 1
            continue
        if not sized:
            empty.add(name)
            continue
        key = pick(sized, resolution)
        m = SIZED.search(key)
        target = f"screensaver.{m[3].lower()}"
        old = recorded.get(name)
        path = os.path.join(themes, name, target)
        exists = os.path.exists(path)
        if exists and (old or {}).get("file", "").lower() != target:
            _not_ours(name, target)
            continue
        try:
            data = s3.get_bytes(key)
        except s3.ERRORS as e:
            ui.warn(f"Couldn't read {key} from storage: {e}")
            failures += 1
            continue
        current = None
        if exists:
            try:
                with open(path, "rb") as f:
                    current = f.read()
            except OSError as e:
                ui.warn(f"Couldn't read Themes/{name}/{target}: {e}")
                failures += 1
                continue
            if current != data and _sha256(current) != old["sha256"]:  # replaced on the card since sync wrote it
                _not_ours(name, target)
                result.pop(name)
                continue
        size = f"{m[1]}x{m[2]}"
        if current == data:
            result[name] = _record(target, data)
            continue
        if dry_run:
            print(ui.dim(f"🧪 Dry run: would write Themes/{name}/{target} ({size})"))
            continue
        try:
            store.replace_file(path, data)
        except OSError as e:
            ui.warn(f"Couldn't write Themes/{name}/{target}: {e}")
            failures += 1
            continue
        if old and old["file"] != target and not remove(name, old):  # the earlier pick had another extension
            failures += 1
        result[name] = _record(target, data)
        if wrote is not None:
            wrote.append(path)
        print(f"🖥️  Screensaver: {name} → {size}")
    for name in [n for n in recorded if n not in names or n in empty]:
        if keep:
            continue
        if name not in names:  # not synced now: a theme still on the card (selected, or not ours) keeps its file
            if not dry_run and not os.path.isdir(os.path.join(themes, name)):
                result.pop(name)  # the theme left the card, and its file with it
            continue
        if remove(name, recorded[name]):
            result.pop(name)
        elif not dry_run:
            failures += 1
    if not dry_run and result != (saved if isinstance(saved, dict) else {}):
        if result:
            store.update_card(card, **{FIELD: result})
        else:
            store.drop_card_field(card, FIELD)
    return failures
