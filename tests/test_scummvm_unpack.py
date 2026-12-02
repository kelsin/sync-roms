import os
import tempfile
import unittest
import zipfile
from unittest import mock

import helpers  # noqa: F401  (imports isolate first)
from sync_roms import runtime, s3
from sync_roms import scummvm_unpack as U

V1 = "V1"
ENTRY1 = {"version": "V1", "id": "e:g", "size": 6}
ENTRY2 = {"version": "V2", "id": "e:g", "size": 8}


class UnpackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.zip = os.path.join(self.tmp, "G.zip")
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("G/V1/a.dat", "abc")
            z.writestr("G/V1/sub/b.dat", "xyz")
            z.writestr("G/V1/sound.txt", "x")
            z.writestr("G/V2/a.dat", "abcde")
            z.writestr("G/V2/c.dat", "123")
        self.dest = os.path.join(self.tmp, "Roms", "SCUMMVM")
        self.folder = os.path.join(self.dest, "G")

    def read(self, *parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()

    def run_unpack(self, entry=ENTRY1, layout="spruce", dry=False):
        return U.unpack(self.zip, entry, layout, self.dest, "G", dry)

    def test_shapes(self):
        self.assertEqual(U.paths("spruce", "/c/Roms/SCUMMVM", "G", "e:g"), ("/c/Roms/SCUMMVM/G", "/c/Roms/SCUMMVM/G.scummvm"))
        self.assertEqual(U.paths("muos", "/c/s", "G", "e:g"), ("/c/s/G", "/c/s/G.scummvm"))
        self.assertEqual(U.paths("esde", "/c/scummvm", "G", "e:g"), ("/c/scummvm/G.scummvm", "/c/scummvm/G.scummvm/G.scummvm"))
        self.assertEqual(U.paths("emudeck", "/c/scummvm", "G", "e:g"), ("/c/scummvm/G.scummvm", "/c/scummvm/G.scummvm/g.scummvm"))
        self.assertEqual(U.paths("knulli", "/c/roms/scummvm", "G", "e:g"), ("/c/roms/scummvm/G", "/c/roms/scummvm/G/G.scummvm"))

    def test_first_unpack_writes_files_list_and_id(self):
        self.assertEqual(self.run_unpack(), 0)
        self.assertEqual(self.read(self.folder, "a.dat"), "abc")
        self.assertEqual(self.read(self.folder, "sub", "b.dat"), "xyz")
        self.assertFalse(os.path.exists(os.path.join(self.folder, "sound.txt")))
        self.assertEqual(self.read(self.folder, ".sync-roms-files"), "a.dat\nsub/b.dat\n")
        self.assertEqual(self.read(self.dest, "G.scummvm"), "e:g\n")

    def test_emudeck_inner_file(self):
        self.run_unpack(layout="emudeck")
        self.assertEqual(self.read(self.dest, "G.scummvm", "g.scummvm"), "e:g\n")
        self.assertEqual(self.read(self.dest, "G.scummvm", "a.dat"), "abc")

    def test_second_run_writes_nothing(self):
        self.run_unpack()
        with zipfile.ZipFile(self.zip) as zf:
            self.assertEqual(U.plan(zf, "V1", self.folder), ([], []))

    def test_version_change_deletes_only_listed_stale_files(self):
        self.run_unpack()
        with open(os.path.join(self.folder, "save.sav"), "w") as f:
            f.write("s")
        self.assertEqual(self.run_unpack(ENTRY2), 0)
        self.assertEqual(self.read(self.folder, "a.dat"), "abcde")
        self.assertEqual(self.read(self.folder, "c.dat"), "123")
        self.assertFalse(os.path.exists(os.path.join(self.folder, "sub", "b.dat")))
        self.assertTrue(os.path.exists(os.path.join(self.folder, "save.sav")))
        self.assertEqual(self.read(self.folder, ".sync-roms-files"), "a.dat\nc.dat\n")

    def test_stopped_unpack_has_no_list_and_is_finished_next_time(self):
        os.makedirs(self.folder)
        with open(os.path.join(self.folder, "a.dat"), "w") as f:
            f.write("abc")
        with zipfile.ZipFile(self.zip) as zf:
            entries, stale = U.plan(zf, "V1", self.folder)
        self.assertEqual([e.filename for e in entries], ["G/V1/sub/b.dat"])
        self.assertEqual(stale, [])
        self.run_unpack()
        self.assertEqual(self.read(self.folder, "sub", "b.dat"), "xyz")
        self.assertTrue(os.path.exists(os.path.join(self.folder, "a.dat")))

    def test_muos_keeps_an_existing_scummvm_file(self):
        os.makedirs(self.dest)
        with open(os.path.join(self.dest, "G.scummvm"), "w") as f:
            f.write("g-1")
        self.run_unpack(layout="muos")
        self.assertEqual(self.read(self.dest, "G.scummvm"), "g-1")
        self.run_unpack(layout="spruce")
        self.assertEqual(self.read(self.dest, "G.scummvm"), "e:g\n")

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.run_unpack(dry=True), 0)
        self.assertFalse(os.path.exists(self.dest))

    def test_unsafe_zip_names_write_nothing_outside(self):
        bad = os.path.join(self.tmp, "B.zip")
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("G/V1/ok.dat", "ok")
            z.writestr("G/V1/../../evil", "x")
            z.writestr("G/V1//abs", "x")
            z.writestr("G/V1/back\\slash", "x")
        self.assertGreater(U.unpack(bad, ENTRY1, "spruce", self.dest, "G", False), 0)
        for rel in ("evil", "abs"):
            self.assertFalse(os.path.exists(os.path.join(self.dest, rel)))
            self.assertFalse(os.path.exists(os.path.join(self.tmp, rel)))
        self.assertFalse(os.path.exists(os.path.join(self.folder, U.LIST)))
        self.assertFalse(os.path.exists(os.path.join(self.dest, "G.scummvm")))
        self.assertEqual(self.read(self.folder, "ok.dat"), "ok")

    def test_list_with_escape_is_ignored(self):
        outside = os.path.join(self.dest, "x")
        os.makedirs(self.folder)
        with open(outside, "w") as f:
            f.write("keep")
        with open(os.path.join(self.folder, U.LIST), "w") as f:
            f.write("../x\n/abs\n")
        self.assertEqual(self.run_unpack(), 0)
        self.assertTrue(os.path.exists(outside))
        with open(os.path.join(self.folder, U.LIST), "w") as f:
            f.write("../x\n")
        self.assertNotIn(outside, U.remove("spruce", self.dest, "G", "e:g"))

    def test_unpacked_size(self):
        with zipfile.ZipFile(self.zip) as zf:
            self.assertEqual(U.unpacked_size(zf, "V1"), 6)
            self.assertEqual(U.unpacked_size(zf, "V2"), 8)

    def test_safe_normalizes_the_folder(self):
        self.assertTrue(U.safe(self.folder + "/", "a.dat"))
        self.assertTrue(U.safe(self.folder.replace(os.sep + "G", os.sep + os.sep + "G"), "sub/b.dat"))
        self.assertFalse(U.safe(self.folder + "/", "../x"))

    def test_unpack_into_a_folder_spelled_with_a_trailing_slash(self):
        self.assertEqual(U.unpack(self.zip, ENTRY1, "spruce", self.dest + os.sep, "G", False), 0)
        self.assertEqual(self.read(self.folder, "a.dat"), "abc")

    def test_unpacked_size_skips_unsafe_names_without_a_root(self):
        with zipfile.ZipFile(self.zip, "a") as z:
            z.writestr("G/V1/../evil", "123456789")
        with zipfile.ZipFile(self.zip) as zf:
            self.assertEqual(U.unpacked_size(zf, "V1"), 6)

    def test_source_is_the_read_folders_file(self):
        with mock.patch.object(s3, "read_root", lambda: self.tmp), mock.patch.object(runtime, "ROOT", self.tmp):
            with U.source("scummvm/G.zip") as path:
                self.assertEqual(path, os.path.join(self.tmp, "scummvm", "G.zip"))

    def test_source_from_a_bucket_is_a_temporary_download(self):
        got = []

        def download(job, storage=False):
            got.append((job[0], storage))
            with open(job[1], "wb") as f:
                f.write(b"zip")
        with mock.patch.object(s3, "read_root", lambda: None), mock.patch.object(s3, "download", download), \
                mock.patch.object(runtime, "ROOT", None):
            with U.source("scummvm/G.zip") as path:
                self.assertTrue(os.path.isfile(path))
        self.assertEqual(got, [("scummvm/G.zip", True)])
        self.assertFalse(os.path.exists(path))

    def test_source_falls_back_to_the_storage_folder_when_the_mirror_lacks_the_zip(self):
        mirror = os.path.join(self.tmp, "mirror")
        os.makedirs(mirror)
        with mock.patch.object(s3, "read_root", lambda: mirror), mock.patch.object(runtime, "ROOT", self.tmp):
            with U.source("scummvm/G.zip") as path:
                self.assertEqual(path, os.path.join(self.tmp, "scummvm", "G.zip"))

    def test_played_is_what_the_frontend_lists(self):
        self.assertEqual(U.played("esde", "G.zip"), "G.scummvm")
        self.assertEqual(U.played("emudeck", "G.zip"), "G.scummvm")
        self.assertEqual(U.played("spruce", "G.zip"), "G.scummvm")
        self.assertEqual(U.played("muos", "G.zip"), "G.scummvm")
        self.assertEqual(U.played("knulli", "G.zip"), "G/G.scummvm")

    def test_remove_order_is_data_then_list_then_id_then_folders(self):
        self.run_unpack()
        got = U.remove("spruce", self.dest, "G", "e:g")
        j = lambda *p: os.path.join(self.folder, *p)  # noqa: E731
        self.assertEqual(got, [j("a.dat"), j("sub", "b.dat"), j(U.LIST), os.path.join(self.dest, "G.scummvm"), j("sub"), self.folder])

    def test_remove_lists_only_its_files(self):
        self.run_unpack()
        extra = os.path.join(self.folder, "save.sav")
        with open(extra, "w") as f:
            f.write("s")
        got = U.remove("spruce", self.dest, "G", "e:g")
        self.assertIn(os.path.join(self.folder, "a.dat"), got)
        self.assertIn(os.path.join(self.folder, ".sync-roms-files"), got)
        self.assertIn(os.path.join(self.dest, "G.scummvm"), got)
        self.assertIn(os.path.join(self.folder, "sub"), got)
        self.assertNotIn(extra, got)
        self.assertNotIn(self.folder, got)

    def test_remove_lists_folder_when_it_would_be_empty(self):
        self.run_unpack()
        got = U.remove("spruce", self.dest, "G", "e:g")
        self.assertIn(self.folder, got)
        self.assertLess(got.index(os.path.join(self.folder, "sub")), got.index(self.folder))


if __name__ == "__main__":
    unittest.main()
