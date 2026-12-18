import contextlib
import io
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import adb, android, android_n64, android_ps2, spruce_syncthing, store  # noqa: E402

PATH = "/storage/V/N64/GameData"
TARGET = android.Target("S", "Model", "V", "card")


class Apply(unittest.TestCase):
    def setUp(self):
        self.out, self.err = io.StringIO(), io.StringIO()
        quiet = contextlib.ExitStack()
        quiet.enter_context(contextlib.redirect_stdout(self.out))
        quiet.enter_context(contextlib.redirect_stderr(self.err))
        self.addCleanup(quiet.close)
        self.shells, self.failed = [], []
        self.packages = f"package:{android_n64.PACKAGE}\npackage:other"
        self.dirs, self.listing = set(), ""
        self.srv = {"id": "X", "address": "dynamic", "folders": [], "n64": "n64-gamedata"}
        for target, name, value in ((spruce_syncthing, "enabled", lambda card=None: True),
                                    (spruce_syncthing, "server", lambda: self.srv),
                                    (android_n64, "plays_n64", lambda card: True),
                                    (adb, "shell", self.shell)):
            self.enterContext(mock.patch.object(target, name, value))

    def shell(self, serial, *words, check=True):
        self.shells.append(words)
        if words[:3] == ("pm", "list", "packages"):
            return self.packages
        if words[:2] == ("sh", "-c"):
            return "y\n" if words[-1] in self.dirs else "n\n"
        if words[:2] == ("ls", "-1"):
            return self.listing
        return ""

    def run_apply(self, dry_run=False):
        return android_n64.apply("S", TARGET, dry_run, self.failed)

    def test_card_with_syncthing_off_shares_nothing(self):
        with mock.patch.object(spruce_syncthing, "enabled", lambda card=None: card != "card"):
            self.assertIsNone(self.run_apply())
        self.assertEqual(self.shells, [])

    def test_missing_folder_is_made_and_reminder_printed(self):
        self.assertEqual(self.run_apply(), PATH)
        self.assertIn(("mkdir", "-p", PATH), self.shells)
        self.assertIn("External game data location", self.out.getvalue())
        self.assertIn("/storage/V/N64", self.out.getvalue())

    def test_dry_run_makes_nothing(self):
        self.assertEqual(self.run_apply(dry_run=True), PATH)
        self.assertFalse(any(w[0] == "mkdir" for w in self.shells))

    def test_existing_folder_with_a_game_gets_no_reminder(self):
        self.dirs.add(PATH)
        self.listing = "Super Mario 64 US abc\n"
        self.assertEqual(self.run_apply(), PATH)
        self.assertFalse(any(w[0] == "mkdir" for w in self.shells))
        self.assertNotIn("External game data location", self.out.getvalue())

    def test_existing_empty_folder_gets_the_reminder(self):
        self.dirs.add(PATH)
        self.assertEqual(self.run_apply(), PATH)
        self.assertIn("External game data location", self.out.getvalue())

    def test_not_installed_shares_nothing(self):
        self.packages = "package:other"
        self.assertIsNone(self.run_apply())
        self.assertIn("M64Plus FZ isn't installed", self.out.getvalue())
        self.assertEqual(self.failed, [])

    def test_skipped_without_n64_id_or_n64_device(self):
        self.srv = {**self.srv, "n64": None}
        self.assertIsNone(self.run_apply())
        self.srv = {**self.srv, "n64": "n64-gamedata"}
        with mock.patch.object(android_n64, "plays_n64", lambda card: False):
            self.assertIsNone(self.run_apply())
        self.assertEqual(self.shells, [])

    def test_adb_error_fails(self):
        with mock.patch.object(adb, "shell", side_effect=adb.AdbError("gone")):
            self.assertIsNone(self.run_apply())
        self.assertEqual(self.failed, ["M64Plus FZ"])


class Paths(unittest.TestCase):
    def test_gamedata_comes_from_syncthing_json(self):
        self.assertEqual(android_n64.gamedata("V"), PATH)

    def test_plays_n64_asks_ps2_module(self):
        with mock.patch.object(android_ps2, "plays", lambda card, system: (card, system) == ("c", "n64")):
            self.assertTrue(android_n64.plays_n64("c"))


class Plays(unittest.TestCase):
    def test_full_card(self):
        with mock.patch.object(store, "load_cards", lambda: {"c": {"device": "full"}}):
            self.assertTrue(android_ps2.plays("c", "n64"))

    def test_unknown_card(self):
        with mock.patch.object(store, "load_cards", lambda: {}):
            self.assertFalse(android_ps2.plays("nope", "n64"))


if __name__ == "__main__":
    unittest.main()
