"""Interactive pickers: full-screen list screens (Textual)."""
import collections
import functools
import io
import math
import os
import queue
import re
import shutil
import signal
import sys
import threading
import time
from dataclasses import dataclass

from . import ui


def pick_device(devices, cursor=0):
    """Returns a device dict, "full", or None on Esc."""
    ui.require_terminal("pick a device and firmware", "--device ID --layout NAME")
    options = [(f"📟 {d['name']}", d) for d in devices] + [("🌍 Full (every system)", "full")]
    i = filter_list("🎯 Which device?", [label for label, _ in options], cursor=cursor,
                    hint="/ filter · j/k move · Enter continue · Esc quit")
    return None if i is None else options[i][1]


def pick_layout(layouts, default):
    """Returns a layout (firmware) name, or None on Esc. default: layout name the cursor starts on."""
    names = list(layouts)
    labels = [f"{l['label']}  ({l['roms_dir']}/ {l['bios_dir']}/)" for l in layouts.values()]
    i = filter_list("🗂️  Which firmware?", labels, cursor=names.index(default) if default in names else 0,
                    hint="/ filter · j/k move · Enter continue · Esc back")
    return None if i is None else names[i]


def device_layouts(device, layouts):
    """The layouts (firmwares) a device can run, in its own order: the first is its default."""
    return {name: layouts[name] for name in device["firmwares"]}


def saved_setup(saved, devices, layouts, card=None):
    """(device dict or None for Full, layout name) from a card's saved entry, or None if it no longer applies (with a warning saying why)."""
    if not isinstance(saved, dict):
        return None
    who = f"Saved setup for {card!r}" if card else "Saved setup"
    layout = saved.get("layout")
    if layout not in layouts:
        ui.warn(f"{who} ignored: its layout {layout!r} doesn't exist (known: {', '.join(layouts)})")
        return None
    if saved.get("device") == "full":
        return None, layout
    device = next((d for d in devices if d["id"] == saved.get("device")), None)
    if not device:
        ui.warn(f"{who} ignored: its device {saved.get('device')!r} doesn't exist")
        return None
    if layout not in device["firmwares"]:
        ui.warn(f"{who} ignored: {device['id']} doesn't run the {layout!r} firmware (has: {', '.join(device['firmwares'])})")
        return None
    return device, layout


def choose_setup(manifest, current=None):
    """Ask for the device, then its firmware (Esc steps back; a single firmware isn't asked).
    current: a (device dict or None for Full, layout name) the cursors start on.
    Returns (device dict or None for Full, layout name)."""
    devices, layouts = manifest["devices"], manifest["layouts"]
    while True:
        cursor = 0
        if current:
            cursor = next((i for i, d in enumerate(devices) if d is current[0]), len(devices))
        choice = pick_device(devices, cursor)
        if choice is None:
            print(ui.yellow("👋 Cancelled."))
            raise SystemExit(0)
        device = choice if isinstance(choice, dict) else None
        offered = device_layouts(device, layouts) if device else layouts
        if len(offered) == 1:
            return device, next(iter(offered))
        layout = pick_layout(offered, current[1] if current else next(iter(offered)))
        if layout is not None:
            return device, layout


SINGLE_HINT = "Enter select · Esc back · j/k ^N/^P move · / filter"
MULTI_HINT = "Space toggle · Enter done · / filter · a all · V view · u revert"
SORT_HINT = " · o sort · O reverse"  # after the hint of a list with sortable columns
SORT_MENU_HINT = "Enter sort by it · Esc back · j/k move"  # while the o menu is up
HELP_HINT = "? help · "  # starts every hint line, so a narrow list cuts it last
TYPING_HINT = "Enter keep filter · Esc clear · ^N/^P move · ^A/^E ^B/^F ^K ^W ^U edit"
HELP_FOOTER = "j/k ↑/↓ PgUp/PgDn scroll · Esc/q/? close"
# under "Working..." in an editor session, after a Ctrl-C the editor has not got yet; the second line once it is true
STOPPING = "🛑 Ctrl-C: stopping when this step ends."
QUIT_NOW = "   Press Ctrl-C again to quit now: unsaved changes in the open editor are lost."
REQUEST_WAIT = 0.1  # longest the session's main thread waits for the worker in one go (_Session.next_request)
QUIT_AFTER = 1  # seconds after that Ctrl-C from which another one quits; sooner, it is the same press (a double tap, a held key)


RELABEL_HELP = [("N", "file names / scraped names"), ("E", "file extensions on / off")]


def help_lines(multi, hint, hidden_count=False, has_note=False, key_help=None, select_all=True, esc_asks=False,
               has_locked=False, sortable=False, relabel=False):
    """Every key a filter_list accepts, then this screen's own keys: key_help's (keys, what they do) pairs, or else
    the hint's entries (less the ones this list already describes). A key key_help describes is listed only there.
    sortable: the list has sortable columns (o and O). relabel: the list has N and E (RELABEL_HELP), listed last."""
    lines = ["j/k ↑/↓ ^N/^P   move", "g/G             top / bottom", "^D/^U           half page",
             "^F/^B PgDn/PgUp page",
             "/               filter (Enter or Tab keeps it, Esc clears it)",
             "Enter           " + ("done" if multi else "pick"), "Esc/q/^G        clear the filter, then go back"
             + (" (asks whether to keep changes)" if multi and esc_asks else "")]
    if sortable:
        lines += ["o               sort by a column", "O               reverse the order"]
    if multi:
        lines += ["Space/Tab       toggle the row",
                  *(["a               toggle all shown (all off if all are on)"] if select_all else []),
                  "V               view: all / on / changed",
                  "u               revert this list and hidden rows (asks if more than one change)"]
        if has_note:
            lines.append("w               edit the row's note")
        if has_locked:
            lines.append("🔒              locked rows can't be toggled (a skips them)")
    if hidden_count:
        lines.append("z               show / hide hidden rows")
    lines.append("?               this help")
    if key_help:
        key_help = [*key_help, *RELABEL_HELP * relabel]

        def keys(text):
            return set(re.split(r"[/ ]", text)) - {""}
        described = set().union(*(keys(k) for k, _ in key_help))
        lines = [line for line in lines if not (own := keys(line[:16])) or not own <= described]  # the "/" line's key splits to nothing
        return lines + ["", "This screen:"] + [f"{k:<15} {what}" for k, what in key_help]
    generic = ("/ filter", "? help", "j/k ")
    extra = [e for e in hint.split(" · ") if e and not e.startswith(generic)] if hint else []
    if extra or relabel:
        lines += ["", "This screen:"] + ["  " + e for e in extra] + [f"{k:<15} {what}" for k, what in RELABEL_HELP * relabel]
    return lines


MIN_LABEL = 20  # cells a cut row keeps of its label; past that, the row's end (its extras) is cut instead


def _cut(text, width):
    """Cut a Rich Text to width cells, ending in "…" (a wide character is never split)."""
    if text.cell_len > width:
        text.truncate(width - 1)
        text.rstrip()
        text.append("…")


def fit_row(label, extras, width, label_width=0):
    """A row of width cells (Rich Texts, cells as Textual counts them): label padded to label_width cells (the table's
    label column), then extras, then blanks to the end. The label is cut with "…" to the room the extras leave, but
    keeps MIN_LABEL cells (all of a shorter one); a row still too wide is cut at its end."""
    label.rstrip()
    room = max(width - extras.cell_len, min(label.cell_len, MIN_LABEL))
    _cut(label, room)
    label.append(" " * max(0, min(label_width, room) - label.cell_len))  # in the row's style: the highlight spans it
    label.append_text(extras)
    label.append(" " * max(0, width - label.cell_len))
    _cut(label, width)
    return label


def extras_widths(extras):
    """Cells of each extras column, the widest of its rows: a row's (text, color) parts are its columns, in order."""
    from rich.cells import cell_len
    widths = []
    for parts in extras or ():
        for j, (text, _) in enumerate(parts):
            n = cell_len(text)
            if j == len(widths):
                widths.append(n)
            elif n > widths[j]:
                widths[j] = n
    return widths


@dataclass(frozen=True)
class Column:
    """A list column: its id (what sort_value is asked for), its header, whether the list sorts by it, whether `/`
    matches its cells (as it does the label) and whether picking it with o starts it largest (or newest) first."""
    id: str
    header: str
    sortable: bool = False
    searchable: bool = False
    descending: bool = False


class Sort:
    """How lists sort: the column the user put first with o (None: the default order) and whether O reversed it.
    Kept for the run by whoever shares it (GAMES_SORT for every game list), never saved."""

    def __init__(self, default):
        self.default = tuple(default)
        self.first = None
        self.reverse = False

    def order(self, available):
        """The sort columns of a list with the sortable column ids available: the first one, then the default
        order, then the rest. A first column the list lacks is left out (the list sorts by default) but kept."""
        rest = [c for c in self.default if c != self.first and c in available]
        rest += [c for c in available if c not in self.default and c != self.first]
        return [self.first] + rest if self.first in available else rest


GAMES_SORT = Sort(("year", "name", "system"))  # every game list's: Year, then Name, then System


def _ranks(values):
    """Each value's rank among the known (not None) ones, equal values sharing one; None for unknown."""
    known = sorted((i for i, v in enumerate(values) if v is not None), key=values.__getitem__)
    ranks, rank, prev = [None] * len(values), -1, None
    for i in known:
        if rank < 0 or values[i] != prev:
            rank, prev = rank + 1, values[i]
        ranks[i] = rank
    return ranks


def sorted_positions(columns, reverse):
    """Each row's place in the order that sorts by columns (each a list of every row's values, None unknown), then
    by row index; reverse flips every known value's order and the index's, unknown values staying last."""
    n = len(columns[0]) if columns else 0
    sign = -1 if reverse else 1
    ranks = [_ranks(values) for values in columns]
    def key(i):
        return tuple((r[i] is None, sign * r[i] if r[i] is not None else 0) for r in ranks) + (sign * i,)
    positions = [0] * n
    for at, i in enumerate(sorted(range(n), key=key)):
        positions[i] = at
    return positions


def header_row(m, width):
    """The header line of a list with columns (m: its _ListModel), width cells wide and laid out as its rows: each
    header dim, the first sort column's bold and marked ▲ (▼ reversed)."""
    from rich.text import Text
    first = m.sort.order(m.sortable)[0] if m.sort else None
    mark = " ▼" if m.sort and m.reversed() else " ▲"

    def cell(column):
        on = column.id == first
        return Text(column.header + (mark if on else ""), "bold" if on else "dim")

    label = Text("   " if m.multi or any(m.locked) else "", "dim").append_text(cell(m.columns[0]))
    extras = Text()
    for j, w in enumerate(m.column_widths(), 1):
        part = Text(" " * m.lead(j), "dim").append_text(cell(m.columns[j])) if j < len(m.columns) else Text()
        extras.append_text(part)
        extras.append(" " * max(0, w - part.cell_len), "dim")
    return fit_row(label, extras, width, m.label_width)


