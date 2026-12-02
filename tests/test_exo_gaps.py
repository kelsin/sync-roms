import argparse
import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from unittest import mock  # noqa: E402
from sync_roms import exo_gaps, ignore, inventory  # noqa: E402
from test_exo_archive import make_pack  # noqa: E402
from test_exo_import import snapshot  # noqa: E402

TORRENT = (b"d8:announce3:url4:infod5:filesld6:lengthi5e4:pathl1:a5:b.txteed6:lengthi7e4:pathl5:c.zipeee4:name4:packee")


class GapsTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.pack_root = os.path.join(self.tmp.name, "pack")
        make_pack(self.pack_root)

    def run_gaps(self, torrent=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = exo_gaps.gaps_command(argparse.Namespace(path=self.pack_root, torrent=torrent))
        return code, out.getvalue()

    def test_bdecode_and_torrent_files(self):
        self.assertEqual(exo_gaps.bdecode(b"d1:ai1e1:bl1:xi-2eee"), {"a": 1, "b": [b"x", -2]})
        self.assertEqual(exo_gaps.torrent_files(TORRENT), {"a/b.txt": 5, "c.zip": 7})
        self.assertEqual(exo_gaps.torrent_files(b"d4:infod6:lengthi3e4:name1:xee"), {"x": 3})
        for bad in (b"i1", b"d1:ae", b"5:ab", b"i1ejunk", b""):
            with self.assertRaises(ValueError):
                exo_gaps.bdecode(bad)

    def test_bad_torrents_raise_value_error(self):
        for bad in (b"de", b"d4:infoi1ee", b"d4:infod5:filesi1eee", b"d4:infod5:filesli1eeee",
                    b"d4:infod5:filesld6:lengthi1eeeee", b"d4:infod5:filesld6:lengthi1e4:pathli1eeeeee",
                    b"d4:infod5:filesld6:lengthi1e4:pathleeeee", b"l" * 5000 + b"e" * 5000, b"[]"):
            with self.assertRaises(ValueError, msg=bad[:30]):
                exo_gaps.torrent_files(bad)

    def test_padding_skipped(self):
        data = (b"d4:infod5:filesld6:lengthi5e4:pathl1:aeed4:attr1:p6:lengthi3e4:pathl4:.pad1:0eee4:name1:xee")
        self.assertEqual(exo_gaps.torrent_files(data), {"a": 5})

    def test_command_bad_torrent_exits_2(self):
        bad = os.path.join(self.tmp.name, "bad.torrent")
        with open(bad, "wb") as f:
            f.write(b"junk")
        for path in (bad, os.path.join(self.tmp.name, "missing.torrent")):
            with self.assertRaises(SystemExit) as cm:
                self.run_gaps(path)
            self.assertEqual(cm.exception.code, 2)

    def test_drive_gaps(self):
        expected = {"Content/Manual.pdf": 6, "Content/IFBooks.zip": 99, "gone.txt": 1,
                    "eXo/eXoWin3x/A.zip": 7, "eXo/eXoWin3x/run.bat": 1, "eXo/util/tool.exe": 5, "Content/LaunchBox.zip": 1,
                    "Content/Dependencies/x.dll": 1}
        g = exo_gaps.drive_gaps(expected, self.pack_root)
        self.assertEqual(g, {"missing": ["gone.txt"], "short": ["Content/IFBooks.zip"], "extra": []})
        os.remove(os.path.join(self.pack_root, "Content", "Manual.pdf"))
        self.assertEqual(exo_gaps.drive_gaps({"Content/IFBooks.zip": 5}, self.pack_root)["extra"],
                         sorted(r for r in ("Content/LaunchBox.zip", "Content/Dependencies/x.dll", "eXo/eXoWin3x/A.zip",
                                            "eXo/eXoWin3x/run.bat", "eXo/util/tool.exe")))

    def test_storage_gaps_skips_rules(self):
        listing = {"Content/Manual.pdf": 6, "Content/IFBooks.zip": 1}
        got = exo_gaps.storage_gaps("eXoWin3x", self.pack_root, listing, {})
        self.assertEqual(got, ["Content/IFBooks.zip", "eXo/util/tool.exe", "windows3x/A.zip"])
        self.assertNotIn("Content/LaunchBox.zip", got)
        got = exo_gaps.storage_gaps("eXoWin3x", self.pack_root, listing, {"windows3x/A.zip": 7})
        self.assertNotIn("windows3x/A.zip", got)

    def test_storage_gaps_skips_ignored_zips(self):
        self.enterContext(mock.patch.object(ignore, "_keys", frozenset({"windows3x/A.zip"})))
        got = exo_gaps.storage_gaps("eXoWin3x", self.pack_root, {}, {})
        self.assertNotIn("windows3x/A.zip", got)

    def test_command_exit_codes(self):
        for key, data in (("os/exo/eXoWin3x/Content/Manual.pdf", b"manual"), ("os/exo/eXoWin3x/Content/IFBooks.zip", b"books"),
                          ("os/exo/eXoWin3x/eXo/util/tool.exe", b"tool!")):
            self.put(key, data)
        code, _ = self.run_gaps()
        self.assertEqual(code, 1)  # the game zip isn't in windows3x/
        self.put("windows3x/A.zip", b"zipdata")
        inventory.reset()
        before = snapshot(self.root)
        code, out = self.run_gaps()
        self.assertEqual((code, snapshot(self.root)), (0, before))
        self.assertIn("No gaps", out)
        torrent = os.path.join(self.tmp.name, "p.torrent")
        with open(torrent, "wb") as f:
            f.write(TORRENT)
        code, out = self.run_gaps(torrent)
        self.assertEqual(code, 1)
        self.assertIn("a/b.txt", out)
        self.assertEqual(snapshot(self.root), before)


if __name__ == "__main__":
    unittest.main()
