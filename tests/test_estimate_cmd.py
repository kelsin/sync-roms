import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from helpers import Cmd  # noqa: E402
from sync_roms import budget, estimate, estimate_cmd, picker, runtime, s3, ui, usersettings  # noqa: E402

GBA = {"bucket": "gba", "name": "Game Boy Advance", "company": "Nintendo", "media": "cartridge", "portable": True, "generation": 6}
PS1 = {"bucket": "psx", "name": "PlayStation", "company": "Sony", "media": "disc", "generation": 5}
SYS = [GBA, PS1]
USAGES = {"gba": budget.Usage(100, 2, False), "psx": budget.Usage(1000, 3, False)}


class EstimateCommand(Cmd):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(usersettings, "load_settings"))
        self.enterContext(mock.patch.object(usersettings, "apply_settings"))
        self.enterContext(mock.patch.object(runtime, "ROOT", "/Volumes/roms"))
        self.enterContext(mock.patch.object(s3, "root_problem", return_value=None))
        self.enterContext(mock.patch.object(estimate, "systems_for", return_value=SYS))
        self.enterContext(mock.patch.object(estimate, "sizes", return_value=USAGES))
        self.enterContext(mock.patch.object(estimate, "total", side_effect=lambda u, on, s: budget.Usage(
            sum(u[b].bytes for b in on), sum(u[b].count for b in on), False)))

    def test_json_summarizes_every_system_and_writes_nothing(self):
        code, out, _ = self.run_cmd("estimate", "--layout", "knulli", "--json")
        data = json.loads(out)
        self.assertEqual((code, data["total"]["bytes"], len(data["systems"])), (0, 1100, 2))
        self.assertEqual(data["groups"]["Disc"]["bytes"], 1000)
        self.assertFalse(os.path.exists(self.path("cards.json")))

    def test_dry_run_is_accepted(self):
        self.assertEqual(self.run_cmd("estimate", "-l", "knulli", "-n")[0], 0)

    def test_unknown_layout_and_missing_layout(self):
        self.assertEqual(self.run_cmd("estimate", "--layout", "nope")[0], 2)
        self.assertEqual(self.run_cmd("estimate")[0], 2)  # no terminal: needs --layout

    def test_no_storage_configured_fails_without_prompting(self):
        with mock.patch.object(runtime, "ROOT", None), mock.patch.object(runtime, "BUCKET", None), \
                mock.patch.object(usersettings, "ensure_bucket") as ask:
            code, _, err = self.run_cmd("estimate", "--layout", "knulli", "--json")
        self.assertEqual(code, 3)
        self.assertIn("no storage configured", err)
        ask.assert_not_called()

    def test_unmounted_folder_fails(self):
        with mock.patch.object(s3, "root_problem", return_value="The storage folder x (is the share mounted?)"):
            code, _, err = self.run_cmd("estimate", "--layout", "knulli")
        self.assertEqual(code, 3)
        self.assertIn("mounted", err)

    def test_text_summary_without_terminal(self):
        code, out, _ = self.run_cmd("estimate", "--layout", "knulli")
        self.assertEqual(code, 0)
        self.assertIn("Total: 2 systems", out)
        self.assertIn("Disc:", out)

    def test_picker_esc_exits_zero(self):
        with mock.patch.object(ui, "has_terminal", return_value=True), \
                mock.patch.object(picker, "pick_layout", return_value=None):
            code, out, _ = self.run_cmd("estimate")
        self.assertEqual((code, out), (0, ""))

    def test_hotkeys_then_enter(self):
        calls = []

        def fake(title, labels, **kw):
            calls.append(list(kw["session"]["sel"]))
            return [("C", 0), ("B", 0), [False, True]][len(calls) - 1]

        with mock.patch.object(picker, "filter_list", side_effect=fake):
            on = estimate_cmd.choose("knulli", SYS, USAGES)
        self.assertEqual(calls, [[True, True], [True, False], [True, True]])  # C drops the disc, B (some off) switches gen 6 and below on
        self.assertEqual(on, {"psx"})

    def test_kind_hotkeys_toggle_their_groups(self):
        kinds = SYS + [{"bucket": "mame", "name": "MAME", "company": "Arcade", "media": "other", "kind": "arcade"},
                       {"bucket": "dos", "name": "DOS", "company": "IBM", "media": "other", "kind": "computer"},
                       {"bucket": "doom", "name": "Doom", "company": "id", "media": "other", "kind": "engine"}]
        usages = {**USAGES, **{b: budget.Usage(1, 1, False) for b in ("mame", "dos", "doom")}}
        calls = []

        def fake(title, labels, **kw):
            calls.append(list(kw["session"]["sel"]))
            return [("M", 0), ("P", 0), ("E", 0), [True] * 3 + [False] * 2][len(calls) - 1] if len(calls) < 4 else [True, True, False, False, False]

        with mock.patch.object(picker, "filter_list", side_effect=fake):
            on = estimate_cmd.choose("knulli", kinds, usages)
        self.assertEqual(calls[1], [True, True, False, True, True])
        self.assertEqual(calls[2], [True, True, False, False, True])
        self.assertEqual(calls[3], [True, True, False, False, False])
        self.assertEqual(on, {"gba", "psx"})

    def test_json_has_kind_subtotals(self):
        kinds = SYS + [{"bucket": "mame", "name": "MAME", "company": "Arcade", "media": "other", "kind": "arcade"}]
        usages = {**USAGES, "mame": budget.Usage(7, 1, False)}
        groups = estimate_cmd.summary("knulli", kinds, usages, {s["bucket"] for s in kinds})["groups"]
        self.assertEqual((groups["Arcade"]["bytes"], groups["Computers"]["bytes"], groups["Engines"]["bytes"]), (7, 0, 0))

    def test_key_help_and_hint_list_kind_keys(self):
        self.assertIn("M P E", estimate_cmd.KEY_HELP[0][0])
        for word in ("M arcade", "P computers", "E engines"):
            self.assertIn(word, estimate_cmd.HINT)

    def test_esc_returns_none(self):
        with mock.patch.object(picker, "filter_list", return_value=None):
            self.assertIsNone(estimate_cmd.choose("knulli", SYS, USAGES))


if __name__ == "__main__":
    unittest.main()