def line_key(text, pos, k):
    """Emacs-style single-line editing. Returns (text, cursor position), or None if k isn't an editing key.
    ^A/^E start/end · ^B/^F left/right · ^D delete char · ^K kill to end · ^U kill to start · ^W kill word."""
    if k in ("ctrl+a", "home"):
        return text, 0
    if k in ("ctrl+e", "end"):
        return text, len(text)
    if k in ("ctrl+b", "left"):
        return text, max(0, pos - 1)
    if k in ("ctrl+f", "right"):
        return text, min(len(text), pos + 1)
    if k in ("ctrl+d", "delete"):
        return text[:pos] + text[pos + 1:], pos
    if k in ("backspace", "ctrl+h"):  # ctrl+h: how Textual names ^H under the kitty keyboard protocol
        return (text[:pos - 1] + text[pos:], pos - 1) if pos else (text, pos)
    if k == "ctrl+k":
        return text[:pos], pos
    if k == "ctrl+u":
        return text[pos:], 0
    if k == "ctrl+w":
        start = text.rfind(" ", 0, len(text[:pos].rstrip())) + 1
        return text[:start] + text[pos:], start
    if k == "space":
        k = " "
    if len(k) == 1 and k.isprintable():
        return text[:pos] + k + text[pos:], pos + 1
    return None


