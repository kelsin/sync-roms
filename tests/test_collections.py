import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from helpers import DataDir  # noqa: E402
from sync_roms import collections, commands, store, ui  # noqa: E402

FAVS = {"name": "Favs", "games": [{"title": "Ruby", "system": "gba", "bucket": "gba/Ruby.zip"}]}

FF7 = {"title": "FF7", "system": "psx", "bucket": "psx/FF7.m3u",
       "files": ["psx/FF7 (Disc 1).chd", "psx/FF7 (Disc 2).chd"]}


class Files(DataDir):
    def test_save_and_load_round_trip_sorted_by_name_without_the_id(self):
        collections.save_collection({"id": "zelda", "name": "zelda", "description": "", "games": []})
        collections.save_collection({"id": "favs", **FAVS})
        self.assertEqual([c["id"] for c in collections.load_collections()], ["favs", "zelda"])
        self.assertEqual(self.read("collections/favs.json"), FAVS)
        self.assertEqual(self.read("collections/zelda.json"), {"name": "zelda", "games": []})
        with open(self.path("collections/favs.json"), encoding="utf-8") as f:
            self.assertTrue(f.read().endswith("}\n"))

    def test_unreadable_file_is_warned_and_skipped(self):
        collections.save_collection({"id": "favs", **FAVS})
        with open(self.path("collections/bad.json"), "w") as f:
            f.write("{")
        with mock.patch.object(ui, "warn") as warn:
            self.assertEqual([c["id"] for c in collections.load_collections()], ["favs"])
        self.assertIn("collections/bad.json", warn.call_args[0][0])

    def test_malformed_files_are_warned_and_skipped_and_check_reports_them(self):
        collections.save_collection({"id": "favs", **FAVS})
        bad = {"a": {}, "b": [], "c": {"name": 5, "games": []}, "d": {"name": "X", "games": None}}
        for n, data in bad.items():
            self.write_json(f"collections/{n}.json", data)
        with mock.patch.object(ui, "warn") as warn:
            self.assertEqual([c["id"] for c in collections.load_collections()], ["favs"])
        self.assertEqual(warn.call_count, 4)
        problems = commands.check_data()
        self.assertEqual(len(problems), 4)
        self.assertTrue(all(p.startswith("collections/") for p in problems))

    def test_malformed_games_are_dropped_with_one_warning_per_file(self):
        os.makedirs(self.path("collections"))
        self.write_json("collections/mixed.json", {"name": "Mixed", "description": 5, "games": [
            "gba/Loose.zip", None, 7, {"title": "No system", "bucket": "gba/A.zip"}, {"system": "gba"},
            {"system": "", "bucket": "gba/B.zip"}, {"system": 3, "bucket": "gba/C.zip"}, {"system": "gba", "bucket": ["x"]},
            {"title": "Kept", "system": "gba", "bucket": "gba/Kept.zip", "files": "gba/Kept.sav"},
            {"title": "Discs", "system": "psx", "bucket": "psx/FF7.m3u", "files": ["psx/FF7 (Disc 1).chd", 5, None]},
            FF7]})
        with mock.patch.object(ui, "warn") as warn:
            loaded = collections.load_collections()
            collections.load_collections()
        self.assertEqual(warn.call_count, 1)
        self.assertIn("collections/mixed.json", warn.call_args[0][0])
        (coll,) = loaded
        self.assertEqual(coll["description"], "")
        self.assertEqual(coll["games"], [{"title": "Kept", "system": "gba", "bucket": "gba/Kept.zip"},
                                         {"title": "Discs", "system": "psx", "bucket": "psx/FF7.m3u",
                                          "files": ["psx/FF7 (Disc 1).chd"]}, FF7])
        self.assertEqual(collections.collection_games(coll), coll["games"])

    def test_clean_file_warns_nothing(self):
        collections.save_collection({"id": "favs", "description": "Mine", **FAVS})
        with mock.patch.object(ui, "warn") as warn:
            self.assertEqual(collections.load_collections()[0]["games"], FAVS["games"])
        warn.assert_not_called()

    def test_unreadable_file_warns_once_per_run(self):
        os.makedirs(self.path("collections"))
        with open(self.path("collections/bad.json"), "w") as f:
            f.write("{")
        with mock.patch.object(ui, "warn") as warn:
            collections.load_collections()
            collections.load_collections()
        self.assertEqual(warn.call_count, 1)

    def test_no_folder_is_no_collections_and_delete_removes_the_file(self):
        self.assertEqual(collections.load_collections(), [])
        collections.save_collection({"id": "favs", **FAVS})
        collections.delete_collection("favs")
        self.assertFalse(os.path.exists(self.path("collections/favs.json")))
        self.assertTrue(os.path.exists(self.path("collections/favs.json.bak")))  # kept, and never loaded
        self.assertEqual(collections.load_collections(), [])

    def test_collection_problem(self):
        self.assertEqual(collections.collection_problem(" ** ", []), "A collection needs a name with letters or digits.")
        self.assertEqual(collections.collection_problem("Favs!", ["favs"]), "There is already a collection with the id favs.")
        self.assertIsNone(collections.collection_problem("Favs 2", ["favs"]))
        for name in ("Surprise", "surprise.", "SUR*PRISE"):  # safe_name drops * and .
            self.assertEqual(collections.collection_problem(name, []), "Surprise is used by the Surprise option.")

    def test_collection_games_skips_entries_without_a_bucket(self):
        self.assertEqual(collections.collection_games({"games": [{"title": "x"}, *FAVS["games"]]}), FAVS["games"])

    def test_remove_from_cards_and_cards_using_skip_non_dict_cards(self):
        from sync_roms import collectionedit
        self.write_json("cards.json", {"a": {"collections": ["favs"]}, "b": "junk", "c": None, "d": ["favs"]})
        self.assertEqual(collectionedit.cards_using("favs"), ["a"])
        self.assertEqual(collections.remove_from_cards("favs"), ["a"])
        self.assertEqual(self.read("cards.json")["b"], "junk")

    def test_remove_from_cards_rewrites_only_cards_that_use_it(self):
        self.write_json("cards.json", {"a": {"collections": ["favs", "x"]}, "b": {"collections": ["favs"]}, "c": {}})
        self.assertEqual(collections.remove_from_cards("favs"), ["a", "b"])
        self.assertEqual(self.read("cards.json"), {"a": {"collections": ["x"]}, "b": {"collections": []}, "c": {}})


