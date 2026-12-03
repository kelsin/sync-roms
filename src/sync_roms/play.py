"""The `play` command: pick a game, unpack it into the local library and launch it in its emulator."""
import sys

from . import play_games, play_launch, play_library, play_tools, play_unpack, s3, ui


def _size(n: int) -> str:
    return f"{n / 1048576:.1f} MiB"


def _check(args) -> int:
    code = play_tools.check_command(args)
    local = play_library.local()
    print("Local library:" if local else "Local library: empty")
    for system, stem, size in local:
        print(f"  {system}  {stem}  {_size(size)}")
    return code


def _matches(args) -> list | None:
    try:
        if args.query:
            return play_games.find(args.query, args.system)
        games = play_games.listing()
    except s3.ERRORS as e:
        ui.warn(f"can't read storage: {e}")
        return None
    return [g for g in games if args.system is None or g.system == args.system]


def _reset(args) -> int:
    if not args.system or not args.query:
        ui.warn("reset needs a system and a game: play reset SYSTEM QUERY")
        return 2
    try:
        found = play_games.find(args.query, args.system)
    except s3.ERRORS as e:
        ui.warn(f"can't read storage: {e}")
        return 1
    found = [g for g in found if play_library.played(g.system, g.stem) is not None]
    if len(found) != 1:
        print(f"{len(found)} unpacked games match {args.query!r} in {args.system}"
              + ("" if not found else ":"))
        for g in found:
            print(f"  {g.system}  {g.title}")
        return 2
    game = found[0]
    if not args.yes and not ui.confirm(f"Delete the unpacked copy of {game.title}?", default=False):
        return 0
    play_library.reset(game.system, game.stem)
    print(f"Reset {game.title}")
    return 0


def _choose(args, matches):
    if len(matches) == 1 and args.query:
        return matches[0]
    if not sys.stdin.isatty():
        print(f"{len(matches)} games match; narrow the query:")
        for g in matches:
            print(f"  {g.system}  {g.title}")
        return None
    from . import play_picker
    return play_picker.pick(matches, args.query or "")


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


def _play(args) -> int:
    matches = _matches(args)
    if matches is None:
        return 1
    if not matches:
        print("No games match" + (f" {args.query!r}" if args.query else ""))
        return 2
    game = _choose(args, matches)
    if game is None:
        return 2 if not sys.stdin.isatty() else 0
    game = play_games.probe(game)
    if game.blocked:
        print(f"{game.title}: {game.blocked}")
        return 1
    tool = play_tools.TOOL_OF[game.system]
    if play_tools.find(tool) is None:
        print(f"{tool} isn't installed: {play_tools.hint(tool)}")
        return 1
    if not play_unpack.ensure(game, yes=args.yes):
        return 1
    try:
        argv = play_launch.prepare(game, _variant(game, sys.stdin.isatty()))
    except play_launch.Missing as e:
        print(f"{e} isn't installed")
        return 1
    except (FileNotFoundError, *s3.ERRORS) as e:
        print(f"can't start {game.title}: {e}")
        return 1
    tag = (play_library.played(game.system, game.stem) or {}).get("tag", "")
    play_library.mark(game.system, game.stem, tag)
    code = play_launch.run(argv, play_library.game_dir(game.system, game.stem))
    return code if code else 0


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
