import io
import os
import struct
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import StorageDir  # noqa: E402
from sync_roms import inventory, rom_ids, runtime, s3  # noqa: E402


def header_3ds(title_id=0x000400000F700100):
    return b"\0" * 0x100 + b"NCSD" + b"\0" * 4 + struct.pack("<Q", title_id) + b"\0" * 0x40


class RomIds(StorageDir):
    def test_iso_and_rvz_ids(self):
        self.put("gc/A (USA).iso", b"GFZE01" + b"\0" * 100)
        self.put("gc/B (USA).rvz", b"RVZ\x01" + b"\0" * 0x54 + b"GALE01" + b"\0" * 10)
        self.assertEqual(rom_ids.index("gc"), {"GFZE01": ["gc/A (USA).iso"], "GALE01": ["gc/B (USA).rvz"]})

    def test_other_system_is_empty(self):
        self.put("gba/A.gba", b"GFZE01")
        self.assertEqual(rom_ids.index("gba"), {})

    def test_3ds_and_zip_ids(self):
        self.put("n3ds/X.3ds", header_3ds())
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("readme.txt", "hi")
            z.writestr("Y.3ds", header_3ds(0x0004000000123400) + b"\1" * 5000)
        self.put("3ds/Y.zip", buf.getvalue())
        self.assertEqual(rom_ids.index("n3ds"), {"000400000F700100": ["n3ds/X.3ds"]})
        self.assertEqual(rom_ids.index("3ds"), {"0004000000123400": ["3ds/Y.zip"]})

    def test_cache_rereads_only_changed(self):
        self.put("gc/A.iso", b"GFZE01" + b"\0" * 10)
        rom_ids.index("gc")
        real = s3.read_range
        with mock.patch.object(s3, "read_range", side_effect=real) as m:
            self.assertEqual(rom_ids.index("gc"), {"GFZE01": ["gc/A.iso"]})
            self.assertEqual(m.call_count, 0)
            self.put("gc/A.iso", b"GALE01" + b"\0" * 20)
            self.assertEqual(rom_ids.index("gc"), {"GALE01": ["gc/A.iso"]})
            self.assertGreater(m.call_count, 0)

    def test_unreadable_header_is_none(self):
        self.put("gc/A.iso", b"abc")
        self.assertEqual(rom_ids.index("gc"), {})
        self.assertEqual(self.read_cache()["ids"]["gc/A.iso"], [3, None])

    def test_read_error_is_not_cached(self):
        self.put("gc/A.iso", b"GFZE01" + b"\0" * 10)
        self.put("gc/B.iso", b"GALE01" + b"\0" * 10)
        real = s3.read_range

        def flaky(key, start, end):
            if key == "gc/A.iso":
                raise OSError("boom")
            return real(key, start, end)
        with mock.patch.object(s3, "read_range", flaky), mock.patch.object(rom_ids.ui, "warn") as warn:
            self.assertEqual(rom_ids.index("gc"), {"GALE01": ["gc/B.iso"]})
        self.assertEqual(warn.call_count, 1)
        self.assertIn("gc/A.iso", warn.call_args[0][0])
        self.assertNotIn("gc/A.iso", self.read_cache()["ids"])
        self.assertEqual(rom_ids.index("gc"), {"GFZE01": ["gc/A.iso"], "GALE01": ["gc/B.iso"]})

    def read_cache(self):
        import json
        with open(os.path.join(self.data, "cache", "rom-ids.json")) as f:
            return json.load(f)

    def test_playlist_disc_maps_to_m3u(self):
        self.put("gc/RE Zero (USA) (Disc 1).rvz", b"RVZ\x01" + b"\0" * 0x54 + b"GRZE08" + b"\0" * 10)
        self.put("gc/RE Zero (USA) (Disc 2).rvz", b"RVZ\x01" + b"\0" * 0x54 + b"GRZE08" + b"\0" * 10)
        self.put("gc/RE Zero (USA).m3u", b"x.rvz\n")
        self.assertEqual(rom_ids.index("gc"), {"GRZE08": ["gc/RE Zero (USA).m3u"]})


    def test_playlist_disc_without_the_m3u_keeps_its_key(self):
        self.put("gc/RE Zero (USA) (Disc 1).rvz", b"RVZ\x01" + b"\0" * 0x54 + b"GRZE08" + b"\0" * 10)
        self.put("gc/RE Zero (USA) (Disc 2).rvz", b"RVZ\x01" + b"\0" * 0x54 + b"GRZE08" + b"\0" * 10)
        self.assertEqual(rom_ids.index("gc"), {"GRZE08": ["gc/RE Zero (USA) (Disc 1).rvz",
                                                          "gc/RE Zero (USA) (Disc 2).rvz"]})

    def test_cache_is_per_storage(self):
        self.put("gc/A.iso", b"GFZE01" + b"\0" * 10)
        self.assertEqual(rom_ids.index("gc"), {"GFZE01": ["gc/A.iso"]})
        other = os.path.join(self.tmp.name, "other")
        os.makedirs(os.path.join(other, "gc"))
        with open(os.path.join(other, "gc", "A.iso"), "wb") as f:
            f.write(b"GALE01" + b"\0" * 10)  # same key and size, another game
        with mock.patch.object(runtime, "ROOT", other), mock.patch.object(s3, "_root_checked", other):
            inventory.reset()
            self.assertEqual(rom_ids.index("gc"), {"GALE01": ["gc/A.iso"]})
        inventory.reset()
        self.assertEqual(rom_ids.index("gc"), {"GFZE01": ["gc/A.iso"]})
        self.assertEqual(self.read_cache()["source"], self.root)


if __name__ == "__main__":
    unittest.main()