class Art(DataDir):
    def test_art_is_saved_and_loaded_and_a_bad_value_ignored(self):
        collections.save_collection({"id": "favs", "art": "rpg", **FAVS})
        self.assertEqual(collections.load_collections()[0]["art"], "rpg")
        collections.save_collection({"id": "favs", **FAVS})
        self.assertNotIn("art", collections.load_collections()[0])
        with open(os.path.join(collections.collections_dir(), "favs.json"), "w") as f:
            json.dump({**FAVS, "art": 5}, f)
        self.assertNotIn("art", collections.load_collections()[0])

    def test_esde_main_round_trips_and_is_only_stored_when_true(self):
        collections.save_collection({"id": "favs", "esde_main": True, **FAVS})
        self.assertIs(collections.load_collections()[0]["esde_main"], True)
        self.assertEqual(list(self.read("collections/favs.json")), ["name", "esde_main", "games"])
        self.assertIs(self.read("collections/favs.json")["esde_main"], True)
        collections.save_collection({"id": "favs", "esde_main": False, **FAVS})
        self.assertNotIn("esde_main", self.read("collections/favs.json"))
        self.assertNotIn("esde_main", collections.load_collections()[0])
        for bad in ("yes", 1):
            with open(os.path.join(collections.collections_dir(), "favs.json"), "w") as f:
                json.dump({**FAVS, "esde_main": bad}, f)
            self.assertNotIn("esde_main", collections.load_collections()[0])


