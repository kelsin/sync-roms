import argparse
import contextlib
import io
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from unittest import mock  # noqa: E402
from sync_roms import exo_gaps, inventory  # noqa: E402
from test_exo_torrent import torrent  # noqa: E402

ENTRIES = [("eXo/eXoDOS/A.zip", 3), ("eXo/eXoDOS/B.zip", 4), ("Content/Manual.pdf", 5), ("Content/Other.pdf", 6)]


class GapsTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.put("os/exo/eXoDOS.torrent", torrent("eXoDOS", ENTRIES))

    def fill(self, **skip):
        for key, size in (("dos/A.zip", 3), ("dos/B.zip", 4), ("os/exo/eXoDOS/Content/Manual.pdf", 5),
                          ("os/exo/eXoDOS/Content/Other.pdf", 6)):
            if key not in skip.get("skip", ()):
                self.put(key, b"x" * size)

    def run_gaps(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = exo_gaps.gaps_command(argparse.Namespace(torrent="eXoDOS"))
        return code, out.getvalue()

    def test_no_gaps_exits_0(self):
        self.fill()
        code, out = self.run_gaps()
        self.assertEqual(code, 0)
        self.assertIn("No gaps", out)

    def test_lists_each_section_exits_1(self):
        self.fill(skip=("dos/B.zip", "os/exo/eXoDOS/Content/Other.pdf"))
        self.put("dos/A.zip", b"xx")
        self.put("os/exo/eXoDOS/Content/Manual.pdf", b"x")
        self.put("os/exo/eXoDOS/old.txt", b"x")
        self.put("os/exo/eXoDOS/manifest.json", json.dumps({"files": {"old.txt": 1}, "games": {}}).encode())
        code, out = self.run_gaps()
        self.assertEqual(code, 1)
        for heading in ("Missing games: 1", "Different size: 2", "Missing files: 1", "Would be deleted: 1"):
            self.assertIn(heading, out)
        for item in ("dos/B.zip", "dos/A.zip", "os/exo/eXoDOS/Content/Other.pdf", "os/exo/eXoDOS/old.txt"):
            self.assertIn(item, out)

    def test_storage_error_exits_3(self):
        real = inventory.files

        def files(prefix, sizes=True, **kwargs):
            if prefix == "dos/":
                raise OSError("down")
            return real(prefix, sizes, **kwargs)
        with mock.patch.object(inventory, "files", side_effect=files):
            with self.assertRaises(SystemExit) as cm:
                self.run_gaps()
        self.assertEqual(cm.exception.code, 3)

    def test_other_torrents_manifest_protects_a_dropped_key(self):
        self.fill()
        self.put("dos/X.zip", b"xx")
        self.put("os/exo/eXoDOS/manifest.json", json.dumps({"files": {}, "games": {"eXo/eXoDOS/X.zip": 2}}).encode())
        self.put("os/exo/eXoDOS2.torrent", torrent("eXoDOS", [("eXo/eXoDOS/X.zip", 2)]))
        self.put("os/exo/eXoDOS2/manifest.json", json.dumps({"files": {}, "games": {"eXo/eXoDOS/X.zip": 2}}).encode())
        code, out = self.run_gaps()
        self.assertEqual((code, "Would be deleted: 0" in out, "dos/X.zip" in out), (0, True, False))
        os.remove(os.path.join(self.root, "os/exo/eXoDOS2/manifest.json"))
        inventory.reset()
        code, out = self.run_gaps()
        self.assertEqual((code, "Would be deleted: 1" in out), (1, True))

    def test_a_manifest_the_stale_cache_lacks_protects_a_moved_game(self):
        win9x = [("eXo/eXoWin9x/1995/A.zip", 3)]
        self.put("os/exo/eXoWin9x 95-97.torrent", torrent("95-97", win9x))
        self.put("windows9x/A.zip", b"xxx")
        self.put("windows9x/Moved.zip", b"xx")
        self.put("os/exo/eXoWin9x 95-97/manifest.json", json.dumps(
            {"files": {}, "games": {"eXo/eXoWin9x/1995/A.zip": 3, "eXo/eXoWin9x/1996/Moved.zip": 2}}).encode())
        with contextlib.redirect_stdout(io.StringIO()):
            inventory.update(True)
        # another volume imported elsewhere since the cache was built, from a local .torrent never stored
        self.put("os/exo/eXoWin9x 98/manifest.json", json.dumps(
            {"files": {}, "games": {"eXo/eXoWin9x/1998/Moved.zip": 2}}).encode())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = exo_gaps.gaps_command(argparse.Namespace(torrent="eXoWin9x 95-97"))
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("Would be deleted: 0", out.getvalue())

    def test_a_game_the_stale_cache_lacks_is_no_gap(self):
        self.fill(skip=("dos/B.zip",))
        self.put("os/exo/eXoDOS/manifest.json", json.dumps(
            {"files": {"Content/Manual.pdf": 5, "Content/Other.pdf": 6}, "games": {"eXo/eXoDOS/A.zip": 3, "eXo/eXoDOS/B.zip": 4}}).encode())
        with contextlib.redirect_stdout(io.StringIO()):
            inventory.update(True)
        self.put("dos/B.zip", b"x" * 4)  # uploaded by another machine since the cache was built
        code, out = self.run_gaps()
        self.assertEqual(code, 0, out)
        self.assertIn("No gaps", out)

    def test_name_collisions_listed(self):
        self.put("os/exo/eXoWin9x 95-97.torrent", torrent("95-97", [("eXo/eXoWin9x/1995/S.zip", 3),
                                                                     ("eXo/eXoWin9x/1996/S.zip", 4)]))
        self.put("windows9x/S.zip", b"xxx")
        inventory.reset()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = exo_gaps.gaps_command(argparse.Namespace(torrent="eXoWin9x 95-97"))
        self.assertEqual(code, 1)
        self.assertIn("Name collisions, only the first imported: 1", out.getvalue())
        self.assertIn("eXo/eXoWin9x/1995/S.zip and eXo/eXoWin9x/1996/S.zip", out.getvalue())

    def test_malformed_manifest_lists_no_deletions(self):
        self.fill()
        for data in (b"{not json", b"[1, 2]", b'{"files": [], "games": {}}'):
            self.put("os/exo/eXoDOS/manifest.json", data)
            code, out = self.run_gaps()
            self.assertEqual((code, "Would be deleted: 0" in out), (0, True))


if __name__ == "__main__":
    unittest.main()
