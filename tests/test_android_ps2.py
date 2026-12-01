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
from sync_roms import adb, android, android_ps2, spruce_syncthing, store  # noqa: E402

MEM = "/storage/V/PS2/memcards"
TARGET = android.Target("S", "Model", "V", "card")


class Apply(unittest.TestCase):
    def setUp(self):
        self.out, self.err = io.StringIO(), io.StringIO()
        quiet = contextlib.ExitStack()
        quiet.enter_context(contextlib.redirect_stdout(self.out))
        quiet.enter_context(contextlib.redirect_stderr(self.err))
        self.addCleanup(quiet.close)
        self.shells, self.failed = [], []
        self.packages = f"package:{android_ps2.PACKAGE}\npackage:other"
        self.dirs, self.files, self.listing = set(), set(), "memcards\n"
        self.srv = {"id": "X", "address": "dynamic", "folders": [], "ps2": "ps2-memcards"}
        for target, name, value in ((spruce_syncthing, "enabled", lambda: True),
                                    (spruce_syncthing, "server", lambda: self.srv),
                                    (android_ps2, "plays_ps2", lambda card: True),
                                    (adb, "shell", self.shell)):
            self.enterContext(mock.patch.object(target, name, value))

    def shell(self, serial, *words, check=True):
        self.shells.append(words)
        if words[:3] == ("pm", "list", "packages"):
            return self.packages
        if words[:3] == ("dumpsys", "deviceidle", "whitelist"):
            return ""
        if words[:2] == ("getprop", "ro.build.version.sdk"):
            return "30\n"
        if words[:2] == ("appops", "get"):
            return "MANAGE_EXTERNAL_STORAGE: default"
        if words[:2] == ("sh", "-c"):
            path = words[-1]
            found = self.dirs if "test -d" in words[2] else self.files
            return "y\n" if path in found else "n\n"
        if words[0] == "ls" and words[-1] == "/storage/V/PS2":
            return self.listing
        return ""

    def run_apply(self, dry_run=False):
        return android_ps2.apply("S", TARGET, dry_run, self.failed)

    def test_creates_the_folder_card_and_returns_the_path(self):
        self.assertEqual(self.run_apply(), MEM)
        self.assertIn(("mkdir", "-p", MEM + "/mcd001.ps2"), self.shells)
        self.assertIn(("appops", "set", "com.armsx2", "MANAGE_EXTERNAL_STORAGE", "allow"), self.shells)
        self.assertFalse(any(w[:3] == ("dumpsys", "deviceidle", "whitelist") and len(w) > 3 for w in self.shells))

    def test_existing_folder_card_left(self):
        self.dirs.add(MEM + "/mcd001.ps2")
        self.assertEqual(self.run_apply(), MEM)
        self.assertFalse(any(w[0] == "mkdir" for w in self.shells))

    def test_file_card_warns_writes_nothing_shares_nothing(self):
        self.files.add(MEM + "/mcd001.ps2")
        self.assertIsNone(self.run_apply())
        self.assertIn("is a file card", self.err.getvalue())
        self.assertFalse(any(w[0] == "mkdir" for w in self.shells))

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.run_apply(dry_run=True), MEM)
        self.assertFalse(any(w[0] == "mkdir" or w[:2] == ("appops", "set") for w in self.shells))

    def test_not_installed_without_terminal_shares_nothing(self):
        self.packages = "package:other"
        with mock.patch.object(android_ps2.android, "wait_for", lambda what, check: False):
            self.assertIsNone(self.run_apply())
        self.assertIn("ARMSX2 isn't installed", self.out.getvalue())
        self.assertEqual(self.failed, [])

    def test_skipped_without_ps2_id_or_ps2_device(self):
        self.srv = {**self.srv, "ps2": None}
        self.assertIsNone(self.run_apply())
        self.srv = {**self.srv, "ps2": "ps2-memcards"}
        with mock.patch.object(android_ps2, "plays_ps2", lambda card: False):
            self.assertIsNone(self.run_apply())
        self.assertEqual(self.shells, [])

    def test_reminder_only_while_ps2_holds_just_memcards(self):
        self.listing = "memcards\n"
        self.run_apply()
        self.assertIn("set the data folder to Custom → /storage/V/PS2", self.out.getvalue())
        self.assertIn("not a file card named mcd001.ps2", self.out.getvalue())
        self.assertIn("mcd002.ps2", self.out.getvalue())
        self.out.truncate(0)
        self.out.seek(0)
        self.listing = "memcards\nsstates\n"
        self.run_apply()
        self.assertNotIn("set the data folder", self.out.getvalue())

    def test_adb_error_fails(self):
        with mock.patch.object(adb, "shell", side_effect=adb.AdbError("gone")):
            self.assertIsNone(self.run_apply())
        self.assertEqual(self.failed, ["ARMSX2"])


class Memcards(unittest.TestCase):
    def test_path_comes_from_syncthing_json(self):
        data = {"android": {"folders": {"ps2": {"path": "Games/PS2/cards"}}}}
        with mock.patch.object(spruce_syncthing, "data", lambda: data):
            self.assertEqual(android_ps2.memcards("V"), "/storage/V/Games/PS2/cards")
            self.assertEqual(android_ps2.ps2_root("V"), "/storage/V/Games/PS2")


class PlaysPs2(unittest.TestCase):
    def cards(self, device):
        return mock.patch.object(store, "load_cards", lambda: {"c": {"device": device}})

    def test_device_with_ps2(self):
        with self.cards("anbernic-rg-cube"):
            self.assertTrue(android_ps2.plays_ps2("c"))

    def test_device_without_ps2(self):
        devices = store.load_catalog()["devices"]
        other = next(d["id"] for d in devices if "ps2" not in d["systems"])
        with self.cards(other):
            self.assertFalse(android_ps2.plays_ps2("c"))

    def test_full_card(self):
        with self.cards("full"):
            self.assertTrue(android_ps2.plays_ps2("c"))

    def test_unknown_card(self):
        with mock.patch.object(store, "load_cards", lambda: {}):
            self.assertFalse(android_ps2.plays_ps2("nope"))


if __name__ == "__main__":
    unittest.main()
