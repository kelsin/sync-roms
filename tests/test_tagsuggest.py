import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
import isolate  # noqa: E402
from sync_roms import commands, ignore, inventory, names, picker, shared, store, tags, tagsuggest, ui  # noqa: E402

SYSTEMS = [{"name": "Nintendo NES", "bucket": "nes", "bios": {"files": []}}]
GENRES = {"Shoot'em Up": ["shmups"], "Sports": ["sports"], "Sports / Football (Soccer)": ["sports", "soccer"],
          "Platform": ["platformers"]}
HERO = "nes/Hero (USA).zip"  # tagged
HERO_DX = "nes/Hero DX (USA).zip"  # its variant
HERO_EU = "nes/Hero (Europe).zip"  # another version: the same scraped name
SHMUP = "nes/Shmup (USA).zip"
SHMUP_BETA = "nes/Shmup (USA) (Beta).zip"
KICK = "nes/Kick (USA).zip"
KICK_WORLD = "nes/Kick (World).zip"  # same scraped name as KICK, later in sort order
METADATA = {
    "Hero (USA).zip": {"name": "Hero", "genre": "Platform / Run & Jump"},
    "Hero DX (USA).zip": {"name": "Hero DX", "genre": "Platform"},
    "Hero (Europe).zip": {"name": "Hero", "genre": "Platform"},
    "Shmup (USA).zip": {"name": "Shmup", "genre": "Shoot'em Up / Vertical"},
    "Shmup (USA) (Beta).zip": {"name": "Shmup Beta", "genre": "Shoot'em Up"},
    "Kick (USA).zip": {"name": "Kick", "genre": "Sports / Football (Soccer)"},
    "Kick (World).zip": {"name": "Kick", "genre": "Sports"},
}
TAG_DEFS = {"hero": {"name": "Hero", "emoji": "🦸"}, "platformers": {"name": "Platformers", "emoji": "🏃"},
            "shmups": {"name": "Shmups", "emoji": "🛸"}, "sports": {"name": "Sports", "emoji": "⚽"}}  # no "soccer"
ALL_SUGGESTED = {HERO: ["platformers"], HERO_DX: ["platformers"], HERO_EU: ["platformers"], SHMUP: ["shmups"],
                 KICK: ["sports"], KICK_WORLD: ["sports"]}


