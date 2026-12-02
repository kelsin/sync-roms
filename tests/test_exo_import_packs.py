import argparse
import contextlib
import io
import json
import os
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import dosbox_conf, exo_conf, exo_import, inventory, upload  # noqa: E402
from test_exo_import import snapshot  # noqa: E402

WIN3X_CONF = "[autoexec]\r\nmount c .\\eXoWin3x\\a\\\r\nc:\r\ncall run\r\n"


def make_win3x(root):
    games = os.path.join(root, "eXo", "eXoWin3x")
    os.makedirs(games)
    for name in ("A (1993).zip", "B (1994).zip"):
        with zipfile.ZipFile(os.path.join(games, name), "w") as z:
            z.writestr("a/GAME.EXE", name * 50)
    os.makedirs(os.path.join(root, "Content"))
    with zipfile.ZipFile(os.path.join(root, "Content", "!Win3Xmetadata.zip"), "w") as z:
        z.writestr("eXo/eXoWin3x/!win3x/a/A (1993).bat", "")
        z.writestr("eXo/eXoWin3x/!win3x/a/dosbox.conf", WIN3X_CONF)


def make_apple(root):
    games = os.path.join(root, "eXo", "eXoAppleIIGS")
    os.makedirs(games)
    for name in ("Game One.zip", "Game Two.zip"):
        with zipfile.ZipFile(os.path.join(games, name), "w") as z:
            z.writestr("disk.po", name * 50)
    os.makedirs(os.path.join(root, "Content"))
    with zipfile.ZipFile(os.path.join(root, "Content", "!AppleIIGSmetadata.zip"), "w") as z:
        z.writestr("eXo/eXoAppleIIGS/!appleiigs/Game One/config.txt", "x")
        z.writestr("eXo/eXoAppleIIGS/!appleiigs/Game One/Game One.bat", "")


class PacksTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.scrape = self.enterContext(mock.patch.object(upload, "scrape_uploaded"))

    def pack(self, make, name="pack"):
        path = os.path.join(self.tmp.name, name)
        make(path)
        return path, exo_import.find_pack(path)

    def run_import(self, path, dry_run=False):
        args = argparse.Namespace(path=path, dry_run=dry_run, yes=True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(exo_import.ui, "ASSUME_YES", True):
            return exo_import.import_command(args), out.getvalue()

    def test_find_pack_kinds(self):
        for make, kind in ((make_win3x, "windows3x"), (make_apple, "apple2gs")):
            with self.subTest(kind=kind):
                _, pack = self.pack(make, kind)
                self.assertEqual((pack.kind, pack.bucket), (kind, kind))

    def test_win3x_zip_and_conf_planned(self):
        _, pack = self.pack(make_win3x)
        paired = exo_import.pairs(pack)
        self.assertEqual(paired, {"A (1993).zip": "a", "B (1994).zip": None})
        with contextlib.redirect_stdout(io.StringIO()):
            confs, _ = exo_import.convert_all(pack, paired)
            plan = exo_import.plan(pack, paired, confs)
        self.assertEqual(sorted(k for k, _, _ in plan["zips_new"]), ["windows3x/A (1993).zip", "windows3x/B (1994).zip"])
        self.assertEqual(plan["confs"], ["os/dosbox/conf/windows3x/A (1993).conf"])
        self.assertEqual(confs["os/dosbox/conf/windows3x/A (1993).conf"],
                         exo_conf.convert("a", WIN3X_CONF, pack="eXoWin3x").text)

    def test_win3x_import_uploads(self):
        path, _ = self.pack(make_win3x)
        code, _ = self.run_import(path)
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(os.path.join(self.root, "windows3x", "A (1993).zip")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "os", "dosbox", "conf", "windows3x", "A (1993).conf")))
        self.scrape.assert_called_once_with("windows3x")

    def test_apple2gs_zip_without_conf(self):
        path, pack = self.pack(make_apple)
        paired = exo_import.pairs(pack)
        self.assertEqual(paired, {"Game One.zip": None, "Game Two.zip": None})
        with contextlib.redirect_stdout(io.StringIO()):
            confs, _ = exo_import.convert_all(pack, paired)
            plan = exo_import.plan(pack, paired, confs)
        self.assertEqual((confs, plan["confs"]), ({}, []))
        self.assertEqual(len(plan["zips_new"]), 2)
        code, _ = self.run_import(path)
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(os.path.join(self.root, "apple2gs", "Game One.zip")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "os")))

    def test_import_fills_exo_metadata_after_scrape(self):
        path, _ = self.pack(make_apple)
        with zipfile.ZipFile(os.path.join(path, "Content", "XOAppleIIGSMetadata.zip"), "w") as z:
            z.writestr("xml/all/Apple IIGS.xml", "<LaunchBox><Game><Title>Game One</Title>"
                       "<ApplicationPath>eXo\\x\\Game One.bat</ApplicationPath></Game></LaunchBox>")
        self.assertTrue(exo_import.find_pack(path).images)
        with mock.patch.object(exo_import.ui, "confirm", return_value=True):
            code, out = self.run_import(path)
        self.assertEqual(code, 0)
        self.assertIn("Filled 1 game(s)", out)
        with open(os.path.join(self.root, "scrapes", "apple2gs", "metadata.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["Game One.zip"]["name"], "Game One")

    def test_dry_run_writes_nothing(self):
        for make, bucket in ((make_win3x, "windows3x"), (make_apple, "apple2gs")):
            with self.subTest(bucket=bucket):
                path = os.path.join(self.tmp.name, bucket)
                make(path)
                before = snapshot(path)
                code, _ = self.run_import(path, dry_run=True)
                self.assertEqual(code, 0)
                self.assertFalse(os.path.exists(os.path.join(self.root, bucket)))
                self.assertFalse(os.path.exists(os.path.join(self.root, "os")))
                self.assertEqual(snapshot(path), before)
        self.scrape.assert_not_called()


if __name__ == "__main__":
    unittest.main()
