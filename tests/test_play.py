import argparse
import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from unittest import mock  # noqa: E402
from sync_roms import play, play_games, play_library, play_tools, ui  # noqa: E402


def game(title, system="dos", blocked=None):
    return play_games.Game(system, f"{system}/{title}.zip", title, title, None, blocked)


def args(action=None, system=None, query=None, yes=False):
    return argparse.Namespace(action=action, system=system, query=query, yes=yes)


class PlayTest(helpers.StorageDir):
    def run_play(self, a, tty=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                mock.patch("sys.stdin.isatty", return_value=tty):
            return play.play_command(a), out.getvalue()

    def patches(self, games, tool="/bin/emu", install=True):
        self.listing = mock.patch.object(play_games, "listing", return_value=games).start()
        mock.patch.object(play_games, "probe", side_effect=lambda g: g).start()
        mock.patch.object(play.play_tools, "find", return_value=tool).start()
        self.install = mock.patch.object(play.play_unpack, "install", return_value=install).start()
        self.prepare = mock.patch.object(play.play_launch, "prepare", return_value=["emu"]).start()
        self.run_ = mock.patch.object(play.play_launch, "run", return_value=0).start()
        self.addCleanup(mock.patch.stopall)

    def test_missing_tool_skips_install(self):
        self.patches([game("Doom")], tool=None)
        code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 1)
        self.assertIn(play_tools.hint("dosbox"), out)  # brew on macOS, winget on Windows
        self.install.assert_not_called()

    def test_play_twice(self):
        self.patches([game("Doom")])
        self.assertEqual(self.run_play(args(query="doom"))[0], 0)
        self.assertEqual(self.run_play(args(query="doom"))[0], 0)
        self.assertEqual(self.run_.call_count, 2)
        self.assertEqual(play_library.played("dos", "Doom")["count"], 2)

    def test_exit_code_passed_on(self):
        self.patches([game("Doom")])
        self.run_.return_value = 7
        self.assertEqual(self.run_play(args(query="doom"))[0], 7)

    def test_several_without_terminal(self):
        self.patches([game("Doom"), game("Doom II"), game("Doom 3")])
        code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 2)
        for t in ("Doom II", "Doom 3"):
            self.assertIn(t, out)
        self.run_.assert_not_called()

    def test_several_with_terminal_uses_picker(self):
        self.patches([game("Doom"), game("Doom II")])
        picker = mock.Mock()
        picker.pick.return_value = game("Doom II")
        with mock.patch.dict(sys.modules, {"sync_roms.play_picker": picker}), \
                mock.patch("sync_roms.play_picker", picker, create=True):
            code, _ = self.run_play(args(query="doom"), tty=True)
        self.assertEqual(code, 0)
        picker.pick.assert_called_once()
        self.assertEqual(self.prepare.call_args[0][0].title, "Doom II")

    def test_no_match(self):
        self.patches([game("Doom")])
        code, out = self.run_play(args(query="zzz"))
        self.assertEqual(code, 2)
        self.assertIn("No games", out)

    def test_blocked(self):
        self.patches([game("Win", "windows3x", blocked="needs Windows")])
        code, out = self.run_play(args(query="win"))
        self.assertEqual(code, 1)
        self.assertIn("needs Windows", out)
        self.install.assert_not_called()

    def test_install_failure(self):
        self.patches([game("Doom")], install=False)
        self.assertEqual(self.run_play(args(query="doom"))[0], 1)
        self.run_.assert_not_called()

    def test_prepare_missing(self):
        self.patches([game("Doom")])
        self.prepare.side_effect = FileNotFoundError("no conf")
        code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 1)
        self.assertIn("no conf", out)

    def test_reset_declined_and_yes(self):
        self.patches([game("Doom")])
        play_library.mark("dos", "Doom", "t")
        with mock.patch("sync_roms.ui.confirm", return_value=False):
            self.assertEqual(self.run_play(args("reset", "dos", "doom"))[0], 0)
        self.assertIsNotNone(play_library.played("dos", "Doom"))
        self.assertEqual(self.run_play(args("reset", "dos", "doom", yes=True))[0], 0)
        self.assertIsNone(play_library.played("dos", "Doom"))

    def test_signal_exit_code(self):
        self.patches([game("Doom")])
        self.run_.return_value = -9
        self.assertEqual(self.run_play(args(query="doom"))[0], 137)

    def test_many_matches_truncated(self):
        self.patches([game(f"Doom {i:03d}") for i in range(100)])
        code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 2)
        self.assertIn("Doom 029", out)
        self.assertNotIn("Doom 030", out)
        self.assertIn("and 70 more; narrow the query", out)

    def test_reset_works_from_local_library_when_storage_lacks_it(self):
        self.patches([])
        play_library.mark("dos", "Gone Game", "t")
        self.assertEqual(self.run_play(args("reset", "dos", "gone", yes=True))[0], 0)
        self.assertIsNone(play_library.played("dos", "Gone Game"))

    def test_reset_works_offline(self):
        self.patches([])
        self.listing.side_effect = OSError("offline")
        play_library.mark("dos", "Doom", "t")
        self.assertEqual(self.run_play(args("reset", "dos", "doom", yes=True))[0], 0)
        self.assertIsNone(play_library.played("dos", "Doom"))

    def test_offline_plays_local_game(self):
        self.patches([])
        self.listing.side_effect = FileNotFoundError("offline")
        mock.patch.object(play_games, "reachable", return_value=False).start()
        play_library.mark("dos", "Doom", "t", title="Doom")
        code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 0)
        self.run_.assert_called_once()
        self.assertIn("local games only", out)

    def test_offline_no_local_match(self):
        self.patches([])
        mock.patch.object(play_games, "reachable", return_value=False).start()
        code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 2)
        self.assertIn("No games match", out)

    def test_offline_no_local_match_at_terminal_says_why(self):
        self.patches([])
        mock.patch.object(play_games, "reachable", return_value=False).start()
        mock.patch.object(play.s3, "root_problem", return_value="The storage folder /nas is gone").start()
        code, out = self.run_play(args(query="doom"), tty=True)
        self.assertEqual(code, 2)
        self.assertIn("can't reach storage (The storage folder /nas is gone): local games only", out)
        self.assertIn("No games match 'doom'", out)

    def test_listing_error_falls_back_to_local_games(self):
        self.patches([])
        self.listing.side_effect = OSError("connection refused")
        mock.patch.object(play_games, "reachable", return_value=True).start()
        play_library.mark("dos", "Doom", "t", title="Doom")
        code, out = self.run_play(args(query="doom"), tty=True)
        self.assertEqual(code, 0)
        self.assertEqual(self.prepare.call_args[0][0].stem, "Doom")
        self.assertIn("can't reach storage (connection refused): local games only", out)

    def test_offline_picker_does_not_warn_again(self):
        self.patches([])
        mock.patch.object(play_games, "reachable", return_value=False).start()
        play_library.mark("dos", "Doom", "t", title="Doom")
        play_library.mark("dos", "Doom II", "t", title="Doom II")
        picker = mock.Mock()
        picker.pick.return_value = None
        with mock.patch.dict(sys.modules, {"sync_roms.play_picker": picker}), \
                mock.patch("sync_roms.play_picker", picker, create=True):
            code, out = self.run_play(args(query="doom"), tty=True)
        self.assertEqual(code, 0)
        self.assertTrue(picker.pick.call_args.kwargs["offline"])
        self.assertNotIn("can't reach storage", out)  # the picker's filter line says so

    def test_online_adds_local_games_storage_lacks(self):
        self.patches([game("Doom II")])
        play_library.mark("dos", "Doom", "t", title="Doom")
        code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 2)
        self.assertIn("2 games match", out)

    def test_reset_no_match_lists_nothing(self):
        self.patches([game("Doom")])
        code, out = self.run_play(args("reset", "dos", "zzz"))
        self.assertEqual(code, 2)
        self.assertIn("0 unpacked games match", out)

    def test_blocked_after_probe_returns_to_picker(self):
        a, b = game("Doom"), game("Doom II")
        self.patches([a, b])
        self.probe = mock.patch.object(play_games, "probe", side_effect=lambda g: g._replace(
            blocked="needs a retro-computer emulator") if g.title == "Doom" else g).start()
        picker = mock.Mock()
        picker.pick.side_effect = [a, b]
        with mock.patch.dict(sys.modules, {"sync_roms.play_picker": picker}), \
                mock.patch("sync_roms.play_picker", picker, create=True), mock.patch.object(ui, "ask") as ask:
            code, out = self.run_play(args(query="doom"), tty=True)
        self.assertEqual(code, 0)
        self.assertEqual(picker.pick.call_count, 2)
        ask.assert_called_once_with(play.BACK_TO_LIST)
        self.assertIn("needs a retro-computer emulator", out)
        self.assertEqual(self.prepare.call_args[0][0].title, "Doom II")

    def test_install_failure_returns_to_picker(self):
        a, b = game("Doom"), game("Doom II")
        self.patches([a, b])
        self.install.side_effect = [False, True]
        events = []
        picker = mock.Mock()
        picker.pick.side_effect = lambda *_, **__: events.append("pick") or [a, b][events.count("pick") - 1]
        with mock.patch.dict(sys.modules, {"sync_roms.play_picker": picker}), \
                mock.patch("sync_roms.play_picker", picker, create=True), \
                mock.patch.object(ui, "ask", side_effect=lambda q: events.append(q)):
            code, _ = self.run_play(args(query="doom"), tty=True)
        self.assertEqual(code, 0)
        self.assertEqual(events, ["pick", "Press Enter to go back to the list ", "pick"])  # paused before reopening
        first, second = picker.pick.call_args_list
        self.assertIs(first.kwargs["state"], second.kwargs["state"])  # reopened with its filters and place

    def test_failure_without_picker_does_not_pause(self):
        self.patches([game("Doom")], install=False)
        with mock.patch.object(ui, "ask") as ask:
            self.assertEqual(self.run_play(args(query="doom"), tty=True)[0], 1)
        ask.assert_not_called()

    def test_os_error_on_run_and_mark(self):
        self.patches([game("Doom")])
        self.run_.side_effect = OSError("no exec")
        code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 1)
        self.assertIn("no exec", out)
        self.run_.side_effect = None
        with mock.patch.object(play_library, "mark", side_effect=OSError("disk full")):
            code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 1)
        self.assertIn("disk full", out)

    def test_mark_records_title(self):
        self.patches([play_games.Game("dos", "dos/doom.zip", "doom", "Doom", None, None)])
        self.assertEqual(self.run_play(args(query="doom"))[0], 0)
        self.assertEqual(play_library.played("dos", "doom")["title"], "Doom")

    def test_check_missing_tool(self):
        with mock.patch.object(play.play_tools, "find", return_value=None):
            code, out = self.run_play(args("check"))
        self.assertEqual(code, 1)
        self.assertIn("Local library", out)


if __name__ == "__main__":
    unittest.main()
