import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from helpers import VITA_DLC as DLC, VITA_GAME as G, DataDir  # noqa: E402
from sync_roms import budget, ignore, inventory, kids, scrape_plan, scummvm_games, store  # noqa: E402

GBA = {"bucket": "gba", "name": "GBA"}
SIZES = {"gba/A.zip": 100, "gba/B.zip": 200, "gba/C.zip": 400}
SCRAPES = {"scrapes/gba/screenshots/A.png": 10, "scrapes/gba/onion/A.png": 3,
           "scrapes/gba/screenshots/B.png": 20}
VITA = {"bucket": "psvita", "name": "Vita"}
UPD = "psvita/G [PCSE00349] [USA] [PATCH] [v1.02] [NoNpDRM].zip"


def g(key):
    return {"title": key, "bucket": key}


class Budget(DataDir):
    def setUp(self):
        super().setUp()
        self.cache = {"gba/": SIZES, "scrapes/gba/": SCRAPES}
        for target, new in (("cached", lambda p: self.cache.get(p)), ):
            self.enterContext(mock.patch.object(inventory, target, new))

    def usage(self, card, layout="onion"):
        return budget.system_usage({"layout": layout, **card}, GBA)

    def test_rom_plus_layout_scrapes(self):
        self.assertEqual(tuple(self.usage({"games": {"gba": [g("gba/A.zip")]}}, "onion")), (103, 1, False))
        self.assertEqual(self.usage({"games": {"gba": [g("gba/A.zip")]}}, "esde").bytes, 110)

    def test_hidden_picks_are_not_counted(self):
        with mock.patch.object(kids, "hidden", return_value=frozenset({"gba/B.zip"})):
            self.assertEqual(tuple(self.usage({"games": {"gba": [g("gba/A.zip"), g("gba/B.zip")]}})), (103, 1, False))

    def test_an_unpacked_scummvm_game_costs_its_versions_size(self):
        self.cache["scummvm/"] = {"scummvm/G.zip": 100, "scummvm/N.zip": 70}
        svm = {"bucket": "scummvm", "name": "ScummVM"}
        card = {"games": {"scummvm": [g("scummvm/G.zip"), g("scummvm/N.zip")]}}
        with mock.patch.object(scummvm_games, "load", lambda: {"G.zip": {"version": "v", "id": "e:g", "size": 500}}):
            self.assertEqual(budget.system_usage({"layout": "spruce", **card}, svm).bytes, 570)
            self.assertEqual(budget.system_usage({"layout": "other", **card}, svm).bytes, 170)

    def test_layout_without_scrapes(self):
        self.assertEqual(self.usage({"games": {"gba": [g("gba/A.zip")]}}, "other").bytes, 100)

    def test_collection_games_honour_exclusions(self):
        fav = {"id": "fav", "name": "Fav", "games": [{"system": "gba", "bucket": "gba/C.zip"}, {"system": "gba", "bucket": "gba/A.zip"}]}
        with mock.patch("sync_roms.collections.load_collections", lambda: [fav]):
            u = self.usage({"games": {"gba": [g("gba/A.zip")]}, "collections": ["fav"],
                            "excluded": {"gba": ["gba/C.zip"]}}, "other")
        self.assertEqual((u.bytes, u.count), (100, 1))  # gba/C.zip is excluded

    def test_an_off_system_is_empty(self):
        for games in ([g("gba/A.zip")], {"full_system": True}):
            self.assertEqual(tuple(self.usage({"games": {"gba": games}, "systems_off": ["gba"]}, "onion")), (0, 0, False))

    def test_card_fetch_bytes_leaves_an_off_system_out(self):
        every = lambda s, keys: set(keys)  # noqa: E731
        for games in ([g("gba/A.zip")], {"full_system": True}):
            card = {"layout": "other", "games": {"gba": games}}
            self.assertGreater(budget.card_fetch_bytes(card, [GBA], every), 0)
            self.assertEqual(budget.card_fetch_bytes({**card, "systems_off": ["gba"]}, [GBA], every), 0)

    def test_card_usage_has_no_bios_for_an_off_system(self):
        self.cache["BIOS/"] = {"BIOS/gba_bios.bin": 16}
        gba = {**GBA, "bios": {"files": ["gba_bios.bin"]}}
        off = {"layout": "other", "games": {"gba": [g("gba/A.zip")]}, "systems_off": ["gba"]}
        self.assertEqual(budget.card_usage(off, [gba]).bytes, budget.card_usage({"layout": "other"}, [gba]).bytes)

    def test_old_set_references_count_nothing(self):
        u = self.usage({"games": {"gba": [g("gba/A.zip")], "sets": ["s"]}}, "other")
        self.assertEqual((u.bytes, u.count), (100, 1))

    def test_full_system(self):
        u = self.usage({"games": {"gba": {"full_system": True}}}, "other")
        self.assertEqual((u.bytes, u.count), (700, 3))

    def test_vita_game_costs_include_its_extras_and_count_once(self):
        self.cache["psvita/"] = {G: 1000, DLC: 20, UPD: 300}
        self.assertEqual(budget.game_costs({"layout": "other"}, VITA, [G]), ({G: 1320}, False))
        u = budget.system_usage({"layout": "other", "games": {"psvita": [g(G)]}}, VITA)
        self.assertEqual((u.bytes, u.count), (1320, 1))

    def test_vita_full_system_counts_each_file_once(self):
        self.cache["psvita/"] = {G: 1000, DLC: 20, UPD: 300}
        u = budget.system_usage({"layout": "other", "games": {"psvita": {"full_system": True}}}, VITA)
        self.assertEqual(u.bytes, 1320)

    def test_vita_listed_extras_count_once(self):
        self.cache["psvita/"] = {G: 1000, DLC: 20, UPD: 300}
        u = budget.system_usage({"layout": "other", "games": {"psvita": [g(G), g(DLC)]}}, VITA)
        self.assertEqual(u.bytes, 1320)
        self.assertEqual(budget.fetch_bytes(VITA, [G, DLC], lambda s, keys: set(keys)), 1320)

    def test_vita_fetch_counts_extras(self):
        self.cache["psvita/"] = {G: 1000, DLC: 20, UPD: 300}
        asked = []
        self.assertEqual(budget.fetch_bytes(VITA, [G], lambda s, keys: asked.extend(keys) or set(keys)), 1320)
        self.assertEqual(sorted(asked), sorted([G, DLC, UPD]))

    def test_fetch_with_no_keys_is_zero(self):
        self.assertEqual(budget.fetch_bytes(VITA, None, lambda s, keys: set(keys)), 0)

    def test_excluded(self):
        fav = {"id": "fav", "name": "Fav", "games": [{"system": "gba", "bucket": "gba/A.zip"}, {"system": "gba", "bucket": "gba/B.zip"}]}
        with mock.patch("sync_roms.collections.load_collections", lambda: [fav]):
            u = self.usage({"collections": ["fav"], "excluded": {"gba": ["gba/A.zip"]}}, "other")
        self.assertEqual((u.bytes, u.count), (200, 1))

    def test_full_usage_is_every_file_its_scrapes_and_the_system_bios(self):
        self.cache["BIOS/"] = {"BIOS/gba_bios.bin": 16, "BIOS/other.bin": 99}
        gba = {**GBA, "bios": {"files": ["gba_bios.bin"]}}
        card = {"layout": "esde", "games": {"gba": [g("gba/A.zip")]}, "excluded": {"gba": ["gba/B.zip"]}}
        self.assertEqual(tuple(budget.full_usage(card, gba)), (700 + 10 + 20 + 16, 3, False))  # picks don't matter
        self.cache.pop("BIOS/")
        self.assertEqual(tuple(budget.full_usage(card, gba)), (730, 3, True))
        self.cache.pop("gba/")
        self.assertEqual(tuple(budget.full_usage(card, GBA)), (0, 0, True))

    def test_full_system_ignores_exclusions_like_sync(self):
        u = self.usage({"games": {"gba": {"full_system": True}}, "excluded": {"gba": ["gba/A.zip"]}}, "other")
        self.assertEqual((u.bytes, u.count), (700, 3))

    def test_uncached_is_partial(self):
        self.cache.pop("gba/")
        u = self.usage({"games": {"gba": [g("gba/A.zip")]}}, "other")
        self.assertEqual(tuple(u), (0, 1, True))
        self.cache["gba/"] = SIZES
        self.cache.pop("scrapes/gba/")
        u = self.usage({"games": {"gba": [g("gba/A.zip")]}}, "esde")
        self.assertEqual(tuple(u), (100, 1, True))

    def test_card_usage_sums(self):
        u = budget.card_usage({"layout": "other", "games": {"gba": [g("gba/A.zip")]}}, [GBA, {"bucket": "ps2"}])
        self.assertEqual(tuple(u), (100, 1, False))  # ps2 has nothing picked, so its missing cache doesn't matter
        u = budget.card_usage({"layout": "other", "games": {"gba": [g("gba/A.zip")], "ps2": [g("ps2/X.iso")]}},
                              [GBA, {"bucket": "ps2"}])
        self.assertEqual(tuple(u), (100, 2, True))  # ps2 has no cache

    def test_card_usage_adds_bios_of_picked_systems_once(self):
        self.cache["BIOS/"] = {"BIOS/gba_bios.bin": 16, "BIOS/gb_bios.bin": 1, "BIOS/scph1001.bin": 512}
        gba = {**GBA, "bios": {"files": ["gba_bios.bin", "gb_bios.bin", "missing.bin"]}}
        gb = {"bucket": "gb", "bios": {"files": ["gb_bios.bin"]}}
        ps1 = {"bucket": "psx", "bios": {"files": ["scph1001.bin"]}}
        self.cache["gb/"] = {"gb/T.gb": 7}
        card = {"layout": "other", "games": {"gba": [g("gba/A.zip")], "gb": [g("gb/T.gb")]}}
        self.assertEqual(tuple(budget.card_usage(card, [gba, gb, ps1])), (100 + 7 + 17, 2, False))  # psx unpicked

    def test_bios_usage_counts_rom_folder_bios(self):
        self.cache["BIOS/"] = {"BIOS/gamate.zip": 5, "BIOS/a.bin": 2}
        gamate = {"bucket": "gamate", "bios": {"files": ["a.bin"], "rom_files": ["gamate.zip"]}}
        self.assertEqual(tuple(budget.bios_usage([gamate])), (7, 2, False))

    def test_bios_uncached_is_partial(self):
        gba = {**GBA, "bios": {"files": ["gba_bios.bin"]}}
        u = budget.card_usage({"layout": "other", "games": {"gba": [g("gba/A.zip")]}}, [gba])
        self.assertEqual(tuple(u), (100, 1, True))
        self.assertEqual(tuple(budget.bios_usage([GBA])), (0, 0, False))  # no BIOS needed: nothing to size

    def test_picked_game_not_in_storage_costs_nothing_and_is_not_partial(self):
        u = self.usage({"games": {"gba": [g("gba/A.zip"), g("gba/Gone.zip")]}}, "other")
        self.assertEqual(tuple(u), (100, 2, False))
        u = self.usage({"games": {"gba": [g("gba/A.zip"), g("gba/Gone.zip")]}}, "onion")
        self.assertEqual(tuple(u), (103, 2, False))

    def test_nothing_picked_is_not_partial(self):
        self.cache.clear()
        self.assertEqual(tuple(self.usage({})), (0, 0, False))

    def test_game_costs(self):
        costs, missing = budget.game_costs({"layout": "onion"}, GBA, ["gba/A.zip", "gba/B.zip", "gba/Z.zip"])
        self.assertEqual((costs, missing), ({"gba/A.zip": 103, "gba/B.zip": 200}, False))
        self.cache.pop("scrapes/gba/")
        self.assertEqual(budget.game_costs({"layout": "esde"}, GBA, ["gba/A.zip"]), ({"gba/A.zip": 100}, True))

    def test_system_usages_merges_the_lists_once(self):
        gb = {"bucket": "gb", "name": "GB"}
        self.cache["gb/"] = {"gb/T.gb": 7}
        card = {"layout": "onion", "games": {"gba": [g("gba/C.zip"), g("gba/A.zip"), g("gba/B.zip")], "gb": [g("gb/T.gb")]}}
        real, calls = store.merge_lists, []
        with mock.patch.object(store, "merge_lists", lambda *a: calls.append(a) or real(*a)):
            usages = budget.system_usages(card, [GBA, gb])
        self.assertEqual(len(calls), 1)
        self.assertEqual(usages, {"gba": budget.system_usage(card, GBA), "gb": budget.system_usage(card, gb)})
        self.assertEqual(tuple(usages["gba"]), (100 + 3 + 200 + 400, 3, False))

    def test_system_usages_computes_locked_games_once(self):
        gb = {"bucket": "gb", "name": "GB"}
        card = {"layout": "onion", "games": {"gba": [g("gba/A.zip")], "gb": [g("gb/T.gb")]}}
        real, calls = store.card_locked_games, []
        with mock.patch.object(store, "card_locked_games", lambda *a: calls.append(a) or real(*a)):
            budget.system_usages(card, [GBA, gb])
        self.assertEqual(len(calls), 1)

    def test_capacity(self):
        self.assertEqual(budget.card_capacity({"size": "512 GB"}), 512 * 10 ** 9)
        self.assertEqual(budget.card_capacity({"size": "1 TB"}), 10 ** 12)
        for bad in ({}, {"size": ""}, {"size": "lots"}, {"size": 5}, {"size": None}):
            self.assertIsNone(budget.card_capacity(bad))


