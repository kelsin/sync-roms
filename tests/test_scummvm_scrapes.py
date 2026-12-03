"""Scrapes of unpacked ScummVM games: gamelist entries name the listed .scummvm, and its media isn't stale."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402,F401  (imports isolate first)
from helpers import touch  # noqa: E402
from sync_roms import cardfs, scrape_plan  # noqa: E402

SVM = {"name": "ScummVM", "bucket": "scummvm", "muos_catalogue": "ScummVM",
       "folders": {"esde": "scummvm", "emudeck": "scummvm", "knulli": "scummvm", "spruce": "SCUMMVM", "muos": "scummvm"}}
LISTING = {"scrapes/scummvm/covers/G.png": 4, "scrapes/scummvm/screenshots/G.png": 4, "scrapes/scummvm/spruce/G.qoi": 4}
META = {"G.zip": {"name": "Game G"}}


class GamelistTest(unittest.TestCase):
    def plan(self, layout, present=lambda path: True):
        with tempfile.TemporaryDirectory() as base:
            roms = os.path.join(base, "roms")
            plan = scrape_plan.build_scrape_plan(layout, [SVM], {"scummvm": (dict(LISTING), META)}, {"scummvm": ["G.zip"]},
                                                 lambda s: os.path.join(roms, s["folders"][layout]), os.path.join(base, "ES-DE"),
                                                 present, base)
            return plan, base

    def entries(self, layout):
        plan, _ = self.plan(layout)
        return {rom for entries in plan["gamelists"].values() for rom in entries}

    def test_each_layout_names_what_its_frontend_lists(self):
        self.assertEqual(self.entries("esde"), {"G.scummvm"})
        self.assertEqual(self.entries("emudeck"), {"G.scummvm"})
        self.assertEqual(self.entries("spruce"), {"G.scummvm"})
        self.assertEqual(self.entries("knulli"), {"G/G.scummvm"})

    def test_presence_is_checked_on_the_listed_file(self):
        for layout, listed in (("esde", "G.scummvm"), ("knulli", os.path.join("G", "G.scummvm")), ("muos", "G.scummvm"),
                               ("spruce", "G.scummvm")):
            plan, _ = self.plan(layout, lambda path, listed=listed: os.path.normpath(path).endswith(os.sep + listed))
            self.assertTrue(plan["jobs"], layout)
            plan, _ = self.plan(layout, lambda path: path.endswith("G.zip"))
            self.assertFalse(plan["jobs"], layout)

    def test_esde_media_is_named_after_the_scummvm_folder(self):
        for layout in ("esde", "emudeck"):
            plan, _ = self.plan(layout)
            names = sorted(os.path.relpath(path, os.path.dirname(os.path.dirname(path))) for _, path, _ in plan["jobs"])
            self.assertEqual(names, [os.path.join("covers", "G.scummvm.png"), os.path.join("screenshots", "G.scummvm.png")],
                             layout)


class StaleMediaTest(unittest.TestCase):
    def test_an_unpacked_games_esde_media_is_not_stale(self):
        with tempfile.TemporaryDirectory() as base:
            roms = os.path.join(base, "ROMs")
            touch(os.path.join(roms, "scummvm", "G.scummvm", "G.scummvm"), b"e:g\n")
            touch(os.path.join(roms, "scummvm", "G.scummvm", "a.dat"))
            es_dir = os.path.join(base, "ES-DE")
            covers = os.path.join(es_dir, "downloaded_media", "scummvm", "covers")
            kept = os.path.join(covers, "G.scummvm.png")
            gone = [os.path.join(covers, "Old.png"), os.path.join(covers, "G.png")]
            for path in (kept, *gone):
                touch(path)
            cardfs.clear()
            stale = scrape_plan.stale_media("esde", [SVM], roms, es_dir, base)
            self.assertNotIn(kept, stale)
            for path in gone:
                self.assertIn(path, stale)


if __name__ == "__main__":
    unittest.main()
