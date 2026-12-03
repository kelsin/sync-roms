import argparse
import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from unittest import mock  # noqa: E402
from sync_roms import play_tools  # noqa: E402


class PlayToolsTest(unittest.TestCase):
    def test_find_uses_path(self):
        with mock.patch("shutil.which", return_value="/x/mame"):
            self.assertEqual(play_tools.find("mame"), "/x/mame")

    def test_find_darwin_bundle(self):
        with mock.patch("shutil.which", return_value=None), \
                mock.patch("os.path.isfile", return_value=True):
            self.assertEqual(play_tools.find("dosbox", "darwin"),
                             "/Applications/DOSBox Staging.app/Contents/MacOS/dosbox")

    def test_find_windows_program_files(self):
        seen = []

        def isfile(path):
            seen.append(path)
            return False

        with mock.patch("shutil.which", return_value=None), \
                mock.patch("os.path.isfile", isfile), \
                mock.patch.dict(os.environ, {"ProgramFiles": "C:\\PF"}):
            self.assertIsNone(play_tools.find("scummvm", "win32"))
        self.assertTrue(any("C:\\PF" in p or "PF" in p for p in seen))

    def test_find_missing(self):
        with mock.patch("shutil.which", return_value=None), \
                mock.patch("os.path.isfile", return_value=False):
            self.assertIsNone(play_tools.find("gargoyle", "darwin"))

    def test_hints(self):
        self.assertIn("winget install MAMEdev.MAME", play_tools.hint("mame", "win32"))
        self.assertIn("brew install --cask dosbox-staging", play_tools.hint("dosbox", "darwin"))

    def test_every_system_has_tool_and_hints(self):
        for system in play_tools.SYSTEMS:
            tool = play_tools.TOOL_OF[system]
            for plat in ("darwin", "win32"):
                self.assertTrue(play_tools.hint(tool, plat))

    def test_check_command(self):
        out = io.StringIO()
        with mock.patch.object(play_tools, "find", return_value=None), \
                contextlib.redirect_stdout(out):
            code = play_tools.check_command(argparse.Namespace())
        self.assertEqual(code, 1)
        for tool in set(play_tools.TOOL_OF.values()):
            self.assertIn(play_tools.hint(tool), out.getvalue())
        out = io.StringIO()
        with mock.patch.object(play_tools, "find", return_value="/p"), \
                contextlib.redirect_stdout(out):
            self.assertEqual(play_tools.check_command(argparse.Namespace()), 0)
        self.assertIn("ok /p", out.getvalue())


if __name__ == "__main__":
    unittest.main()
