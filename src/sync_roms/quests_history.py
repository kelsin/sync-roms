"""The Quests app's history files (JSONL), merged into one local file in the data folder."""
import json
import os

from . import adb, guest, report, store, ui

NAME = "quests-history.jsonl"
ANDROID_FILE = "/sdcard/Android/data/io.github.kelsin.quests/files/history.jsonl"


def PATH():
    return os.path.join(store.data_dir(), NAME)


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except FileNotFoundError:
        return None


def _records(text):
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            record = json.loads(raw)
        except ValueError:
            continue
        if isinstance(record, dict):
            yield record


def _key(record):
    if record.get("v") is not None and record.get("id") is not None:
        return ("id", str(record["id"]))
    return ("v1",) + tuple(json.dumps(record.get(k)) for k in ("assigned_at", "completed_at", "type", "game", "system"))


def _sort_key(record):
    value = record.get("completed_at")
    return (0, value) if isinstance(value, (int, float)) and not isinstance(value, bool) else (1, 0)


def load():
    """The merged local records ([] when there is no file)."""
    return list(_records(_read(PATH()) or ""))


def _merge(sources, write):
    existing = _read(PATH()) or ""
    records = list(_records(existing))
    seen = {_key(r) for r in records}
    added = 0
    for text in sources:
        for record in _records(text):
            key = _key(record)
            if key not in seen:
                seen.add(key)
                records.append(record)
                added += 1
    records.sort(key=_sort_key)
    if write and added:
        text = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in records)
        if text != existing:
            os.makedirs(os.path.dirname(PATH()), exist_ok=True)
            store.write_text(PATH(), text)
    return added, len(records)


def merge(*sources):
    """Merge JSONL texts into the local file; returns (added, total). Writes only when the content changes."""
    return _merge(sources, True)


def card_source(base):
    """The text of <base>/Saves/quests-history.jsonl, or None when the card has none."""
    return _read(os.path.join(base, "Saves", NAME))


def _report(text, dry_run):
    added, total = _merge([text], not dry_run)
    print(ui.dim(f"Quests history: +{added} new ({total} total)" + (" (dry run)" if dry_run else "")))
    if added:
        report.changed(added)
    else:
        report.unchanged()


def import_card(card_name, layout, base, dry_run):
    """Merge a non-guest spruce card's history into the local file. Returns the number of failures (0 or 1)."""
    if layout != "spruce" or guest.is_guest(store.saved_card(card_name)):
        return 0
    try:
        text = card_source(base)
        if text is None:
            print(ui.dim("Quests history: no file on the card"))
            report.skipped("no file on the card")
            return 0
        _report(text, dry_run)
    except OSError as e:
        ui.warn(f"Quests history: {e}")
        return 1
    return 0


def import_android(serial, tmp, dry_run):
    """Pull the Quests app's history from an Android device into tmp and merge it. Returns the failures (0 or 1)."""
    local = os.path.join(tmp, NAME)
    try:
        adb.pull(serial, ANDROID_FILE, local)
        text = _read(local)
        if text is None:
            print(ui.dim("Quests history: no file on the device"))
            report.skipped("no file on the device")
            return 0
        _report(text, dry_run)
    except adb.AdbError as e:
        if "No such file" in str(e) or "does not exist" in str(e):
            print(ui.dim("Quests history: no file on the device"))
            report.skipped("no file on the device")
            return 0
        ui.warn(f"Quests history: {e}")
        report.skipped(str(e))
        return 0
    except OSError as e:
        ui.warn(f"Quests history: {e}")
        return 1
    return 0
