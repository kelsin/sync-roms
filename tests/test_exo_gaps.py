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
        with mock.patch.object(inventory, "files", side_effect=OSError("down")):
            with self.assertRaises(SystemExit) as cm:
                self.run_gaps()
        self.assertEqual(cm.exception.code, 3)


if __name__ == "__main__":
    unittest.main()
