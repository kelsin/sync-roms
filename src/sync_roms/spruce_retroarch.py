"""The RetroArch preferences of data/retroarch.json, set in each Saves/ra-configs/retroarch-*.cfg of a spruce card (always, not only with Syncthing)."""
import os

from . import android_settings, applied, cardfs, report, spruce_hotkeys, store, ui


def settings():
    return store.repo_json("retroarch")["settings"]


def _pairs(card, text):
    """[(key, value)] to set in one cfg: the settings, and on a card with RetroAchievements off the cleared login keys the cfg already has (never added)."""
    pairs = list(settings().items())
    if card is not None and not store.ra_enabled(store.saved_card(card)):
        pairs += [(k, v) for k, v in android_settings.RA_CLEARED.items() if spruce_hotkeys._value(text, k) is not None]
    return pairs


def _texts(base):
    """[(path, shown, text)] for each readable RetroArch config; unreadable ones warn."""
    result = []
    paths = spruce_hotkeys._configs(base)
    if not paths:
        report.skipped("no RetroArch configs on the card")
    for path in paths:
        shown = f"Saves/ra-configs/{os.path.basename(path)}"
        try:
            result.append((path, shown, cardfs.raw_text(path)))  # raw: cardfs.text would turn CRLF into LF
        except (OSError, ValueError):
            ui.warn(f"{shown} can't be read; its RetroArch settings left as they are")
    return result


def entries(base, card=None):
    """[Entry] for every RetroArch setting in each config, changed or not (a login key's values are hidden)."""
    return [applied.Entry(shown, key, spruce_hotkeys._value(text, key), value, key in android_settings.RA_CLEARED and key != "cheevos_enable")
            for _, shown, text in _texts(base) for key, value in _pairs(card, text)]


def install(card, layout_name, base, dry_run):
    """Set the RetroArch preferences in each RetroArch config of a spruce card, other lines kept. The failure count."""
    if layout_name != "spruce":
        return 0
    changed = failures = 0
    for path, shown, text in _texts(base):
        new = text
        for key, value in _pairs(card, text):
            new = spruce_hotkeys._edit(new, key, value)
        if new == text:
            report.unchanged()
            continue
        if not dry_run:
            try:
                cardfs.write_text(path, new)
            except OSError as e:
                ui.warn(f"{shown} can't be written: {e}")
                failures += 1
                continue
        changed += 1
    if changed:
        report.changed(changed)
        print(ui.dim(f"🧪 Would set RetroArch's save state and netplay settings in {changed} RetroArch config(s)") if dry_run
              else f"🕹️  RetroArch's save state and netplay settings set in {changed} RetroArch config(s)")
    return failures
