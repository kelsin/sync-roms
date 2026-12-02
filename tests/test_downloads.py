import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
from sync_roms import downloads, inventory, s3  # noqa: E402


class HardExitTest(helpers.StorageFolder):
    def test_saves_the_cache_patches_before_leaving(self):
        self.build()
        s3.write_file("gba/new.zip", lambda tmp: helpers.touch(tmp, b"12345"))
        with mock.patch.object(os, "_exit") as leave:
            downloads.hard_exit()
        leave.assert_called_once_with(130)
        inventory.reset()
        self.assertEqual(inventory.files("gba/")["gba/new.zip"], 5)


class DosConfTest(unittest.TestCase):
    def test_find_extras_keeps_a_conf_while_its_zip_is_listed(self):
        with tempfile.TemporaryDirectory() as dest:
            for name in ("A (1990).zip", "A (1990).conf", "Z (1999).conf"):
                helpers.touch(os.path.join(dest, name))
            self.assertEqual(downloads.find_extras(dest, ["dos/A (1990).zip"]), [os.path.join(dest, "Z (1999).conf")])

    def test_card_only_conf_beside_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("A.zip", "A.conf", "lone.conf"):
                helpers.touch(os.path.join(folder, name))
            self.assertTrue(downloads.card_only(folder, "A.conf"))
            self.assertFalse(downloads.card_only(folder, "lone.conf"))


class ScummvmTest(unittest.TestCase):
    def test_card_only_unpacked_game_files(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("G/.sync-roms-files", "G/a.dat", "G.scummvm", "E.scummvm/.sync-roms-files", "Mine/a.dat", "Mine.scummvm"):
                helpers.touch(os.path.join(folder, name))
            for rel in ("G/a.dat", "G/sub/b.dat", "G.scummvm", "E.scummvm/a.dat", "E.scummvm/E.scummvm"):
                self.assertTrue(downloads.card_only(folder, rel), rel)
            for rel in ("Mine/a.dat", "Mine.scummvm", "G.zip"):
                self.assertFalse(downloads.card_only(folder, rel), rel)

    def test_never_uploaded_unpacked_files_even_without_a_list(self):
        for rel in ("G/a.dat", "G/sub/b.dat", "G.scummvm", "E.scummvm/a.dat", "E.scummvm/E.scummvm"):
            self.assertTrue(downloads.never_uploaded("scummvm", rel), rel)
        self.assertFalse(downloads.never_uploaded("scummvm", "G.zip"))
        self.assertFalse(downloads.never_uploaded("dos", "G/a.dat"))
        self.assertFalse(downloads.never_uploaded("dos", "G.scummvm"))

    def test_find_extras_keeps_unrecorded_games_and_removes_recorded_ones_no_longer_wanted(self):
        with tempfile.TemporaryDirectory() as dest:
            for name, text in (("G.zip", "z"), ("G/a.dat", "a"), ("G/.sync-roms-files", "a.dat\n"), ("G/save.sav", "s"),
                               ("G.scummvm", "e:g\n"), ("Mine/x.dat", "x"), ("Mine.scummvm", "e:m\n"),
                               ("H/a.dat", "a"), ("H/sub/b.dat", "b"), ("H/.sync-roms-files", "a.dat\nsub/b.dat\n"),
                               ("H.scummvm", "e:h\n")):
                helpers.touch(os.path.join(dest, name), text.encode())
            recorded = {"G": ("G", "G.scummvm"), "H": ("H", "H.scummvm")}
            got = downloads.find_extras(dest, ["scummvm/G.zip"], scummvm=recorded)
            j = lambda *p: os.path.join(dest, *p)  # noqa: E731
            self.assertEqual(sorted(got), sorted([j("G.zip"), j("H", ".sync-roms-files"), j("H", "a.dat"),
                                                  j("H", "sub", "b.dat"), j("H.scummvm"), j("H", "sub"), j("H")]))
            self.assertLess(got.index(j("H", "sub")), got.index(j("H")))


if __name__ == "__main__":
    unittest.main()
