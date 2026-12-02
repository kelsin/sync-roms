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


if __name__ == "__main__":
    unittest.main()
