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
from sync_roms import play, play_games, play_library  # noqa: E402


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

    def patches(self, games, tool="/bin/emu", ensure=True):
        self.listing = mock.patch.object(play_games, "listing", return_value=games).start()
        mock.patch.object(play_games, "probe", side_effect=lambda g: g).start()
        mock.patch.object(play.play_tools, "find", return_value=tool).start()
        self.ensure = mock.patch.object(play.play_unpack, "ensure", return_value=ensure).start()
        self.prepare = mock.patch.object(play.play_launch, "prepare", return_value=["emu"]).start()
        self.run_ = mock.patch.object(play.play_launch, "run", return_value=0).start()
        self.addCleanup(mock.patch.stopall)

    def test_missing_tool_skips_ensure(self):
        self.patches([game("Doom")], tool=None)
        code, out = self.run_play(args(query="doom"))
        self.assertEqual(code, 1)
        self.assertIn("brew", out)
        self.ensure.assert_not_called()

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
        self.ensure.assert_not_called()

    def test_ensure_failure(self):
        self.patches([game("Doom")], ensure=False)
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

    def test_check_missing_tool(self):
        with mock.patch.object(play.play_tools, "find", return_value=None):
            code, out = self.run_play(args("check"))
        self.assertEqual(code, 1)
        self.assertIn("Local library", out)


if __name__ == "__main__":
    unittest.main()
