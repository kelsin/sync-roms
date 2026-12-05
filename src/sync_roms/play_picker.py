"""The searchable list `play` picks a game from, like the other games lists: Name, System, Year, Size, status and Tags,
narrowed by the s menu (system, tags, local only), with i (install), e (edit config), t (tags) and R (reset), and the
highlighted game's scraped picture at the right, as in the editors' games lists."""
import os

from . import cardedit, gamecols, inventory, picker, play, play_edit, play_games, play_library, play_unpack, previews, s3, store, tagui, ui

FILTER_KEY, RESET_KEY, INSTALL_KEY, EDIT_KEY = "s", "R", "i", "e"
CONF_SYSTEMS = ("dos", "windows3x")  # the systems with a local play.conf to edit
UNTAGGED = ("if", "dreamm")  # their keys are under os/exo/, not <system>/<file>: tags.json can't hold them
HINT = "Enter play · i install · e edit config · s filter · R reset · t tags · c clear · / search"
KEY_HELP = [("Enter", "play the highlighted game"), (INSTALL_KEY, "install the game without playing it"),
            (EDIT_KEY, "edit the game's local DOSBox config (DOS, Windows 3.x)"),
            (FILTER_KEY, "narrow the list: system, tags, local only"),
            (RESET_KEY, "reset the game: delete its local copy and saves"), tagui.KEY_HELP,
            (tagui.CLEAR_KEY, "clear the filters and the / search")]
OFFLINE = "storage unreachable: local games only"
NEEDS_STORAGE = "Tags need storage"
INSTALL_NEEDS_STORAGE = "Installing needs storage"
FORCED_LOCAL = "Storage can't be reached: only local games"
PLACEHOLDER = "No games match · s filter · c clear"
NO_MATCH = "No games match the filters"
COLUMNS = [picker.Column("size", "Size", True, descending=True), picker.Column("status", ""),
           picker.Column("tags", "Tags")]


def _status(game: play_games.Game) -> str:
    info = play_library.played(game.system, game.stem)
    if info is None:
        return ""
    try:
        tag = inventory.tag(game.key)
    except s3.ERRORS + (OSError,):
        tag = None  # no tag to compare: no mark
    return "⟳" if tag is not None and tag != info.get("tag") else "✓"  # None also when the zip left storage


def _in_storage(game, offline) -> bool:
    """Whether storage holds game's zip (True when that can't be told, so the row stays)."""
    if offline:
        return False
    try:
        return inventory.tag(game.key) is not None
    except s3.ERRORS + (OSError,):
        return True


def _conf(game) -> str:
    return os.path.join(play_library.folder(game.system, game.stem), "play.conf")


@ui.uses_terminal
def _at_terminal(action, *args) -> bool:
    """action(*args) on the normal screen (an editor session's list suspended), where its messages show. When it fails
    (False), waits for Enter so they can be read before the list comes back."""
    done = action(*args)
    if not done:
        ui.ask(play.BACK_TO_LIST)
    return done


def _pane(shown, offline) -> dict:
    """filter_list's picture arguments: the highlighted game's scraped picture (previews.game_thumb). None offline,
    and none for UNTAGGED games, whose keys have no scrapes/<system>/ to look in."""
    if offline:
        return {}
    return {"preview": lambda i: previews.game_thumb(shown[i].key)
            if i < len(shown) and shown[i].system not in UNTAGGED else None, "preview_width": previews.GAME_WIDTH}


def _names() -> dict[str, str]:
    return {x["bucket"]: store.short_name(x) for x in store.repo_json("systems")}


def _narrowed(games, view, local):
    """games in the s menu's system, and only the local ones while Local only is on."""
    return [g for g in games if view["system"] in (None, g.system) and (not view["local"] or (g.system, g.stem) in local)]


def _size(game, local) -> int | None:
    """The size the Size column shows: the installed size of a local game, else its storage size."""
    return local.get((game.system, game.stem), game.size)


def _size_cell(game, local):
    if (game.system, game.stem) in local:
        return f"  💾 {cardedit.size_text(local[game.system, game.stem])}", "green"
    if game.size is not None:
        return f"  📦 {cardedit.size_text(game.size)}", "dim"
    return "  —", "dim"


def _kept(games, view, local, offline):
    """games the s menu's filters leave: its system, Local only and, online, the tag filter."""
    rows = _narrowed(games, view, local)
    return rows if offline else [g for g in rows if tagui.FILTER.keep(g.key)]


def _pick_system(games, view, names, local, offline):
    """The System choice, among the systems of the rows the other filters (Local only, tags) leave."""
    rows = _kept(games, {**view, "system": None}, local, offline)
    systems = sorted({g.system for g in rows}, key=lambda s: names.get(s, s).casefold())
    got = picker.filter_list("🎮 Play: system", ["All systems"] + [names.get(s, s) for s in systems],
                             cursor=systems.index(view["system"]) + 1 if view["system"] in systems else 0)
    if got is not None:
        view["system"] = systems[got - 1] if got else None


def _menu(games, view, offline, names, local):
    """The s menu: System, Tags and Local only, until Esc. Offline, Tags and Local only can't be changed."""
    cursor = 0
    while True:
        system = view["system"]
        labels = [f"System: {names.get(system, system) if system else 'All'}",
                  f"Tags: {'none' if offline else tagui.FILTER.describe() or 'none'}",
                  f"Local only: {'on' if view['local'] else 'off'}"]
        got = picker.filter_list("🎮 Play: filter", labels, cursor=cursor, locked=[False, offline, offline],
                                 locked_note=["", NEEDS_STORAGE, FORCED_LOCAL], hint="Enter change · Esc back to the games")
        if got is None:
            return
        cursor = got
        if got == 0:
            _pick_system(games, view, names, local, offline)
        elif offline:
            continue
        elif got == 1:
            tagui.FILTER.pick([g.key for g in _narrowed(games, view, local) if g.system not in UNTAGGED])
        else:
            view["local"] = not view["local"]


