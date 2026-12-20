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
from sync_roms import adb, android, android_ps2, android_save_folders, spruce_syncthing  # noqa: E402

TARGET = android.Target("S", "Model", "V", "card")
KEYS = ("psp-saves", "psp-states", "3ds-saves", "3ds-states", "nds")


class Apply(unittest.TestCase):
    def setUp(self):
        self.out, self.err = io.StringIO(), io.StringIO()
        quiet = contextlib.ExitStack()
        quiet.enter_context(contextlib.redirect_stdout(self.out))
        quiet.enter_context(contextlib.redirect_stderr(self.err))
        self.addCleanup(quiet.close)
        self.shells, self.failed, self.dirs = [], [], set()
        self.packages = ("package:org.ppsspp.ppssppgold\npackage:org.azahar_emu.azahar\n"
                         "package:me.magnum.melondualds")
        self.srv = {"id": "X", "address": "dynamic", "folders": [], **{k: f"{k}-id" for k in KEYS}}
        for target, name, value in ((spruce_syncthing, "enabled", lambda card=None: True),
                                    (spruce_syncthing, "server", lambda: self.srv),
                                    (android_ps2, "plays", lambda card, system: True),
                                    (adb, "shell", self.shell)):
            self.enterContext(mock.patch.object(target, name, value))

    def shell(self, serial, *words, check=True):
        self.shells.append(words)
        if words[:3] == ("pm", "list", "packages"):
            return self.packages
        if words[:2] == ("sh", "-c"):
            return "y\n" if words[-1] in self.dirs else "n\n"
        return ""

    def run_apply(self, dry_run=False):
        return android_save_folders.apply("S", TARGET, dry_run, self.failed)

    def test_all_installed_shares_every_folder_and_makes_missing_ones(self):
        self.assertEqual(self.run_apply(), {
            "psp-saves": "/storage/V/PSP/SAVEDATA", "psp-states": "/storage/V/PSP/PPSSPP_STATE",
            "3ds-saves": "/storage/V/3DS/sdmc/Nintendo 3DS", "3ds-states": "/storage/V/3DS/states", "nds": "/storage/V/NDS"})
        self.assertIn(("mkdir", "-p", "/storage/V/3DS/sdmc/Nintendo 3DS"), self.shells)

    def test_existing_folder_is_not_made(self):
        self.dirs.add("/storage/V/NDS")
        self.run_apply()
        self.assertNotIn(("mkdir", "-p", "/storage/V/NDS"), self.shells)

    def test_dry_run_makes_nothing(self):
        self.assertEqual(len(self.run_apply(dry_run=True)), 5)
        self.assertFalse(any(w[0] == "mkdir" for w in self.shells))

    def test_free_ppsspp_counts_and_both_count_once(self):
        self.packages = "package:org.ppsspp.ppsspp\npackage:org.ppsspp.ppssppgold"
        self.assertEqual(set(self.run_apply()), {"psp-saves", "psp-states"})

    def test_missing_emulator_is_a_note_not_a_failure(self):
        self.packages = "package:org.ppsspp.ppssppgold"
        self.assertEqual(set(self.run_apply()), {"psp-saves", "psp-states"})
        self.assertIn("Azahar isn't installed", self.out.getvalue())
        self.assertIn("WatermelonDS isn't installed", self.out.getvalue())
        self.assertEqual(self.failed, [])

    def test_only_keys_with_an_id(self):
        self.srv = {**self.srv, "psp-states": None, "3ds-saves": None, "3ds-states": None}
        self.assertEqual(set(self.run_apply()), {"psp-saves", "nds"})

    def test_device_that_doesnt_play_or_syncthing_off_gets_nothing(self):
        with mock.patch.object(android_ps2, "plays", lambda card, system: system == "nds"):
            self.assertEqual(set(self.run_apply()), {"nds"})
        self.shells.clear()
        with mock.patch.object(spruce_syncthing, "enabled", lambda card=None: False):
            self.assertEqual(self.run_apply(), {})
        self.assertEqual(self.shells, [])

    def test_3ds_plays_on_n3ds_only_device(self):
        with mock.patch.object(android_ps2, "plays", lambda card, system: system == "n3ds"):
            self.assertEqual(set(self.run_apply()), {"3ds-saves", "3ds-states"})

    def test_adb_error_fails_that_emulator(self):
        with mock.patch.object(adb, "shell", side_effect=adb.AdbError("gone")):
            self.assertEqual(self.run_apply(), {})
        self.assertEqual(self.failed, ["PSP, 3DS and NDS saves"])


class Paths(unittest.TestCase):
    def test_path_comes_from_syncthing_json(self):
        self.assertEqual(android_save_folders.path("V", "nds"), "/storage/V/NDS")


if __name__ == "__main__":
    unittest.main()
