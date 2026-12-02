import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from helpers import DataDir, StorageFolder  # noqa: E402
from sync_roms import budget, estimate, inventory, store  # noqa: E402

GBA = {"bucket": "gba", "media": "cartridge", "portable": True, "generation": 6, "bios": {"files": ["a.bin", "shared.bin"]}}
GB = {"bucket": "gb", "media": "cartridge", "portable": True, "generation": 4, "bios": {"files": ["shared.bin"]}}
PS1 = {"bucket": "psx", "media": "disc", "generation": 5}
NDS = {"bucket": "nds", "media": "cartridge", "portable": True, "generation": 7}
SYS = [GBA, GB, PS1, NDS]
ids = lambda s: {x["bucket"] for x in s}  # noqa: E731


class Toggles(unittest.TestCase):
    def pred(self, key):
        fn = next(f for k, _, f in estimate.GROUPS if k == key)
        return lambda s: fn(s, {"nds"})

    def test_group_predicates(self):
        self.assertEqual(ids(s for s in SYS if self.pred("d")(s)), {"nds"})
        self.assertEqual(ids(s for s in SYS if self.pred("c")(s)), {"psx"})
        self.assertEqual(ids(s for s in SYS if self.pred("r")(s)), {"gba", "gb", "nds"})
        self.assertEqual(ids(s for s in SYS if self.pred("h")(s)), {"gba", "gb", "nds"})
        self.assertEqual([k for k, _, _ in estimate.GROUPS], list("dcrhmpe"))

    def test_kind_group_predicates(self):
        kinds = [{"bucket": "mame", "kind": "arcade"}, {"bucket": "dos", "kind": "computer"},
                 {"bucket": "doom", "kind": "engine"}, GBA]
        for key, bucket in (("m", "mame"), ("p", "dos"), ("e", "doom")):
            self.assertEqual(ids(s for s in kinds if self.pred(key)(s)), {bucket})
            self.assertEqual(estimate.toggle_group(set(), kinds, self.pred(key)), {bucket})
            self.assertEqual(estimate.toggle_group({bucket}, kinds, self.pred(key)), set())

    def test_toggle_group(self):
        on = estimate.toggle_group({"psx"}, SYS, self.pred("r"))
        self.assertEqual(on, {"psx", "gba", "gb", "nds"})
        self.assertEqual(estimate.toggle_group(on, SYS, self.pred("r")), {"psx"})
        self.assertEqual(estimate.toggle_group({"gba"}, SYS, self.pred("r")), {"gba", "gb", "nds"})  # some: all on

    def test_generations(self):
        self.assertEqual(estimate.generations(SYS + [{"bucket": "x"}]), [4, 5, 6, 7])
        self.assertEqual(estimate.at_or_below(SYS, 5), {"gb", "psx"})
        self.assertEqual(estimate.toggle_generation(set(), SYS, 6, None), {"gba"})
        self.assertEqual(estimate.toggle_generation({"gba"}, SYS, 6, None), set())
        self.assertEqual(estimate.toggle_generation(set(), SYS, 5, "below"), {"gb", "psx"})
        self.assertEqual(estimate.toggle_generation({"gb", "psx", "nds"}, SYS, 5, "below"), {"nds"})

    def test_systems_for_uses_the_layout(self):
        got = estimate.systems_for("spruce")
        self.assertIn("gba", ids(got))
        self.assertNotIn("ports", ids(got))
        self.assertTrue(all(s["folders"].get("spruce") for s in got))


class Everything(StorageFolder):
    def test_no_layout_counts_every_system_and_all_files(self):
        got = estimate.systems_for(None)
        self.assertEqual(len(got), len(store.repo_json("systems")))
        self.assertIn("ports", ids(got))

    def test_everything_counts_roms_all_scrapes_and_bios_once(self):
        a = {"bucket": "gba", "bios": {"files": ["x.bin"]}}
        b = {"bucket": "ports", "bios": {"files": ["x.bin"]}}
        self.put("ports/p.zip", 10)
        for key, n in (("scrapes/gba/metadata.json", 5), ("scrapes/gba/miximages/a.png", 7), ("scrapes/gba/spruce/a.qoi", 11),
                       ("scrapes/gba/matches.json", 13)):
            self.put(key, n)
        self.build()
        usages = estimate.sizes(None, [a, b])
        self.assertEqual((usages["gba"].bytes, usages["gba"].count), (1 + 2 + 5 + 7 + 11 + 13 + 3, 6))
        self.assertEqual((usages["ports"].bytes, usages["ports"].count), (10 + 3, 1))
        self.assertEqual(estimate.total(usages, {"gba", "ports"}, [a, b]).bytes, 3 + 10 + 36 + 3)

    def test_everything_is_partial_without_a_cache(self):
        self.assertTrue(estimate.sizes(None, [{"bucket": "gba"}])["gba"].partial)


class Totals(DataDir):
    def setUp(self):
        super().setUp()
        self.cache = {"gba/": {"gba/A.zip": 100}, "gb/": {"gb/B.gb": 10}, "psx/": {"psx/C.bin": 1000},
                      "BIOS/": {"BIOS/a.bin": 5, "BIOS/shared.bin": 7}}
        self.enterContext(mock.patch.object(inventory, "cached", lambda p: self.cache.get(p)))

    def test_shared_bios_counts_once_and_matches_card_usage(self):
        usages = estimate.sizes("other", SYS)
        self.assertEqual(tuple(usages["gba"]), (112, 1, False))
        got = estimate.total(usages, {"gba", "gb"}, SYS)
        card = {"layout": "other", "games": {s["bucket"]: {"full_system": True} for s in (GBA, GB)}}
        self.assertEqual(tuple(got), tuple(budget.card_usage(card, [GBA, GB])))
        self.assertEqual(got.bytes, 100 + 10 + 5 + 7)

    def test_only_enabled_systems_count(self):
        usages = estimate.sizes("other", SYS)
        self.assertEqual(tuple(estimate.total(usages, {"psx"}, SYS)), (1000, 1, False))
        self.assertEqual(tuple(estimate.total(usages, set(), SYS)), (0, 0, False))

    def test_partial_propagates(self):
        self.cache.pop("psx/")
        usages = estimate.sizes("other", SYS)
        self.assertTrue(usages["psx"].partial)
        self.assertTrue(estimate.total(usages, {"gba", "psx"}, SYS).partial)
        self.assertFalse(estimate.total(usages, {"gba"}, SYS).partial)
        self.cache.pop("BIOS/")
        self.assertTrue(estimate.total(estimate.sizes("other", SYS), {"gba"}, SYS).partial)


if __name__ == "__main__":
    unittest.main()
