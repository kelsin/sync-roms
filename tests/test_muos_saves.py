import datetime
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import muos_saves, save_store, store, ui  # noqa: E402

LAYOUT = store.repo_json("layouts")["muos"]
SYSTEMS = [{"bucket": "gba", "folders": {"muos": "gba"}},
           {"bucket": "snes", "folders": {"muos": "snes"}},
           {"bucket": "none", "folders": {"muos": None}}]


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.base = self.enterContext(tempfile.TemporaryDirectory())

    def p(self, *a):
        return os.path.join(self.base, "MUOS", "pickles", *"/".join(a).split("/"))

    def scan(self):
        return muos_saves.scan(self.base, LAYOUT, SYSTEMS)

    def test_scan_finds_a_save_and_maps_its_system(self):
        helpers.touch(self.p("sram/mgba/GBA/Game.srm"), "abc")
        helpers.touch(self.p("sram/mgba/GBA/Game.rtc"), "c")
        helpers.touch(self.p("sram/mgba/GBA/notes.txt"), "x")
        helpers.touch(self.p("sram/mgba/GBA/._Game.srm"), "x")
        games, skipped = self.scan()
        self.assertEqual((list(games), skipped), ([("gba", "Game")], 0))
        e = sorted(games[("gba", "Game")], key=lambda x: x["name"])
        self.assertEqual([(x["name"], x["kind"], x["core"], x["rel"]) for x in e],
                         [("Game.rtc", "save", "mgba", "GBA"), ("Game.srm", "save", "mgba", "GBA")])
        self.assertEqual((e[1]["path"], e[1]["size"]), (self.p("sram/mgba/GBA/Game.srm"), 3))
        self.assertIn("mtime", e[1])

    def test_scan_groups_state_slots_and_states_ini_under_one_game(self):
        for n in ("slot_0.state", "slot_1.state", "states.ini"):
            helpers.touch(self.p("state/mgba/gba/Game", n), "s")
        helpers.touch(self.p("sram/mgba/gba/Game.srm"), "s")
        games, skipped = self.scan()
        self.assertEqual((list(games), skipped), ([("gba", "Game")], 0))
        e = games[("gba", "Game")]
        self.assertEqual(sorted((x["name"], x["kind"]) for x in e),
                         [("Game.srm", "save"), ("slot_0.state", "state"), ("slot_1.state", "state"),
                          ("states.ini", "state")])
        self.assertTrue(all(x["rel"] == "gba" and x["core"] == "mgba" for x in e))

    def test_scan_maps_a_nested_rom_dir(self):
        helpers.touch(self.p("sram/snes9x/snes/Hacks/Game.srm"), "s")
        helpers.touch(self.p("state/snes9x/snes/Hacks/Game/slot_1.state"), "s")
        games, skipped = self.scan()
        self.assertEqual((list(games), skipped), ([("snes", "Game")], 0))
        self.assertEqual({x["rel"] for x in games[("snes", "Game")]}, {"snes/Hacks"})

    def test_scan_matches_folder_case_insensitively(self):
        systems = [{"bucket": "sfc", "folders": {"muos": "Super Famicom"}}]
        helpers.touch(self.p("sram/snes9x/super-famicom/Game.srm"), "s")
        helpers.touch(self.p("sram/snes9x/SUPER_FAMI+COM/Other.srm"), "s")
        games, skipped = muos_saves.scan(self.base, LAYOUT, systems)
        self.assertEqual((sorted(games), skipped), ([("sfc", "Game"), ("sfc", "Other")], 0))

    def test_scan_skips_unknown_folders_and_counts_them(self):
        helpers.touch(self.p("sram/mgba/Nope/Game.srm"), "s")
        helpers.touch(self.p("state/mgba/Nope/Game/slot_1.state"), "s")
        helpers.touch(self.p("state/mgba/Nope/Game/states.ini"), "s")
        helpers.touch(self.p("sram/mgba/gba/Game.srm"), "s")
        games, skipped = self.scan()
        self.assertEqual((list(games), skipped), ([("gba", "Game")], 3))

    def test_scan_without_a_rom_dir_maps_by_rom(self):
        helpers.touch(os.path.join(self.base, "ROMS", "gba", "Game.zip"), "r")
        helpers.touch(self.p("sram/mgba/Game.srm"), "s")
        helpers.touch(self.p("sram/mgba/Lost.srm"), "s")
        games, skipped = self.scan()
        self.assertEqual((list(games), skipped), ([("gba", "Game")], 1))
        self.assertEqual(games[("gba", "Game")][0]["rel"], "")

    def test_scan_missing_pickles(self):
        with mock.patch.object(ui, "warn") as warn:
            self.assertEqual(self.scan(), ({}, 0))
        warn.assert_not_called()


class PlanApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.src = os.path.join(self.tmp, "stash")
        self.card = os.path.join(self.tmp, "card")
        files = {"Game.srm": "a", "slot_1.state": "b", "states.ini": "c"}
        for n, c in files.items():
            helpers.touch(os.path.join(self.src, n), c)
        self.stash = {"dir": self.src, "system": "snes", "game": "Game",
                      "files": [{"rel": n, "kind": "save" if n.endswith(".srm") else "state",
                                 "pickles_rel": "snes/Hacks", "core": "snes9x"} for n in files]}

    def pk(self, *a):
        return os.path.join(self.card, "MUOS", "pickles", *"/".join(a).split("/"))

    def test_plan_apply_writes_the_same_relative_paths(self):
        plan = muos_saves.plan_apply(self.stash, self.card, LAYOUT)
        self.assertEqual(plan, [
            (os.path.join(self.src, "Game.srm"), self.pk("sram/snes9x/snes/Hacks/Game.srm"), "new"),
            (os.path.join(self.src, "slot_1.state"), self.pk("state/snes9x/snes/Hacks/Game/slot_1.state"), "new"),
            (os.path.join(self.src, "states.ini"), self.pk("state/snes9x/snes/Hacks/Game/states.ini"), "new")])

    def test_plan_apply_marks_a_differing_file_as_differs(self):
        helpers.touch(self.pk("sram/snes9x/snes/Hacks/Game.srm"), "a")
        helpers.touch(self.pk("state/snes9x/snes/Hacks/Game/slot_1.state"), "zzz")
        plan = muos_saves.plan_apply(self.stash, self.card, LAYOUT)
        self.assertEqual([s for _, _, s in plan], ["same", "differs", "new"])

    def test_plan_apply_without_a_rom_dir(self):
        stash = dict(self.stash, files=[dict(f, pickles_rel="") for f in self.stash["files"]])
        plan = muos_saves.plan_apply(stash, self.card, LAYOUT)
        self.assertEqual([d for _, d, _ in plan][:2], [self.pk("sram/snes9x/Game.srm"),
                                                       self.pk("state/snes9x/Game/slot_1.state")])


class StoragePlanApplyTest(helpers.StorageDir):
    def test_pickles_stash_from_storage_goes_to_its_paths(self):
        src = os.path.join(self.tmp.name, "src")
        entries = []
        for rel, name, kind in (("GBA", "Game.srm", "save"), ("GBA/Hacks", "Game.srm", "save"),
                                ("GBA/Hacks", "slot_1.state", "state")):
            path = os.path.join(src, rel, name)
            helpers.touch(path, f"{rel}-{name}")
            entries.append({"path": path, "emulator": "pickles", "rel": f"mGBA/{rel}/{name}", "kind": kind,
                            "core": "mGBA", "pickles_rel": rel})
        save_store.write("tester", "gba", "Game", "MU", "muos", entries, datetime.datetime(2026, 12, 1, 10))
        [stash] = save_store.stashes("tester")
        local = save_store.fetch(stash)
        card = os.path.join(self.tmp.name, "card")
        plan = muos_saves.plan_apply(dict(stash, dir=os.path.join(local, "pickles")), card, LAYOUT)
        pk = os.path.join(card, "MUOS", "pickles")
        self.assertEqual([(os.path.relpath(d, pk).replace(os.sep, "/"), s) for _, d, s in plan],
                         [("sram/mGBA/GBA/Game.srm", "new"), ("sram/mGBA/GBA/Hacks/Game.srm", "new"),
                          ("state/mGBA/GBA/Hacks/Game/slot_1.state", "new")])
        got = []
        for src_path, _, _ in plan:
            with open(src_path) as f:
                got.append(f.read())
        self.assertEqual(got, ["GBA-Game.srm", "GBA/Hacks-Game.srm", "GBA/Hacks-slot_1.state"])


if __name__ == "__main__":
    unittest.main()
