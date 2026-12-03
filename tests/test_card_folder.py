import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import commands, saves, settings_apply, store, winvol  # noqa: E402


class CardFolder(unittest.TestCase):
    def test_macos(self):
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertEqual(store.card_folder("SD"), "/Volumes/SD")

    def test_windows_single_none_many(self):
        with mock.patch.object(sys, "platform", "win32"):
            with mock.patch.object(winvol, "folder_for_label", return_value=["E:\\"]):
                self.assertEqual(store.card_folder("SD"), "E:\\")
            with mock.patch.object(winvol, "folder_for_label", return_value=[]):
                self.assertEqual(store.card_folder("SD"), "SD")
            with mock.patch.object(winvol, "folder_for_label", return_value=["E:\\", "F:\\"]), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as cm:
                    store.card_folder("SD")
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("E:\\", err.getvalue())
        self.assertIn("F:\\", err.getvalue())

    def test_linux_prefers_existing(self):
        with mock.patch.object(sys, "platform", "linux"), mock.patch("getpass.getuser", return_value="me"):
            with mock.patch.object(os.path, "isdir", lambda p: p == "/run/media/me/SD"):
                self.assertEqual(store.card_folder("SD"), "/run/media/me/SD")
            with mock.patch.object(os.path, "isdir", return_value=False):
                self.assertEqual(store.card_folder("SD"), "/media/me/SD")

    def test_drive_root_keeps_card_name(self):
        with mock.patch.object(store, "card_folder", return_value="E:\\"):
            self.assertEqual(settings_apply._mounted("SD"), ("E:\\", "SD"))
            args = mock.Mock(card="SD")
            with mock.patch.object(store, "load_cards", return_value={"SD": {}}), \
                    mock.patch.object(saves, "_saved_setup", return_value=(None, "spruce")), \
                    mock.patch.object(store, "load_catalog", return_value={}), \
                    mock.patch.object(os.path, "isdir", lambda p: p == "E:\\"):
                self.assertEqual(saves.card_setup(args)[:2], ("E:\\", "SD"))

    def test_callers_use_it(self):
        with mock.patch.object(store, "card_folder", return_value="/x/SPRUCE"):
            self.assertEqual(settings_apply._mounted("SPRUCE"), ("/x/SPRUCE", "SPRUCE"))
            args = mock.Mock(card="SPRUCE")
            with mock.patch.object(store, "load_cards", return_value={"SPRUCE": {}}), \
                    mock.patch.object(saves, "_saved_setup", return_value=(None, "spruce")), \
                    mock.patch.object(store, "load_catalog", return_value={}), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit):
                    saves.card_setup(args)
            self.assertIn("No folder /x/SPRUCE", err.getvalue())
            with mock.patch.object(store, "saved_card", return_value={"layout": "spruce"}), \
                    mock.patch.object(commands, "IMPORTERS", {"spruce": lambda b: None}), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit):
                    commands.import_settings("SPRUCE")
            self.assertIn("No folder /x/SPRUCE", err.getvalue())


if __name__ == "__main__":
    unittest.main()
