import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from helpers import touch  # noqa: E402
from sync_roms import cli  # noqa: E402
from sync_roms import android, downloads, picker, store  # noqa: E402


def repo(name):
    return store.repo_json(os.path.splitext(name)[0])


LAYOUTS = {"esde": {"label": "ES-DE"}, "knulli": {"label": "Knulli"}, "muos": {"label": "muOS"}}
DEVICES = [{"id": "a", "firmwares": ["knulli", "muos"]}, {"id": "b", "firmwares": ["esde"]}]


class ShippedDataTest(unittest.TestCase):
    def test_every_device_firmware_is_a_layout(self):
        layouts = repo("layouts.json")
        for d in repo("devices.json"):
            self.assertTrue(d["firmwares"], d["id"])
            self.assertNotIn("layout", d)
            for fw in d["firmwares"]:
                self.assertIn(fw, layouts, d["id"])

    def test_every_system_has_a_folder_entry_for_every_layout(self):
        layouts = repo("layouts.json")
        for s in repo("systems.json"):
            self.assertEqual(set(s["folders"]), set(layouts), s["bucket"])

    def test_muos_bios_dir_is_nested(self):
        self.assertEqual(repo("layouts.json")["muos"]["bios_dir"], "MUOS/bios")


class SetupTest(unittest.TestCase):
    def test_device_layouts_keep_the_devices_order(self):
        self.assertEqual(list(picker.device_layouts(DEVICES[0], LAYOUTS)), ["knulli", "muos"])

    def test_saved_setup_resolves_a_current_card(self):
        saved = {"device": "a", "layout": "muos", "android_media": "never"}
        self.assertEqual(picker.saved_setup(saved, DEVICES, LAYOUTS), (DEVICES[0], "muos"))

    def test_saved_setup_from_before_firmwares_still_loads(self):
        self.assertEqual(picker.saved_setup({"device": "b", "layout": "esde"}, DEVICES, LAYOUTS), (DEVICES[1], "esde"))

    def test_saved_setup_full_accepts_any_layout(self):
        self.assertEqual(picker.saved_setup({"device": "full", "layout": "muos"}, DEVICES, LAYOUTS), (None, "muos"))

    def test_saved_setup_rejects_a_firmware_the_device_lacks(self):
        self.assertIsNone(picker.saved_setup({"device": "b", "layout": "knulli"}, DEVICES, LAYOUTS))

    def test_saved_setup_rejects_unknown_device_layout_or_junk(self):
        for saved in ({"device": "zzz", "layout": "esde"}, {"device": "a", "layout": "nope"}, None, "x"):
            self.assertIsNone(picker.saved_setup(saved, DEVICES, LAYOUTS))

    def test_choose_setup_skips_the_prompt_for_a_single_firmware(self):
        manifest = {"devices": DEVICES, "layouts": LAYOUTS}
        with mock.patch.object(picker, "pick_device", return_value=DEVICES[1]), \
                mock.patch.object(picker, "pick_layout") as pick:
            self.assertEqual(picker.choose_setup(manifest), (DEVICES[1], "esde"))
        pick.assert_not_called()

    def test_choose_setup_offers_only_the_devices_firmwares_default_first(self):
        manifest = {"devices": DEVICES, "layouts": LAYOUTS}
        with mock.patch.object(picker, "pick_device", return_value=DEVICES[0]), \
                mock.patch.object(picker, "pick_layout", return_value="muos") as pick:
            self.assertEqual(picker.choose_setup(manifest), (DEVICES[0], "muos"))
        offered, default = pick.call_args[0]
        self.assertEqual(list(offered), ["knulli", "muos"])
        self.assertEqual(default, "knulli")

    def test_choose_setup_full_offers_every_layout(self):
        manifest = {"devices": DEVICES, "layouts": LAYOUTS}
        with mock.patch.object(picker, "pick_device", return_value="full"), \
                mock.patch.object(picker, "pick_layout", return_value="esde") as pick:
            self.assertEqual(picker.choose_setup(manifest), (None, "esde"))
        self.assertEqual(list(pick.call_args[0][0]), list(LAYOUTS))


