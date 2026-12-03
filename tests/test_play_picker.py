import asyncio
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import picker, play_games, play_library, play_picker  # noqa: E402

G = play_games.Game


def game(system, stem, blocked=None):
    return G(system, f"{system}/{stem}.zip", stem, stem, None, blocked)


GAMES = [game("dos", "Doom"), game("dos", "Keen"), game("scummvm", "Monkey Island"), game("dos", "Broken", "no conf")]


def run(script, games=GAMES, query="", tags=None):
    def runner(app, **_):
        async def drive():
            async with app.run_test(size=(100, 24)) as pilot:
                await script(pilot)
            return app.return_value
        return asyncio.run(drive())
    with mock.patch("sync_roms.inventory.tag", side_effect=lambda k: (tags or {}).get(k, "t1")), \
            mock.patch.object(picker._app_class(), "run", runner):
        return play_picker.pick(games, query)


class PlayPickerTest(helpers.DataDir):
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
            await pilot.press("enter")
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

    def test_system_filter_cycles(self):
        seen = []

        async def script(pilot):
            if not seen:
                await pilot.press("s")  # the list returns the hotkey; pick reopens it
                seen.append(1)
            else:
                seen.append("\n".join(helpers.screen_text(pilot.app)))
                await pilot.press("q")
        run(script)
        self.assertIn("Doom", seen[1])
        self.assertNotIn("Monkey", seen[1])


if __name__ == "__main__":
    unittest.main()
