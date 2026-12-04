import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import gamecols, gamemeta, picker, store  # noqa: E402

SYSTEMS = [{"bucket": "snes", "name": "Super Nintendo", "short": "SNES"}, {"bucket": "gba", "name": "Game Boy Advance"}]


def meta(indexes):
    """Patch gamemeta.Metadata.get: indexes is a dict (bucket -> index) or a callable returning one."""
    def get(self):
        found = indexes() if callable(indexes) else indexes
        return found.get(self.bucket, None) if found is not None else gamemeta.LOADING
    return get


class GameColumnsTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(store, "repo_json", lambda name: SYSTEMS))
        self.enterContext(mock.patch.object(gamemeta, "_spawn", lambda fn: None))

    def test_columns_and_cells(self):
        index = {"snes": {"snes/A.sfc": {"year": {"1994"}}}, "gba": {}}
        with mock.patch.object(gamemeta.Metadata, "get", meta(index)):
            cols = gamecols.GameColumns([("snes", "A", "snes/A.sfc"), ("gba", "B", "gba/B.gba")])
            kw = cols.kwargs()
        self.assertEqual([c.id for c in kw["columns"]], ["name", "system", "year"])
        self.assertEqual(kw["extras"][0], [("  SNES", "dim"), ("  1994", "dim")])
        self.assertEqual(kw["extras"][1], [("  Game Boy Advance", "dim"), ("  —", "dim")])
        self.assertIs(kw["sort"], picker.GAMES_SORT)
        self.assertEqual(kw["sort_value"](0, "system"), "snes")
        self.assertEqual(kw["sort_value"](0, "name"), store.sort_key("A"))
        self.assertEqual(kw["sort_value"](1, "year"), None)

    def test_name_sort_follows_the_names_mode(self):
        from helpers import scraped_names
        from sync_roms import names
        scraped_names(self, {"snes": {"b.sfc": "Zelda"}})
        with mock.patch.object(gamemeta.Metadata, "get", meta({})):
            cols = gamecols.GameColumns([("snes", "Stored", "snes/b.sfc"), ("snes", "Chrono", None)])
        self.assertEqual(cols.sort_value(0, "name"), store.sort_key("Zelda"))
        self.assertEqual(cols.sort_value(1, "name"), store.sort_key("Chrono"))
        names.toggle_files()
        self.assertEqual(cols.sort_value(0, "name"), store.sort_key("b"))
        names.toggle_ext()
        self.assertEqual(cols.sort_value(0, "name"), store.sort_key("b.sfc"))
        self.assertEqual(cols.sort_value(1, "name"), store.sort_key("Chrono"))

    def test_name_sort_can_keep_the_title(self):
        from helpers import scraped_names
        scraped_names(self, {"snes": {"b.sfc": "Zelda"}})
        with mock.patch.object(gamemeta.Metadata, "get", meta({})):
            cols = gamecols.GameColumns([("snes", "Stored", "snes/b.sfc")], display=False)
        self.assertEqual(cols.sort_value(0, "name"), store.sort_key("Stored"))

    def test_years_fill_in_on_poll(self):
        state = {"index": None}
        with mock.patch.object(gamemeta.Metadata, "get", meta(lambda: state["index"])):
            cols = gamecols.GameColumns([("snes", "A", "snes/A.sfc")])
            kw = cols.kwargs()
            self.assertEqual(kw["extras"][0][1], ("  —", "dim"))
            kw["poll"]()
            self.assertEqual(kw["extras"][0][1], ("  —", "dim"))
            state["index"] = {"snes": {"snes/A.sfc": {"year": {"1994"}}}}
            kw["poll"]()
        self.assertEqual(kw["extras"][0][1], ("  1994", "dim"))
        self.assertEqual(kw["sort_value"](0, "year"), "1994")

    def test_lead_columns_sit_between_name_and_system(self):
        state = {"index": None}
        with mock.patch.object(gamemeta.Metadata, "get", meta(lambda: state["index"])):
            cols = gamecols.GameColumns([("snes", "A", "snes/A.sfc")], lead_columns=[picker.Column("on", "")])
            kw = cols.kwargs(lead=[[("⬜", "")]])
            self.assertEqual([c.id for c in kw["columns"]], ["name", "on", "system", "year"])
            state["index"] = {"snes": {"snes/A.sfc": {"year": {"1994"}}}}
            kw["poll"]()
        self.assertEqual(kw["extras"][0], [("⬜", ""), ("  SNES", "dim"), ("  1994", "dim")])

    def test_stem_year_for_saves(self):
        year = lambda y: {"year": {y}}  # noqa: E731
        index = {"snes": {"snes/Chrono Trigger (USA).sfc": year("1995")}}
        with mock.patch.object(gamemeta.Metadata, "get", meta(index)):
            cols = gamecols.GameColumns([("snes", "Chrono Trigger (USA)", None)])
            self.assertEqual(cols.kwargs()["extras"][0][1], ("  1995", "dim"))
        index = {"snes": {"snes/Chrono Trigger (USA).sfc": year("1995"), "snes/sub/Chrono Trigger (USA).smc": year("1996")}}
        with mock.patch.object(gamemeta.Metadata, "get", meta(index)):
            cols = gamecols.GameColumns([("snes", "Chrono Trigger (USA)", None)])
            self.assertEqual(cols.kwargs()["extras"][0][1], ("  —", "dim"))

    def test_caller_poll_and_extras_kept(self):
        calls = []
        extra = [[("  1 MB", "green")]]
        with mock.patch.object(gamemeta.Metadata, "get", meta({"snes": {}})):
            cols = gamecols.GameColumns([("snes", "A", "snes/A.sfc")], [picker.Column("size", "Size", True)],
                                        extra_values=lambda i, c: 7)
            kw = cols.kwargs(extra, lambda: calls.append(1))
            kw["poll"]()
            self.assertEqual(kw["columns"][-1].id, "size")
            self.assertEqual(kw["extras"][0][2:], [("  1 MB", "green")])
            self.assertEqual(kw["sort_value"](0, "size"), 7)
            self.assertEqual(calls, [1])
            kw["poll"]()
            self.assertEqual(calls, [1, 1])


    def test_poll_says_whether_anything_changed(self):
        state = {"index": None}
        with mock.patch.object(gamemeta.Metadata, "get", meta(lambda: state["index"])):
            cols = gamecols.GameColumns([("snes", "A", "snes/A.sfc"), ("gba", "B", "gba/B.gba")])
            kw = cols.kwargs()
            self.assertFalse(kw["poll"]())  # still loading
            state["index"] = {"snes": {"snes/A.sfc": {"year": {"1994"}}}}
            self.assertTrue(kw["poll"]())  # a year came in
            self.assertFalse(kw["poll"]())  # gba answered with no metadata: nothing shown changed
            self.assertEqual(cols.pending, {})
            self.assertFalse(kw["poll"]())

    def test_the_callers_poll_decides_once_every_system_answered(self):
        with mock.patch.object(gamemeta.Metadata, "get", meta({"snes": {}})):
            cols = gamecols.GameColumns([("snes", "A", "snes/A.sfc")])
            self.assertIsNone(cols.kwargs(poll=lambda: None)["poll"]())  # None: maybe changed, as a plain poll
            self.assertFalse(cols.kwargs(poll=lambda: False)["poll"]())
            self.assertTrue(cols.kwargs(poll=lambda: True)["poll"]())

    def test_a_row_with_no_system_sorts_last_by_system(self):
        with mock.patch.object(gamemeta.Metadata, "get", meta({"snes": {}})):
            cols = gamecols.GameColumns([("", "x", None), ("snes", "A", "snes/A.sfc")])
        self.assertIsNone(cols.sort_value(0, "system"))
        self.assertIsNone(cols.sort_value(0, "year"))
        self.assertEqual(cols.sort_value(1, "system"), "snes")