class Suggest(unittest.TestCase):
    def setUp(self):
        data_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(store, "data_dir", return_value=data_dir))
        self.root = self.start({})
        self.enterContext(mock.patch.dict(os.environ, {"ROMS_ROOT": self.root}))  # what commands.run applies
        self.enterContext(mock.patch.object(
            store, "repo_json", lambda name: SYSTEMS if name == "systems" else GENRES if name == "genre-tags" else []))

    def start(self, declined, root=None):
        root = helpers.storage_tags(self, {
            "tags": TAG_DEFS, "games": {HERO: {"tags": ["hero"], "variants": [{"bucket": HERO_DX, "note": "more"}]}},
            "declined": declined}, root)
        for key in (HERO, HERO_DX, HERO_EU, SHMUP, SHMUP_BETA, KICK, KICK_WORLD):
            helpers.touch(os.path.join(root, key))
        helpers.touch(os.path.join(root, "scrapes/nes/metadata.json"), json.dumps(METADATA))
        tagsuggest.reset()
        self.addCleanup(tagsuggest.reset)
        names.reset()  # the lists show the scraped names in storage
        self.addCleanup(setattr, names, "_scraped", isolate.NO_SCRAPED)
        return root

    def test_pool_includes_every_version_of_a_game(self):
        pool = tagsuggest.pool(SYSTEMS[0])
        self.assertEqual({k: pool[k] for k in (KICK, KICK_WORLD)}, {KICK: "Kick", KICK_WORLD: "Kick"})
        self.assertEqual(set(pool), {HERO_DX, HERO_EU, SHMUP, KICK, KICK_WORLD})  # a Beta isn't a candidate
        self.assertEqual(tagsuggest.untagged(SYSTEMS[0]), 5)

    def test_untagged_doesnt_read_scraped_metadata(self):
        with mock.patch.object(tagsuggest.scrape_plan, "load_metadata", side_effect=AssertionError("read")):
            self.assertEqual(tagsuggest.untagged(SYSTEMS[0]), 5)

    def test_pool_skips_tagged_and_ignored_games_and_suggestions_skip_declined_ones(self):
        self.assertNotIn(HERO, tagsuggest.pool(SYSTEMS[0]))  # tagged
        helpers.touch(os.path.join(self.root, ignore.KEY), json.dumps({"nes": ["Kick (World).zip"]}))
        ignore.reset()
        inventory.reset()
        self.addCleanup(setattr, ignore, "_keys", frozenset())  # no ignore list, as isolate leaves it
        self.assertNotIn(KICK_WORLD, tagsuggest.pool(SYSTEMS[0]))
        self.assertNotIn(KICK_WORLD, tagsuggest.suggestions(SYSTEMS))
        self.start({SHMUP: ["shmups"]}, self.root)
        self.assertNotIn(SHMUP, tagsuggest.suggestions(SYSTEMS))

    def test_suggestions_are_mapped_tags_the_game_lacks(self):
        self.assertEqual(tagsuggest.suggestions(SYSTEMS), {
            HERO: ["platformers"],  # tagged hero already; its genre's part before " / " maps to platformers
            HERO_DX: ["platformers"], HERO_EU: ["platformers"],
            SHMUP: ["shmups"],  # SHMUP_BETA isn't in the pool
            KICK: ["sports"],  # its genre maps to sports and soccer, and there is no soccer tag
            KICK_WORLD: ["sports"]})

    def test_a_declined_pair_is_not_suggested(self):
        self.start({SHMUP: ["shmups"]}, self.root)
        self.assertEqual(tagsuggest.suggestions(SYSTEMS), {k: v for k, v in ALL_SUGGESTED.items() if k != SHMUP})

    def test_an_existing_tag_is_not_suggested(self):
        tags.change_game_tags(SHMUP, add=["shmups"])
        self.assertNotIn(SHMUP, tagsuggest.suggestions(SYSTEMS))

    def run_review(self, uncheck, confirm=True):
        """`tags suggest nes` with the rows whose label contains uncheck switched off; (code, labels, writes)."""
        shown = []

        def fake(title, labels, **kw):
            shown.extend(labels)
            return [uncheck not in label for label in labels]
        writes = mock.patch.object(shared, "update", wraps=shared.update)
        out = io.StringIO()
        with mock.patch.object(picker, "filter_list", fake), mock.patch.object(ui, "confirm", return_value=confirm), \
                writes as update, contextlib.redirect_stdout(out):
            code = commands.run(["tags", "suggest", "nes"])
        return code, shown, update.call_count, out.getvalue()

    def test_review_adds_checked_and_declines_unchecked_in_one_write_each(self):
        code, shown, writes, out = self.run_review("Shmup")
        self.assertEqual(code, 0)
        # the two "Hero" rows are HERO_EU then HERO: one title, ordered by key
        self.assertEqual(shown, ["Hero", "Hero", "Hero DX", "Shmup", "Kick", "Kick"])
        self.assertEqual(writes, 2)
        tags.reset()
        self.assertEqual(tags.tags_of(HERO), ["hero", "platformers"])
        self.assertEqual(tags.tags_of(KICK), ["sports"])
        self.assertEqual(tags.tags_of(SHMUP), [])
        self.assertEqual(tags.load()["declined"], {SHMUP: ["shmups"]})
        self.assertIn("Added 5 tag(s) to 5 game(s); turned down 1", out)

    def test_suggested_tag_column(self):
        seen = {}

        def fake(title, labels, **kw):
            seen.update(kw, labels=list(labels))
            return [True] * len(labels)
        with mock.patch.object(picker, "filter_list", fake), mock.patch.object(ui, "confirm", return_value=False), \
                contextlib.redirect_stdout(io.StringIO()):
            commands.run(["tags", "suggest", "nes"])
        self.assertEqual(seen["labels"], ["Hero", "Hero", "Hero DX", "Shmup", "Kick", "Kick"])
        cols = seen["columns"]
        self.assertEqual([c.id for c in cols][:4], ["name", "system", "year", "tag"])
        self.assertEqual(cols[3], picker.Column("tag", "Tag", True, searchable=True))
        self.assertEqual(seen["extras"][3][2], ("  🛸 Shmups", ""))
        self.assertEqual(seen["sort_value"](3, "tag"), "shmups")
        self.assertEqual(seen["sort_value"](0, "tag"), "platformers")

    def test_slash_finds_a_suggested_tag_by_name(self):
        seen = {}

        def fake(title, labels, **kw):
            m = picker._ListModel(title, labels, True, kw["initial"], "", None, kw["extras"], None, "", (), None, None,
                                  True, None, None, True, None, None, None, None, columns=kw["columns"],
                                  sort_value=kw["sort_value"], sort=picker.Sort(("year", "name", "system")))
            m.resize(30, 120)
            m.key("/")
            for c in "shmups":
                m.key(c)
            seen["vis"] = [labels[i] for i in m.vis]
            return kw["initial"]
        with mock.patch.object(picker, "filter_list", fake), mock.patch.object(ui, "confirm", return_value=False), \
                contextlib.redirect_stdout(io.StringIO()):
            commands.run(["tags", "suggest", "nes"])
        self.assertEqual(seen["vis"], ["Shmup"])

    def test_review_offers_no_notes(self):
        with mock.patch.object(tagsuggest.edit, "toggle_games") as toggle, \
                mock.patch.object(ui, "confirm", return_value=False), contextlib.redirect_stdout(io.StringIO()):
            commands.run(["tags", "suggest", "nes"])
        self.assertIs(toggle.call_args.kwargs["notes"], False)

    def test_review_not_confirmed_saves_nothing(self):
        code, _, writes, _ = self.run_review("Shmup", confirm=False)
        self.assertEqual((code, writes), (0, 0))

    def test_a_storage_error_while_saving_fails_without_a_traceback(self):
        for error in (OSError("share gone"), ValueError("bad JSON")):
            err = io.StringIO()
            with mock.patch.object(tags, "add_tags", side_effect=error), contextlib.redirect_stderr(err):
                with self.assertRaises(SystemExit) as e:
                    self.run_review("Shmup")
            self.assertEqual(e.exception.code, 1)
            self.assertIn(str(error), err.getvalue())

    def test_unknown_system_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as e:
                commands.run(["tags", "suggest", "nope"])
        self.assertEqual(e.exception.code, 2)


class AddTags(helpers.StorageFolder):
    def setUp(self):
        super().setUp()
        helpers.storage_tags(self, {"tags": TAG_DEFS, "games": {HERO: {"tags": ["hero"]}}, "declined": {}},
                             self.root.name)

    def test_adds_each_games_tags_in_one_write(self):
        with mock.patch.object(shared, "update", wraps=shared.update) as update:
            tags.add_tags({HERO: ["platformers"], SHMUP: ["shmups", "sports"]})
        self.assertEqual(update.call_count, 1)
        self.assertEqual(tags.tags_of(HERO), ["hero", "platformers"])
        self.assertEqual(tags.tags_of(SHMUP), ["shmups", "sports"])


if __name__ == "__main__":
    unittest.main()
