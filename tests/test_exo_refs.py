import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402

from sync_roms import collections, exo_refs, ignore, inventory, scrape_state, store, tags, usersettings  # noqa: E402

OLD, NEW, KEEP = "dos/Old (1990).zip", "dos/Foo (1991).zip", "dos/Keep (1992).zip"


class Refs(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(usersettings, "apply_settings"))
        self.put("dos/Old (1990).zip")
        self.put("dos/Keep (1992).zip")
        self.put("scrapes/dos/metadata.json", b'{"Old (1990).zip": {"name": "Old"}, "Keep (1992).zip": {"name": "Keep"}}')
        self.put("scrapes/dos/covers/Old (1990).png")
        self.put("scrapes/dos/covers/Keep (1992).png")
        helpers.storage_tags(self, {"tags": {"a": {"name": "A", "emoji": "🅰️"}},
                                    "games": {OLD: {"tags": ["a"]},
                                              KEEP: {"tags": ["a"], "variants": [{"bucket": OLD, "note": "x"}]}},
                                    "declined": {}}, self.root)
        ignore.reset()
        self.addCleanup(ignore.reset)
        scrape_state.reset()
        self.addCleanup(scrape_state.reset)
        pick = {"system": "dos", "bucket": OLD, "title": "Old"}
        keep = {"system": "dos", "bucket": KEEP, "title": "Keep"}
        self.write_data("cards.json", data={"c": {"device": "full", "layout": "esde", "games": {"dos": [pick, keep]},
                                            "excluded": {"dos": [OLD]}}})
        collections.save_collection({"id": "k", "name": "K", "games": [pick, keep]})

    def test_drop_removes_every_reference(self):
        ignore.add({"dos": ["Old (1990).zip"]})
        exo_refs.drop("dos", ["Old (1990).zip"])
        inventory.reset()
        tags.reset()
        self.assertNotIn(OLD, tags.load()["games"])
        self.assertNotIn("variants", tags.load()["games"][KEEP])
        self.assertEqual(self.read_data("cards.json")["c"]["games"]["dos"], [{"system": "dos", "bucket": KEEP, "title": "Keep"}])
        self.assertEqual(self.read_data("cards.json")["c"]["excluded"]["dos"], [])
        self.assertEqual([g["bucket"] for g in collections.load_collections()[0]["games"]], [KEEP])
        self.assertEqual(list(self.read_json("scrapes/dos/metadata.json")), ["Keep (1992).zip"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "scrapes/dos/covers/Old (1990).png")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "scrapes/dos/covers/Keep (1992).png")))
        self.assertNotIn("dos", self.read_json("ignored.json"))

    def test_drop_keeps_shared_media_stem(self):
        self.put("dos/Old (1990).7z")  # another ROM with the same stem
        exo_refs.drop("dos", ["Old (1990).zip"])
        self.assertTrue(os.path.exists(os.path.join(self.root, "scrapes/dos/covers/Old (1990).png")))

    def test_carry_moves_ignore_entry(self):
        ignore.add({"dos": ["Foo (1990).zip"]})
        self.put("dos/Foo (1991).zip")
        with mock.patch.object(exo_refs.upload, "move_references") as moved:
            exo_refs.carry("dos", [("Foo (1990).zip", "Foo (1991).zip")])
        moved.assert_called_once_with("dos", [("Foo (1990).zip", "Foo (1991).zip")])
        self.assertEqual(self.read_json("ignored.json"), {"dos": ["Foo (1991).zip"]})

    def test_carry_moves_tags(self):
        self.put("dos/New (1991).zip")
        exo_refs.carry("dos", [("Old (1990).zip", "New (1991).zip")])
        tags.reset()
        self.assertIn("dos/New (1991).zip", tags.load()["games"])
        self.assertNotIn(OLD, tags.load()["games"])


if __name__ == "__main__":
    unittest.main()
