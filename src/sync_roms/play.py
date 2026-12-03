"""The `play` command: pick a game, unpack it into the local library and launch it in its emulator."""
import sys

from . import play_games, play_launch, play_library, play_tools, play_unpack, s3, ui


MAX_LISTED = 30
BACK_TO_LIST = "Press Enter to go back to the list "  # after a failure: its messages are read before the picker comes back


def _size(n: int) -> str:
    return f"{n / 1048576:.1f} MiB"


def _check(args) -> int:
    code = play_tools.check_command(args)
    local = play_library.local()
    print("Local library:" if local else "Local library: empty")
    for system, stem, size in local:
        print(f"  {system}  {stem}  {_size(size)}")
    return code


def _matches(args) -> tuple[list, bool, str | None]:
    """(games, offline, reason): storage's games and the local library's others, or only the local ones when storage
    can't be reached (reason: why, when known)."""
    games = reason = None
    if not play_games.reachable():
        reason = s3.root_problem()
    else:
        try:
            games = play_games.listing()
        except s3.ERRORS as e:
            reason = str(e)
    offline = games is None
    games = play_games.local_games(games) if offline else games + play_games.local_games(games)
    q = (args.query or "").lower()
    return [g for g in games if (args.system is None or g.system == args.system)
            and (q in g.title.lower() or q in g.stem.lower())], offline, reason


def _reset(args) -> int:
    if not args.system or not args.query:
        ui.warn("reset needs a system and a game: play reset SYSTEM QUERY")
        return 2
    titles = {}
    try:
        titles = {(g.system, g.stem): g.title for g in play_games.listing()}
    except s3.ERRORS as e:
        ui.warn(f"can't read storage, using the local library only: {e}")
    q = args.query.lower()
    found = [(stem, titles.get((system, stem), stem)) for system, stem, _ in play_library.local()
             if system == args.system and (q in stem.lower() or q in titles.get((system, stem), stem).lower())]
    if len(found) != 1:
        print(f"{len(found)} unpacked games match {args.query!r} in {args.system}"
              + ("" if not found else ":"))
        for _, title in found:
            print(f"  {args.system}  {title}")
        return 2
    stem, title = found[0]
    if not args.yes and not ui.confirm(f"Delete the unpacked copy of {title}?", default=False):
        return 0
    play_library.reset(args.system, stem)
    print(f"Reset {title}")
    return 0


def _choose(args, matches, offline=False, state=None):
    if len(matches) == 1 and args.query:
        return matches[0]
    if not sys.stdin.isatty():
        print(f"{len(matches)} games match; narrow the query:")
        for g in matches[:MAX_LISTED]:
            print(f"  {g.system}  {g.title}")
        if len(matches) > MAX_LISTED:
            print(f"  ... and {len(matches) - MAX_LISTED} more; narrow the query")
        return None
    from . import play_picker
    return play_picker.pick(matches, args.query or "", offline=offline, state=state)


def _variant(game, tty):
    if game.system != "dreamm":
        return None
    names = play_launch.variants(play_library.game_dir(game.system, game.stem))
    if len(names) < 2 or not tty:
        return names[0] if names else None
    for i, name in enumerate(names, 1):
        print(f"  {i}. {name}")
    while True:
        answer = (ui.ask(f"Which one? [1-{len(names)}, default 1] ") or "1").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(names):
            return names[int(answer) - 1]


def _start(args, game, tty) -> int | None:
    """The exit code of running game, or None when it can't start (the reason is printed)."""
    game = play_games.probe(game)
    if game.blocked:
        print(f"{game.title}: {game.blocked}")
        return None
    tool = play_tools.TOOL_OF[game.system]
    if play_tools.find(tool) is None:
        print(f"{tool} isn't installed: {play_tools.hint(tool)}")
        return None
    if not play_unpack.install(game):
        return None
    try:
        argv = play_launch.prepare(game, _variant(game, tty))
    except play_launch.Missing as e:
        print(f"{e} isn't installed")
        return None
    except (FileNotFoundError, *s3.ERRORS) as e:
        print(f"can't start {game.title}: {e}")
        return None
    try:
        tag = (play_library.played(game.system, game.stem) or {}).get("tag", "")
        play_library.mark(game.system, game.stem, tag, title=game.title)
        code = play_launch.run(argv, play_library.game_dir(game.system, game.stem))
    except OSError as e:
        print(f"can't run {game.title}: {e}")
        return 1
    return 128 - code if code < 0 else code


def _play(args) -> int:
    matches, offline, reason = _matches(args)
    tty = sys.stdin.isatty()
    picker = tty and bool(matches) and not (len(matches) == 1 and args.query)
    if offline and not picker:  # the picker's filter line says so itself
        ui.warn(f"can't reach storage{f' ({reason})' if reason else ''}: local games only")
    if not matches:
        print("No games match" + (f" {args.query!r}" if args.query else ""))
        return 2
    state = {}  # the picker's filters and place, kept when it reopens after a failure
    while True:
        game = _choose(args, matches, offline, state)
        if game is None:
            return 0 if tty else 2
        code = _start(args, game, tty)
        if code is not None:
            return code
        if not picker:
            return 1
        ui.ask(BACK_TO_LIST)


def parse_words(words):
    """(action, system, query) from the words after `play`: `check` or `reset` first, then a system id, then the query."""
    words = list(words)
    action = words.pop(0) if words and words[0] in ("check", "reset") else None
    system = words.pop(0) if words and words[0] in play_tools.SYSTEMS else None
    return action, system, " ".join(words) or None


def play_command(args) -> int:
    if args.action == "check":
        return _check(args)
    if args.action == "reset":
        return _reset(args)
    return _play(args)
