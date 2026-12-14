import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402,F401
from sync_roms import store  # noqa: E402


class CollectionModeTest(unittest.TestCase):
    def test_absent_is_any(self):
        self.assertEqual(store.collection_mode({}), "any")
        self.assertEqual(store.collection_mode(None), "any")

    def test_legacy_false_is_off(self):
        self.assertEqual(store.collection_mode({"custom_collections": False}), "off")
        self.assertEqual(store.collection_mode({"custom_collections": True}), "any")

    def test_valid_values(self):
        self.assertEqual(store.collection_mode({"collection_mode": "chosen"}), "chosen")
        self.assertEqual(store.collection_mode({"collection_mode": "off"}), "off")

    def test_new_field_wins_over_legacy(self):
        entry = {"custom_collections": False, "collection_mode": "chosen"}
        self.assertEqual(store.collection_mode(entry), "chosen")

    def test_garbage_is_any(self):
        for bad in ("all", 1, True):
            with self.subTest(bad=bad):
                self.assertEqual(store.collection_mode({"collection_mode": bad}), "any")
        self.assertEqual(store.collection_mode({"collection_mode": "bad", "custom_collections": False}), "off")

    def test_set_migrates_and_stores_only_non_default(self):
        e = {"custom_collections": False, "games": {}}
        store.set_collection_mode(e, "chosen")
        self.assertEqual(e, {"games": {}, "collection_mode": "chosen"})
        store.set_collection_mode(e, "any")
        self.assertEqual(e, {"games": {}})
        with self.assertRaises(ValueError):
            store.set_collection_mode(e, "nope")


if __name__ == "__main__":
    unittest.main()
