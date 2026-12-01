import os
import sys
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


if __name__ == "__main__":
    unittest.main()
