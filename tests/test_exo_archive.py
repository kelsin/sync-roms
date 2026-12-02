import argparse
import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import exo_archive, inventory  # noqa: E402
from test_exo_import import snapshot  # noqa: E402


def make_pack(root, pack="eXoWin3x"):
    def w(rel, data=b"x"):
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    w(f"eXo/{pack}/A.zip", b"zipdata")
    w(f"eXo/{pack}/.DS_Store")
    w(f"eXo/{pack}/run.bat")
    w("Content/LaunchBox.zip")
    w("Content/Dependencies/x.dll")
    w("Content/Manual.pdf", b"manual")
    w("Content/IFBooks.zip", b"books")
    w("eXo/util/tool.exe", b"tool!")


class ArchiveTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.pack_root = os.path.join(self.tmp.name, "pack")
        make_pack(self.pack_root)

    def run_archive(self, dry_run=False):
        args = argparse.Namespace(path=self.pack_root, dry_run=dry_run, yes=True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(exo_archive.ui, "ASSUME_YES", True):
            return exo_archive.archive_command(args), out.getvalue()

    def test_skipped_rules(self):
        s = exo_archive.skipped
        for rel in (".DS_Store", "x/._a", "a.part", "Content/LaunchBox.zip", "Content/Dependencies/a/b.dll", "x/run.bat", "eXo/eXoDOS/X.zip"):
            self.assertTrue(s("eXoDOS", rel), rel)
        for rel in ("Content/IFBooks.zip", "eXo/eXoIF/Pawn.zip", "Content/Manual.pdf"):
            self.assertFalse(s("eXoIF", rel), rel)
        self.assertFalse(s("eXoDREAMM", "eXo/eXoDREAMM/X.zip"))
        self.assertTrue(s("eXoDOS", "eXo/eXoDOS/X.zip"))
        self.assertFalse(s("eXoDOS", "eXo/eXoDOS/sub/X.zip"))

    def test_games_exclude_junk(self):
        root = os.path.join(self.tmp.name, "dos")
        make_pack(root, "eXoDOS")
        with open(os.path.join(root, "eXo", "eXoDOS", "._A.zip"), "wb") as f:
            f.write(b"junk")
        _, games = exo_archive.scan(root, "eXoDOS")
        self.assertEqual(games, {"eXo/eXoDOS/A.zip": 7})

    def test_pack_name(self):
        self.assertEqual(exo_archive.pack_name(self.pack_root), "eXoWin3x")

    def test_plan_resumes(self):
        p = exo_archive.plan(self.pack_root, "eXoWin3x", {"os/exo/eXoWin3x/Content/Manual.pdf": 6,
                                                         "os/exo/eXoWin3x/Content/IFBooks.zip": 1})
        self.assertEqual([k for k, _, _ in p["same"]], ["os/exo/eXoWin3x/Content/Manual.pdf"])
        self.assertEqual([k for k, _, _ in p["changed"]], ["os/exo/eXoWin3x/Content/IFBooks.zip"])
        self.assertEqual([k for k, _, _ in p["new"]], ["os/exo/eXoWin3x/eXo/util/tool.exe"])

    def test_dry_run_writes_nothing(self):
        before, packed = snapshot(self.root), snapshot(self.pack_root)
        code, _ = self.run_archive(dry_run=True)
        self.assertEqual(code, 0)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(snapshot(self.pack_root), packed)

    def test_manifest_written_after_uploads(self):
        code, _ = self.run_archive()
        self.assertEqual(code, 0)
        with open(os.path.join(self.root, "os/exo/eXoWin3x/manifest.json")) as f:
            manifest = json.load(f)
        self.assertEqual(manifest["files"], {"Content/IFBooks.zip": 5, "Content/Manual.pdf": 6, "eXo/util/tool.exe": 5})
        self.assertEqual(manifest["games"], {"eXo/eXoWin3x/A.zip": 7})
        self.assertTrue(os.path.exists(os.path.join(self.root, "os/exo/eXoWin3x/Content/Manual.pdf")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "os/exo/eXoWin3x/Content/LaunchBox.zip")))
        code, out = self.run_archive()
        self.assertIn("Nothing to upload", out)

    def test_malformed_stored_manifest_is_rewritten(self):
        self.run_archive()
        path = os.path.join(self.root, "os/exo/eXoWin3x/manifest.json")
        with open(path, "w") as f:
            f.write("{not json")
        inventory.reset()
        code, _ = self.run_archive()
        self.assertEqual(code, 0)
        with open(path) as f:
            self.assertEqual(json.load(f)["games"], {"eXo/eXoWin3x/A.zip": 7})


if __name__ == "__main__":
    unittest.main()