@picker.one_app
def pick(games: list[play_games.Game], query: str = "", offline: bool = False,
         state: dict | None = None) -> play_games.Game | None:
    """The game chosen with Enter, None on Esc. Blocked games are dimmed with their reason and Enter on one does
    nothing. offline: storage can't be reached, so games are the local library's, Local only stays on and there are
    no tags. state: a dict kept between calls, so the list reopens with the filters, search and place it had."""
    names = _names()
    state = {} if state is None else state
    view = state.setdefault("view", {"system": None, "local": offline})
    session = state.setdefault("session", {"query": query})
    gone = state.setdefault("gone", set())  # rows reset away: neither local nor in storage
    games = [g for g in games if g not in gone]
    while True:
        local = {(system, stem): size for system, stem, size in play_library.local()}
        rows = _narrowed(games, view, local)
        shown = _kept(games, view, local, offline)
        # the highlighted game, kept across passes (and calls) as the rows change
        session["row"] = next((i for i, g in enumerate(shown) if g == state.get("place")), None)
        taggable = [not offline and g.system not in UNTAGGED for g in shown]
        info = tagui.summary([g.key for g in shown])
        tag_cells = [] if offline else tagui.column([g.key for g in shown])
        extras = [[_size_cell(g, local),
                   ("  " + (g.blocked or ("✓" if offline else _status(g))), "red" if g.blocked else "green"),
                   tag_cells[n] if taggable[n] else ("", "")] for n, g in enumerate(shown)]
        cols = gamecols.GameColumns([(g.system, g.title, g.key) for g in shown], extra_columns=COLUMNS,
                                    extra_values=lambda i, col: _size(shown[i], local) if col == "size" else None,
                                    display=False)
        listed = cols.kwargs(extras)
        if not shown:  # one locked row, so s and c still work (hotkeys need a row)
            listed.update(extras=[[("", "dim")] * (len(listed["columns"]) - 1)], sort_value=lambda i, col: None)
        parts = [f"system: {names.get(view['system'], view['system'])}" if view["system"] else "",
                 OFFLINE if offline else "local only" if view["local"] else "",
                 "" if offline else tagui.banner(len(shown), len(rows))]

        def refuse(key, i):
            """The note for a key that does nothing on row i, else False (the list returns the key)."""
            if not shown:
                return key in (RESET_KEY, tagui.TAG_KEY, INSTALL_KEY, EDIT_KEY) and NO_MATCH
            game = shown[i]
            if key == INSTALL_KEY and offline:
                return INSTALL_NEEDS_STORAGE
            if key == INSTALL_KEY and game.blocked:
                return f"{game.title}: {game.blocked}"
            if key == EDIT_KEY and game.system not in CONF_SYSTEMS:
                return f"{game.title} has no config to edit"
            if key == EDIT_KEY and not os.path.isfile(_conf(game)):
                return f"Install {game.title} first ({INSTALL_KEY})"
            if key == RESET_KEY and (game.system, game.stem) not in local:
                return f"{game.title} isn't copied to this computer"
            if key == tagui.TAG_KEY and offline:
                return NEEDS_STORAGE
            if key == tagui.TAG_KEY and game.system in UNTAGGED:
                return "These games can't be tagged"
            return False
        got = picker.filter_list("🎮 Play", [g.title for g in shown] or [PLACEHOLDER], session=session,
                                 hotkeys=(FILTER_KEY, tagui.CLEAR_KEY, RESET_KEY, tagui.TAG_KEY, INSTALL_KEY, EDIT_KEY),
                                 on_hotkey=refuse,
                                 filters=" · ".join(p for p in parts if p),
                                 locked=[bool(g.blocked) for g in shown] or [True],
                                 locked_note=[g.blocked or "" for g in shown] or [NO_MATCH], hint=HINT,
                                 key_help=KEY_HELP, search=[g.stem for g in shown],
                                 tag_info=None if offline or not shown else (lambda i: info(i) if taggable[i] else []),
                                 **_pane(shown, offline), **listed)
        if shown and session.get("row") is not None:
            state["place"] = shown[session["row"]]
        if got is None:
            return None
        if not isinstance(got, tuple):
            if shown and not shown[got].blocked:
                return shown[got]
            continue
        key, at = got
        game = shown[at] if shown else None  # None: the placeholder, where only s and c get here
        if key == FILTER_KEY:
            _menu(games, view, offline, names, local)
        elif key == tagui.CLEAR_KEY:
            tagui.handle_key(key, [], {"session": session})
            view.update(system=None, local=offline)
        elif key == tagui.TAG_KEY:
            tagui.tag_key(key, game.key, game.title)
        elif key == RESET_KEY and ui.confirm(f"Delete the local copy and saves of {game.title}?", default=False):
            play_library.reset(game.system, game.stem)
            if not _in_storage(game, offline):  # nothing left to play
                gone.add(game)
                games = [g for g in games if g != game]
        elif key == INSTALL_KEY and _at_terminal(play_unpack.install, game):
            picker.queue_note(f"{game.title} is installed")
        elif key == EDIT_KEY:
            _at_terminal(play_edit.edit, _conf(game))