class Check(DataDir):
    def test_collection_files_are_checked(self):
        os.makedirs(self.path("collections"))
        self.write_json("collections/mine.json", {"name": "Mine", "games": [
            {"title": "A", "system": "gba", "bucket": "gba/A.zip"},
            {"title": "B", "system": "nope", "bucket": "nope/B.zip"},
            {"title": "C", "system": "gba", "bucket": "nes/C.zip"}]})
        with open(self.path("collections/bad.json"), "w") as f:
            f.write("{")
        problems = commands.check_data()
        self.assertIn("collections/mine.json: nope/B.zip: unknown system 'nope'", problems)
        self.assertIn("collections/mine.json: 'nes/C.zip' isn't under gba/", problems)
        self.assertTrue(any(p.startswith("collections/bad.json: not valid JSON") for p in problems))
        self.assertEqual(len(problems), 3)

    def test_card_collection_fields_are_checked(self):
        collections.save_collection({"id": "mine", "name": "Mine", "games": []})
        self.write_json("cards.json", {"c": {"device": "full", "layout": "esde", "collections": ["mine", "ghost"],
                                             "frontend_collections": "Mine", "drivers": [1], "boot_logos": "K.png"}})
        self.assertEqual(commands.check_data(), ["cards.json: c: unknown collection 'ghost'",
                                                 "cards.json: c: 'frontend_collections' must be a list of names",
                                                 "cards.json: c: 'drivers' must be a list of names",
                                                 "cards.json: c: 'boot_logos' must be a list of names"])


