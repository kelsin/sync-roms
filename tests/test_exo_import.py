import argparse
import contextlib
import io
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import dosbox_conf, exo_conf, exo_import, ignore, inventory, upload  # noqa: E402

CONFS = {
    "a": "[cpu]\r\ncycles=max\r\n[autoexec]\r\nmount c .\\eXoDOS\\a\\\r\nc:\r\ncall run\r\n",
    "b": "[cpu]\r\ncycles=auto\r\n[autoexec]\r\nmount c .\\eXoDOS\\\r\nimgmount d .\\eXoDOS\\b\\discs\\b.cue -t iso\r\nc:\r\ncd b\r\nb.exe\r\n",
}


def make_pack(root):
    games = os.path.join(root, "eXo", "eXoDOS")
    os.makedirs(games)
    for name, folder in (("A (1990).zip", "a"), ("B (1991).zip", "b"), ("C (1992).zip", "c")):
        with zipfile.ZipFile(os.path.join(games, name), "w") as z:
            z.writestr(f"{folder}/GAME.EXE", name * 50)
    os.makedirs(os.path.join(root, "Content"))
    with zipfile.ZipFile(os.path.join(root, "Content", "!DOSmetadata.zip"), "w") as z:
        z.writestr("eXo/eXoDOS/!dos/!create_update_index.bat", "")
        for short, title in (("a", "A (1990)"), ("b", "B (1991)")):
            z.writestr(f"eXo/eXoDOS/!dos/{short}/{title}.bat", "")
            z.writestr(f"eXo/eXoDOS/!dos/{short}/install.bat", "")
            z.writestr(f"eXo/eXoDOS/!dos/{short}/Extras/Alternate Launcher.bat", "")
            z.writestr(f"eXo/eXoDOS/!dos/{short}/dosbox.conf", CONFS[short])


def snapshot(root):
    return sorted((os.path.relpath(os.path.join(d, f), root), os.stat(os.path.join(d, f)).st_mtime_ns)
                  for d, _, fs in os.walk(root) for f in fs)


class ImportTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.pack_dir = os.path.join(self.tmp.name, "pack")
        make_pack(self.pack_dir)
        self.pack = exo_import.find_pack(self.pack_dir)
        self.scrape = self.enterContext(mock.patch.object(upload, "scrape_uploaded"))

    def run_import(self, dry_run=False):
        args = argparse.Namespace(path=self.pack_dir, dry_run=dry_run, yes=True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(exo_import.ui, "ASSUME_YES", True):
            code = exo_import.import_command(args)
        return code, out.getvalue()

    def plan(self):
        inventory.reset()
        pairs = exo_import.pairs(self.pack)
        with contextlib.redirect_stdout(io.StringIO()):
            confs, _ = exo_import.convert_all(self.pack, pairs)
            return exo_import.plan(self.pack, pairs, confs)

    def stored(self, key):
        with open(os.path.join(self.root, key), "rb") as f:
            return f.read()

    def test_pairs_by_bat_name(self):
        self.assertEqual(exo_import.pairs(self.pack), {"A (1990).zip": "a", "B (1991).zip": "b", "C (1992).zip": None})

    def batch(self, zips, confs):
        pack = exo_import.pack_at("eXoDOS", self.pack_dir, self.pack.metadata, None)
        with contextlib.redirect_stdout(io.StringIO()):
            return exo_import.import_batch(pack, zips, confs)

    def test_import_batch_only_named_zips(self):
        result = self.batch(["A (1990).zip"], [])
        self.assertEqual((result.uploaded, result.failed), (["dos/A (1990).zip"], 0))
        self.assertFalse(os.path.exists(os.path.join(self.root, "dos", "B (1991).zip")))

    def test_conf_names_independent_of_zips(self):
        result = self.batch([], ["A (1990).zip", "B (1991).zip"])
        self.assertEqual(sorted(result.uploaded), sorted(dosbox_conf.conf_key(f"dos/{n}.zip") for n in ("A (1990)", "B (1991)")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "dos")))

    def test_pack_at_matches_find_pack(self):
        self.assertEqual(exo_import.pack_at("eXoDOS", self.pack_dir, self.pack.metadata, None), self.pack)

    def test_missing_metadata_fails_naming_it(self):
        os.remove(os.path.join(self.pack_dir, "Content", "!DOSmetadata.zip"))
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            exo_import.find_pack(self.pack_dir)
        self.assertIn("Content/!DOSmetadata.zip", err.getvalue())

    def test_missing_games_folder_fails_naming_it(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            exo_import.find_pack(self.tmp.name)
        self.assertIn("eXo/eXoDOS", err.getvalue())

    def test_dry_run_reports_and_writes_nothing(self):
        code, out = self.run_import(dry_run=True)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(os.path.join(self.root, "dos")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "os")))
        self.assertIn("no conf: C (1992).zip", out)
        self.scrape.assert_not_called()

    def test_dry_run_checks_storage_first(self):
        with mock.patch.object(exo_import.s3, "check_root", side_effect=FileNotFoundError("/x is missing")), \
                mock.patch.object(exo_import, "plan", side_effect=AssertionError("planned before checking storage")), \
                contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as cm:
            self.run_import(dry_run=True)
        self.assertEqual(cm.exception.code, 3)
        self.assertIn("/x is missing", err.getvalue())

    def test_import_uploads_zips_byte_for_byte_and_confs(self):
        code, _ = self.run_import()
        self.assertEqual(code, 0)
        for name in ("A (1990).zip", "B (1991).zip", "C (1992).zip"):
            with open(os.path.join(self.pack_dir, "eXo", "eXoDOS", name), "rb") as f:
                self.assertEqual(self.stored(f"dos/{name}"), f.read())
        for short, name in (("a", "A (1990)"), ("b", "B (1991)")):
            want = exo_conf.convert(short, CONFS[short]).text
            self.assertEqual(self.stored(dosbox_conf.conf_key(f"dos/{name}.zip")), want.encode())
        self.assertFalse(os.path.exists(os.path.join(self.root, dosbox_conf.conf_key("dos/C (1992).zip"))))
        self.scrape.assert_called_once_with("dos")

    def test_rerun_uploads_nothing(self):
        self.run_import()
        plan = self.plan()
        self.assertEqual((plan["zips_new"], plan["zips_changed"], plan["confs"]), ([], [], []))
        self.assertEqual(len(plan["zips_same"]), 3)
        with mock.patch.object(upload, "run_uploads") as ran:
            code, out = self.run_import()
        self.assertEqual(code, 0)
        ran.assert_not_called()

    def test_changed_conf_is_rewritten_only(self):
        self.run_import()
        key = dosbox_conf.conf_key("dos/A (1990).zip")
        self.put(key, b"[cpu]\r\ncycles=auto\r\n")
        plan = self.plan()
        self.assertEqual(plan["confs"], [key])
        self.assertEqual((plan["zips_new"], plan["zips_changed"]), ([], []))

    def test_only_top_level_zips_go_to_dos(self):
        helpers.touch(os.path.join(self.pack_dir, "eXo", "eXoDOS", "!dos", "a", "dosbox.conf"), b"[cpu]\r\n")
        helpers.touch(os.path.join(self.pack_dir, "eXo", "eXoDOS", "a", "GAME.EXE"), b"game")
        plan = self.plan()
        self.assertEqual(sorted(k for k, _, _ in plan["zips_new"]), ["dos/A (1990).zip", "dos/B (1991).zip", "dos/C (1992).zip"])
        self.run_import()
        written = sorted(os.path.relpath(os.path.join(d, f), self.root) for d, _, fs in os.walk(os.path.join(self.root, "dos")) for f in fs)
        self.assertEqual(written, ["dos/A (1990).zip", "dos/B (1991).zip", "dos/C (1992).zip"])

    def test_zip_stored_in_another_case_is_same(self):
        with open(os.path.join(self.pack_dir, "eXo", "eXoDOS", "A (1990).zip"), "rb") as f:
            self.put("dos/a (1990).zip", f.read())
        plan = self.plan()
        self.assertEqual([k for k, _, _ in plan["zips_same"]], ["dos/a (1990).zip"])
        self.assertEqual(sorted(k for k, _, _ in plan["zips_new"]), ["dos/B (1991).zip", "dos/C (1992).zip"])

    def test_ignored_zip_gets_no_conf(self):
        self.enterContext(mock.patch.object(ignore, "_keys", frozenset({"dos/A (1990).zip"})))
        self.assertEqual(exo_import.pairs(self.pack), {"B (1991).zip": "b", "C (1992).zip": None})
        self.run_import()
        self.assertFalse(os.path.exists(os.path.join(self.root, "dos", "A (1990).zip")))
        self.assertFalse(os.path.exists(os.path.join(self.root, dosbox_conf.conf_key("dos/A (1990).zip"))))
        self.assertTrue(os.path.exists(os.path.join(self.root, dosbox_conf.conf_key("dos/B (1991).zip"))))

    def test_non_ascii_conf_bytes_survive(self):
        conf = "[autoexec]\r\nmount c .\\eXoDOS\\a\\\r\nc:\r\necho caf\xe9 \xc4\r\n".encode("latin-1")
        os.remove(self.pack.metadata)
        with zipfile.ZipFile(self.pack.metadata, "w") as z:
            z.writestr("eXo/eXoDOS/!dos/a/A (1990).bat", "")
            z.writestr("eXo/eXoDOS/!dos/a/dosbox.conf", conf)
        self.run_import()
        stored = self.stored(dosbox_conf.conf_key("dos/A (1990).zip"))
        self.assertIn("echo caf\xe9 \xc4\r\n".encode("latin-1"), stored)
        self.assertEqual(self.plan()["confs"], [])

    def test_never_writes_the_pack(self):
        before = snapshot(self.pack_dir)
        self.run_import()
        self.assertEqual(snapshot(self.pack_dir), before)


def load_tests(loader, tests, pattern):
    """Importing eXo packs is tooling that Windows users don't need."""
    return unittest.TestSuite() if sys.platform == "win32" else tests


if __name__ == "__main__":
    unittest.main()
