import contextlib
import io
import os
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import exo_import, inventory, scummvm_detect, scummvm_games, upload  # noqa: E402

B_DAT = b"b" * 300
DETECTED = {"a.dat": ["scumm:a"], "b.dat": ["engb:b"], "c.z5": []}


def write_zip(path, members):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)


def make_pack(root):
    games = os.path.join(root, "eXo", "eXoScummVM")
    os.makedirs(games)
    write_zip(os.path.join(games, "A (DOS).zip"), {"A (DOS)/A (DOS)/a.dat": b"a" * 100, "A (DOS)/A (DOS)/platform.txt": b"x"})
    write_zip(os.path.join(games, "B (Multi-Platform).zip"), {
        "B (Multi-Platform)/B (Amiga)/b.adf": b"adf", "B (Multi-Platform)/B (DOS CD)/b.dat": B_DAT})
    write_zip(os.path.join(games, "C (IF).zip"), {"C (IF)/C (IF)/c.z5": b"c"})
    os.makedirs(os.path.join(root, "eXo", "util"))
    write_zip(os.path.join(root, "eXo", "util", "utilSVM.zip"), {
        "scummvm.txt": "A (DOS);scumm:a;scummvm.exe\nB (Multi-Platform);b;2.9.0\\scummvm.exe\n"})


def snapshot(root):
    return sorted((os.path.relpath(os.path.join(d, f), root), os.stat(os.path.join(d, f)).st_mtime_ns)
                  for d, _, fs in os.walk(root) for f in fs)


class ScummvmImportTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.pack_dir = os.path.join(self.tmp.name, "pack")
        make_pack(self.pack_dir)
        self.pack = self.pack_at()
        self.scrape = self.enterContext(mock.patch.object(upload, "scrape_uploaded"))
        self.calls = []

        def fake_detect(path, exe):
            self.calls.append(sorted(os.listdir(path)))
            return next((ids for f, ids in DETECTED.items() if os.path.exists(os.path.join(path, f))), [])
        self.detect = self.enterContext(mock.patch.object(scummvm_detect, "detect", side_effect=fake_detect))
        self.binary = self.enterContext(mock.patch.object(scummvm_detect, "binary", return_value="scummvm"))

    def pack_at(self, images=None):
        return exo_import.pack_at("eXoScummVM", self.pack_dir, os.path.join(self.pack_dir, "eXo", "util", "utilSVM.zip"), images)

    def run_import(self, names=None):
        """Every zip of the pack (or names) as one batch."""
        names = names or sorted(os.listdir(os.path.join(self.pack_dir, "eXo", "eXoScummVM")))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            result = exo_import.scummvm_batch(self.pack, names)
        return result, out.getvalue()

    def scrape_offer(self, result):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(exo_import.ui, "ASSUME_YES", True):
            exo_import.offer_scrape(self.pack, result.uploaded)
        return out.getvalue()

    def test_images_zip_found_and_filled_after_the_scrape(self):
        meta = os.path.join(self.pack_dir, "Content", "XOScummVMMetadata.zip")
        os.makedirs(os.path.dirname(meta))
        write_zip(meta, {})
        self.pack = self.pack_at(meta)
        order = []
        self.scrape.side_effect = lambda b: order.append("scrape")
        result, _ = self.run_import()
        with mock.patch.object(exo_import.scummvm_exo_meta, "fill",
                               side_effect=lambda pack, zips, dry: order.append("fill") or len(zips)) as fill:
            out = self.scrape_offer(result)
        self.assertEqual((result.failed, order), (0, ["scrape", "fill"]))
        self.assertEqual(fill.call_args.args[0].images, meta)
        self.assertEqual(fill.call_args.args[1], ["A (DOS).zip", "B (Multi-Platform).zip", "C (IF).zip"])
        self.assertIn("Filled 3 game(s)", out)

    def test_no_images_zip_skips_the_fill_with_a_note(self):
        result, _ = self.run_import()
        with mock.patch.object(exo_import.scummvm_exo_meta, "fill") as fill:
            out = self.scrape_offer(result)
        fill.assert_not_called()
        self.assertIn("XOScummVMMetadata.zip", out)

    def test_scummvm_batch_detects_only_named(self):
        pack = exo_import.pack_at("eXoScummVM", self.pack_dir, self.pack.metadata, None)
        self.assertEqual(pack, self.pack)
        helpers.touch(os.path.join(self.root, "scummvm", "C (IF).zip"), b"stored")
        with contextlib.redirect_stdout(io.StringIO()):
            result = exo_import.scummvm_batch(pack, ["A (DOS).zip"])
        self.assertEqual((result.uploaded, result.failed), (["scummvm/A (DOS).zip"], 0))
        self.assertEqual(list(scummvm_games.load()), ["A (DOS).zip"])
        self.assertEqual(len(self.calls), 1)

    def test_entries(self):
        zips = ["A (DOS).zip", "B (Multi-Platform).zip", "C (IF).zip"]
        with contextlib.redirect_stdout(io.StringIO()):
            entries, report = exo_import.scummvm_entries(self.pack, zips, "scummvm")
        self.assertEqual(entries["B (Multi-Platform).zip"], {"version": "B (DOS CD)", "id": "engb:b", "size": len(B_DAT)})
        self.assertEqual(entries["A (DOS).zip"], {"version": "A (DOS)", "id": "scumm:a", "size": 100})
        self.assertNotIn("C (IF).zip", entries)
        self.assertEqual(report["none"], ["C (IF).zip"])
        self.assertEqual(report["picked"], ["B (Multi-Platform).zip: B (DOS CD)"])
        self.assertIn(["a.dat"], self.calls)  # the side file wasn't unpacked

    def bad_zip(self):
        helpers.touch(os.path.join(self.pack_dir, "eXo", "eXoScummVM", "D (DOS).zip"), b"not a zip")

    def test_a_zip_that_cant_be_read_is_reported_and_the_rest_go_on(self):
        self.bad_zip()
        with contextlib.redirect_stdout(io.StringIO()):
            entries, report = exo_import.scummvm_entries(self.pack, ["D (DOS).zip", "A (DOS).zip"], "scummvm")
        self.assertEqual(list(entries), ["A (DOS).zip"])
        self.assertEqual(report["bad zip"], ["D (DOS).zip"])

    def test_a_zip_that_cant_be_read_is_not_uploaded(self):
        self.bad_zip()
        result, _ = self.run_import()
        self.assertEqual(result.failed, 0)
        self.assertEqual(result.report["kinds"]["bad zip"], ["D (DOS).zip"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "scummvm", "D (DOS).zip")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "scummvm", "A (DOS).zip")))

    def test_import_writes_zips_and_games_json(self):
        result, _ = self.run_import()
        self.assertEqual(result.failed, 0)
        for name in ("A (DOS).zip", "B (Multi-Platform).zip", "C (IF).zip"):
            with open(os.path.join(self.pack_dir, "eXo", "eXoScummVM", name), "rb") as f:
                with open(os.path.join(self.root, "scummvm", name), "rb") as g:
                    self.assertEqual(g.read(), f.read())
        inventory.reset()
        self.assertEqual(scummvm_games.load(), {
            "A (DOS).zip": {"version": "A (DOS)", "id": "scumm:a", "size": 100},
            "B (Multi-Platform).zip": {"version": "B (DOS CD)", "id": "engb:b", "size": len(B_DAT)}})
        self.assertFalse([d for d, _, fs in os.walk(os.path.join(self.root, "scummvm")) if d != os.path.join(self.root, "scummvm")])

    def test_changed_zip_is_detected_again(self):
        self.run_import()
        self.detect.reset_mock()
        write_zip(os.path.join(self.pack_dir, "eXo", "eXoScummVM", "A (DOS).zip"),
                  {"A (DOS)/A (DOS)/a.dat": b"a" * 5000})
        inventory.reset()
        with mock.patch.object(upload, "run_uploads", wraps=upload.run_uploads) as ran:
            self.run_import(["A (DOS).zip"])
        self.assertEqual(self.detect.call_count, 1)
        self.assertEqual([j[0] for j in ran.call_args[0][0]], ["scummvm/A (DOS).zip"])
        inventory.reset()
        self.assertEqual(scummvm_games.load()["A (DOS).zip"]["size"], 5000)

    def test_no_scummvm_stops_before_uploading(self):
        self.binary.return_value = None
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            self.run_import()
        self.assertIn("brew install --cask scummvm-app", err.getvalue())
        self.assertFalse(os.path.exists(os.path.join(self.root, "scummvm")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "os")))

    def test_never_writes_the_pack(self):
        before = snapshot(self.pack_dir)
        self.run_import()
        self.assertEqual(snapshot(self.pack_dir), before)


if __name__ == "__main__":
    unittest.main()
