import io
import json
import os
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import StorageDir  # noqa: E402
from sync_roms import drivers, serials  # noqa: E402

DAT = """<?xml version="1.0"?><datafile>
<game name="Wipeout Pulse (Asia) (En,Fr,De,Es,It)"><serial>UCAS 40179, UCKS 45078</serial></game>
<game name="Wipeout Pulse (Europe, Australia) (En,Fr,De,Es,It)"><serial>UCES-00465, UCES-00465/ANZ, UCES-00465/P</serial></game>
<game name="Wipeout Pulse (USA) (En,Fr,De,Es,It)"><serial>UCUS-98712</serial></game>
<game name="Wipeout Pulse (USA) (En,Fr,De,Es,It) (Beta)"><serial>UCUS-98712</serial></game>
<game name="Other (USA)"><serial>SCUS 97258</serial></game>
</datafile>"""
USA = "Wipeout Pulse (USA) (En,Fr,De,Es,It)"


def dat_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Sony - PlayStation Portable.dat", DAT)
    return buf.getvalue()


class Serials(StorageDir):
    def setUp(self):
        super().setUp()
        serials.reset()
        self.addCleanup(serials.reset)

    def test_parse_splits_and_normalizes(self):
        got = serials.parse(DAT)
        self.assertEqual(got["UCES00465"], ["Wipeout Pulse (Europe, Australia) (En,Fr,De,Es,It)"])
        self.assertEqual(got["UCUS98712"], [USA, USA + " (Beta)"])
        self.assertEqual(got["UCAS40179"], ["Wipeout Pulse (Asia) (En,Fr,De,Es,It)"])
        self.assertEqual(got["SCUS97258"], ["Other (USA)"])

    def refreshed(self):
        with mock.patch.object(drivers, "can_write", return_value=True), \
                mock.patch.object(serials, "download", return_value=DAT):
            serials.refresh("psp")

    def test_lookup_exact(self):
        self.refreshed()
        self.assertEqual(serials.lookup("psp", "UCUS98712", {USA}), USA)

    def test_lookup_other_region(self):
        self.refreshed()
        self.assertEqual(serials.lookup("psp", "UCES00465", {USA}), USA)

    def test_lookup_none(self):
        self.refreshed()
        self.assertIsNone(serials.lookup("psp", "NOPE00000", {USA}))
        self.assertIsNone(serials.lookup("ps2", "UCUS98712", {USA}))

    def test_psx_is_a_serial_system(self):
        self.assertIn("psx", serials.SYSTEMS)

    def test_lookup_psx(self):
        ff7 = "Final Fantasy VII (USA) (Disc 1)"
        self.put("scrapes/psx/serials.json", json.dumps({"SCUS94163": [ff7]}).encode())
        self.assertEqual(serials.lookup("psx", "SCUS94163", {ff7}), ff7)

    def test_load_reads_storage_once(self):
        self.refreshed()
        with mock.patch.object(serials.inventory, "tag", wraps=serials.inventory.tag) as tag:
            serials.lookup("psp", "UCUS98712", {USA})
            serials.lookup("psp", "UCES00465", {USA})
        self.assertEqual(tag.call_count, 1)

    def test_missing_only_without_a_list(self):
        self.assertTrue(serials.missing("psp"))
        self.refreshed()
        self.assertFalse(serials.missing("psp"))
        self.put("scrapes/ps2/serials.json", b"{not json")  # unreadable, not missing: warned about instead
        with mock.patch.object(serials.ui, "warn"):
            self.assertFalse(serials.missing("ps2"))

    def test_load_invalid_json_warns(self):
        self.put("scrapes/psp/serials.json", b"{not json")
        with mock.patch.object(serials.ui, "warn") as warn:
            self.assertEqual(serials.load("psp"), {})
        warn.assert_called_once()

    def test_load_download_error_warns(self):
        self.put("scrapes/psp/serials.json", b"{}")
        with mock.patch.object(serials.s3, "download", side_effect=OSError("boom")), \
                mock.patch.object(serials.ui, "warn") as warn:
            self.assertEqual(serials.load("psp"), {})
        warn.assert_called_once()

    def test_refresh_writes_storage(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = dat_zip()
        with mock.patch.object(drivers, "can_write", return_value=True), \
                mock.patch("urllib.request.urlopen", return_value=resp):
            self.assertEqual(serials.refresh("psp"), 5)
        self.assertEqual(self.read_json("scrapes/psp/serials.json")["UCUS98712"], [USA, USA + " (Beta)"])

    def test_download_over_the_cap_fails_clearly(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.side_effect = lambda n=-1: b"x" * (n if n >= 0 else serials.MAX_BYTES + 10)
        with mock.patch("urllib.request.urlopen", return_value=resp), \
                self.assertRaisesRegex(ValueError, "the Redump list is larger than 64 MiB"):
            serials.download("psp")

    def test_dry_run_writes_nothing(self):
        with mock.patch.object(serials, "download", return_value=DAT):
            self.assertEqual(serials.refresh("psp", dry_run=True), 5)
        self.assertFalse(os.path.exists(os.path.join(self.root, "scrapes")))

    def test_refresh_refuses_read_only(self):
        with mock.patch.object(drivers, "can_write", return_value=False), \
                mock.patch.object(serials, "download") as d:
            with self.assertRaises(ValueError):
                serials.refresh("psp")
        d.assert_not_called()


if __name__ == "__main__":
    unittest.main()
