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


PACKS = {make_win3x: ("eXoWin3x", "!Win3Xmetadata.zip"), make_apple: ("eXoAppleIIGS", "!AppleIIGSmetadata.zip")}


class PacksTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.scrape = self.enterContext(mock.patch.object(upload, "scrape_uploaded"))

    def pack(self, make, name="pack"):
        path = os.path.join(self.tmp.name, name)
        make(path)
        return path, self.pack_at(make, path)

    def pack_at(self, make, path):
        pack_name, metadata = PACKS[make]
        images = os.path.join(path, *exo_import.EXO_META[exo_import.PACKS[pack_name].kind].images)
        return exo_import.pack_at(pack_name, path, os.path.join(path, "Content", metadata),
                                  images if os.path.isfile(images) else None)

    def run_import(self, pack):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            return exo_import.import_batch(pack, None, None), out.getvalue()

    def test_pack_at_kinds(self):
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
        _, pack = self.pack(make_win3x)
        result, _ = self.run_import(pack)
        self.assertEqual(result.failed, 0)
        self.assertTrue(os.path.exists(os.path.join(self.root, "windows3x", "A (1993).zip")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "os", "dosbox", "conf", "windows3x", "A (1993).conf")))

    def test_apple2gs_zip_without_conf(self):
        path, pack = self.pack(make_apple)
        paired = exo_import.pairs(pack)
        self.assertEqual(paired, {"Game One.zip": None, "Game Two.zip": None})
        with contextlib.redirect_stdout(io.StringIO()):
            confs, _ = exo_import.convert_all(pack, paired)
            plan = exo_import.plan(pack, paired, confs)
        self.assertEqual((confs, plan["confs"]), ({}, []))
        self.assertEqual(len(plan["zips_new"]), 2)
        result, _ = self.run_import(pack)
        self.assertEqual(result.failed, 0)
        self.assertTrue(os.path.exists(os.path.join(self.root, "apple2gs", "Game One.zip")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "os")))

    def test_import_fills_exo_metadata_after_scrape(self):
        path, _ = self.pack(make_apple)
        with zipfile.ZipFile(os.path.join(path, "Content", "XOAppleIIGSMetadata.zip"), "w") as z:
            z.writestr("xml/all/Apple IIGS.xml", "<LaunchBox><Game><Title>Game One</Title>"
                       "<ApplicationPath>eXo\\x\\Game One.bat</ApplicationPath></Game></LaunchBox>")
        pack = self.pack_at(make_apple, path)
        self.assertTrue(pack.images)
        result, _ = self.run_import(pack)
        out = io.StringIO()
        with mock.patch.object(exo_import.ui, "confirm", return_value=True), contextlib.redirect_stdout(out):
            exo_import.offer_scrape(pack, result.uploaded)
        self.scrape.assert_called_once_with("apple2gs")
        self.assertIn("Filled 1 game(s)", out.getvalue())
        with open(os.path.join(self.root, "scrapes", "apple2gs", "metadata.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["Game One.zip"]["name"], "Game One")

if __name__ == "__main__":
    unittest.main()
