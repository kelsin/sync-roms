import json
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
        with self.assertRaises(ValueError) as cm:
            exo_download.batches([(1, "a", 9 * GIB, "k")], exo_download.MARGIN + 8 * GIB)
        self.assertEqual(str(cm.exception), "a needs 9.0 GB, and 8.0 GB is free once 10.0 GB is kept free")
        with self.assertRaises(ValueError) as cm:
            exo_download.batches([(1, "a", 1, "k")], GIB)
        self.assertIn("0 B is free", str(cm.exception))  # never a negative free

    def test_batches_never_exceed_the_cap(self):
        cap = exo_download.BATCH_CAP
        self.assertEqual(cap, 100 * GIB)
        files = [(i, f"f{i}", 30 * GIB, f"k{i}") for i in range(7)] + [(9, "big", 150 * GIB, "kb")]
        got = exo_download.batches(files, exo_download.MARGIN + 1000 * GIB)
        self.assertTrue(all(sum(f[2] for f in b) <= cap for b in got if len(b) > 1))
        self.assertIn([files[-1]], got)  # larger than the cap: a batch of its own
        self.assertEqual(sorted(f for b in got for f in b), sorted(files))

    def test_staged_files_lead_after_first(self):
        a, b, c = (1, "a", GIB, "ka"), (2, "b", GIB, "kb"), (3, "c", GIB, "kc")
        got = exo_download.batches([a, b, c], exo_download.MARGIN + 1000 * GIB, first={"c"}, staged={"b"})
        self.assertEqual(got, [[c, b, a]])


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
        if sys.platform == "win32":
            self.skipTest("the fake aria2c is a Python script with a shebang, which Windows can't run")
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

    def test_fetch_resumes_the_batch_and_prunes_the_rest(self):
        entries = [("eXo/eXoDOS/a.zip", 8), ("eXo/eXoDOS/b.zip", 6)]
        with self.assertRaises(RuntimeError):
            self.run_fetch("pack", entries, {"eXo/eXoDOS/a.zip", "eXo/eXoDOS/b.zip"}, FAKE_ARIA2C_PARTIAL="1")
        root = os.path.join(self.tmp.name, "stage")
        self.assertEqual(os.path.getsize(os.path.join(root, "pack/eXo/eXoDOS/a.zip")), 4)  # kept after the failure
        self.assertTrue(os.path.exists(os.path.join(root, "pack.aria2")))
        log = os.path.join(self.tmp.name, "log")
        self.run_fetch("pack", entries, {"eXo/eXoDOS/a.zip"}, FAKE_ARIA2C_LOG=log)
        with open(log) as f:
            run = json.loads(f.readline())
        self.assertIn("--continue=true", run["args"])
        self.assertIn("--check-integrity=true", run["args"])
        self.assertEqual((run["staged"], run["control"]), (["pack/eXo/eXoDOS/a.zip"], True))
        self.assertFalse(os.path.exists(os.path.join(root, "pack/eXo/eXoDOS/b.zip")))  # not this batch's: pruned

    def test_staged_files_counts_bytes_on_the_disk(self):
        t = exo_torrent.parse(torrent("pack", [("eXo/eXoDOS/a.zip", 8), ("eXo/eXoDOS/b.zip", 6)]), "stem")
        files = [(i, rel, size, "k") for i, rel, size in t.files]
        root = os.path.join(self.tmp.name, "stage")
        self.assertEqual(exo_download.staged_files(t, files, root), (0, set()))
        helpers.touch(os.path.join(root, "pack/eXo/eXoDOS/a.zip"), b"1234")
        self.assertEqual(exo_download.staged_files(t, files, root), (4, {"eXo/eXoDOS/a.zip"}))


if __name__ == "__main__":
    unittest.main()
