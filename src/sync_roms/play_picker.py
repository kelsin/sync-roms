"""The searchable list `play` picks a game from."""
from . import inventory, picker, play_games, play_library, s3, store

SYSTEM_KEY = "s"
COLUMNS = [picker.Column("title", "Title"), picker.Column("system", "System", searchable=True),
           picker.Column("status", "")]


def _status(game: play_games.Game) -> str:
    info = play_library.played(game.system, game.stem)
    if info is None:
        return ""
    try:
        changed = inventory.tag(game.key) != info.get("tag")
    except s3.ERRORS + (OSError,):
        changed = False  # no tag to compare: no mark
    return "⟳" if changed else "✓"


def _names() -> dict[str, str]:
    return {x["bucket"]: store.short_name(x) for x in store.repo_json("systems")}


def pick(games: list[play_games.Game], query: str = "", offline: bool = False) -> play_games.Game | None:
    """The game chosen with Enter, None on Esc. Blocked games are dimmed with their reason and Enter on one does
    nothing; s cycles through the systems."""
    names = _names()
    systems = sorted({g.system for g in games})
    system = None
    session = {"query": query}
    while True:
        shown = [g for g in games if system in (None, g.system)]
        extras = [[("  " + names.get(g.system, g.system), "dim" if g.blocked else "cyan"),
                   ("  " + (g.blocked or _status(g)), "red" if g.blocked else "green")] for g in shown]
        filters = f"system: {names.get(system, system)}" if system else ""
        got = picker.filter_list("🎮 Play", [g.title for g in shown], extras=extras, columns=COLUMNS, session=session,
                                 hotkeys=(SYSTEM_KEY,), filters=filters, locked=[bool(g.blocked) for g in shown],
                                 locked_note=[g.blocked or "" for g in shown], hint="s system")
        if got is None:
            return None
        if isinstance(got, tuple):
            at = systems.index(system) + 1 if system else 0
            system = systems[at] if at < len(systems) else None
            session.pop("row", None)
            continue
        if not shown[got].blocked:
            return shown[got]
        session["row"] = got