def move_key(k, cur, last, view):
    """The new cursor row for a movement key (arrows, ^N/^P, PgUp/PgDn/^V, Home/End, and vim's j/k, ^B/^F, g/G and
    the half pages ^U/^D, which only get here while no text is being typed), or None if k isn't one."""
    if k in ("up", "ctrl+p", "k"):
        return max(0, cur - 1)
    if k in ("down", "ctrl+n", "j"):
        return min(last, cur + 1)
    if k in ("pageup", "ctrl+b"):
        return max(0, cur - view)
    if k in ("pagedown", "ctrl+v", "ctrl+f"):
        return min(last, cur + view)
    if k == "ctrl+u":
        return max(0, cur - max(1, view // 2))
    if k == "ctrl+d":
        return min(last, cur + max(1, view // 2))
    if k in ("home", "g"):
        return 0
    if k in ("end", "G"):
        return max(0, last)
    return None


POLL_MS = 200  # how often filter_list calls its poll while it waits for a key
SCROLL_MS = 125  # how often the one-line tag summary moves one cell
SCROLL_HOLD = 16  # SCROLL_MS ticks (2 s) the one-line tag summary rests at each end
TAG_MIN_ROWS = 8  # game rows the list keeps before the highlighted game's tag lines may take room
PREVIEW_IDLE_MS = 150  # how long the highlighted row stays put before its picture loads (holding a key loads none)
PREVIEW_SHARE = 34  # percent of the width a picture's pane may take (one with no preview_width)
PREVIEW_PX = (800, 800)  # a loaded picture is cut down to this (more than the pane shows) so drawing it is cheap
PREFETCH_ROWS = 3  # a fixed-width picture's list then loads this many rows' pictures each way into their cache
MIN_LIST_WIDTH = 40  # a fixed-width picture (preview_width) is left out when it would leave the list fewer cells
_preview_lock = threading.Lock()  # one picture loads at a time: the preview callables' caches aren't shared safely
NOTE_PROMPT = "Note (empty clears, Esc cancels): "
KEEP = object()  # _ListModel.key: the list stays open
UNCHANGED = object()  # _ListModel.tick: the list stays open and nothing it shows changed (no redraw)
COLUMN_GAP = 2  # blanks before every extras column of a list with columns, counting those its cells start with
HOTKEY_CHARS = {"space": " ", "tab": "\t"}  # keys callers name in hotkeys by their character


def _fit(text, width):
    """text cut with "…" to width cells."""
    if ui.cell_width(text) <= width:
        return text
    return ui.cut_cells(text, max(0, width - 1)).rstrip() + "…" if width > 0 else ""


def tag_lines(infos, width):
    """One line per tag, (emoji, name, description) each: emoji, name and the description after the names' column,
    cut to width cells with "…"."""
    wide = max((ui.cell_width(name) for _, name, _ in infos), default=0)
    return [_fit(f"{emoji} {name}" + (" " * (wide - ui.cell_width(name)) + "  " + desc if desc else ""), width)
            for emoji, name, desc in infos]


def tag_names(infos):
    """The tags' emoji and names on one line."""
    return " · ".join(f"{emoji} {name}" for emoji, name, _ in infos)


def scroll_offset(step, text_width, width):
    """How many cells a line text_width wide is scrolled left in a width-cell space after `step` ticks: 0 for
    SCROLL_HOLD ticks, one cell more each tick until its end shows, there for SCROLL_HOLD ticks, then back to 0."""
    over = text_width - width
    if over <= 0:
        return 0
    return min(max(step % (over + 2 * SCROLL_HOLD) - SCROLL_HOLD, 0), over)


def window(text, offset, width):
    """The width cells of text from cell offset on, padded with blanks; a wide character the edge cuts is a blank."""
    out, pos = [], 0
    for c in text:
        w = ui.cell_width(c)
        if pos + w > offset + width:
            break
        if pos >= offset:
            out.append(c)
        elif pos + w > offset:
            out.append(" " * (pos + w - offset))
        pos += w
    line = "".join(out)
    return line + " " * (width - ui.cell_width(line))


class _ListModel:
    """filter_list's state and what each key does to it, apart from drawing (the arguments are filter_list's)."""

    def __init__(self, title, labels, multi, initial, hint, cursor, extras, locked, locked_note, hotkeys, note_text,
                 on_note, esc_asks, hidden, status, diff_marks, session, poll, links, on_hotkey, preview=None, row_note=None,
                 key_help=None, filters="", preview_width=None, select_all=True, outside=(0, 0), on_revert=None,
                 tag_info=None, columns=None, sort_value=None, sort=None, pinned=None, relabel=None, search=None):
        self.relabel, self.search = relabel, search
        self.tag_info, self.width, self.scroll, self.scroll_row = tag_info, 80, 0, None
        self.tag_block, self.tag_line = [], ""  # the highlighted game's tags: a line each, or all on one scrolling line
        self.preview, self.row_note, self.key_help, self.filters = preview, row_note, key_help, filters
        self.preview_width, self.select_all = preview_width, select_all
        self.outside, self.on_revert = outside, on_revert
        self.title, self.labels, self.multi, self.hint, self.extras = title, labels, multi, hint, extras
        self.locked_note, self.hotkeys, self.note_text, self.on_note = locked_note, hotkeys, note_text, on_note
        self.esc_asks, self.status, self.diff_marks, self.poll = esc_asks, status, diff_marks, poll
        self.links, self.on_hotkey = links, on_hotkey
        self.columns, self.sort_value = columns, sort_value
        self.sortable = [c.id for c in columns or () if c.sortable]
        self.sort = (sort or Sort(self.sortable)) if self.sortable else None
        self.pinned = pinned or [False] * len(labels)
        self.sort_menu = None  # the o menu's highlighted entry (of sort_columns) while it is up
        self.sorted = None  # (what the order was worked out from, each row's place in it, the rows in that order)
        self.laid_out = None  # layout's (gaps, leads, widths), until extras may have changed
        self.name_keys = {}  # row -> store.sort_key of its label, for the rows sort_value gives no name
        self.start = list(initial) if initial is not None else [False] * len(labels)
        self.locked = locked or [False] * len(labels)
        self.hidden = hidden or [False] * len(labels)
        self.hidden_count = sum(self.hidden)
        self.marked = multi or any(self.locked)  # each label then follows a 3-cell mark (✅ or 🔒 and a space)
        self.from_labels()
        self.session = {} if session is None else session
        self.state = list(self.session["sel"]) if "sel" in self.session else list(self.start)
        self.view_mode = self.session.get("view_mode", 0)  # multi: 0 all rows, 1 only rows that are on, 2 only rows changed
        self.revealed = self.session.get("revealed", False)
        self.restore = self.session.get("row") if self.session.get("row") is not None else cursor  # a label index
        self.query = self.session.get("query", "")
        self.qpos, self.typing = len(self.query), False
        self.cur, self.top = cursor or 0, 0
        self.notice = ""  # or (text, color)
        self.asking = False  # multi-mode Esc: waiting for keep or revert
        self.reverting = False  # multi-mode u with several changes: waiting for y
        self.note = None  # (text, cursor position) while a note for row note_row is typed after w
        self.note_row = None
        self.help = None  # the help lines while they are shown
        self.height = 24  # screen rows; the app sets it
        self.vis = list(range(len(labels)))  # a sorted list starts on row cursor, wherever it sorts (None: the top)
        self.reset = cursor is None  # the cursor was put on the top: update doesn't follow a row
        self.update()

    def from_labels(self):
        """Work out what comes from the labels (their search text, widest cell, name sort keys, sorted order and
        layout), at the start and after relabel gave new ones."""
        labels, extras = self.labels, self.extras
        searched = [j - 1 for j, c in enumerate(self.columns or ()) if j and c.searchable]
        self.lowered = ["\n".join([l, *(extras[i][j][0].strip() for j in searched if extras and len(extras[i]) > j),
                                   *([self.search[i]] if self.search and self.search[i] else [])]).casefold()
                        for i, l in enumerate(labels)]
        self.label_width = max([ui.cell_width(l) for l in labels] + ([self.header_width(0)] if self.columns else []),
                               default=0) + (3 if self.marked else 0)
        self.name_keys, self.sorted, self.laid_out = {}, None, None

    def toggle_names(self, k):
        """N or E: flip names' file-name or extension mode and take the caller's new labels, the highlighted row staying
        highlighted. Returns the notice."""
        from . import names
        if k == "N":
            names.toggle_files()
            notice = "file names" if names.SHOW_FILES else "scraped names"
        else:
            names.toggle_ext()
            notice = "extensions on" if names.SHOW_EXT else "extensions off"
        if self.vis:
            self.restore = self.vis[self.cur]
        self.labels = list(self.relabel())
        self.from_labels()
        return notice

    def header_width(self, j):
        """Cells of column j's header, with room for the sort mark of a sortable one."""
        column = self.columns[j]
        return ui.cell_width(column.header) + (2 if column.sortable else 0)

    def lead(self, j):
        """The blanks column j's header starts after: those its non-empty cells start with (the fewest), and the gap."""
        return self.layout()[1][j - 1]

    def gap(self, j):
        """The blanks drawn before each of column j's cells, so at least COLUMN_GAP separate it from the one before."""
        return self.layout()[0][j - 1]

    def column_widths(self):
        """Cells of each extras column, its gap included: its widest cell, or its header after its lead."""
        return self.layout()[2]

    def layout(self):
        """(gaps, leads, widths) of the extras columns, worked out from every row again only after extras may have
        changed (a key, a poll that changed something): see gap, lead and column_widths."""
        if self.laid_out is None:
            widths = extras_widths(self.extras)
            count = len(self.columns or ())
            widths += [0] * (count - 1 - len(widths))
            gaps, leads = [0] * len(widths), [0] * len(widths)
            for j in range(1, count):
                cells = [parts[j - 1][0] for parts in self.extras or ()
                         if j - 1 < len(parts) and parts[j - 1][0].strip()]
                lead = min((len(c) - len(c.lstrip(" ")) for c in cells), default=0)
                if cells or self.columns[j].header:  # an empty column with no header takes no room
                    gaps[j - 1] = max(0, COLUMN_GAP - lead)
                leads[j - 1] = gaps[j - 1] + lead
                widths[j - 1] = gaps[j - 1] + max(widths[j - 1], lead + self.header_width(j))
            self.laid_out = gaps, leads, widths
        return self.laid_out

    def sort_columns(self):
        """The sortable columns, in display order: the o menu's entries."""
        return [c for c in self.columns or () if c.sortable]

    def sort_menu_lines(self):
        """The o menu: each sortable column's header (the first sort column's marked ▲, or ▼ reversed) and whether
        it is highlighted."""
        first = self.sort.order(self.sortable)[0]
        mark = " ▼" if self.reversed() else " ▲"
        return [(c.header + (mark if c.id == first else ""), at == self.sort_menu)
                for at, c in enumerate(self.sort_columns())]

    def falls_back(self):
        """Whether the sort's first column (picked in another list sharing it) isn't this list's: it then sorts in
        its default order and direction, leaving the sort's first column and direction for the lists that have it."""
        return self.sort.first is not None and self.sort.first not in self.sortable

    def reversed(self):
        """Whether this list's order is reversed: the sort's direction, unless the list falls back (falls_back)."""
        return self.sort.reverse and not self.falls_back()

    def sort_hint(self):
        """What a list with sortable columns adds to its hint."""
        return SORT_HINT if self.sortable else ""

    def positions(self):
        """Each row's place in the list's sort, worked out again only when the values or the sort changed (None:
        unknown; a name the caller doesn't give sorts as store.sort_key does)."""
        order = self.sort.order(self.sortable)
        rows, given = range(len(self.labels)), self.sort_value
        values = []
        for c in order:
            column = [given(i, c) for i in rows] if given else [None] * len(rows)
            if c == "name" and None in column:
                from . import store
                for i, v in enumerate(column):
                    if v is None and i not in self.name_keys:
                        self.name_keys[i] = store.sort_key(self.labels[i])
                column = [self.name_keys[i] if v is None else v for i, v in enumerate(column)]
            values.append(column)
        basis = (order, self.reversed(), values)
        if self.sorted is None or self.sorted[0] != basis:
            place = sorted_positions(values, self.reversed())
            ordered = [0] * len(place)
            for i, at in enumerate(place):
                ordered[at] = i
            self.sorted = basis, place, ordered
        return self.sorted[1]

    def update(self):
        """Work out the shown rows (vis), keep the cursor on one and in view, save the session and work out the
        bottom row (line, see status_line)."""
        terms = self.query.casefold().split()
        vis = [i for i, l in enumerate(self.lowered) if (self.revealed or not self.hidden[i]) and all(t in l for t in terms)
               and (self.view_mode == 0 or (self.state[i] if self.view_mode == 1 else self.state[i] != self.start[i]))]
        follow = None  # a sorted list keeps its highlighted row when the order changes, unless the cursor went to the top
        if self.sort:
            if not self.reset and 0 <= self.cur < len(self.vis):
                follow = self.vis[self.cur]
            self.positions()
            shown = set(vis)  # in the sort's order, without sorting again: pinned rows last, as given
            vis = [i for i in self.sorted[2] if i in shown and not self.pinned[i]] + [i for i in vis if self.pinned[i]]
        self.reset = False
        if self.revealed and self.hidden_count:
            vis.sort(key=lambda i: self.hidden[i])  # revealed rows go last; stable within each group
        target = self.restore if self.restore is not None else follow
        if target is not None and target in vis:
            self.cur = vis.index(target)
        self.restore = None
        self.cur = max(0, min(self.cur, len(vis) - 1))
        self.vis = vis
        self.tag_block, self.tag_line = [], ""
        infos = self.tag_info(vis[self.cur]) if self.tag_info and vis else []
        if vis and self.scroll_row != vis[self.cur]:
            self.scroll, self.scroll_row = 0, vis[self.cur]
        full = max(1, self.height - 6 - bool(self.columns))  # the list's rows with no tags shown
        mid = full // 2  # the cursor's screen row, whatever the tags take below it
        if infos:
            lines = tag_lines(infos, self.width)
            if self.height - 6 - len(lines) >= TAG_MIN_ROWS and len(lines) < full - mid:
                self.tag_block = lines
            elif self.height - 7 >= 3:
                self.tag_line = tag_names(infos)
        self.view = max(1, full - (len(self.tag_block) or bool(self.tag_line)))
        self.top = max(0, self.cur - min(mid, self.view - 1))  # the cursor stays mid-screen; past the end, ~ rows
        self.session.update(sel=self.state, view_mode=self.view_mode, revealed=self.revealed,
                            row=vis[self.cur] if vis else None, query=self.query, visible=list(vis))
        self.line = self.status_line()

    def linked(self, rows):
        """rows and the rows linked to them, without locked ones."""
        out = dict.fromkeys(rows)
        for i in rows:
            out.update(dict.fromkeys(self.links[i] if self.links else ()))
        return [i for i in out if not self.locked[i]]

    def pending(self):
        """(rows switched on, rows switched off) against initial."""
        return (sum(1 for a, b in zip(self.state, self.start) if a and not b),
                sum(1 for a, b in zip(self.state, self.start) if b and not a))

    def status_line(self):
        """The bottom row as (text, color or None, cursor index or None): the keep/revert question, the note being
        typed, or the status (a notice, the highlighted locked row's note, its row note, or the counts)."""
        added, removed = self.pending()
        added, removed = added + self.outside[0], removed + self.outside[1]
        if self.reverting:
            return f"Revert {added + removed} change(s)? [y/N]", "red", None
        if self.asking:
            return (f"Keep +{added} −{removed} pending change(s)?  y/Enter keep · u revert · else edit",
                    "red", None)
        if self.note is not None:
            return NOTE_PROMPT + self.note[0], None, len(NOTE_PROMPT) + self.note[1]
        line, line_color = self.status(self.state) if self.status else "", None
        if isinstance(line, tuple):
            line, line_color = line
        parts = [f"+{added} −{removed}"] if self.multi and self.diff_marks else []
        parts += [line] if line else []
        if self.multi and (self.diff_marks or self.view_mode):
            parts.append(f"view: {('all', 'on only', 'changed only')[self.view_mode]}")
        if not self.revealed and self.hidden_count:
            parts.append(f"{self.hidden_count} hidden (press z)")
        line = " · ".join(parts)
        vis, cur = self.vis, self.cur
        if vis and self.row_note and (text := self.row_note(vis[cur])):
            line = text
        if vis and self.locked[vis[cur]]:
            line = f"🔒 {self.locked_note[vis[cur]] if isinstance(self.locked_note, list) else self.locked_note}"
        if self.notice:
            line, line_color = self.notice if isinstance(self.notice, tuple) else (self.notice, line_color)
        return line, line_color, None

    def position(self, compact=False):
        """Where the cursor is and how many rows the filter shows, for the right end of the status row when it fits ("" while
        a prompt has the row). compact: the same numbers without words, for when the full form doesn't fit."""
        if self.asking or self.reverting or self.note is not None:
            return ""
        shown = f"{len(self.vis)}/{len(self.labels)}" + ("" if compact else " shown")
        return (f"{self.cur + 1} · " if compact else f"row {self.cur + 1} · ") + shown if self.vis else shown

    def revert(self):
        """Put every row back as it was when opened, and have the caller put back what it keeps in rows this list doesn't show."""
        self.state = list(self.start)
        if any(self.outside) and self.on_revert:
            self.on_revert()
            self.outside = (0, 0)
            self.laid_out = None
        self.notice = "Reverted this list to how it was when opened"

    def tick(self):
        """Call poll, unless help, the o menu or a prompt is up (those wait for a key). Returns KEEP when poll may have
        changed what the list shows (it returned None or a true value: the list is updated and redrawn), else
        UNCHANGED."""
        if (self.poll and not self.help and not self.asking and not self.reverting and self.note is None
                and self.sort_menu is None):
            changed = self.poll()
            if changed is None or changed:
                self.laid_out = None
                self.update()
                return KEEP
        return UNCHANGED

    def scroll_advance(self):
        """Move the one-line tag summary on a cell, unless it fits or a prompt, note or notice has the screen. Whether
        what shows changed."""
        if (not self.tag_line or self.help or self.asking or self.reverting or self.note is not None or self.notice
                or ui.cell_width(self.tag_line) <= self.width):
            return False
        before = scroll_offset(self.scroll, ui.cell_width(self.tag_line), self.width)
        self.scroll += 1
        return scroll_offset(self.scroll, ui.cell_width(self.tag_line), self.width) != before

    def tag_area(self):
        """The lines above the status row for the highlighted game's tags."""
        if self.tag_line:
            return [window(self.tag_line, scroll_offset(self.scroll, ui.cell_width(self.tag_line), self.width), self.width)]
        return self.tag_block

    def resize(self, height, width=None):
        """The screen is now height rows and width cells big. Returns KEEP."""
        self.height = height
        if width:
            self.width = width
        self.update()
        return KEEP

    def key(self, k):
        """Act on one key: a Textual key name ("enter", "ctrl+a", ...) or a printable character.
        Returns the list's result once it is done, else KEEP."""
        self.notice = ""
        got = self.act(k)
        self.update()
        return got

    def act(self, k):
        if self.help:
            if k in ("escape", "q", "?", "ctrl+g"):
                self.help = None
            return KEEP
        if self.reverting:
            self.reverting = False
            if k in ("y", "Y"):
                self.revert()
            return KEEP
        if self.asking:
            self.asking = False
            if k in ("y", "Y", "enter"):
                return self.state
            if k in ("u", "U"):
                if self.on_revert:
                    self.on_revert()
                return list(self.start)
            return KEEP
        if self.note is not None:
            if k == "enter":
                self.notice = self.on_note(self.note_row, self.note[0].strip())
                self.laid_out = None  # the note may have changed extras in place
                self.note = None
            elif k in ("escape", "ctrl+g"):
                self.note = None
            else:
                self.note = line_key(*self.note, k) or self.note
            return KEEP
        if self.sort_menu is not None:
            last = len(self.sort_columns()) - 1
            moved = move_key(k, self.sort_menu, last, last + 1)
            if moved is not None:
                self.sort_menu = moved
            elif k == "enter":
                column = self.sort_columns()[self.sort_menu]
                self.sort.first, self.sort.reverse = column.id, column.descending
                self.sort_menu = None
            elif k in ("escape", "q", "o", "ctrl+g"):
                self.sort_menu = None
            return KEEP
        vis, cur = self.vis, self.cur
        if self.typing:
            edited = line_key(self.query, self.qpos, k)
            if k in ("enter", "tab"):
                self.typing = False
            elif k in ("escape", "ctrl+g"):
                self.query, self.qpos, self.typing = "", 0, False
                self.cur = self.top = 0
                self.reset = True
            elif edited:
                if edited[0] != self.query:
                    self.cur = self.top = 0
                    self.reset = True
                self.query, self.qpos = edited
            else:
                moved = move_key(k, cur, len(vis) - 1, self.view)
                self.cur = cur if moved is None else moved
            return KEEP
        moved = move_key(k, cur, len(vis) - 1, self.view)
        hot = HOTKEY_CHARS.get(k, k)
        if hot in self.hotkeys and (vis or self.multi):
            handled = self.on_hotkey and self.on_hotkey(hot, vis[cur] if vis else None)
            if handled:
                self.laid_out = None  # the hotkey may have changed extras in place
                if isinstance(handled, str):  # a message to show
                    self.notice = handled
                return KEEP
            return hot, (vis[cur] if vis else None)
        if moved is not None:
            self.cur = moved
        elif k in ("N", "E") and self.relabel:
            self.notice = self.toggle_names(k)
        elif k == "/":
            self.typing, self.qpos = True, len(self.query)
        elif k == "?":
            self.help = help_lines(self.multi, self.hint, self.hidden_count, bool(self.on_note), self.key_help,
                                   self.select_all, self.esc_asks, any(self.locked), bool(self.sortable),
                                   bool(self.relabel))
        elif k in ("escape", "q", "ctrl+g"):
            if self.query:
                self.query, self.qpos = "", 0
                self.cur = self.top = 0
                self.reset = True
                return KEEP
            if not self.multi or not self.esc_asks:
                return None
            if self.state == self.start and not any(self.outside):
                return self.state
            self.asking = True
        elif k == "enter":
            if self.multi:
                return self.state
            if vis:
                return vis[cur]
        elif k == "z" and self.hidden_count:
            self.revealed = not self.revealed
        elif k == "o" and self.sortable:
            first = self.sort.order(self.sortable)[0]
            self.sort_menu = next(at for at, c in enumerate(self.sort_columns()) if c.id == first)
        elif k == "O" and self.sortable:
            if self.falls_back():  # this list's own default order, reversed (the first column then is this list's)
                self.sort.first, self.sort.reverse = self.sort.order(self.sortable)[0], True
            else:
                self.sort.reverse = not self.sort.reverse
        elif not self.multi:
            pass
        elif k == "u":
            if sum(self.pending()) + sum(self.outside) > 1:
                self.reverting = True
            else:
                self.revert()
        elif k == "V":
            self.view_mode = (self.view_mode + 1) % 3
            self.cur = self.top = 0
            self.reset = True
        elif k in ("tab", "space") and vis:
            if not self.locked[vis[cur]]:
                target = not self.state[vis[cur]]
                for i in self.linked([vis[cur]]):
                    self.state[i] = target
        elif k == "w" and vis and self.on_note and not self.locked[vis[cur]]:
            text = self.note_text(vis[cur]) if self.note_text else ""
            self.note, self.note_row = (text, len(text)), vis[cur]
        elif k in ("a", "ctrl+a") and vis and self.select_all:
            free = [i for i in vis if not self.locked[i]]
            target = not all(self.state[i] for i in free)
            for i in self.linked(free):
                self.state[i] = target
        return KEEP


class _PromptModel:
    """A question an editor session asks in its app (ui.in_app): the text the editor printed before it (above), the
    question, and what each key does. keys maps keys (y, enter, ...) to answers, others are ignored; with keys None
    the answer is a line of text, given by Enter, or "" by Esc or ^G (None when cancellable)."""
    poll = preview = help = note = None  # what the app asks of a list's model

    def __init__(self, question, keys, above, cancellable=False):
        self.question, self.keys, self.above, self.cancellable = question, keys, above, cancellable
        self.typing = keys is None  # pasted text goes in
        self.text, self.pos = "", 0

    def key(self, k):
        if not self.typing:
            return self.keys.get(k.lower() if len(k) == 1 else k, KEEP)
        if k == "enter":
            return self.text
        if k in ("escape", "ctrl+g"):
            return None if self.cancellable else ""
        self.text, self.pos = line_key(self.text, self.pos, k) or (self.text, self.pos)
        return KEEP


def _key_name(event):
    """What _ListModel.key takes for a Textual key event: the character for printable keys (but "space"), else its name."""
    c = event.character
    return c if event.key != "space" and c and len(c) == 1 and c.isprintable() else event.key


def _with_cursor(text, at):
    """text with a reverse-video block at character at, where typing goes."""
    if at >= len(text):
        text.append(" ")
    text.stylize("reverse", at, at + 1)
    return text


@functools.cache
def _app_class():
    """The list's Textual app class, built on first use: importing Textual takes a while, and only a list needs it."""
    os.environ.setdefault("ESCDELAY", "25")  # read when Textual is imported: Esc acts at once
    from rich.cells import cell_len
    from rich.text import Text
    from textual import events
    from textual._time import get_time  # the clock Textual stamps events with (pinned by TextualPrintHook tests)
    from textual.app import App
    from textual.containers import Horizontal, VerticalScroll
    from textual.screen import Screen
    from textual.widget import Widget
    from textual.widgets import Static

    class _ListLines(Widget):
        """The list screen's middle: the shown rows, between the borders (a picture sits beside them)."""

        def on_resize(self, event):
            self.app.step(self.app.model.resize, self.screen.size.height, self.screen.size.width)
            if self.app.model.preview and self.screen is self.app.list_screen:
                self.app.fit_preview()  # the terminal's size changed, or the picture's column came or went

        def row(self, m, pos, columns):
            i = m.vis[pos]
            style = ["reverse"] if pos == m.cur else []
            if m.locked[i]:
                line = f"🔒 {m.labels[i]}"
                style.append("dim")
            elif m.multi:
                if not m.diff_marks or m.state[i] == m.start[i]:
                    mark = "✅" if m.state[i] else "⬜"
                    style += ["green"] if m.state[i] and not m.diff_marks else []
                else:
                    mark = "➕" if m.state[i] else "➖"
                    style.append("green" if m.state[i] else "red")
                line = f"{mark} {m.labels[i]}"
            else:
                line = m.labels[i]
            if m.hidden[i]:
                style.append("dim")
            text, extras = Text(line, " ".join(style)), Text()
            parts = m.extras[i] if m.extras else []
            for j, w in enumerate(columns):  # every column padded, so the next one lines up
                part, color = parts[j] if j < len(parts) else ("", "")
                gap = m.gap(j + 1)
                extras.append(" " * gap, " ".join(style))
                extras.append(part, " ".join(style + [color]))
                extras.append(" " * (w - gap - cell_len(part)), " ".join(style))
            if self.size.width < 1:  # not laid out yet
                return text.append_text(extras)
            return fit_row(text, extras, self.size.width, m.label_width)

        def render(self):
            m = self.app.model
            columns = m.column_widths()  # every row's, not just the shown ones: columns stay put while filtering
            lines = [header_row(m, self.size.width)] if m.columns and self.size.width > 0 else []
            if m.sort_menu is not None:  # the o menu, in place of the rows
                return Text("\n").join(lines + [Text(f"  {text}", "reverse" if on else "")
                                                for text, on in m.sort_menu_lines()])
            rows = [self.row(m, pos, columns) for pos in range(m.top, min(len(m.vis), m.top + m.view))]
            if m.top:  # scrolled past the list's end: ~ rows, as vim does, keep the cursor mid-screen
                rows += [Text("~", "dim")] * (m.view - len(rows))
            return Text("\n").join(lines + rows)


    class _ListHeader(Widget):
        """The list screen's top: title, filter, hint and the border under them, always full width."""

        def render(self):
            m = self.app.model
            query = Text("🔎 " + m.query)
            if m.typing:
                hint = TYPING_HINT
            elif m.sort_menu is not None:
                hint = SORT_MENU_HINT
            else:
                hint = HELP_HINT + (m.hint or (MULTI_HINT if m.multi else SINGLE_HINT)) + m.sort_hint()
            if m.typing:
                _with_cursor(query, 2 + m.qpos)
            if m.filters:
                query.append("  " + m.filters, "cyan")
            lines = [Text(m.title, "bold cyan"), query, Text(hint, "dim"), Text("─" * self.size.width, "dim")]
            return Text("\n").join(lines)


    class _ListFooter(Widget):
        """The list screen's bottom: the border, the highlighted game's tags and the status row, always full width."""

        def render(self):
            m = self.app.model
            text, color, at = m.line
            status = Text(text, f"bold {color}" if color else "bold")
            for position in (m.position(), m.position(compact=True)):  # on the right, the first form the status leaves room for
                if position and status.cell_len + 2 + len(position) <= self.size.width:
                    status.append(" " * (self.size.width - status.cell_len - len(position)) + position, "bold")
                    break
            area = m.tag_area() if hasattr(m, "tag_area") else []
            lines = [Text("─" * self.size.width, "dim")] + [Text(a, "dim") for a in area]  # the border, always
            lines += [status if at is None else _with_cursor(status, at)]
            return Text("\n").join(lines)


    class _ListScreen(Screen):
        """The list; every key goes to the app's model."""

        def compose(self):
            yield _ListHeader(id="header")
            with Horizontal(id="body"):  # between the borders: the rows and, beside them, the picture
                yield _ListLines(id="lines")
                if self.app.model.preview:
                    from textual_image.widget import Image  # already imported (and the terminal probed) by filter_list
                    fixed = "fixed" if self.app.model.preview_width else None  # sized by the app (fit_preview)
                    yield Image(None, id="preview", classes=fixed)  # the app loads the picture (follow_preview)
            yield _ListFooter(id="footer")

        def on_mount(self):
            if self.app.model.preview and self is self.app.list_screen:
                self.app.fit_preview()
                self.app.follow_preview()
            if self.app.session and self is self.app.list_screen:
                self.app.list_ready()

        def on_key(self, event):
            event.stop()
            self.app.feed(_key_name(event))

        def on_paste(self, event):
            event.stop()
            self.app.paste(event.text)


    class _HelpScreen(Screen):
        """The key list over the list, scrolled by the movement keys; the model closes it on Esc, q or ?."""
        SCROLL = {"j": "scroll_down", "down": "scroll_down", "ctrl+n": "scroll_down", "k": "scroll_up", "up": "scroll_up",
                  "ctrl+p": "scroll_up", "pagedown": "scroll_page_down", "ctrl+f": "scroll_page_down",
                  "ctrl+v": "scroll_page_down", "pageup": "scroll_page_up", "ctrl+b": "scroll_page_up",
                  "g": "scroll_home", "home": "scroll_home", "G": "scroll_end", "end": "scroll_end"}

        def __init__(self, lines):
            super().__init__()
            self.lines = lines

        def compose(self):
            with VerticalScroll():
                yield Static(Text("\n").join([Text("Keybindings", "bold"), Text()] + [Text(l) for l in self.lines]),
                             id="help-text")
            yield Static(Text(HELP_FOOTER, "dim"), id="help-footer")

        def on_key(self, event):
            event.stop()
            k = _key_name(event)
            if k in self.SCROLL:
                getattr(self.query_one(VerticalScroll), self.SCROLL[k])(animate=False)
            else:
                self.app.feed(k)


    class _PromptLine(Widget):
        """A prompt's bottom row: the question, then the answer being typed."""

        def render(self):
            m = self.app.model
            line = Text(m.question, "bold")
            return _with_cursor(line + Text(m.text), len(m.question) + m.pos) if m.typing else line


    class _PromptScreen(Screen):
        """A prompt in an editor session: what the editor printed before it, scrolled to its end, above the question
        (its keys: _ListApp.session_input)."""
        SCROLL = {"down": "scroll_down", "up": "scroll_up", "pagedown": "scroll_page_down", "pageup": "scroll_page_up",
                  "home": "scroll_home", "end": "scroll_end"}

        def compose(self):
            lines = "".join(text for _, text in self.app.model.above).removesuffix("\n").split("\n")
            with VerticalScroll():
                yield Static(Text.from_ansi("\n".join(line.split("\r")[-1] for line in lines)))  # a redraw keeps its last
            yield _PromptLine(id="lines")

        def on_mount(self):
            self.call_after_refresh(self.query_one(VerticalScroll).scroll_end, animate=False)  # once laid out
            if self is self.app.list_screen:
                self.app.list_ready()


    class _WorkingScreen(Screen):
        """An editor session's screen between its lists, with the last line the editor printed and, after a Ctrl-C,
        what that does (its keys: _ListApp.session_input)."""

        def compose(self):
            yield Static(Text("Working...", "dim"))
            yield Static(id="last")
            yield Static(id="stopping")


    class _ListApp(App, inherit_bindings=False):
        """filter_list full screen: draws a _ListModel, feeds it keys and polls it. No bindings of its own, so ^P, ^Q,
        Tab and the rest reach the list; Ctrl-C ends it (interrupted). In an editor session (session: a _Session) it
        shows one list after another, and "Working..." between them, until the session ends it."""
        ENABLE_COMMAND_PALETTE = False
        CSS = """
        _ListLines { width: 1fr; height: 1fr; text-wrap: nowrap; text-overflow: clip; }
        _ListHeader { dock: top; width: 100%; height: 4; text-wrap: nowrap; text-overflow: clip; }
        _ListFooter { dock: bottom; width: 100%; height: auto; text-wrap: nowrap; text-overflow: clip; }
        _ListScreen #body { width: 100%; height: 1fr; }
        _ListScreen #preview { width: auto; max-width: 34%; height: 100%; }
        _ListScreen #preview.fixed { max-width: 100%; height: auto; }
        _HelpScreen { align: center middle; }
        _HelpScreen VerticalScroll { width: auto; height: auto; max-height: 100%; }
        _HelpScreen #help-footer { dock: bottom; width: 100%; text-align: center; }
        _HelpScreen Static { width: auto; }
        _PromptScreen VerticalScroll { height: 1fr; }
        _PromptLine { dock: bottom; height: auto; }
        """

        def __init__(self, model, session=None, reply=None):
            super().__init__(ansi_color=True)
            self.model = model
            self.session, self.reply = session, reply  # in a session: the queue that gets the list's (result, error)
            self.done = session is not None  # in a session no list is up until show
            self.interrupted = False
            self.error = None  # what a step (a caller's callback, say) raised: filter_list raises it
            self.timer = self.scroll_timer = None
            self.keys_from = 0  # in a session: keys stamped earlier were read as the app suspended for a prompt
            self.ended_at = 0  # in a session: when the last list ended (keys stamped earlier were typed for it)
            self.ready = False  # in a session: the list screen is up and composed
            self.typeahead = []  # in a session: keys typed while no list was up yet, for the next one
            self.quit_timer = None  # in a session: shows the "quit now" line once another Ctrl-C would quit
            self.preview_row = None  # the label index whose picture the pane shows or is loading
            self.preview_timer = None  # starts that load once the row has stayed put
            self.preview_gen = 0  # bumped when the row or the list changes: a load for an older one is dropped

        def get_default_screen(self):
            if self.session:
                return _WorkingScreen()
            self.list_screen = _ListScreen()
            return self.list_screen

        def on_mount(self):
            if self.session:
                self.request("list", self.model, self.reply)
            else:
                if self.model.poll:
                    self.set_interval(POLL_MS / 1000, lambda: self.step(self.model.tick))
                if self.model.tag_info:
                    self.set_interval(SCROLL_MS / 1000, self.scroll_step)

        def scroll_step(self):
            """Move the tag summary on, redrawing only when what it shows changed."""
            if not self.done and getattr(self.model, "scroll_advance", lambda: False)():
                self.step(lambda: KEEP)

        def show(self, model, reply):
            """Show the next list (or prompt: a _PromptModel) of the session; its (result, error) goes to reply when it
            is done."""
            if self.deliver(reply):  # a Ctrl-C since the worker asked (just after a prompt's answer, say)
                return
            if model.preview and self.session.draws is None:  # the terminal is asked once, on the normal screen
                with self.suspend():
                    self.suspending()
                    _, error = _outcome(lambda: self.session.at_terminal(self.session.probe, model))
                if error is not None:  # Ctrl-C while it asked: as in the list
                    return self.answer(reply, (None, error))
                if self.deliver(reply):  # a Ctrl-C as the app came back
                    return
            if not self.session.draws:
                model.preview = None
            self.model, self.reply = model, reply
            self.done, self.interrupted, self.error = False, False, None
            self.preview_row = None
            self.last_line("")
            self.timer = self.set_interval(POLL_MS / 1000, lambda: self.step(self.model.tick)) if model.poll else None
            self.scroll_timer = (self.set_interval(SCROLL_MS / 1000, self.scroll_step)
                                 if getattr(model, "tag_info", None) else None)
            self.ready = False
            if isinstance(model, _PromptModel):  # keys typed while the editor worked weren't typed for its question
                self.typeahead = []
                self.list_screen = _PromptScreen()
            else:
                self.list_screen = _ListScreen()
            self.push_screen(self.list_screen)

        def list_ready(self):
            """The list screen is composed: it takes keys now, the ones typed ahead first."""
            self.ready = True
            typed, self.typeahead = self.typeahead, []
            for event in typed:
                self.session_input(event)
                if not self.done and self.screen is not self.list_screen:  # it opened help: the rest is dropped
                    break

        def suspending(self):
            """The app has just suspended: what its input read as it stopped, and keys typed ahead, were typed before
            what the terminal now shows (a prompt, a command), so none of it reaches a list."""
            self.keys_from = get_time()
            self.typeahead = []

        async def on_event(self, event):
            """In a session every key and paste goes to session_input, in the order they came; outside one, as usual."""
            if self.session and isinstance(event, (events.Key, events.Paste)) and not event.is_forwarded:
                return self.session_input(event)
            await super().on_event(event)

        def post_message(self, message):
            """As Textual's. In a session, a Ctrl-C the app no longer takes (read as it closes: typed during the
            editor's last step) still counts for the session."""
            posted = super().post_message(message)
            if not posted and self.session and isinstance(message, events.Key) and _key_name(message) == "ctrl+c":
                self.session.interrupt()
            return posted

        def session_input(self, event):
            """A key or paste in a session (in arrival order, so a Ctrl-C right behind the key that ended a list is
            seen before that list's result is sent): dropped if typed before a prompt; for a list that has just
            ended, only a Ctrl-C counts (it makes that list's result an interrupt, as without a session); while no
            list is up, Ctrl-C is for the editor's next request (or, the second time, ends the session) and other
            keys wait for the next list."""
            if event.time < self.keys_from:
                return
            k = _key_name(event) if isinstance(event, events.Key) else None
            if event.time < self.ended_at:
                if k == "ctrl+c":
                    self.late_ctrl_c()
                return
            if self.done:
                if k == "ctrl+c":  # like a terminal's Ctrl-C, it also discards what was typed ahead
                    self.typeahead = []
                    self.session.interrupt()
                    self.stopping()
                elif k == "ctrl+z":
                    self.action_suspend_process()
                else:
                    self.typeahead.append(event)
            elif not self.ready:
                self.typeahead.append(event)
            elif k is None:
                self.paste(event.text)
            elif isinstance(self.screen, (_HelpScreen, _PromptScreen)) and k in self.screen.SCROLL:
                getattr(self.screen.query_one(VerticalScroll), self.screen.SCROLL[k])(animate=False)
            else:
                self.feed(k)

        def late_ctrl_c(self):
            """A Ctrl-C typed for the list that just ended."""
            if self.done and self.reply is not None:  # its result is not sent yet: it becomes the interrupt
                self.interrupted = True
            elif not self.done:  # the next list is already up: it ends with the interrupt
                self.interrupted = True
                self.finish(None)
            else:
                self.session.interrupt()
                self.stopping()

        def stopping(self, due=False):
            """Show where the session's Ctrl-C stands (_Session.interrupt): its line under "Working..." while the
            editor has not got it, and a second line from when another Ctrl-C would quit (due: that time has come);
            the end of the app once one abandoned the editor."""
            if self.session.abandoned:
                return self.exit()
            wait = self.session.quit_wait()
            text = "" if wait is None else STOPPING if wait and not due else STOPPING + "\n" + QUIT_NOW
            for line in self.screen_stack[0].query("#stopping"):  # none before the working screen is composed
                line.update(Text(text, "yellow"))
            if self.quit_timer:
                self.quit_timer.stop()
            self.quit_timer = self.set_timer(wait, lambda: self.stopping(True)) if wait and not due else None

        def deliver(self, reply):
            """Answer reply with the Ctrl-C that waits for the editor's next request, if one does."""
            delivered = self.session.deliver(reply)
            if delivered:
                self.stopping()
            return delivered

        def answer(self, reply, outcome, pressed=None):
            """Give the editor a list's outcome (_Session.answer); a Ctrl-C that still waits for its next request
            shows as its step starts."""
            self.session.answer(reply, outcome, pressed)
            if self.session.interrupted:
                self.stopping()

        def request(self, kind, payload, reply):
            """A request from the session's worker (_Session.ask): show a list or a prompt, or suspend the app and run
            calls on the normal screen (after what the worker printed meanwhile) until the next list or prompt, or the
            end."""
            if kind != "call":
                return self.show(payload, reply)
            if self.deliver(reply):
                return
            session = self.session
            with self.suspend():
                self.suspending()
                sys.stdout, sys.stderr = session.streams  # suspend() restores Textual's on the way out
                session.flush()
                with session.lock:
                    session.suspended = True
                request = session.prompts((kind, payload, reply))
                with session.lock:
                    session.suspended = False
            if request is None:  # the editor is done, or abandoned
                session.requests.put(None)  # for _Session.run, once the app has closed
                self.exit()
            else:
                self.show(*request[1:])

        def last_line(self, line):
            for last in self.screen_stack[0].query("#last"):  # none before the working screen is composed
                last.update(Text(line, "dim"))

        def _print(self, text, stderr=False):
            """What the worker prints while the app runs is kept for the normal screen, and its last line shown under
            "Working..."; other threads' goes to Textual. Overrides Textual's private App._print, which its print
            capture calls with every write while the app runs (TextualPrintHook tests pin that)."""
            if self.session and threading.get_ident() == self.session.worker:
                if self.session.abandoned:
                    return
                self.session.printed.append((stderr, text))
                line = self.session.last_line(text)
                if line is not None:
                    self.call_later(self.last_line, line)
            else:
                super()._print(text, stderr)

        def feed(self, k):
            if k == "ctrl+c":
                self.interrupted = True
                self.finish(None)
            elif k == "ctrl+z":  # raw mode clears ISIG, so the terminal no longer suspends on its own
                self.action_suspend_process()
            else:
                self.step(self.model.key, k)

        def paste(self, text):
            """Pasted text goes into the filter or note being typed, a character at a time (newlines dropped)."""
            if self.model.typing or self.model.note is not None:
                for c in text.replace("\r", "").replace("\n", ""):
                    self.step(self.model.key, c)

        def step(self, act, *args):
            """Run one model step and redraw, or end the list with its result (or what it raised). The model is only
            called through here, so Textual never swallows a callback's error."""
            if self.done:
                return
            try:
                got = act(*args)
            except BaseException as error:
                self.error = error
                return self.finish(None)
            if got is UNCHANGED:
                return
            if got is not KEEP:
                return self.finish(got)
            if self.model.help and not isinstance(self.screen, _HelpScreen):
                self.push_screen(_HelpScreen(self.model.help))
            elif not self.model.help and isinstance(self.screen, _HelpScreen):
                self.pop_screen()
            self.list_screen.query_one("#lines").refresh(layout=isinstance(self.model, _PromptModel))  # it may wrap
            if not isinstance(self.model, _PromptModel):
                self.list_screen.query_one("#header").refresh()
                self.list_screen.query_one("#footer").refresh(layout=True)  # its height follows the tag lines
            if self.model.preview:
                self.follow_preview()

        def follow_preview(self):
            """When the highlighted row changes, clear the pane (no picture beside the wrong row) and load the row's
            picture once it has stayed put for PREVIEW_IDLE_MS, off the UI thread (load_preview): reading it from the
            NAS, or downloading it, never holds up a key, and holding one loads nothing."""
            row = self.model.vis[self.model.cur] if self.model.vis else None
            if row == self.preview_row:
                return
            self.stop_preview()
            self.preview_row = row
            pane = self.list_screen.query_one("#preview")
            if pane.image is not None:  # the setter re-transmits the image, so only touch it when it changed
                pane.image = None
                self.fit_preview()
            if row is not None:
                gen = self.preview_gen
                self.preview_timer = self.set_timer(PREVIEW_IDLE_MS / 1000, lambda: self.load_preview(gen, row))

        def stop_preview(self):
            """Drop the pending or running load of a picture: its row or its list is gone."""
            self.preview_gen += 1
            if self.preview_timer:
                self.preview_timer.stop()
            self.preview_timer = None

        def load_preview(self, gen, row):
            """The row has stayed put: load its picture in a thread of its own."""
            self.preview_timer = None
            near = []  # a fixed-width picture (a game's) is cached by its callable: the rows the cursor goes to next
            if self.model.preview_width:
                vis, cur = self.model.vis, self.model.cur
                near = [vis[at] for step in range(1, PREFETCH_ROWS + 1) for at in (cur + step, cur - step)
                        if 0 <= at < len(vis)]
            threading.Thread(target=self.preview_worker, args=(gen, self.model.preview, row, self.model.preview_width, near),
                             name="preview", daemon=True).start()

        def preview_worker(self, gen, preview, row, width, near=()):
            """In its own thread: the picture for row, handed to the UI thread (show_preview), then the pictures of the
            rows near (results dropped: the callable caches them) while row stays highlighted. The lock is taken per
            picture and the row checked under it, so a newly highlighted row waits for at most one of those. Previews
            are cosmetic, so one that fails to come (an error, a missing or corrupt file) just leaves the pane empty."""
            try:
                with _preview_lock:
                    image = _preview_image(preview(row), width)
            except Exception:
                image = None
            if image is not None:
                try:
                    self.call_from_thread(self.show_preview, gen, image)
                except RuntimeError:  # the app has closed meanwhile
                    return
            for other in near:
                with _preview_lock:
                    if gen != self.preview_gen or self.done:  # the cursor moved on, or the list ended
                        return
                    try:
                        preview(other)
                    except Exception:
                        pass

        def show_preview(self, gen, image):
            if gen == self.preview_gen and not self.done:  # still the highlighted row of the list that is up
                self.list_screen.query_one("#preview").image = image
                self.fit_preview()

        def fit_preview(self):
            """A fixed-width picture (preview_width) gets a column of its own at the right between the borders, as many cells wide as it
            needs. Without room for it (the list would get fewer than MIN_LIST_WIDTH cells, or the picture is taller than
            the rows between the borders) there is no column and the list takes the whole width. Any other picture is
            fit, keeping its shape, in PREVIEW_SHARE of the width and the rows between the borders."""
            from textual_image._terminal import get_cell_size  # cached: textual-image measured it on import
            cell = get_cell_size()
            pane = self.list_screen.query_one("#preview")
            room = self.list_screen.query_one("#body").size.height or self.size.height - 6  # the rows between the borders
            if not self.model.preview_width:
                if pane.image is None:
                    pane.styles.width = pane.styles.height = None  # back to the CSS
                    return
                width, height = pane.image.size
                scale = min(self.size.width * PREVIEW_SHARE // 100 * cell.width / width,
                            room * cell.height / height)
                pane.styles.width = max(1, round(width * scale / cell.width))
                pane.styles.height = max(1, round(height * scale / cell.height))
                return
            columns = math.ceil(self.model.preview_width / cell.width)
            rows = math.ceil(pane.image.height / cell.height) if pane.image is not None else 0
            pane.styles.width = columns
            shown = self.size.width - columns >= MIN_LIST_WIDTH and rows <= room
            if shown and not pane.display:  # textual-image sizes its height from its width as last laid out (none while
                self.call_after_refresh(pane.refresh, layout=True)  # hidden): lay it out again once it has one
            pane.display = shown

        def finish(self, result):
            self.done = True
            self.stop_preview()
            if not self.session:
                return self.exit(result)
            if self.timer:
                self.timer.stop()
            if self.scroll_timer:
                self.scroll_timer.stop()
            self.ended_at = get_time()
            while len(self.screen_stack) > 1:
                self.pop_screen()
            self.call_later(self.send, result)  # after the keys already queued (session_input)

        def send(self, result):
            """Hand the ended list's result to the worker."""
            reply, self.reply = self.reply, None
            self.answer(reply, (result, self.error or (KeyboardInterrupt() if self.interrupted else None)),
                        _now() if self.interrupted else None)

    return _ListApp


def _outcome(call):
    """(what call() returns, None), or (None, what it raised)."""
    try:
        return call(), None
    except BaseException as error:  # noqa: BLE001 -- handed to the thread waiting for it, which raises it
        return None, error


_session = None  # the editor session (one_app) running now, if any
_ESCAPES = re.compile(r"\x1b(\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(\x07|\x1b\\)|[0-~])")  # CSI, OSC, other ESC sequences


def _now():
    """The clock an editor session times Ctrl-C with, in seconds (one function, so tests can set it)."""
    return time.monotonic()


def _in_session():
    """Whether this thread is an editor session's worker."""
    return _session is not None and _session.worker == threading.get_ident()


class _Output:
    """sys.stdout or sys.stderr (stream) during an editor session: all of it, except what the session's worker writes
    once the session is abandoned, which goes nowhere."""

    def __init__(self, session, stream):
        self.session, self.stream = session, stream

    def write(self, text):
        if self.session.abandoned and threading.get_ident() == self.session.worker:
            return len(text)
        return self.stream.write(text)

    def __getattr__(self, name):
        return getattr(self.stream, name)


class _Session:
    """One list app for a whole editor run (one_app). The editor runs on a worker thread. The main thread starts the
    app at the first list (or prompt) and keeps it until the editor is done, with "Working..." between lists. Each
    list, each prompt (ui.ask, confirm, choose: ui.in_app) and each call is a request the worker hands to the main
    thread (to the app while it runs) and waits for. Lists and prompts show in the app, a prompt under what the
    worker printed since its last request was answered; calls (ui.uses_terminal: commands that may ask) run on the
    main thread with the app suspended until the next list or prompt, so input, Ctrl-C and output between them work
    as without a session. Notes (edit.note) show on the next list's status line. The rest of what the worker prints
    while the app shows comes out, in order, when the normal screen is back; its last line shows under "Working...",
    and the notes no list showed (and kept ones) follow it once the app has closed. Ctrl-C while the
    editor works reaches it as KeyboardInterrupt from its next request; another one a second or more later, before
    that request, abandons it: the session ends at once, and the worker, left to itself, gets KeyboardInterrupt from
    every request and prints nothing (interrupt). Nothing is ever raised in the worker but by its own requests."""

    def __init__(self):
        self.requests = queue.SimpleQueue()  # the worker's (kind, payload, reply) while no app takes them; None: no more
        self.lock = threading.RLock()  # app, suspended, waiting, working, abandoned: for both threads (re-entrant: on_sigint)
        self.app = None  # the running app
        self.suspended = False  # the app is suspended for prompts: the main thread takes requests from the queue
        self.waiting = None  # the reply the worker waits for from the app
        self.worker = None  # the worker's thread id, while it runs
        self.result = None  # the editor's _outcome
        self.prompting = False  # the main thread runs a prompt (at_terminal): Ctrl-C raises KeyboardInterrupt there
        self.working = True  # the worker runs editor code: it is not waiting for a request's answer, and has not ended
        self.interrupted = False  # a Ctrl-C the worker gets from its next request (or once the editor is done)
        self.interrupted_at = 0  # when it came (_now), or when the worker went back to work with it still waiting
        self.pressed = None  # when the Ctrl-C came that the worker has just got, until its next request
        self.abandoned = False  # a later Ctrl-C ended the session without waiting for the worker
        self.tail = ""  # the worker's printed text after its last newline
        self.draws = None  # _draws_images(), asked when the first list with a preview comes, on the normal screen
        self.streams = None  # sys.stdout and sys.stderr from before the app started
        self.printed = collections.deque()  # (to stderr, text) the worker printed while the app ran
        self.answered_at = 0  # how long printed was when the worker's last request was answered
        self.notes = []  # (text, keep) edit.note's texts for the next list
        self.kept = []  # texts of notes a list showed that are also printed after the app

    def run(self, fn, args, kwargs):
        """Run fn(*args, **kwargs) on the worker and serve its requests until it is done; returns or raises what it
        did, once the app is closed. Raises KeyboardInterrupt without waiting for it once it is abandoned."""
        global _session
        _session, ui.terminal_runner, ui.prompter = self, self.outside, self.prompt
        handler = signal.signal(signal.SIGINT, self.on_sigint)  # also keeps asyncio.run's own (it would cancel the app)
        outputs = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = _Output(self, sys.stdout), _Output(self, sys.stderr)
        try:
            threading.Thread(target=self.work, args=(fn, args, kwargs), name="editor", daemon=True).start()
            while (request := self.prompts(self.next_request())) is not None:
                self.serve(*request[1:])
        finally:
            signal.signal(signal.SIGINT, handler)
            if not self.abandoned:  # else it all stays, for the worker that lives on: its requests raise, its output is dropped
                sys.stdout, sys.stderr = outputs
                _session = ui.terminal_runner = ui.prompter = None
        if self.abandoned:
            raise KeyboardInterrupt
        for text in self.kept + [text for text, _ in self.notes]:  # no list showed the last ones
            print(text)
        value, error = self.result
        if error is None and self.interrupted:  # Ctrl-C after the last list
            error = KeyboardInterrupt()
        if error is not None:
            raise error
        return value

    def prompts(self, request):
        """On the main thread: answer requests while they are calls. Returns the first list or prompt request (the
        terminal probed for it if it needs that), or None once the editor is done or abandoned."""
        while request is not None:
            kind, payload, reply = request
            if self.deliver(reply):
                pass
            elif kind != "call":
                _, error = _outcome(lambda: self.at_terminal(self.probe, payload))  # the terminal is still ours here
                if error is None:
                    return request
                self.answer(reply, (None, error))  # Ctrl-C while it asked: as in the list
            else:
                self.answer(reply, _outcome(lambda: self.at_terminal(payload)))
            request = self.next_request()
        return None

    def next_request(self):
        """On the main thread: the worker's next request, waited for in steps of REQUEST_WAIT. CPython runs a signal
        handler only once the thread is back in Python code, so a SIGINT that came as one wait started (before it
        slept) would run on_sigint only when the worker's next request came; this way it runs within REQUEST_WAIT."""
        while True:
            try:
                return self.requests.get(timeout=REQUEST_WAIT)
            except queue.Empty:
                pass

    def deliver(self, reply):
        """On the main thread: answer reply with the Ctrl-C that waits for the worker's next request, if one does."""
        if not self.interrupted:
            return False
        self.interrupted = False
        self.answer(reply, (None, KeyboardInterrupt()), self.interrupted_at)
        return True

    def answer(self, reply, outcome, pressed=None):
        """On the main thread: give the worker the outcome of its request, and so send it back to work. pressed: when
        the Ctrl-C came that the outcome carries (it ended the list, or it waited for this request); until the
        worker's next request another one less than QUIT_AFTER after it is the same press. A Ctrl-C that still waits
        (it came while the list or the prompt was up) counts from now, when the step it waits for starts."""
        with self.lock:
            self.pressed = pressed
            if self.interrupted:
                self.interrupted_at = _now()
        reply.put(outcome)

    def at_terminal(self, fn, *args):
        """Run a prompt (or the image probe) on the main thread, where Ctrl-C raises KeyboardInterrupt in it."""
        try:
            self.prompting = True
            return fn(*args)
        finally:
            self.prompting = False

    def on_sigint(self, signum, frame):
        """The session's SIGINT handler (main thread): KeyboardInterrupt in a prompt, else interrupt; never an
        exception in the session's own code."""
        if self.prompting:
            raise KeyboardInterrupt
        self.interrupt()
        app = self.app
        if app:  # the app shows it (stopping) from its loop: a signal handler runs inside that loop and must not post to it
            import asyncio
            try:
                asyncio.get_running_loop().call_soon_threadsafe(app.call_later, app.stopping)
            except RuntimeError:  # the loop is not running: the app is starting, or has closed
                pass

    def interrupt(self):
        """Ctrl-C while neither a list nor a prompt is up (main thread): the worker gets KeyboardInterrupt from its
        next request. Another one QUIT_AFTER seconds or more later, while the worker is still at work on the same
        step, abandons it: the session ends now. One that comes sooner counts as the same press, and so does one
        that comes that soon after the Ctrl-C the worker has just got (pressed)."""
        with self.lock:
            if self.pressed is not None and _now() - self.pressed < QUIT_AFTER:
                return
            if not self.interrupted:
                self.interrupted, self.interrupted_at = True, _now()
            elif self.working and not self.quit_wait():
                self.abandoned = True
                self.requests.put(None)  # for the main thread, if it waits for the worker (safe from a signal handler)

    def quit_wait(self):
        """On the main thread: the seconds until another Ctrl-C quits (0: it does now), or None when no Ctrl-C waits
        for the worker."""
        return max(0, self.interrupted_at + QUIT_AFTER - _now()) if self.interrupted else None

    def work(self, fn, args, kwargs):
        """The worker: run the editor, then end the app and the main thread's loop."""
        self.worker = threading.get_ident()
        self.result = _outcome(lambda: fn(*args, **kwargs))
        with self.lock:
            self.working = False
            if self.app and not self.suspended:  # a suspended app ends when its prompts get the None below
                self.app.call_later(self.app.exit)
        self.requests.put(None)
        self.worker = None  # another thread may get its id (an abandoned session stays in place)

    def serve(self, model, reply):
        """Run the app, showing model first, until the editor is done. If the app fails instead, the worker's pending
        request fails the way _run does without a session."""
        cls = _app_class()
        app = cls(model, self, reply)
        self.streams = sys.stdout, sys.stderr
        with self.lock:
            self.app = app
        try:
            app.run(mouse=False)
        finally:
            with self.lock:
                self.app = None
                pending = [r for r in (app.reply, self.waiting) if r is not None]
            self.flush()
        for r in pending:
            r.put((None, SystemExit(app.return_code or 1)))

    def flush(self):
        """Write out what the worker printed while the app showed (main thread)."""
        out, err = self.streams
        while self.printed:
            to_err, text = self.printed.popleft()
            (err if to_err else out).write(text)
        out.flush()
        err.flush()

    def ask(self, kind, payload):
        """On the worker: have the main thread show a list (kind "list", payload its model) or a prompt ("prompt", a
        _PromptModel), or run a call ("call", payload a callable), and wait. Returns its result or raises its error: at
        once, KeyboardInterrupt, once abandoned."""
        reply = queue.Queue()
        with self.lock:
            if self.abandoned:
                raise KeyboardInterrupt
            self.working, self.pressed = False, None
            if self.app and not self.suspended and self.app.call_later(self.app.request, kind, payload, reply):
                self.waiting = reply
            else:
                self.requests.put((kind, payload, reply))
        value, error = reply.get()
        with self.lock:
            self.waiting = None
            self.working = True
        self.answered_at = len(self.printed)
        if error is not None:
            raise error
        return value

    def probe(self, model):
        """Ask the terminal whether it draws images, once, when the first list with a preview comes (main thread, with
        the terminal not taken by the app)."""
        if model.preview and self.draws is None:
            _app_class()
            self.draws = _draws_images()

    def last_line(self, text):
        """On the worker: the last complete line once text is printed, as plain text (escape sequences and control
        characters dropped), or None when text completes no line with something in it."""
        lines = (self.tail + text).split("\n")
        self.tail = lines.pop()[-1000:]  # a line that never ends (a progress bar's redraws) is never shown
        for line in reversed(lines):
            for part in reversed(line.split("\r")):  # a progress line redraws itself after \r
                plain = "".join(c for c in _ESCAPES.sub("", part) if c.isprintable()).rstrip()
                if plain.strip():
                    return plain
        return None

    def prompt(self, question, keys, cancellable=False):
        """ui.prompter: on the worker, ask in the app (_PromptModel), under what it printed since its last request was
        answered, which then is not printed again; elsewhere ui.NOT_ASKED."""
        if threading.get_ident() != self.worker:
            return ui.NOT_ASKED
        above = [self.printed.pop() for _ in range(len(self.printed) - self.answered_at)][::-1]
        return self.ask("prompt", _PromptModel(question, keys, above, cancellable))

    def outside(self, fn, *args, **kwargs):
        """ui.terminal_runner: fn called on the worker runs on the main thread, on the normal screen."""
        if threading.get_ident() != self.worker:
            return fn(*args, **kwargs)
        return self.ask("call", functools.partial(fn, *args, **kwargs))


def one_app(fn):
    """An editor (fn) whose lists all show in one app (_Session) instead of one app each. Only with a terminal; inside
    another editor's session it just runs."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        if _session or not ui.has_terminal() or threading.current_thread() is not threading.main_thread():
            return fn(*args, **kwargs)
        return _Session().run(fn, args, kwargs)
    return run


def queue_note(text, keep=False):
    """On an editor session's worker: show text (escape codes dropped, trimmed) on the status line of the session's
    next list, after any other notes queued for it, and return True. Elsewhere False. keep: also print it once the
    app has closed, even when a list showed it (a link to keep). A note that doesn't fit the terminal's width is kept too."""
    if not _in_session():
        return False
    if _ESCAPES.sub("", text).strip():
        _session.notes.append((text, keep))
    return True


def _run(model):
    """Show the list full screen until it is done; returns its result. Ctrl-C raises KeyboardInterrupt."""
    if _in_session():
        if _session.notes:
            shown = " · ".join(_ESCAPES.sub("", text).strip() for text, _ in _session.notes)
            model.notice = shown, "yellow"
            model.update()
            clipped = ui.cell_width(shown) > shutil.get_terminal_size().columns  # the status row cuts it and the next key clears it
            _session.kept += [text for text, keep in _session.notes if keep or clipped]
            _session.notes = []
        return _session.ask("list", model)
    app = _app_class()(model)
    result = app.run(mouse=False)
    if app.error:
        raise app.error
    if app.interrupted:
        raise KeyboardInterrupt
    if app.return_code:  # Textual itself failed (it already printed the traceback): not an Esc
        raise SystemExit(app.return_code)
    return result


def _probe_through_tmux():
    """Inside tmux, ask the outer terminal instead of tmux, and leave the answer where textual-image keeps its own
    probe's. tmux answers textual-image's device-attributes query itself (claiming Sixel, which it may not be able to
    pass on), before the outer terminal's Kitty graphics reply, which then arrives late, as keys. Passed through,
    every reply comes from the outer terminal, in order. Needs tmux's allow-passthrough; False when it gets no answer.
    Uses textual-image internals (0.14), so anything unexpected also means False."""
    import sys
    try:
        from textual_image import _terminal as term
        from textual_image._tmux import tmux_escape
        if not (sys.__stdout__ and sys.__stdout__.isatty()):
            return False
        with term.capture_until_primary_da(term._PROBE_TIMEOUT) as response:
            sys.__stdout__.write(term._tgp_support_query() + tmux_escape("\x1b[16t") + tmux_escape("\x1b[c"))
            sys.__stdout__.flush()
        sixel, tgp, width, height = term._parse_probe_response(response.sequence)
        if not (width and height):
            rows, columns, x_pixels, y_pixels = term.get_tiocgwinsz()
            width, height = x_pixels // columns, y_pixels // rows
        if not (width and height):
            return False
        term.probe_terminal._result = term.TerminalCapabilities(term.CellSize(width, height), sixel=sixel, tgp=tgp)
    except Exception:  # noqa: BLE001 -- a missing internal, a closed stdin or no answer: no images
        return False
    return sixel or tgp


def _preview_image(path, width=None):
    """The picture at path decoded and cut down to PREVIEW_PX, or resized to exactly width px wide (keeping its shape)
    so the pane barely resizes it again; None when there is none. Raises when it won't load (missing or corrupt:
    decoding it here keeps it from crashing the image pane)."""
    if not path:
        return None
    from PIL import Image  # textual-image depends on Pillow
    with open(path, "rb") as f:  # one read: Pillow's many small reads are each a slow round trip on a network share
        image = Image.open(io.BytesIO(f.read()))
    image.load()
    image.filename = path
    if width and image.width != width:
        return image.resize((width, max(1, round(image.height * width / image.width))))
    image.thumbnail(PREVIEW_PX)
    return image


def _draws_images():
    """True when the terminal speaks Kitty graphics or Sixel. textual-image probes the terminal on import, which must
    happen before the app starts; its block fallbacks are too coarse for the art, so they don't count."""
    import logging
    logging.getLogger("textual_image").setLevel(logging.ERROR)  # a terminal that doesn't answer isn't worth a traceback
    if os.environ.get("TMUX") and not _probe_through_tmux():
        return False
    from textual_image import renderable
    if renderable.Image not in (renderable.TGPImage, renderable.SixelImage):
        return False
    import textual_image.widget  # noqa: F401 -- also asks the terminal for its cell size
    return True


def filter_list(title, labels, multi=False, initial=None, hint="", cursor=None, extras=None, locked=None, locked_note="",
                hotkeys=(), note_text=None, on_note=None, esc_asks=True, hidden=None, status=None, diff_marks=True,
                session=None, poll=None, links=None, on_hotkey=None, preview=None, row_note=None, key_help=None, filters="",
                preview_width=None, select_all=True, outside=(0, 0), on_revert=None, tag_info=None, columns=None,
                sort_value=None, sort=None, pinned=None, relabel=None, search=None):
    """Modal list: vim keys for moving and acting, Emacs keys for editing the filter.

    Normal mode: j/k ↑/↓ ^N/^P move · g/G top/bottom · ^D/^U half page · ^F/^B/PgUp/PgDn/^V page · / filter ·
    Enter picks · Esc/q/^G clears the filter, then goes back · ? help. Multi mode adds Space/Tab toggle · a all/none
    shown · V view (all / on / changed) · u revert · w note. A list with sortable columns adds o (a menu of them: the
    one picked sorts first, the others follow in the sort's default order) and O (reverses the whole order; unknown
    values stay last). After `/`, typed text filters (every space-separated term must appear in a label or in the
    row's searchable column cells, case-insensitive); Enter or Tab keeps the filter, Esc clears it.

    Single mode returns the chosen index, or None on Esc. Multi mode returns the list of on/off states on Enter;
    Esc asks whether to keep or revert pending changes (esc_asks=False: it just returns None).
    cursor: index of the label the highlight starts on (None: the top row).
    extras: per label, a list of (text, color) drawn after it (color: green, red, cyan or dim); the rows are a
    left-aligned table, each part a column by position, so a row without a column's part passes ("", color); a long
    label is cut with "…" to leave them room. They are not matched by the filter.
    locked: optional per-label flags; those rows are greyed out, can't be toggled, and show locked_note
    (one string, or one per label).
    on_note: optional callable(label index, text) -> message, called with a line typed after `w` on a row (multi mode);
    note_text(label index) gives the text to start from.
    hotkeys: normal-mode keys that return (key, label index) for the highlighted row instead of acting.
    key_help: optional (keys, what they do) pairs that `?` lists as this screen's keys; without it, it lists the hint's
    entries. Every hint line starts with "? help".
    hidden: optional per-label flags; those rows are left out (and drawn dim) until `z` reveals them.
    status(states) -> text, or (text, color): the status row's text, after the pending counts (+on −off); its right end
    shows the cursor's row and "N/M shown" when the text leaves room (only the numbers when just those fit). filters: the caller's own filters, shown on the
    filter line after the typed text. diff_marks: show ➕/➖ against `initial` (else ✅/⬜ only).
    session: a dict the caller keeps so selection, view, revealed rows, filter text and cursor survive reopening
    the list (carry_place keeps them across passes that list the same rows).
    poll: optional callable, called on the list's thread every POLL_MS while it waits for a key; unless it returns a
    false value other than None (nothing changed), the list is then updated and redrawn, so poll can update extras in
    place (and status can read what it changed).
    links: optional per-label lists of the label indexes switched together with it (multi mode): Space/Tab and `a`
    set them all to the toggled row's new state (locked ones excepted).
    on_hotkey: optional callable(key, label index) -> bool, tried first for a hotkey; True (or a message to show) means it
    handled the key in place (the list stays open and is redrawn, so it can update extras), False returns (key, index) as usual.
    preview: optional callable(label index) -> path of an image file, or None; the list then shares the screen with an
    image pane showing the highlighted row's image (blank when there is none), updated as the cursor and filter change.
    Only in a terminal that draws real images (Kitty graphics or Sixel), and not inside tmux; elsewhere there is no pane.
    preview_width: with preview, the image is shown preview_width px wide (games' pictures) in a column of its own at the
    right between the borders instead, and not at all when the terminal has no room for it.
    row_note: optional callable(label index) -> text; when non-empty for the highlighted row it replaces the status
    line (below a notice and a locked row's note).
    select_all: False turns `a` (toggle all shown) off.
    outside: (on, off) pending changes the caller keeps in rows this list doesn't show (multi mode): Esc asks about
    them too, and counts them in its question; on_revert() is called whenever they are reverted: by u (which asks first
    when there is more than one change in all) or by u at the Esc question.
    tag_info: optional callable(label index) -> [(emoji, name, description)], the tags of the highlighted row's game
    (tagui.summary). They show above the status row: a line each when the list keeps TAG_MIN_ROWS rows, else one line
    of emoji and names that scrolls a cell at a time when it is wider than the screen.
    columns: optional list of Column; columns[0] is the label's, columns[1:] the extras parts' by position (every row
    then has len(columns) - 1 parts). A header line names them above the rows (the first sort column bold, ▲ or ▼).
    Each extras column starts COLUMN_GAP blanks after the one before, header and cells alike (blanks its cells start
    with count).
    sort_value: optional callable(label index, column id) -> a value to sort by, or None when unknown (sorted last
    both ways); called on every redraw, so values that come later (from poll) re-sort the list, the highlighted row
    staying highlighted. A "name" column with no value sorts by store.sort_key of the label.
    sort: the Sort the list uses and changes with o and O (share one, like GAMES_SORT, to keep it across lists; a list
    without its first column sorts in its default order and direction, and O there reverses that order); by
    default a new one whose default order is the sortable columns in display order. Without sortable columns the rows
    stay in the caller's order. Indexes (cursor, states, the result, the session's row and visible) are always the
    caller's; only the order rows are shown in changes.
    pinned: optional per-label flags; those rows (actions like "➕ New tag") go after all others, in the caller's order,
    whatever the sort.
    relabel: optional callable() -> the labels again (same rows, same order) in the current names mode (names.display).
    It makes N (file names / scraped names) and E (file extensions on / off) keys: each flips the process-wide mode,
    then the list takes the new labels, works out everything from them again (search text, widths, the Name sort) and
    keeps the highlighted row and the filter. A hotkey of the same letter wins.
    search: optional per-label text (or None) the `/` filter also matches, never drawn.
    """
    if preview and not _in_session():  # a session asks the terminal once, before its app starts
        _app_class()  # first: it sets up Textual's environment
        if not _draws_images():
            preview = None
    return _run(_ListModel(title, labels, multi, initial, hint, cursor, extras, locked, locked_note, hotkeys, note_text,
                           on_note, esc_asks, hidden, status, diff_marks, session, poll, links, on_hotkey, preview, row_note,
                           key_help, filters, preview_width, select_all, outside, on_revert, tag_info, columns,
                           sort_value, sort, pinned, relabel, search))


PLACE = ("row", "query", "view_mode")  # the session entries carry_place keeps


def on_screen(place, items):
    """The items (one per row) of the rows the last list of place (picker.carry_place's) showed, after its / search
    and V view, in the order it showed them (its sort); all of them, as given, when the list didn't say."""
    visible = (place.get("session") or {}).get("visible")
    return items if visible is None else [items[i] for i in visible]


def carry_place(place, keys, session):
    """Start a list's session where its last pass left off (row, filter text, view) when this pass lists the
    same keys; place is a dict the caller keeps across passes. Only what is shown is kept, never the rows' states."""
    if place.get("keys") == keys:
        session.update({k: v for k, v in place["session"].items() if k in PLACE})
    place.update(keys=list(keys), session=session)
