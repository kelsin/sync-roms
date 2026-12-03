import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import play_edit, ui  # noqa: E402


class EditorCommandTest(unittest.TestCase):
    def test_visual_wins(self):
        with mock.patch.dict(os.environ, {"VISUAL": "code -w", "EDITOR": "vim"}):
            self.assertEqual(play_edit.editor_command("/p.conf"), ["code", "-w", "/p.conf"])

    def test_editor_then_system(self):
        with mock.patch.dict(os.environ, {"EDITOR": "vim"}, clear=True):
            self.assertEqual(play_edit.editor_command("/p"), ["vim", "/p"])
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("sys.platform", "darwin"):
            self.assertEqual(play_edit.editor_command("/p"), ["open", "-t", "/p"])
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("sys.platform", "win32"):
            self.assertEqual(play_edit.editor_command("/p"), ["notepad", "/p"])
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("sys.platform", "linux"):
            self.assertEqual(play_edit.editor_command("/p"), ["xdg-open", "/p"])

    def test_empty_visual_is_unset(self):
        with mock.patch.dict(os.environ, {"VISUAL": "", "EDITOR": "nano"}, clear=True):
            self.assertEqual(play_edit.editor_command("/p"), ["nano", "/p"])


class EditTest(unittest.TestCase):
    def test_runs_the_editor(self):
        with mock.patch.dict(os.environ, {"VISUAL": "vim"}), mock.patch("subprocess.run") as run:
            self.assertTrue(play_edit.edit("/p.conf"))
        run.assert_called_once_with(["vim", "/p.conf"])

    def test_missing_editor_warns(self):
        with mock.patch.dict(os.environ, {"VISUAL": "no-such-editor"}), \
                mock.patch("subprocess.run", side_effect=FileNotFoundError("no-such-editor")), \
                mock.patch.object(ui, "warn") as warn:
            self.assertFalse(play_edit.edit("/p.conf"))
        warn.assert_called_once_with("can't open an editor: no-such-editor")


if __name__ == "__main__":
    unittest.main()
