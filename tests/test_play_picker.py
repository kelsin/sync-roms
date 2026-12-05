import asyncio
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import picker, play_edit, play_games, play_library, play_picker, play_unpack, tags, tagui, ui  # noqa: E402

G = play_games.Game


def game(system, stem, blocked=None):
    return G(system, f"{system}/{stem}.zip", stem, stem, None, blocked)


GAMES = [game("dos", "Doom"), game("dos", "Keen"), game("scummvm", "Monkey Island"), game("dos", "Broken", "no conf")]


def run(script, games=GAMES, query="", tags=None, offline=False, state=None):
    def runner(app, **_):
        async def drive():
            async with app.run_test(size=(120, 24)) as pilot:
                await script(pilot)
            return app.return_value
        return asyncio.run(drive())
    with mock.patch("sync_roms.inventory.tag", side_effect=lambda k: (tags or {}).get(k, "t1")), \
            mock.patch.object(ui, "has_terminal", return_value=False), \
            mock.patch.object(picker._app_class(), "run", runner):
        return play_picker.pick(games, query, offline=offline, state=state)


def run_keys(steps, **kwargs):
    """Run the picker pressing steps[n]'s keys in the nth list it opens (the games, the s menu, ...). Returns (what
    pick returned, each list's screen text as it opened)."""
    screens = []

    async def script(pilot):
        keys = steps[len(screens)]
        screens.append("\n".join(helpers.screen_text(pilot.app)))
        await pilot.press(*keys)
    return run(script, **kwargs), screens


def row(screen, name):
    return next(line for line in screen.splitlines() if name in line)


DOOM = ("/", "d", "o", "o", "m", "enter")  # the / search narrowed to Doom, kept