class ScrapeIndex(DataDir):
    """A real cache tree: the scrape index is kept until sync-roms patches the cache or a new one is read."""

    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.tree = inventory.Tree("s", 0, {**SIZES, **SCRAPES}, {})
        self.asked = []
        real = inventory.cached
        for target, name, new in ((inventory, "current", lambda: self.tree), (ignore, "keys", frozenset),
                                  (inventory, "cached", lambda p: self.asked.append(p) or real(p))):
            self.enterContext(mock.patch.object(target, name, new))

    def costs(self, *keys):
        return budget.game_costs({"layout": "onion"}, GBA, list(keys))[0]

    def test_scrapes_are_split_once_per_cache(self):
        self.assertEqual(self.costs("gba/A.zip", "gba/B.zip"), {"gba/A.zip": 103, "gba/B.zip": 200})
        self.assertEqual(self.costs("gba/A.zip"), {"gba/A.zip": 103})
        self.assertEqual(self.asked.count("scrapes/gba/"), 1)

    def test_each_roms_scrape_bytes_are_priced_once_per_cache(self):
        priced = []
        real = scrape_plan.scrape_cost
        with mock.patch.object(scrape_plan, "scrape_cost", lambda *a, **kw: priced.append(a[2]) or real(*a, **kw)):
            self.costs("gba/A.zip")
            self.assertEqual(self.costs("gba/A.zip", "gba/B.zip"), {"gba/A.zip": 103, "gba/B.zip": 200})
        self.assertEqual(priced, ["A.zip", "B.zip"])

    def test_a_patch_drops_the_kept_scrapes(self):
        self.assertEqual(self.costs("gba/C.zip"), {"gba/C.zip": 400})
        inventory.wrote("scrapes/gba/onion/C.png", 9)
        self.assertEqual(self.costs("gba/C.zip"), {"gba/C.zip": 409})
        inventory.removed(["scrapes/gba/onion/A.png"])
        self.assertEqual(self.costs("gba/A.zip"), {"gba/A.zip": 100})

    def test_a_cache_read_again_drops_the_kept_scrapes(self):
        self.assertEqual(self.costs("gba/B.zip"), {"gba/B.zip": 200})
        self.tree = inventory.Tree("s", 0, {**SIZES, **SCRAPES, "scrapes/gba/onion/B.png": 4}, {})  # reset or update
        self.assertEqual(self.costs("gba/B.zip"), {"gba/B.zip": 204})

    def test_a_system_listing_is_read_once_per_cache(self):
        every = lambda s, keys: set(keys)  # noqa: E731
        self.assertEqual(budget.fetch_bytes(GBA, ["gba/A.zip", "gba/B.zip"], every), 300)
        self.assertEqual(budget.fetch_bytes(GBA, ["gba/C.zip"], every), 400)
        self.costs("gba/A.zip")
        self.assertEqual(self.asked.count("gba/"), 1)

    def test_a_patch_refreshes_the_kept_listing(self):
        every = lambda s, keys: set(keys)  # noqa: E731
        self.assertEqual(budget.fetch_bytes(GBA, ["gba/D.zip"], every), 0)
        inventory.wrote("gba/D.zip", 50)
        self.assertEqual(budget.fetch_bytes(GBA, ["gba/D.zip"], every), 50)
        self.assertEqual(self.costs("gba/D.zip"), {"gba/D.zip": 50})

    def test_vita_extras_are_scanned_only_for_vita(self):
        from sync_roms import vita
        every = lambda s, keys: set(keys)  # noqa: E731
        with mock.patch.object(vita, "extras", wraps=vita.extras) as scan:
            budget.fetch_bytes(GBA, ["gba/A.zip"], every)
            self.costs("gba/A.zip")
            self.assertEqual(scan.call_count, 0)
            self.tree = inventory.Tree("s", 1, {G: 1000, DLC: 300, **SIZES}, {})
            self.assertEqual(budget.fetch_bytes(VITA, [G], every), 1300)
            self.assertEqual(scan.call_count, 1)


if __name__ == "__main__":
    unittest.main()
