import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import cli, commands, inventory, runtime, s3, ui  # noqa: E402

LITTER = ["._root", ".DS_Store", "gba/._a.zip", "gba/sub/.DS_Store", "gba/sub/._deep.zip"]
KEPT = ["gba/a.zip", "gba/._b.zip.part", "gba/c.zip.part", ".Trashes/._t", "gba/.fseventsd/._f", ".Spotlight-V100/.DS_Store"]


class JunkTest(unittest.TestCase):
    def test_appledouble_is_junk(self):
        self.assertTrue(s3.junk("3ds/._x.3ds"))
        self.assertTrue(s3.junk("._x"))
        self.assertTrue(s3.junk("gba/.DS_Store"))
        self.assertTrue(s3.junk("gba/a.zip.part"))
        self.assertFalse(s3.junk("gba/a._x.zip"))
        self.assertFalse(s3.junk("gba/_x.zip"))

    def test_litter_is_macos_files_only(self):
        self.assertTrue(s3.litter("._x.3ds"))
        self.assertTrue(s3.litter(".DS_Store"))
        self.assertFalse(s3.litter("a.zip.part"))
        self.assertFalse(s3.litter("._a.zip.part"))
        self.assertFalse(s3.litter("a.zip"))


class FolderLitterTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        for key in LITTER + KEPT:
            self.put(key)
        outside = os.path.join(self.tmp.name, "outside")
        os.makedirs(outside)
        open(os.path.join(outside, "._linked"), "w").close()
        os.symlink(outside, os.path.join(self.root, "gba", "link"))

    def test_finds_nested_litter_and_skips_the_rest(self):
        self.assertEqual(inventory.litter(), sorted(LITTER))

    def test_ignores_the_cache(self):
        with mock.patch.object(inventory, "current", side_effect=AssertionError("cache read")):
            self.assertEqual(s3.list_litter(), sorted(LITTER))

    def test_cache_and_listings_leave_appledouble_out(self):
        self.assertEqual(s3.folder_sizes(self.root, "gba/"), {"gba/a.zip": 3})

    def test_missing_root_raises(self):
        with mock.patch.object(runtime, "ROOT", os.path.join(self.tmp.name, "gone")), self.assertRaises(FileNotFoundError):
            inventory.litter()

    def test_delete_keys_removes_them(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(s3.delete_keys(inventory.litter()), [])
        self.assertEqual(inventory.litter(), [])
        for key in KEPT:
            self.assertTrue(os.path.exists(os.path.join(self.root, key)), key)


class BucketLitterTest(unittest.TestCase):
    def setUp(self):
        for name, value in (("ROOT", None), ("BUCKET", "roms"), ("ENDPOINT", None)):
            self.enterContext(mock.patch.object(runtime, name, value))
        self.client = mock.Mock()
        self.client.get_paginator.return_value.paginate.return_value = [
            {"Contents": [{"Key": "gba/._a.zip", "Size": 1}, {"Key": "gba/a.zip", "Size": 2}, {"Key": "gba/", "Size": 0}]},
            {"Contents": [{"Key": ".DS_Store", "Size": 3}, {"Key": "gba/b.zip.part", "Size": 4}]}, {}]
        self.enterContext(mock.patch.object(s3, "s3_client", return_value=self.client))

    def test_one_listing_of_the_whole_bucket(self):
        self.assertEqual(inventory.litter(), [".DS_Store", "gba/._a.zip"])
        self.client.get_paginator.assert_called_once_with("list_objects_v2")
        self.client.get_paginator.return_value.paginate.assert_called_once_with(Bucket="roms")


class CommandTest(helpers.Cmd):
    def setUp(self):
        super().setUp()
        self.root = os.path.join(self.tmp.name, "storage")
        for key in LITTER + KEPT:
            helpers.touch(os.path.join(self.root, key), b"x")
        self.enterContext(mock.patch.dict(os.environ, {"ROMS_ROOT": self.root}))
        self.enterContext(mock.patch.object(s3, "_root_checked", self.root))
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.terminal = self.enterContext(mock.patch.object(ui, "has_terminal", return_value=True))

    def left(self):
        return sorted(k for k in LITTER if os.path.exists(os.path.join(self.root, k)))

    def test_dry_run_lists_every_file_and_deletes_nothing(self):
        with mock.patch.object(ui, "confirm", side_effect=AssertionError("asked")):
            code, out, _ = self.run_cmd("storage", "clean", "--dry-run")
        self.assertEqual(code, 0)
        for key in LITTER:
            self.assertIn(key, out)
        self.assertIn("5 macOS file(s)", out)
        self.assertEqual(self.left(), sorted(LITTER))

    def test_confirmed_deletes(self):
        asked = []
        with mock.patch.object(ui, "confirm", lambda q, default=True, **k: asked.append((q, default)) or True):
            code, out, _ = self.run_cmd("storage", "clean")
        self.assertEqual(code, 0)
        self.assertEqual(asked, [(f"Delete 5 macOS file(s) from {self.root}?", True)])
        self.assertEqual(self.left(), [])
        self.assertTrue(os.path.exists(os.path.join(self.root, "gba", "a.zip")))

    def test_declined_keeps_them(self):
        with mock.patch.object(ui, "confirm", return_value=False):
            code, _, _ = self.run_cmd("storage", "clean")
        self.assertEqual(code, 0)
        self.assertEqual(self.left(), sorted(LITTER))

    def test_yes_deletes_without_asking(self):
        self.terminal.return_value = False
        with mock.patch.object(ui, "confirm", side_effect=AssertionError("asked")):
            code, _, _ = self.run_cmd("storage", "clean", "--yes")
        self.assertEqual(code, 0)
        self.assertEqual(self.left(), [])

    def test_no_terminal_without_yes_exits_2(self):
        self.terminal.return_value = False
        code, _, err = self.run_cmd("storage", "clean")
        self.assertEqual(code, 2)
        self.assertIn("--yes", err)
        self.assertEqual(self.left(), sorted(LITTER))

    def test_nothing_to_clean(self):
        for key in LITTER:
            os.remove(os.path.join(self.root, key))
        code, out, _ = self.run_cmd("storage", "clean")
        self.assertEqual(code, 0)
        self.assertIn("Nothing to clean", out)

    def test_failed_delete_exits_1(self):
        with mock.patch.object(s3, "delete_keys", return_value=[{"Key": "._root", "Message": "busy"}]):
            code, _, err = self.run_cmd("storage", "clean", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("._root", err)

    def test_storage_error_exits_3(self):
        with mock.patch.object(s3, "list_litter", side_effect=OSError("share gone")):
            code, _, err = self.run_cmd("storage", "clean", "--yes")
        self.assertEqual(code, 3)
        self.assertIn("share gone", err)


    def test_never_offers_to_build_the_cache(self):
        with mock.patch.object(inventory, "prepare", side_effect=AssertionError("cache offered")):
            code, _, _ = self.run_cmd("storage", "clean", "--dry-run")
        self.assertEqual(code, 0)

    def test_missing_root_exits_3(self):
        os.rename(self.root, self.root + "-gone")
        code, _, err = self.run_cmd("storage", "clean", "--yes")
        self.assertEqual(code, 3)
        self.assertIn("is missing", err)

    def test_error_after_a_batch_says_how_many_went(self):
        def delete(keys, deleted):
            deleted += keys[:2]
            raise OSError("share gone")
        with mock.patch.object(s3, "delete_keys", delete):
            code, _, err = self.run_cmd("storage", "clean", "--yes")
        self.assertEqual(code, 3)
        self.assertIn("deleted 2 of 5 before it", err)


class BucketDeleteTest(unittest.TestCase):
    def setUp(self):
        for name, value in (("ROOT", None), ("BUCKET", "roms"), ("ENDPOINT", None)):
            self.enterContext(mock.patch.object(runtime, name, value))
        self.client = mock.Mock()
        self.enterContext(mock.patch.object(s3, "s3_client", return_value=self.client))
        self.enterContext(mock.patch.object(inventory, "removed"))

    def test_deleted_collects_each_batch_before_a_later_one_raises(self):
        keys = [f"gba/._{i}" for i in range(1500)]
        self.client.delete_objects.side_effect = [{"Errors": [{"Key": "gba/._3"}]}, OSError("gone")]
        deleted = []
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(OSError):
            s3.delete_keys(keys, deleted)
        self.assertEqual(deleted, [k for k in keys[:1000] if k != "gba/._3"])


class WiringTest(unittest.TestCase):
    def test_listed_everywhere(self):
        self.assertIn("storage", commands.COMMANDS)
        self.assertIn("storage", cli.SUBCOMMANDS)
        self.assertIn("storage", cli.TOPICS)
        self.assertEqual(commands.second_words()["storage"], ["clean"])


if __name__ == "__main__":
    unittest.main()
