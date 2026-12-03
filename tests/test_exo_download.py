import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from unittest import mock  # noqa: E402
from sync_roms import exo_download, exo_torrent  # noqa: E402
from test_exo_torrent import torrent  # noqa: E402

GIB = 2**30
FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "fake-aria2c")


class Batches(unittest.TestCase):
    def test_batches_fit_and_order(self):
        a, b, c = (1, "a", 4 * GIB, "ka"), (2, "b", 3 * GIB, "kb"), (3, "c", 5 * GIB, "kc")
        free = exo_download.MARGIN + 8 * GIB
        self.assertEqual(exo_download.batches([a, b, c], free), [[a, b], [c]])
        self.assertEqual(exo_download.batches([a, b, c], free, {"c"})[0][0], c)

    def test_batches_too_big_raises(self):
        with self.assertRaises(ValueError):
            exo_download.batches([(1, "a", 9 * GIB, "k")], exo_download.MARGIN + 8 * GIB)


class Fetch(helpers.StorageDir):
    def test_prune_removes_unselected(self):
        root = os.path.join(self.tmp.name, "stage")
        for rel in ("keep.zip", "d/drop.zip", "d/keep2.zip.aria2", "e/f/g.zip"):
            os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
            open(os.path.join(root, rel), "w").close()
        exo_download.prune(root, {"keep.zip"})
        self.assertEqual([(d, f) for d, _, f in os.walk(root)], [(root, ["keep.zip"])])
        self.assertEqual(os.listdir(root), ["keep.zip"])

    def run_fetch(self, name, entries, pick, **env):
        data = torrent(name, entries)
        t = exo_torrent.parse(data, "stem")
        batch = [(i, rel, size, "k") for i, rel, size in t.files if rel in pick]
        root = os.path.join(self.tmp.name, "stage")
        with mock.patch("sync_roms.external.find_tool", return_value=FAKE), mock.patch.dict(os.environ, env):
            exo_download.fetch(t, batch, root)
        return root

    def test_fetch_with_fake_aria2c(self):
        root = self.run_fetch("pack", [("eXo/eXoDOS/a.zip", 5), ("eXo/eXoDOS/b.zip", 7)], {"eXo/eXoDOS/a.zip"})
        self.assertEqual(os.path.getsize(os.path.join(root, "pack/eXo/eXoDOS/a.zip")), 5)
        self.assertFalse(os.path.exists(os.path.join(root, "pack/eXo/eXoDOS/b.zip")))
        self.assertEqual([(d, f) for d, _, f in os.walk(root) if f], [(os.path.join(root, "pack/eXo/eXoDOS"), ["a.zip"])])

    def test_fetch_win9x_flat(self):
        root = self.run_fetch("95-97", [("eXo/eXoWin9x/1995/A (1995).zip", 10), ("eXo/eXoWin9x/1996/B.zip", 3)],
                              {"eXo/eXoWin9x/1995/A (1995).zip"})
        self.assertEqual(os.path.getsize(os.path.join(root, "95-97/eXo/eXoWin9x/A (1995).zip")), 10)
        self.assertEqual([f for _, _, fs in os.walk(root) for f in fs], ["A (1995).zip"])

    def test_fetch_failure(self):
        with self.assertRaises(RuntimeError):
            self.run_fetch("pack", [("eXo/eXoDOS/a.zip", 5)], {"eXo/eXoDOS/a.zip"}, FAKE_ARIA2C_FAIL="1")


if __name__ == "__main__":
    unittest.main()
