import contextlib
import io
import ntpath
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
            self.assertEqual(store.card_folder("SD"), os.path.join("/Volumes", "SD"))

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
            run_media = os.path.join("/run/media", "me", "SD")
            with mock.patch.object(os.path, "isdir", lambda p: p == run_media):
                self.assertEqual(store.card_folder("SD"), run_media)
            with mock.patch.object(os.path, "isdir", return_value=False):
                self.assertEqual(store.card_folder("SD"), os.path.join("/media", "me", "SD"))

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
        folder = os.path.join("/x", "SPRUCE")
        with mock.patch.object(store, "card_folder", return_value=folder):
            self.assertEqual(settings_apply._mounted("SPRUCE"), (folder, "SPRUCE"))
            args = mock.Mock(card="SPRUCE")
            with mock.patch.object(store, "load_cards", return_value={"SPRUCE": {}}), \
                    mock.patch.object(saves, "_saved_setup", return_value=(None, "spruce")), \
                    mock.patch.object(store, "load_catalog", return_value={}), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit):
                    saves.card_setup(args)
            self.assertIn("No folder " + folder, err.getvalue())
            with mock.patch.object(store, "saved_card", return_value={"layout": "spruce"}), \
                    mock.patch.object(commands, "IMPORTERS", {"spruce": lambda b: None}), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit):
                    commands.import_settings("SPRUCE")
            self.assertIn("No folder " + folder, err.getvalue())


class CardName(unittest.TestCase):
    def test_basename_everywhere_else(self):
        self.assertEqual(store.card_name(os.path.join("/Volumes", "SPRUCE")), "SPRUCE")

    def test_windows_drive_root_uses_label_then_root(self):
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(store.os.path, "basename", ntpath.basename):
            with mock.patch.object(winvol, "label", return_value="SPRUCE") as label:
                self.assertEqual(store.card_name("E:\\"), "SPRUCE")
                label.assert_called_once_with("E")
            with mock.patch.object(winvol, "label", return_value=None):
                self.assertEqual(store.card_name("E:\\"), "E:\\")
            self.assertEqual(store.card_name("E:\\Roms"), "Roms")

    def test_windows_hint_asks_for_the_drive(self):
        with mock.patch.object(sys, "platform", "win32"):
            self.assertIn("no drive labelled 'SD'", store.no_folder_message("SD", "SD", "`x "))
            self.assertIn("E:\\", store.no_folder_message("SD", "SD"))


if __name__ == "__main__":
    unittest.main()
