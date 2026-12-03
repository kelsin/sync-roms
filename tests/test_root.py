import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import inventory  # noqa: E402
from sync_roms import downloads, runtime, s3, scrape_plan, store, usersettings, upload  # noqa: E402


def write_pid(src, dst, box):
    with open(dst, "w") as f:
        f.write(str(os.getpid()))


class IsolationTest(unittest.TestCase):
    def test_tests_never_see_the_real_data_folder_or_home(self):
        self.assertNotEqual(store.data_dir(), isolate.REAL_DATA_DIR)
        self.assertTrue(store.data_dir().startswith(os.environ["SYNC_ROMS_TEST_HOME"]))
        self.assertEqual(os.path.expanduser("~"), os.environ["SYNC_ROMS_TEST_HOME"])


class FolderStorageTest(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(runtime, "ROOT", self.root))

    def test_put_get_list_range(self):
        s3.put_text("scrapes/gba/metadata.json", "héllo")
        self.assertEqual(s3.get_text("scrapes/gba/metadata.json"), "héllo")
        self.assertEqual(s3.list_sizes("scrapes/"), {"scrapes/gba/metadata.json": 6})
        self.assertEqual(s3.read_range("scrapes/gba/metadata.json", 1, 3), "é".encode())

    def test_list_system_stats_only_the_listed_games(self):
        s3.put_text("gba/a.zip", "abc")
        s3.put_text("gba/other.zip", "defg")
        system = {"bucket": "gba", "games": [{"bucket": "gba/a.zip"}, {"bucket": "gba/missing.zip"}]}
        with mock.patch.object(s3, "list_sizes", side_effect=AssertionError("walked the folder")):
            self.assertEqual(store.list_system(system), {"gba/a.zip": 3})
        self.assertEqual(set(store.list_system({"bucket": "gba", "full_system": True})), {"gba/a.zip", "gba/other.zip"})

    def test_list_sizes_without_sizes_skips_the_stat(self):
        s3.put_text("gba/a.zip", "abc")
        with mock.patch.object(os.path, "getsize", side_effect=AssertionError("statted")):
            self.assertEqual(s3.list_sizes("gba/", sizes=False), {"gba/a.zip": None})

    def test_with_sizes_reads_only_the_missing_sizes_and_drops_gone_files(self):
        s3.put_text("gba/a.zip", "abc")
        jobs = [("gba/a.zip", "/x/a", None), ("gba/gone.zip", "/x/g", None), ("gba/b.zip", "/x/b", 7)]
        self.assertEqual(downloads.with_sizes(jobs), [("gba/a.zip", "/x/a", 3), ("gba/b.zip", "/x/b", 7)])
        known = [("gba/b.zip", "/x/b", 7)]
        with mock.patch.object(s3, "stat_sizes", side_effect=AssertionError("statted")):
            self.assertIs(downloads.with_sizes(known), known)

    def test_stat_sizes_ignores_folders(self):
        s3.put_text("gba/a.zip", "abc")
        self.assertEqual(s3.stat_sizes(["gba/a.zip", "gba"]), {"gba/a.zip": 3})

    def test_list_with_etags_marks_folder_tags_as_not_md5(self):
        s3.put_text("gba/a.zip", "abc")
        (size, etag), = s3.list_with_etags("gba/").values()
        self.assertEqual(size, 3)
        self.assertIn("-", etag)

    def test_move_and_delete(self):
        s3.put_text("gba/a.zip", "abc")
        s3.put_text("gba/b.zip", "def")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(s3.move_keys([("gba/a.zip", "gba/sub/c.zip")]), 0)
            self.assertEqual(s3.delete_keys(["gba/b.zip", "gba/missing.zip"]), [])  # a missing file is already deleted
        self.assertEqual(set(s3.list_sizes("gba/")), {"gba/sub/c.zip"})

    def test_run_copies(self):
        src = os.path.join(self.root, "src.bin")
        with open(src, "w") as f:
            f.write("data")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(upload.run_uploads([("gba/x.zip", src, 4)]), 0)
        self.assertEqual(s3.get_text("gba/x.zip"), "data")

    def test_direct_write_skips_the_part_file(self):
        written = []

        def write(path):
            written.append(path)
            with open(path, "w") as f:
                f.write("abc")
        with mock.patch.object(os, "replace", side_effect=AssertionError("renamed")):
            s3.write_file("gba/a.zip", write, atomic=False)
        self.assertEqual(written, [os.path.join(self.root, "gba", "a.zip")])
        self.assertEqual(os.listdir(os.path.join(self.root, "gba")), ["a.zip"])
        self.assertEqual(s3.get_text("gba/a.zip"), "abc")

    def test_failed_direct_write_leaves_no_file(self):
        def fail(path):
            with open(path, "w") as f:
                f.write("ab")
            raise OSError("boom")
        with self.assertRaises(OSError):
            s3.write_file("gba/a.zip", fail, atomic=False)
        self.assertEqual(os.listdir(os.path.join(self.root, "gba")), [])

    def test_run_copies_writes_small_files_directly(self):
        small, large = os.path.join(self.root, "small.bin"), os.path.join(self.root, "large.bin")
        with open(small, "w") as f:
            f.write("data")
        with open(large, "wb") as f:
            f.write(b"x" * (upload.DIRECT_WRITE_MAX + 1))
        calls = {}
        real = s3.write_file

        def spy(key, write, atomic=True):
            calls[key] = atomic
            return real(key, write, atomic=atomic)
        with mock.patch.object(s3, "write_file", spy), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(upload.run_copies([("gba/s.zip", small, 4),
                                                ("gba/l.zip", large, upload.DIRECT_WRITE_MAX + 1)]), 0)
        self.assertEqual(calls, {"gba/s.zip": False, "gba/l.zip": True})
        self.assertEqual(s3.get_text("gba/s.zip"), "data")
        self.assertEqual(os.path.getsize(os.path.join(self.root, "gba", "l.zip")), upload.DIRECT_WRITE_MAX + 1)
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "gba"))), ["l.zip", "s.zip"])

    def test_qoi_conversion_into_a_folder_uses_worker_processes(self):
        src = os.path.join(self.root, "src.png")
        with open(src, "w") as f:
            f.write("x")
        todo = [(f"gba/{c}.qoi", src, 1, (640, 480)) for c in "ab"]
        with mock.patch.object(scrape_plan, "make_art", write_pid), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(upload.run_uploads(todo), 0)
        pids = [int(s3.get_text(f"gba/{c}.qoi")) for c in "ab"]
        self.assertNotIn(os.getpid(), pids)

    def test_unsafe_key_is_rejected(self):
        with self.assertRaises(ValueError):
            s3.put_text("../evil", "x")

    def test_add_job_joins_the_path_and_skips_an_unsafe_one_saying_so(self):
        jobs = []
        with contextlib.redirect_stdout(io.StringIO()) as out:
            downloads.add_job(jobs, "gba/a.zip", self.root, "sub/a.zip", 4)
            downloads.add_job(jobs, "gba/../b.zip", self.root, "../b.zip", 5)
        self.assertEqual(jobs, [("gba/a.zip", os.path.join(self.root, "sub", "a.zip"), 4)])
        self.assertEqual(out.getvalue(), "  ⚠️  skipping unsafe path: '../b.zip'\n")