class SharedReadTests(unittest.TestCase):
    def test_a_second_metadata_waits_on_the_read_in_flight(self):
        loaders, fetched = [], []

        def get_text(key):
            fetched.append(key)
            return '{"A.sfc": {"releasedate": "1994"}}'
        with mock.patch.object(gamemeta, "_spawn", loaders.append), mock.patch.object(gamemeta, "_metadata", {}), \
                mock.patch.object(gamemeta.s3, "get_text", get_text):
            first, second = gamemeta.Metadata("snes"), gamemeta.Metadata("snes")
            self.assertEqual(len(loaders), 1)
            self.assertIs(second.get(), gamemeta.LOADING)
            loaders.pop()()
            self.assertEqual(second.get(), first.get())
            self.assertIn("snes/A.sfc", first.get())
            self.assertIn("snes/A.sfc", gamemeta.Metadata("snes").get())
        self.assertEqual(fetched, ["scrapes/snes/metadata.json"])

    def test_a_failed_read_is_tried_again(self):
        loaders = []
        with mock.patch.object(gamemeta, "_spawn", loaders.append), mock.patch.object(gamemeta, "_metadata", {}), \
                mock.patch.object(gamemeta.s3, "get_text", side_effect=FileNotFoundError("x")):
            first, second = gamemeta.Metadata("snes"), gamemeta.Metadata("snes")
            loaders.pop()()
            self.assertIsNone(second.get())
            gamemeta.Metadata("snes")
            self.assertEqual(len(loaders), 1)


if __name__ == "__main__":
    unittest.main()