class Selection(DataDir):
    def setUp(self):
        super().setUp()
        collections.save_collection({"id": "favs", "name": "Favs", "games": FAVS["games"] + [FF7]})
        collections.save_collection({"id": "more", "name": "More", "games": [{"title": "Zelda", "system": "gba", "bucket": "gba/Zelda.zip"}]})

    def by_id(self):
        return {c["id"]: c for c in collections.load_collections()}

    def test_locked_games_expand_files_and_say_where_they_come_from(self):
        locked = store.card_locked_games({"collections": ["favs", "ghost"]}, self.by_id())
        self.assertEqual(sorted(locked), ["gba", "psx"])
        self.assertEqual(locked["gba"], [{"title": "Ruby", "bucket": "gba/Ruby.zip", "from": "💖 Favs"}])
        self.assertEqual([g["bucket"] for g in locked["psx"]], ["psx/FF7.m3u", "psx/FF7 (Disc 1).chd", "psx/FF7 (Disc 2).chd"])
        by_id = {"favs": {**self.by_id()["favs"], "art": "surprise"}}
        self.assertEqual(store.card_locked_games({"collections": ["favs"]}, by_id)["gba"][0]["from"], "🎁 Favs")
        self.assertEqual(store.card_locked_games({}, self.by_id()), {})

    def gba(self, name="c"):
        return next(s for s in store.load_manifest([name])["systems"] if s["bucket"] == "gba")

    def test_load_manifest_drops_excluded_collection_games(self):
        self.write_json("cards.json", {"c": {"device": "full", "layout": "esde", "collections": ["favs", "more"],
                                             "games": {"gba": [{"bucket": "gba/A.zip"}]},
                                             "excluded": {"gba": ["gba/Ruby.zip"]}}})
        self.assertEqual([g["bucket"] for g in self.gba()["games"]], ["gba/A.zip", "gba/Zelda.zip"])

    def test_load_manifest_keeps_excluded_surprises(self):
        self.write_json("cards.json", {"c": {"device": "full", "layout": "esde", "surprise": True,
                                             "surprises": [{"system": "gba", "bucket": "gba/Surp.zip", "title": "Surp"}],
                                             "excluded": {"gba": ["gba/Surp.zip"]}}})
        self.assertEqual([g["bucket"] for g in self.gba()["games"]], ["gba/Surp.zip"])

    def test_excluded_collection_game_on_a_full_system_still_full(self):
        self.write_json("cards.json", {"c": {"device": "full", "layout": "esde", "collections": ["favs"],
                                             "games": {"gba": {"full_system": True}},
                                             "excluded": {"gba": ["gba/Ruby.zip"]}}})
        self.assertTrue(self.gba()["full_system"])

    def test_systems_off_blank_the_system_and_keep_the_card(self):
        card = {"device": "full", "layout": "esde", "collections": ["favs"], "excluded": {"gba": ["gba/X.zip"]},
                "games": {"gba": [{"bucket": "gba/A.zip"}], "nes": [{"bucket": "nes/N.zip"}]}, "systems_off": ["gba"]}
        self.write_json("cards.json", {"c": card})
        manifest = store.load_manifest(["c"])
        gba = next(s for s in manifest["systems"] if s["bucket"] == "gba")
        self.assertEqual(gba["games"], [])
        self.assertFalse(gba["full_system"])
        nes = next(s for s in manifest["systems"] if s["bucket"] == "nes")
        self.assertEqual([g["bucket"] for g in nes["games"]], ["nes/N.zip"])
        self.assertEqual(store.saved_card("c"), card)
        self.write_json("cards.json", {"c": {**card, "games": {"gba": {"full_system": True}}}})
        gba = self.gba()
        self.assertEqual(gba["games"], [])
        self.assertFalse(gba["full_system"])

    def test_systems_off_ignores_bad_ids(self):
        self.write_json("cards.json", {"c": {"device": "full", "layout": "esde", "games": {"gba": [{"bucket": "gba/A.zip"}]},
                                             "systems_off": ["gba", 3, "nope"]}})
        self.assertEqual(store.systems_off(store.saved_card("c")), {"gba", "nope"})
        self.assertEqual(self.gba()["games"], [])

    def test_systems_off_of_non_lists(self):
        self.assertEqual(store.systems_off({"systems_off": "gba"}), set())
        self.assertEqual(store.systems_off(None), set())

    def test_every_cards_collections_are_in_the_all_cards_list(self):
        self.write_json("cards.json", {"a": {"collections": ["favs"]}, "b": {"collections": ["more"]}})
        gba = next(s for s in store.load_manifest(store.all_card_names())["systems"] if s["bucket"] == "gba")
        self.assertEqual(sorted(g["bucket"] for g in gba["games"]), ["gba/Ruby.zip", "gba/Zelda.zip"])

    def test_every_card_keeps_its_own_excluded_and_systems_off_in_the_all_cards_list(self):
        self.write_json("cards.json", {
            "a": {"collections": ["favs"], "excluded": {"gba": ["gba/Ruby.zip", "gba/B.zip"]}, "systems_off": ["nes"],
                  "games": {"nes": [{"bucket": "nes/N.zip"}], "snes": {"full_system": True}}},
            "b": {"games": {"gba": [{"bucket": "gba/B.zip"}]}},
            "c": {"games": {"snes": [{"bucket": "snes/S.zip"}]}, "systems_off": ["snes"]}})
        by = {s["bucket"]: s for s in store.load_manifest(store.all_card_names())["systems"]}
        self.assertEqual([g["bucket"] for g in by["gba"]["games"]], ["gba/B.zip"])
        self.assertEqual([g["bucket"] for g in by["psx"]["games"]],
                         ["psx/FF7.m3u", "psx/FF7 (Disc 1).chd", "psx/FF7 (Disc 2).chd"])
        self.assertEqual(by["nes"]["games"], [])
        self.assertTrue(by["snes"]["full_system"])
        self.assertEqual(by["snes"]["games"], [])


if __name__ == "__main__":
    unittest.main()