class PlayPickerTest(helpers.DataDir):
    def setUp(self):
        super().setUp()
        self.root = helpers.storage_tags(self, {"tags": {}, "games": {}, "declined": {}})
        self.addCleanup(tagui.FILTER.clear)

    def test_typing_filters(self):
        seen = []

        async def script(pilot):
            await pilot.press("/", "k", "e", "e", "n")
            seen.append(helpers.screen_text(pilot.app))
            await pilot.press("escape", "escape", "q")
        run(script)
        text = "\n".join(seen[0])
        self.assertIn("Keen", text)
        self.assertNotIn("Doom", text)

    def test_typing_matches_the_zip_name_of_a_scraped_title(self):
        seen = []

        async def script(pilot):
            await pilot.press("/", *"monkey1")
            seen.append("\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("escape", "escape", "q")
        run(script, games=[G("scummvm", "scummvm/monkey1.zip", "monkey1", "The Secret of Monkey Island", None, None),
                           game("dos", "Keen")])
        self.assertIn("The Secret of Monkey Island", seen[0])
        self.assertNotIn("Keen", seen[0])

    def test_query_prefills(self):
        seen = []

        async def script(pilot):
            seen.append("\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("q")
            await pilot.press("q")
        run(script, query="monkey")
        self.assertIn("Monkey Island", seen[0])
        self.assertNotIn("Doom", seen[0])

    def test_enter_returns_game(self):
        async def script(pilot):
            await pilot.press(*DOOM, "enter")
        self.assertEqual(run(script).stem, "Doom")

    def test_played_and_changed(self):
        play_library.mark("dos", "Doom", "t1")
        play_library.mark("dos", "Keen", "old")
        seen = []

        async def script(pilot):
            seen.append(helpers.screen_text(pilot.app))
            await pilot.press("q")
        run(script)
        rows = {n: next(r for r in seen[0] if n in r) for n in ("Doom", "Keen")}
        self.assertIn("✓", rows["Doom"])
        self.assertNotIn("⟳", rows["Doom"])
        self.assertIn("⟳", rows["Keen"])

    def test_blocked_shows_reason_and_enter_does_nothing(self):
        presses = []

        async def script(pilot):
            if not presses:
                await pilot.press("/", "b", "r", "o", "k", "e", "n", "enter", "enter")
                presses.append(1)
                self.assertIn("no conf", "\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("escape", "escape", "q")
        self.assertIsNone(run(script))

    def test_escape_returns_none(self):
        async def script(pilot):
            await pilot.press("escape")
        self.assertIsNone(run(script))

    def test_size_column_marks(self):
        play_library.mark("dos", "Doom", "t1")
        games = [GAMES[0], GAMES[1]._replace(size=2_500_000), GAMES[2]]
        _, screens = run_keys([("q",)], games=games)
        self.assertIn("💾", row(screens[0], "Doom"))
        self.assertIn("📦 2.5 MB", row(screens[0], "Keen"))
        self.assertIn("—", row(screens[0], "Monkey"))
        self.assertIn("Size", row(screens[0], "Name"))

    def test_reset_key_confirms_and_resets(self):
        play_library.mark("dos", "Doom", "t1")
        with mock.patch.object(ui, "confirm", return_value=True) as ask:
            _, screens = run_keys([(*DOOM, "R"), ("escape", "q")])
        ask.assert_called_once_with("Delete the local copy and saves of Doom?", default=False)
        self.assertIsNone(play_library.played("dos", "Doom"))
        self.assertIn("✓", row(screens[0], "Doom"))
        self.assertNotIn("✓", row(screens[1], "Doom"))  # reopened on the same search, no longer copied
        self.assertNotIn("💾", row(screens[1], "Doom"))

    def test_reset_reopens_on_the_same_row(self):
        play_library.mark("dos", "Keen", "t1")  # rows by name: Broken, Doom, Keen, Monkey Island
        with mock.patch.object(ui, "confirm", return_value=True):
            picked, _ = run_keys([("down", "down", "R"), ("enter",)])
        self.assertIsNone(play_library.played("dos", "Keen"))
        self.assertEqual(picked.stem, "Keen")

    def test_reset_declined_keeps(self):
        play_library.mark("dos", "Doom", "t1")
        with mock.patch.object(ui, "confirm", return_value=False):
            run_keys([(*DOOM, "R"), ("escape", "q")])
        self.assertIsNotNone(play_library.played("dos", "Doom"))

    def test_reset_not_copied_does_nothing(self):
        seen = []

        async def script(pilot):
            await pilot.press("/", "k", "e", "e", "n", "enter", "R")
            seen.append("\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("escape", "q")
        with mock.patch.object(ui, "confirm") as ask:
            run(script)
        ask.assert_not_called()
        self.assertIn("Keen isn't copied to this computer", seen[0])

    def test_filter_menu_system(self):
        _, screens = run_keys([("s",), ("enter",), ("/", "s", "c", "u", "m", "m", "enter", "enter"), ("escape",), ("q",)])
        self.assertIn("System: All", screens[1])
        self.assertIn("All systems", screens[2])
        self.assertIn("System: ScummVM", screens[3])
        self.assertIn("Monkey Island", screens[4])
        self.assertNotIn("Doom", screens[4])
        self.assertIn("system: ScummVM", screens[4])

    def test_system_choices_follow_the_other_filters(self):
        play_library.mark("dos", "Doom", "t1")
        _, screens = run_keys([("s",), ("enter",), ("escape",), ("down", "down", "enter"), ("up", "up", "enter"),
                               ("escape",), ("escape",), ("q",)])
        self.assertIn("ScummVM", screens[2])
        self.assertIn("Local only: on", screens[4])
        self.assertIn("All systems", screens[5])
        self.assertIn("DOS", screens[5])
        self.assertNotIn("ScummVM", screens[5])  # no local ScummVM game

    def test_state_keeps_the_filters_between_calls(self):
        state = {}
        run_keys([("s",), ("enter",), ("/", "s", "c", "u", "m", "m", "enter", "enter"), ("escape",), ("q",)],
                 state=state)
        _, screens = run_keys([("q",)], state=state)
        self.assertIn("system: ScummVM", screens[0])
        self.assertIn("Monkey Island", screens[0])
        self.assertNotIn("Doom", screens[0])

    def test_installed_game_gone_from_storage_is_not_changed(self):
        play_library.mark("dos", "Keen", "old")
        _, screens = run_keys([("q",)], tags={"dos/Keen.zip": None})
        self.assertIn("✓", row(screens[0], "Keen"))
        self.assertNotIn("⟳", row(screens[0], "Keen"))

    def test_reset_of_a_game_storage_lacks_drops_its_row(self):
        play_library.mark("dos", "Gone", "t1", title="Gone")
        games = [*GAMES, *play_games.local_games(GAMES)]
        with mock.patch.object(ui, "confirm", return_value=True):
            _, screens = run_keys([("/", "g", "o", "n", "e", "enter", "R"), ("escape", "q")], games=games,
                                  tags={"dos/Gone.zip": None})
        self.assertIn("Gone", row(screens[0], "💾"))
        self.assertIsNone(play_library.played("dos", "Gone"))
        self.assertNotIn("Gone", screens[1])  # reopened on the same search, the row left
        self.assertIn("0/4 shown", screens[1])

    def test_filter_menu_local_only(self):
        play_library.mark("dos", "Doom", "t1")
        _, screens = run_keys([("s",), ("down", "down", "enter"), ("escape",), ("q",)])
        self.assertIn("Local only: off", screens[1])
        self.assertIn("Local only: on", screens[2])
        self.assertIn("Doom", screens[3])
        self.assertNotIn("Keen", screens[3])
        self.assertIn("local only", screens[3])

    def test_no_match_shows_a_row_that_s_and_c_work_on(self):
        local_on = [("s",), ("down", "down", "enter"), ("escape",)]  # nothing is copied to this computer
        with mock.patch.object(play_unpack, "install") as install, mock.patch.object(play_edit, "edit") as edit:
            _, screens = run_keys([*local_on, ("enter",), ("R", "t", "i", "e", "s"), ("down", "down", "enter"),
                                   ("escape",), ("q",)])
        install.assert_not_called()
        edit.assert_not_called()
        self.assertIn("No games match · s filter · c clear", screens[3])
        self.assertNotIn("Doom", screens[3])
        self.assertIn("No games match · s filter · c clear", screens[4])  # Enter, R, t, i and e did nothing
        self.assertIn("Local only: on", screens[5])
        self.assertIn("Local only: off", screens[6])
        self.assertIn("Doom", screens[7])
        _, screens = run_keys([*local_on, ("c",), ("q",)])
        self.assertIn("No games match", screens[3])
        self.assertIn("Doom", screens[4])
        self.assertNotIn("local only", screens[4])

    def test_c_clears_the_filters(self):
        play_library.mark("dos", "Doom", "t1")
        _, screens = run_keys([("s",), ("down", "down", "enter"), ("escape",), ("c",), ("q",)])
        self.assertNotIn("Keen", screens[3])
        self.assertIn("Keen", screens[4])
        self.assertNotIn("local only", screens[4])

    def test_offline_forces_local_only(self):
        play_library.mark("dos", "Doom", "t1")
        local = play_games.local_games(None)
        with mock.patch.object(tags, "load", side_effect=AssertionError("tags read offline")):
            _, screens = run_keys([("s",), ("down", "down", "enter"), ("escape",), ("t",), ("q",)],
                                  games=local, offline=True)
        self.assertIn("storage unreachable: local games only", screens[0])
        self.assertIn("✓", row(screens[0], "Doom"))
        self.assertIn("💾", row(screens[0], "Doom"))
        self.assertIn("Local only: on", screens[2])  # Enter on it changed nothing
        self.assertIn("can't be reached", screens[2])
        self.assertIn("Doom", screens[3])

    def test_offline_t_says_tags_need_storage(self):
        play_library.mark("dos", "Doom", "t1")
        seen = []

        async def script(pilot):
            await pilot.press("t")
            seen.append("\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("q")
        with mock.patch.object(tags, "load", side_effect=AssertionError("tags read offline")):
            run(script, games=play_games.local_games(None), offline=True)
        self.assertIn("Tags need storage", seen[0])

    def test_tag_filter_hides_untagged(self):
        helpers.storage_tags(self, {"tags": {"fps": {"name": "FPS", "emoji": "🔫"}}, "declined": {},
                                    "games": {"dos/Doom.zip": {"tags": ["fps"]}}}, self.root)
        zork = G("if", "os/exo/eXoIF/eXo/eXoIF/Zork.zip", "Zork", "Zork", None, None)
        _, screens = run_keys([("q",)], games=[*GAMES, zork])
        self.assertIn("🔫", row(screens[0], "Doom"))
        self.assertIn("Zork", screens[0])
        tagui.FILTER.required.add("fps")
        _, screens = run_keys([("q",)], games=[*GAMES, zork])
        self.assertIn("Doom", screens[0])
        self.assertNotIn("Keen", screens[0])
        self.assertNotIn("Zork", screens[0])
        self.assertIn("✅ 🔫 FPS", screens[0])

    def test_filter_menu_tags(self):
        helpers.storage_tags(self, {"tags": {"fps": {"name": "FPS", "emoji": "🔫"}}, "declined": {},
                                    "games": {"dos/Doom.zip": {"tags": ["fps"]}}}, self.root)
        _, screens = run_keys([("s",), ("down", "enter"), ("enter",), ("escape",), ("escape",), ("q",)])
        self.assertIn("Tags: none", screens[1])
        self.assertIn("⬜ 🔫 FPS (1)", screens[2])  # the tag filter's own list
        self.assertIn("✅ 🔫 FPS (1)", screens[3])
        self.assertIn("Tags: ✅ 🔫 FPS", screens[4])
        self.assertIn("Doom", screens[5])
        self.assertNotIn("Keen", screens[5])

    def test_t_on_if_row_refuses(self):
        zork = G("if", "os/exo/eXoIF/eXo/eXoIF/Zork.zip", "Zork", "Zork", None, None)
        seen = []

        async def script(pilot):
            await pilot.press("t")
            seen.append("\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("q")
        with open(os.path.join(self.root, tags.KEY), encoding="utf-8") as f:
            before = f.read()
        run(script, games=[zork])
        self.assertIn("These games can't be tagged", seen[0])
        with open(os.path.join(self.root, tags.KEY), encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_preview_shows_the_scraped_picture(self):
        zork = G("if", "os/exo/eXoIF/eXo/eXoIF/Zork.zip", "Zork", "Zork", None, None)
        seen = {}

        def filter_list(title, labels, **kwargs):
            seen.update(kwargs, labels=labels)
            return None
        with mock.patch.object(play_picker.picker, "filter_list", filter_list), \
                mock.patch.object(play_picker.previews, "game_thumb", side_effect=lambda k: f"thumb:{k}") as thumb, \
                mock.patch("sync_roms.inventory.tag", return_value="t1"):
            play_picker.pick([GAMES[0], zork])
            at = seen["labels"].index("Doom")
            self.assertEqual(seen["preview"](at), "thumb:dos/Doom.zip")
            self.assertIsNone(seen["preview"](seen["labels"].index("Zork")))  # no scrapes for IF games
            self.assertIsNone(seen["preview"](len(seen["labels"])))
            self.assertEqual(seen["preview_width"], play_picker.previews.GAME_WIDTH)
            thumb.assert_called_once_with("dos/Doom.zip")
            seen.clear()
            play_picker.pick([GAMES[0]], offline=True)
            self.assertNotIn("preview", seen)

    def test_i_installs_without_launching(self):
        with mock.patch.object(play_unpack, "install", return_value=True) as install, \
                mock.patch.object(picker, "queue_note", return_value=True) as note, \
                mock.patch.object(ui, "ask") as ask:
            picked, screens = run_keys([(*DOOM, "i"), ("escape", "q")])
        self.assertIsNone(picked)
        install.assert_called_once_with(GAMES[0])
        note.assert_called_once_with("Doom is installed")
        ask.assert_not_called()  # no pause after a success
        self.assertIn("Doom", screens[1])  # reopened on the same search
        self.assertNotIn("Keen", screens[1])

    def test_i_failed_install_waits_for_enter(self):
        events = []
        with mock.patch.object(play_unpack, "install", side_effect=lambda g: events.append("install") or False), \
                mock.patch.object(ui, "ask", side_effect=lambda q: events.append(q)), \
                mock.patch.object(picker, "queue_note") as note:
            _, screens = run_keys([(*DOOM, "i"), ("escape", "q")])
        self.assertEqual(events, ["install", "Press Enter to go back to the list "])  # its messages are read first
        note.assert_not_called()
        self.assertNotIn("Keen", screens[1])  # then the list reopens on the same search

    def test_e_editor_that_cant_start_waits_for_enter(self):
        play_library.mark("dos", "Doom", "t1")
        with open(os.path.join(play_library.folder("dos", "Doom"), "play.conf"), "w", encoding="utf-8") as f:
            f.write("[autoexec]\n")
        with mock.patch.dict(os.environ, {"VISUAL": "no-such-editor"}), \
                mock.patch("subprocess.run", side_effect=FileNotFoundError("no-such-editor")), \
                mock.patch.object(ui, "warn") as warn, mock.patch.object(ui, "ask") as ask:
            run_keys([(*DOOM, "e"), ("escape", "q")])
        warn.assert_called_once_with("can't open an editor: no-such-editor")
        ask.assert_called_once_with("Press Enter to go back to the list ")

    def test_e_editor_that_runs_does_not_pause(self):
        play_library.mark("dos", "Doom", "t1")
        with open(os.path.join(play_library.folder("dos", "Doom"), "play.conf"), "w", encoding="utf-8") as f:
            f.write("[autoexec]\n")
        with mock.patch.dict(os.environ, {"VISUAL": "vim"}), mock.patch("subprocess.run") as edit_run, \
                mock.patch.object(ui, "ask") as ask:
            run_keys([(*DOOM, "e"), ("escape", "q")])
        edit_run.assert_called_once()
        ask.assert_not_called()

    def test_i_blocked_shows_reason(self):
        seen = []

        async def script(pilot):
            await pilot.press("/", "b", "r", "o", "k", "e", "n", "enter", "i")
            seen.append("\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("escape", "q")
        with mock.patch.object(play_unpack, "install") as install:
            run(script)
        install.assert_not_called()
        self.assertIn("Broken: no conf", seen[0])

    def test_i_offline_notes(self):
        play_library.mark("dos", "Doom", "t1")
        seen = []

        async def script(pilot):
            await pilot.press("i")
            seen.append("\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("q")
        with mock.patch.object(play_unpack, "install") as install:
            run(script, games=play_games.local_games(None), offline=True)
        install.assert_not_called()
        self.assertIn("Installing needs storage", seen[0])

    def test_e_opens_play_conf(self):
        play_library.mark("dos", "Doom", "t1")
        conf = os.path.join(play_library.folder("dos", "Doom"), "play.conf")
        with open(conf, "w", encoding="utf-8") as f:
            f.write("[autoexec]\n")
        with mock.patch.object(play_edit, "edit") as edit:
            picked, screens = run_keys([(*DOOM, "e"), ("escape", "q")])
        self.assertIsNone(picked)
        edit.assert_called_once_with(conf)
        self.assertNotIn("Keen", screens[1])  # reopened on the same search

    def test_e_not_installed_notes(self):
        seen = []

        async def script(pilot):
            await pilot.press("/", "k", "e", "e", "n", "enter", "e")
            seen.append("\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("escape", "q")
        with mock.patch.object(play_edit, "edit") as edit:
            run(script)
        edit.assert_not_called()
        self.assertIn("Install Keen first (i)", seen[0])

    def test_e_non_dos_notes(self):
        seen = []

        async def script(pilot):
            await pilot.press("/", "m", "o", "n", "k", "e", "y", "enter", "e")
            seen.append("\n".join(helpers.screen_text(pilot.app)))
            await pilot.press("escape", "q")
        with mock.patch.object(play_edit, "edit") as edit:
            run(script)
        edit.assert_not_called()
        self.assertIn("Monkey Island has no config to edit", seen[0])

    def test_hint_names_i_and_e(self):
        _, screens = run_keys([("q",)])
        self.assertIn("i install · e edit config", screens[0])


if __name__ == "__main__":
    unittest.main()