class DirectWriteCacheTest(helpers.StorageFolder):
    def test_failed_direct_overwrite_drops_the_file_from_the_cache(self):
        self.build()
        self.assertEqual(inventory.files("gba/").get("gba/a.zip"), 1)

        def fail(path):
            with open(path, "wb") as f:
                f.write(b"ab")
            raise OSError("boom")
        with self.assertRaises(OSError):
            s3.write_file("gba/a.zip", fail, atomic=False)
        self.assertFalse(os.path.exists(os.path.join(self.root.name, "gba", "a.zip")))
        self.assertNotIn("gba/a.zip", inventory.files("gba/"))


class RootSettingTest(unittest.TestCase):
    def test_root_setting_applies_and_wins(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(usersettings, "load_settings", lambda: {"root": d, "bucket": "b"}), \
                mock.patch.object(runtime, "OVERRIDES", {}), mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ROMS_ROOT", None)
            os.environ.pop("ROMS_BUCKET", None)
            with mock.patch.object(runtime, "ROOT", None):
                usersettings.apply_settings()
                self.assertEqual(runtime.ROOT, os.path.abspath(d))

    def test_first_run_folder_answer_saves_root_and_clears_bucket(self):
        saved = {"bucket": "old", "endpoint": "http://x"}
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(usersettings, "load_settings", lambda: dict(saved)), \
                mock.patch.object(usersettings, "save_settings", lambda new: (saved.clear(), saved.update(new))), \
                mock.patch.object(usersettings, "resolve_settings", lambda: {k: (None, "unset") for k in ("bucket", "root", "endpoint")} | {"profile": ("p", ""), "write_profile": ("w", "")}), \
                mock.patch.object(runtime, "ROOT", None), mock.patch.object(runtime, "BUCKET", None), \
                mock.patch("builtins.input", side_effect=["/no/such/folder", d]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            usersettings.ensure_bucket()
            self.assertEqual(saved, {"root": os.path.abspath(d)})
            self.assertEqual(runtime.ROOT, os.path.abspath(d))


class FirstRunAnswerTest(unittest.TestCase):
    """ensure_bucket() with nothing set: what each answer to the storage question does."""

    def first_run(self, answers, quiet=False):
        """Run ensure_bucket() on answers; returns (saved settings, input mock, stdout, stderr)."""
        saved = {}
        unset = {k: (None, "unset") for k in ("bucket", "root", "endpoint")} | {"profile": ("p", ""), "write_profile": ("w", "")}
        out, err = self.out, self.err = io.StringIO(), io.StringIO()
        with mock.patch.object(usersettings, "load_settings", lambda: dict(saved)), \
                mock.patch.object(usersettings, "save_settings", lambda new: (saved.clear(), saved.update(new))), \
                mock.patch.object(usersettings, "resolve_settings", lambda: unset), \
                mock.patch.object(runtime, "ROOT", None), mock.patch.object(runtime, "BUCKET", None), \
                mock.patch.object(runtime, "ENDPOINT", None), mock.patch.object(usersettings.ui, "QUIET", quiet), \
                mock.patch("builtins.input", side_effect=answers) as ask, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            usersettings.ensure_bucket()
        return saved, ask, out.getvalue(), err.getvalue()

    def test_path_without_leading_slash_is_not_saved_as_a_bucket(self):
        with tempfile.TemporaryDirectory() as d:
            saved, ask, _, err = self.first_run(["Volumes/roms", d])
        self.assertEqual(saved, {"root": os.path.abspath(d)})
        self.assertEqual(ask.call_count, 2)  # asked again, and no endpoint question
        self.assertIn("Volumes/roms is not an absolute path", err)

    def test_existing_folder_name_is_a_folder_and_must_be_absolute(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as cwd:
            os.makedirs(os.path.join(cwd, "roms"))
            old = os.getcwd()
            os.chdir(cwd)
            try:
                saved, _, _, err = self.first_run(["roms", d])
            finally:
                os.chdir(old)
        self.assertEqual(saved, {"root": os.path.abspath(d)})
        self.assertIn("roms is not an absolute path", err)

    def test_home_folder_answer_is_expanded(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home, "USERPROFILE": home}):  # Windows reads USERPROFILE
            os.makedirs(os.path.join(home, "roms"))
            saved, _, _, _ = self.first_run(["~/roms"])
        self.assertEqual(saved, {"root": os.path.join(home, "roms")})

    def test_bucket_name_is_still_a_bucket(self):
        saved, ask, _, _ = self.first_run(["s3://my-roms/", ""])
        self.assertEqual(saved, {"bucket": "my-roms"})
        self.assertEqual(ask.call_count, 2)  # bucket, then endpoint

    def test_no_terminal_message_names_variables_and_flags(self):
        with self.assertRaises(SystemExit) as cm:
            self.first_run(EOFError())
        self.assertEqual(cm.exception.code, 3)
        for name in ("ROMS_BUCKET", "ROMS_ROOT", "--bucket", "--root"):
            self.assertIn(name, self.err.getvalue())

    def test_quiet_asks_on_stderr(self):
        with tempfile.TemporaryDirectory() as d:
            _, ask, _, err = self.first_run([d], quiet=True)
        self.assertIn("Which S3 bucket holds your ROMs?", err)
        ask.assert_called_once_with()

    def test_quiet_shows_why_it_asks_again_on_stderr(self):
        with tempfile.TemporaryDirectory() as d:
            gone = os.path.join(d, "gone")
            self.first_run(["Volumes/roms", gone, d], quiet=True)
        err = self.err.getvalue()
        self.assertIn("Volumes/roms is not an absolute path", err)
        self.assertIn(f"{gone} is not a folder", err)


if __name__ == "__main__":
    unittest.main()
