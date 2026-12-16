import helpers  # noqa: F401  (isolate first)
import os
import tempfile
import unittest
from unittest import mock

from sync_roms import collections as colls
from sync_roms import inventory, overlays

LISTING = {
    "os/overlays/640x480/germantacos/gb/640-480-gb-1.cfg": 80, "os/overlays/640x480/germantacos/gb/640-480-gb-1.png": 900,
    "os/overlays/640x480/germantacos/gba/640-480-gba-1.cfg": 80, "os/overlays/752x560/germantacos/gbc/a.cfg": 1,
    "os/overlays/480x800/custom/gb/gb.cfg": 86, "os/overlays/640x480/germantacos/gb/.DS_Store": 6,
    "os/overlays/640x480/": 0,
}
SPRUCE = os.path.join("/c", "RetroArch", ".retroarch", "overlay")


class Match(unittest.TestCase):
    def test_match_exact(self): self.assertEqual(overlays.match("640x480", ["640x480", "752x560"]), "640x480")
    def test_match_within_one_percent(self): self.assertEqual(overlays.match("750x560", ["640x480", "752x560"]), "752x560")
    def test_match_none_outside_one_percent(self): self.assertIsNone(overlays.match("960x720", ["1024x768"]))
    def test_match_never_rotated(self): self.assertIsNone(overlays.match("480x640", ["640x480"]))
    def test_match_closest_of_several(self): self.assertEqual(overlays.match("1000x1000", ["1009x1000", "1003x1000"]), "1003x1000")

    def test_match_bad_resolution(self):
        for bad in (None, "", "640", "axb", "0x0"):
            self.assertIsNone(overlays.match(bad, ["640x480"]))


class Listing(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(inventory, "files", lambda prefix, sizes=True: {k: v for k, v in LISTING.items() if k.startswith(prefix)})
        p.start()
        self.addCleanup(p.stop)

    def test_files_by_resolution_and_system(self):
        self.assertEqual(set(overlays.files({"resolution": "640x480"}, {"gb"})),
                         {"os/overlays/640x480/germantacos/gb/640-480-gb-1.cfg", "os/overlays/640x480/germantacos/gb/640-480-gb-1.png"})

    def test_files_no_device(self): self.assertEqual(overlays.files(None, {"gb"}), {})
    def test_packs_any_resolution(self): self.assertEqual(overlays.packs(), {"germantacos", "custom"})

    def test_card_root(self):
        self.assertEqual(overlays.card_root("spruce", "/c", "640x480"), os.path.join(SPRUCE, "640x480"))
        self.assertEqual(overlays.card_root("esde", "/c", "640x480"), os.path.join("/c", "Bezels", "retroarch"))
        self.assertIsNone(overlays.card_root("onion", "/c", "640x480"))

    def test_jobs_spruce_and_esde(self):
        spruce = overlays.jobs({"resolution": "750x560"}, {"gbc"}, "spruce", "/c")
        self.assertEqual(spruce, [("os/overlays/752x560/germantacos/gbc/a.cfg",
                                   os.path.join(SPRUCE, "752x560", "germantacos", "gbc", "a.cfg"), 1)])
        esde = overlays.jobs({"resolution": "480x800"}, {"gb"}, "esde", "/c")
        self.assertEqual(esde, [("os/overlays/480x800/custom/gb/gb.cfg", os.path.join("/c", "Bezels", "retroarch", "custom", "gb", "gb.cfg"), 86)])
        self.assertEqual(overlays.jobs({"resolution": "640x480"}, {"gb"}, "knulli", "/c"), [])


class Prune(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.root, True)
        self.keep = os.path.join(self.root, "germantacos", "gb", "keep.cfg")
        self.drop = os.path.join(self.root, "germantacos", "gb", "old.png")
        self.empty = os.path.join(self.root, "germantacos", "gba", "x.cfg")
        self.other = os.path.join(self.root, "tobographic", "x.cfg")
        self.loose = os.path.join(self.root, "loose.cfg")
        for p in (self.keep, self.drop, self.empty, self.other, self.loose):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w").close()

    def test_prune_removes_unwanted_in_packs_only(self):
        got = overlays.prune(self.root, {self.keep}, {"germantacos"}, False, False)
        self.assertEqual(sorted(got), sorted([self.drop, self.empty]))
        self.assertTrue(os.path.exists(self.keep) and os.path.exists(self.other) and os.path.exists(self.loose))
        self.assertFalse(os.path.exists(self.drop))
        self.assertFalse(os.path.exists(os.path.dirname(self.empty)))

    def test_prune_removes_empty_pack_folder(self):
        overlays.prune(self.root, set(), {"germantacos"}, False, False)
        self.assertFalse(os.path.exists(os.path.join(self.root, "germantacos")))

    def test_prune_keep_and_dry_run_remove_nothing(self):
        a = overlays.prune(self.root, {self.keep}, {"germantacos"}, True, False)
        b = overlays.prune(self.root, {self.keep}, {"germantacos"}, False, True)
        self.assertEqual(sorted(a), sorted(b))
        self.assertEqual(len(a), 2)
        self.assertTrue(os.path.exists(self.drop) and os.path.exists(self.empty))

    def test_prune_hand_added_file_in_synced_system_is_removed(self):
        hand = os.path.join(self.root, "germantacos", "gb", "mine.cfg")
        open(hand, "w").close()
        self.assertIn(hand, overlays.prune(self.root, {self.keep}, {"germantacos"}, False, False))
        self.assertFalse(os.path.exists(hand))


class CardSystems(unittest.TestCase):
    def test_card_systems(self):
        systems = [{"bucket": b} for b in ("gb", "snes", "gba", "nes")]
        card = {"games": {"gb": [{"bucket": "gb/a.gb"}], "snes": {"full_system": True}},
                "collections": ["c"], "systems_off": ["gb"]}
        coll = {"id": "c", "name": "C", "games": [{"system": "gba", "bucket": "gba/b.gba", "title": "B"}]}
        with mock.patch.object(colls, "load_collections", lambda: [coll]):
            self.assertEqual(overlays.card_systems(card, systems), {"snes", "gba"})


if __name__ == "__main__":
    unittest.main()