class ChooseCardSetupTest(unittest.TestCase):
    def setup_dirs(self, saved, guest=False):
        args = mock.Mock(device=None, layout=None, ask=False, dry_run=False, guest=guest)
        manifest = {"devices": [], "layouts": {"esde": repo("layouts.json")["esde"]}}
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(cli.choose_card_setup(args, tmp, "c", manifest, saved))
            return sorted(os.listdir(tmp))

    def test_android_card_gets_emulator_data_folders(self):
        names = self.setup_dirs({"device": "full", "layout": "esde"})
        self.assertIn("PSP", names)
        self.assertIn("PS2", names)
        self.assertIn("3DS", names)
        self.assertIn("NDS", names)
        self.assertIn("N64", names)

    def test_guest_android_card_gets_neither(self):
        for names in (self.setup_dirs({"device": "full", "layout": "esde", "guest": True}),
                      self.setup_dirs({"device": "full", "layout": "esde"}, guest=True)):
            self.assertNotIn("PSP", names)
            self.assertNotIn("PS2", names)
            self.assertNotIn("3DS", names)
            self.assertNotIn("NDS", names)
            self.assertNotIn("N64", names)


class PrepareDirsTest(unittest.TestCase):
    def test_creates_the_nested_emudeck_bios_folder(self):
        layout = repo("layouts.json")["emudeck"]
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            roms, bios = cli.prepare_dirs(tmp, layout, False, ask=False)
            self.assertTrue(os.path.isdir(os.path.join(tmp, "Emulation", "roms")))
            self.assertTrue(os.path.isdir(os.path.join(tmp, "Emulation", "bios")))
            self.assertEqual(bios, os.path.join(tmp, "Emulation", "bios"))
            self.assertFalse(os.path.exists(os.path.join(tmp, "Emulation", "saves")))

    def test_creates_the_nested_muos_bios_folder(self):
        layout = repo("layouts.json")["muos"]
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            roms, bios = cli.prepare_dirs(tmp, layout, False, ask=False)
            self.assertTrue(os.path.isdir(os.path.join(tmp, "ROMS")))
            self.assertTrue(os.path.isdir(os.path.join(tmp, "MUOS", "bios")))
            self.assertEqual(bios, os.path.join(tmp, "MUOS", "bios"))

    def test_creates_the_esde_retroarch_save_folders(self):
        layout = repo("layouts.json")["esde"]
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            os.makedirs(os.path.join(tmp, "RetroArch", "states", "mGBA"))
            cli.prepare_dirs(tmp, layout, False, ask=False)
            self.assertEqual(sorted(os.listdir(os.path.join(tmp, "RetroArch"))), ["saves", "states"])
            self.assertEqual(os.listdir(os.path.join(tmp, "RetroArch", "states")), ["mGBA"])

    def test_creates_extra_card_folders(self):
        layout = repo("layouts.json")["esde"]
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            os.makedirs(os.path.join(tmp, "PSP", "GAME"))
            cli.prepare_dirs(tmp, layout, False, ask=False, extra=("PSP", "PS2"))
            self.assertTrue(os.path.isdir(os.path.join(tmp, "PS2")))
            self.assertEqual(os.listdir(os.path.join(tmp, "PSP")), ["GAME"])

    def test_dry_run_only_names_extra_folders(self):
        layout = repo("layouts.json")["esde"]
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            cli.prepare_dirs(tmp, layout, True, ask=False, extra=("PS2",))
            self.assertEqual(os.listdir(tmp), [])
        self.assertIn(os.path.join(tmp, "PS2"), out.getvalue())

    def test_card_dirs(self):
        self.assertEqual(android.card_dirs("anbernic-rg-cube", "esde", False), ("PSP", "PS2", "3DS", "NDS", "N64"))
        self.assertEqual(android.card_dirs("full", "esde", False), ("PSP", "PS2", "3DS", "NDS", "N64"))
        self.assertEqual(android.card_dirs("anbernic-rg-cube", "esde", True), ())
        self.assertEqual(android.card_dirs("windows-pc", "esde", False), ())
        self.assertEqual(android.card_dirs("anbernic-rg-cube", "knulli", False), ())

    def test_dry_run_only_says_it_would_create_the_save_folders(self):
        layout = repo("layouts.json")["esde"]
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            cli.prepare_dirs(tmp, layout, True, ask=False)
            self.assertEqual(os.listdir(tmp), [])
        self.assertIn(os.path.join(tmp, "RetroArch", "saves"), out.getvalue())


