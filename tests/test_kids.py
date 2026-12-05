import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
from sync_roms import inventory, kids, store  # noqa: E402

TAGS = {"tags": {"adult": {"name": "Adult", "emoji": "🔞"}, "rpg": {"name": "RPG", "emoji": "🗡"}}, "declined": {},
        "games": {"gba/a.zip": {"tags": ["adult"]}, "gba/b.zip": {"tags": ["rpg"]},
                  "gba/g.m3u": {"tags": ["adult", "rpg"], "files": ["gba/g (Disc 1).zip"]}}}


class KidsTest(helpers.StorageFolder):
    """gba/a.zip and gba/g.m3u (with its disc) are tagged adult; card "c" is a kids mode card unless a test says not."""

    def setUp(self):
        super().setUp()
        helpers.storage_tags(self, TAGS, self.root.name)
        self.card(kids_mode=True)

    def card(self, **entry):
        store.write_cards({"c": {"device": "full", "layout": "spruce", **entry}})

    def each(self, check):
        with self.subTest(cache=False):
            check()
        self.build()
        with self.subTest(cache=True):
            check()

    def test_off_card_hides_nothing(self):
        self.card()
        with kids.active("c"):
            self.assertIn("gba/a.zip", inventory.files("gba/"))
            self.assertFalse(kids.hidden())

    def test_on_card_hides_adult(self):
        def check():
            with kids.active("c"):
                self.assertEqual(inventory.files("gba/"), {"gba/b.zip": 2})
                self.assertEqual(inventory.stat(["gba/a.zip", "gba/b.zip"]), {"gba/b.zip": 2})
                self.assertEqual(inventory.files("gba/", ignored=True), {"gba/a.zip": 1, "gba/b.zip": 2})
        self.each(check)
        with kids.active("c"):
            self.assertEqual(inventory.cached("gba/"), {"gba/b.zip": 2})

    def test_record_files_hidden(self):
        with kids.active("c"):
            self.assertTrue(kids.is_hidden("gba/g.m3u"))
            self.assertTrue(kids.is_hidden("gba/g (Disc 1).zip"))
            self.assertFalse(kids.is_hidden("gba/b.zip"))

    def test_outside_context_nothing_hidden(self):
        self.assertFalse(kids.is_hidden("gba/a.zip"))
        self.assertEqual(inventory.files("gba/"), {"gba/a.zip": 1, "gba/b.zip": 2})

    def test_paused_hides_nothing(self):
        with kids.active("c"), kids.paused():
            self.assertEqual(kids.hidden(), frozenset())
            self.assertIn("gba/a.zip", inventory.files("gba/"))

    def test_exit_recomputes(self):
        self.card()
        with kids.active("c"):
            self.assertFalse(kids.is_hidden("gba/a.zip"))
            with kids.active("c"):
                store.update_card("c", kids_mode=True)
            self.assertTrue(kids.is_hidden("gba/a.zip"))
        self.assertFalse(kids.is_hidden("gba/a.zip"))

    def test_version_changes_with_state(self):
        self.build()
        outside = inventory.version()
        with kids.active("c"):
            on = inventory.version()
            self.assertNotEqual(on, outside)
            with kids.paused():
                self.assertNotEqual(inventory.version(), on)
        self.assertEqual(inventory.version(), outside)

    def test_version_ignores_cards_that_hide_nothing(self):
        store.write_cards({"c": {"device": "full", "layout": "spruce"}, "d": {"device": "full", "layout": "spruce"}})
        self.build()
        outside = inventory.version()
        for card in ("c", "d"):
            with kids.active(card):
                self.assertEqual(inventory.version(), outside)

    def test_listed_and_locked_drop_hidden(self):
        coll = {"name": "X", "games": [{"system": "gba", "bucket": "gba/a.zip", "title": "A"},
                                       {"system": "gba", "bucket": "gba/b.zip", "title": "B"}]}
        with kids.active("c"):
            self.assertEqual(store.listed({"games": [{"bucket": "gba/a.zip"}, {"bucket": "gba/b.zip"}]}), ["gba/b.zip"])
            locked = store.card_locked_games({"collections": ["x"]}, {"x": coll})
        self.assertEqual([g["bucket"] for g in locked["gba"]], ["gba/b.zip"])

    def test_relist_keeps_hidden_in_cache(self):
        self.build()
        with kids.active("c"):
            inventory.relist("gba/")
        self.assertEqual(inventory.cached("gba/"), {"gba/a.zip": 1, "gba/b.zip": 2})


    def test_uncached_finds_hidden(self):
        self.build()
        self.put("gba/g.m3u", 4)
        with kids.active("c"):
            self.assertEqual(inventory.uncached(["gba/g.m3u"]), {"gba/g.m3u"})


class KidsVitaTest(helpers.StorageFolder):
    """An adult Vita game with its DLC and update, beside another game with its own DLC; card "c" is in kids mode."""
    OTHER_DLC = "psvita/E [PCSE00001] [USA] [DLC-Y].zip"

    def setUp(self):
        super().setUp()
        for key in (helpers.VITA_GAME, helpers.VITA_DLC, helpers.VITA_UPDATE, helpers.VITA_OTHER, self.OTHER_DLC):
            self.put(key, 1)
        helpers.storage_tags(self, {"tags": {"adult": {"name": "Adult", "emoji": "🔞"}}, "declined": {},
                                    "games": {helpers.VITA_GAME: {"tags": ["adult"]}}}, self.root.name)
        store.write_cards({"c": {"device": "full", "layout": "spruce", "kids_mode": True}})

    def test_extras_of_a_hidden_game_are_hidden(self):
        for cache in (False, True):
            if cache:
                self.build()
            with self.subTest(cache=cache), kids.active("c"):
                self.assertEqual(set(inventory.files("psvita/")), {helpers.VITA_OTHER, self.OTHER_DLC})
                for key in (helpers.VITA_DLC, helpers.VITA_UPDATE):
                    self.assertTrue(kids.is_hidden(key))
                    self.assertIn(key, kids.hidden())
                self.assertFalse(kids.is_hidden(self.OTHER_DLC))
                self.assertEqual(store.listed({"games": [{"bucket": helpers.VITA_DLC}, {"bucket": self.OTHER_DLC}]}),
                                 [self.OTHER_DLC])

    def test_paused_hides_no_extras(self):
        with kids.active("c"), kids.paused():
            self.assertIn(helpers.VITA_DLC, inventory.files("psvita/"))


if __name__ == "__main__":
    unittest.main()
