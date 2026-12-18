"""The step report of `config apply`: a header and a result line per step, and an end summary.
Calls outside `step` do nothing, so sync's output doesn't change."""
import contextlib
import shutil

from . import ui

_rows = []  # (icon, title, detail, status) in run order
_stack = []  # the steps running now, innermost last
_dry = False


class _Step:
    def __init__(self, title):
        self.title = title
        self.changed = 0
        self.did = False
        self.unchanged = 0
        self.skips = []
        self.failures = []
        self.is_failed = False
        self.warnings = []


def start(dry_run):
    """Forget the earlier rows and remember whether this run is a dry run."""
    global _dry
    _rows.clear()
    _stack.clear()
    _dry = dry_run


def _top():
    return _stack[-1] if _stack else None


def active():
    """Whether a step is running, so a count that costs work is worth making."""
    return bool(_stack)


def changed(n=1):
    if _top():
        _top().did = True
        _top().changed += n


def unchanged(n=1):
    if _top():
        _top().unchanged += n


def skipped(reason):
    if _top():
        _top().skips.append(reason)


def failed(reason=None):
    if _top():
        _top().is_failed = True
        if reason:
            _top().failures.append(reason)


def check(failures):
    if failures:
        failed()


def _reasons(items):
    """items joined with "; ", each once, in order."""
    return "; ".join(dict.fromkeys(items))


def _result(s):
    """(icon, detail, status) for a finished step. A step that wrote nothing but warned was skipped, the warnings its reason;
    one that changed or counted settings keeps its status, its skips or warnings added to the detail."""
    if s.is_failed:
        return "❌", "failed: " + (s.failures[0] if s.failures else s.warnings[0] if s.warnings else "failed"), "failed"
    if not s.did and not s.unchanged:
        if s.skips or s.warnings:
            return "⏭ ", "skipped: " + _reasons(s.skips or s.warnings), "skipped"
        return "·", "nothing to do", "nothing"
    notes = [f"{s.unchanged} already set"] if s.did and s.unchanged else []
    if s.skips:
        notes.append("skipped: " + _reasons(s.skips))
    elif s.warnings:
        notes.append("⚠ " + _reasons(s.warnings))
    if s.did:
        verb = "would change" if _dry else "changed"
        detail, icon, status = (f"{verb} {s.changed}" if s.changed else verb), "✅", "changed"
    else:
        detail, icon, status = f"{s.unchanged} already set", "·", "unchanged"
    return icon, detail + (f" ({'; '.join(notes)})" if notes else ""), status


@contextlib.contextmanager
def step(title, failed=None):
    s = _Step(title)
    before = len(failed) if failed is not None else 0
    _stack.append(s)
    ui.WARN_HOOKS.append(s.warnings.append)
    print(ui.bold(f"▸ {title}"))
    try:
        yield
    except BaseException as e:
        if not (isinstance(e, SystemExit) and e.code in (0, None)):  # a clean exit isn't a failure
            s.is_failed = True
        if str(e) and not isinstance(e, SystemExit):  # an exit code or a blank message isn't a reason: fall back to the warnings
            s.failures.append(str(e))
        raise
    finally:
        ui.WARN_HOOKS.remove(s.warnings.append)
        _stack.pop()
        if failed is not None and len(failed) > before:
            s.is_failed = True
        icon, detail, status = _result(s)
        print(f"   {icon} {detail}")
        _rows.append((icon, title, detail, status))


def summary():
    if not _rows:
        return
    print()
    print(ui.bold("Summary"))
    rows = [r for r in _rows if r[3] != "failed"] + [r for r in _rows if r[3] == "failed"]
    width = shutil.get_terminal_size().columns
    room = width - max(ui.cell_width(r[0]) for r in rows) - max(ui.cell_width(r[1]) for r in rows) - 4  # two gaps of two
    ui.table([(icon, title, _cut(detail, room)) for icon, title, detail, _ in rows])
    counts = {s: sum(1 for r in _rows if r[3] == s) for s in ("changed", "unchanged", "nothing", "skipped", "failed")}
    names = {"changed": "would change" if _dry else "changed", "unchanged": "already set", "nothing": "nothing to do",
             "skipped": "skipped", "failed": "failed"}
    print(" · ".join(f"{n} {names[s]}" for s, n in counts.items() if n))


def _cut(text, width):
    """text cut to width cells, ending with … when cut."""
    if ui.cell_width(text) <= width:
        return text
    return ui.cut_cells(text, max(0, width - 1)) + "…"
