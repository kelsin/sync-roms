"""Kids Mode: on a card with `kids_mode: true`, games tagged `adult` (their record's key and its `files`, and a Vita
game's DLC and updates) are hidden like ignored ROMs while that card's editor or sync runs (`active`). Code that writes
storage or shared state reads with `paused`, or with the listings' own exemptions, so hidden games never look deleted
to it."""
import contextlib
import os

from . import inventory, store, tags, vita

TAG = "adult"
_card = None  # the card active() made current, None for no card
_on = False  # whether _card has Kids Mode on, as of the last refresh()
_paused = 0  # nesting depth of paused()
_memo = (None, frozenset(), frozenset())  # (the tags data it was computed from, adult keys, their Vita title ids)
_extras = (None, None, None, frozenset())  # (the tags data, cache and its version it was computed from, hidden keys)


def enabled(entry):
    """Whether a card's cards.json entry has Kids Mode on."""
    return isinstance(entry, dict) and entry.get("kids_mode") is True


def refresh():
    """Read again from cards.json whether the current card has Kids Mode on (after a toggle)."""
    global _on
    _on = _card is not None and enabled(store.saved_card(_card))


@contextlib.contextmanager
def active(card):
    """Make card (None: no card) the current one; on exit the previous one is current again, read anew."""
    global _card
    before, _card = _card, card
    refresh()
    try:
        yield
    finally:
        _card = before
        refresh()


@contextlib.contextmanager
def paused():
    """Nothing is hidden inside."""
    global _paused
    _paused += 1
    try:
        yield
    finally:
        _paused -= 1


def _title_id(key):
    return vita.TITLE_ID.search(os.path.basename(key))


def hidden():
    """The storage keys hidden now: every adult record's key and its files, and the DLC and updates in storage of an
    adult Vita game (matched by title id, like vita.extras), while the current card has Kids Mode on and it isn't
    paused, else none."""
    global _memo, _extras
    if not _on or _paused:
        return frozenset()
    data = tags.load()
    if _memo[0] is not data:  # a tags write or reset replaces the data
        keys = frozenset(k for key, rec in data["games"].items() if TAG in rec["tags"]
                         for k in [key, *rec.get("files", ())])
        _memo = (data, keys, frozenset(found.group(1) for k in keys if k.startswith(vita.BUCKET + "/")
                                       and vita.kind(k) == "game" and (found := _title_id(k))))
    if not _memo[2]:
        return _memo[1]
    tree = inventory.current()
    version = tree and tree.version
    if not (_extras[0] is data and _extras[1] is tree and _extras[2] == version):  # without a cache: once per tags data
        folder = inventory.files(vita.BUCKET + "/", sizes=False, ignored=True)  # unfiltered: this is what filters it
        _extras = (data, tree, version, _memo[1] | {k for k in folder if vita.is_extra(k)
                                                    and (found := _title_id(k))
                                                    and found.group(1) in _memo[2]})
    return _extras[3]


def is_hidden(key):
    return key in hidden()


def stamp():
    """A value that changes whenever hidden() may (with the cache version, which inventory.version() holds too)."""
    return id(tags.load()) if _on and not _paused else None
