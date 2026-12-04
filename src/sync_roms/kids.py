"""Kids Mode: on a card with `kids_mode: true`, games tagged `adult` (their record's key and its `files`) are hidden like
ignored ROMs while that card's editor or sync runs (`active`). Code that writes storage or shared state reads with
`paused`, or with the listings' own exemptions, so hidden games never look deleted to it."""
import contextlib

from . import store, tags

TAG = "adult"
_card = None  # the card active() made current, None for no card
_on = False  # whether _card has Kids Mode on, as of the last refresh()
_paused = 0  # nesting depth of paused()
_memo = (None, frozenset())  # (the tags data it was computed from, the hidden keys)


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


def hidden():
    """The storage keys hidden now: every adult record's key and its files while the current card has Kids Mode on and
    it isn't paused, else none."""
    global _memo
    if not _on or _paused:
        return frozenset()
    data = tags.load()
    if _memo[0] is not data:  # a tags write or reset replaces the data
        _memo = (data, frozenset(k for key, rec in data["games"].items() if TAG in rec["tags"]
                                 for k in [key, *rec.get("files", ())]))
    return _memo[1]


def is_hidden(key):
    return key in hidden()


def stamp():
    """A value that changes whenever hidden() may."""
    return _card, _on, bool(_paused), id(tags.load()) if _on else None