class FindExtrasTest(unittest.TestCase):
    def test_psvita_file_goes_with_its_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("A.zip", "A.psvita", "Gone.psvita", "Other.psvita", "Other.zip"):
                touch(os.path.join(tmp, name))
            extras = downloads.find_extras(tmp, ["psvita/A.zip"])
            self.assertEqual(sorted(os.path.basename(p) for p in extras), ["Gone.psvita", "Other.psvita", "Other.zip"])

    def test_extracted_files_are_extras(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(os.path.join(tmp, "A.gba"))
            self.assertEqual(len(downloads.find_extras(tmp, ["gba/A.zip"])), 1)

    def test_db_caches_are_ignored_only_when_asked(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(os.path.join(tmp, "cache6.db"))
            self.assertEqual(len(downloads.find_extras(tmp, [])), 1)
            self.assertEqual(downloads.find_extras(tmp, [], skip_db=True), [])
            self.assertTrue(downloads.has_local_files(tmp))
            self.assertFalse(downloads.has_local_files(tmp, skip_db=True))

    def test_a_file_spelled_differently_is_renamed_not_an_extra(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(os.path.join(tmp, "GAME.zip"))
            renames = []
            self.assertEqual(downloads.find_extras(tmp, ["gba/Game.zip"], renames=renames), [])
            self.assertEqual(renames, [(os.path.join(tmp, "GAME.zip"), os.path.join(tmp, "Game.zip"))])

    def walk(self, *names):
        """find_extras over a card folder /card that lists names (a case-sensitive card), without touching the disk."""
        return mock.patch.object(downloads, "walk_roms", lambda dest, **k: iter([(dest, list(names))]))

    def test_a_unicode_form_difference_is_a_rename(self):
        renames = []
        with self.walk("Pok\u0065\u0301mon.zip"):
            self.assertEqual(downloads.find_extras("/card", ["gb/Pok\u00e9mon.zip"], renames=renames), [])
        self.assertEqual(renames, [(os.path.join("/card", "Pok\u0065\u0301mon.zip"), os.path.join("/card", "Pok\u00e9mon.zip"))])

    def test_a_second_spelling_beside_the_expected_file_is_an_extra(self):
        renames = []
        with self.walk("Game.zip", "GAME.zip"):
            self.assertEqual(downloads.find_extras("/card", ["gba/Game.zip"], renames=renames), [os.path.join("/card", "GAME.zip")])
        self.assertEqual(renames, [])

    def test_a_file_matching_two_spellings_is_kept_and_not_renamed(self):
        renames = []
        with self.walk("GAME.zip"):
            self.assertEqual(downloads.find_extras("/card", ["gba/Game.zip", "gba/game.zip"], renames=renames), [])
        with self.walk("GAME.zip", "game.ZIP"):
            self.assertEqual(downloads.find_extras("/card", ["gba/Game.zip"], renames=renames), [])
        self.assertEqual(renames, [])

    def test_psvita_file_goes_with_its_zip_in_any_case(self):
        with self.walk("a.PSVITA", "A.zip"):
            self.assertEqual(downloads.find_extras("/card", ["psvita/A.zip"]), [])

    def test_a_rename_left_half_done_is_an_extra(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(os.path.join(tmp, ".Game.zip.rename"))
            touch(os.path.join(tmp, ".multi-disc", ".A (Disc 1).chd.rename"))
            touch(os.path.join(tmp, ".hidden"))
            self.assertEqual(sorted(downloads.find_extras(tmp, [], disc_dir=".multi-disc")),
                             [os.path.join(tmp, ".Game.zip.rename"), os.path.join(tmp, ".multi-disc", ".A (Disc 1).chd.rename")])
            self.assertFalse(downloads.has_local_files(tmp))

    def test_a_case_only_rename_changes_the_name_on_the_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(os.path.join(tmp, "GAME.zip"), b"abc")
            downloads.rename_on_card(os.path.join(tmp, "GAME.zip"), os.path.join(tmp, "Game.zip"))
            self.assertEqual(os.listdir(tmp), ["Game.zip"])
            with open(os.path.join(tmp, "Game.zip"), "rb") as f:
                self.assertEqual(f.read(), b"abc")


class AfterRenamesTest(unittest.TestCase):
    def test_a_renamed_file_that_is_current_is_not_downloaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(os.path.join(tmp, "GAME.zip"), b"x" * 5)
            renames = [(os.path.join(tmp, "GAME.zip"), os.path.join(tmp, "Game.zip"))]
            todo = [("gba/Game.zip", os.path.join(tmp, "Game.zip"), 5)]
            self.assertEqual(downloads.after_renames(todo, renames), [])

    def test_a_renamed_file_of_another_size_is_downloaded_to_the_new_spelling(self):
        with tempfile.TemporaryDirectory() as tmp:
            touch(os.path.join(tmp, "GAME.zip"), b"x" * 3)
            renames = [(os.path.join(tmp, "GAME.zip"), os.path.join(tmp, "Game.zip"))]
            todo = [("gba/Game.zip", os.path.join(tmp, "game.zip"), 5), ("gba/B.zip", os.path.join(tmp, "B.zip"), 1)]
            self.assertEqual(downloads.after_renames(todo, renames),
                             [("gba/Game.zip", os.path.join(tmp, "Game.zip"), 5), ("gba/B.zip", os.path.join(tmp, "B.zip"), 1)])


class PlanMovesTest(unittest.TestCase):
    JOB = ("gba/Game.zip", "/card/ROMs/gba/Game.zip", 5)

    def test_an_extra_with_the_name_and_size_moves(self):
        self.assertEqual(downloads.plan_moves([self.JOB], {"/card/ROMs/old/GAME.ZIP": 5}),
                         [("/card/ROMs/old/GAME.ZIP", self.JOB)])

    def test_another_size_or_name_does_not_move(self):
        self.assertEqual(downloads.plan_moves([self.JOB], {"/card/ROMs/old/Game.zip": 4, "/card/ROMs/old/Other.zip": 5}), [])

    def test_two_extras_or_two_jobs_with_one_name_and_size_move_nothing(self):
        self.assertEqual(downloads.plan_moves([self.JOB], {"/card/a/Game.zip": 5, "/card/b/Game.zip": 5}), [])
        other = ("gb/Game.zip", "/card/ROMs/gb/Game.zip", 5)
        self.assertEqual(downloads.plan_moves([self.JOB, other], {"/card/a/Game.zip": 5}), [])

    def test_a_job_of_unknown_size_does_not_move(self):
        self.assertEqual(downloads.plan_moves([(*self.JOB[:2], None)], {"/card/a/Game.zip": 5}), [])


class NextUIMediaExtrasTest(unittest.TestCase):
    def test_dot_media_is_never_an_extra(self):
        from sync_roms import downloads
        with tempfile.TemporaryDirectory() as dest:
            touch(os.path.join(dest, "Game.gba"))
            touch(os.path.join(dest, ".media", "Game.png"))
            self.assertEqual(downloads.find_extras(dest, ["gba/Game.gba"]), [])


if __name__ == "__main__":
    unittest.main()
