import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import isolate  # noqa: E402,F401
from sync_roms import exo_plan, exo_torrent  # noqa: E402
from test_exo_torrent import torrent  # noqa: E402


def dos():
    return exo_torrent.parse(torrent("eXoDOS", [
        ("eXo/eXoDOS/Foo (1990).zip", 10),
        ("eXo/eXoDOS/Bar (1990).zip", 11),
        ("eXo/eXoDOS/Ign (1990).zip", 12),
        ("Content/new.pdf", 5),
        ("Content/same.pdf", 6),
        ("Setup.bat", 1),
    ]), "eXoDOS")


class PlanTests(unittest.TestCase):
    def test_gaps(self):
        listing = {"dos/Bar (1990).zip": 99, "os/exo/eXoDOS/Content/same.pdf": 6}
        p = exo_plan.plan(dos(), listing, None, set(), {"dos/Ign (1990).zip"})
        self.assertEqual([g[3] for g in p.games], ["dos/Foo (1990).zip", "dos/Bar (1990).zip"])
        self.assertEqual(p.games[0][:3], (1, "eXo/eXoDOS/Foo (1990).zip", 10))
        self.assertEqual([f[3] for f in p.files], ["os/exo/eXoDOS/Content/new.pdf"])
        self.assertEqual(p.changed, {"dos/Bar (1990).zip"})
        self.assertEqual(p.manifest, {"files": {}, "games": {}})

    def test_deletions_need_manifest(self):
        t = dos()
        listing = {"dos/Old (1990).zip": 1, "os/exo/eXoDOS/Content/old.pdf": 2}
        self.assertEqual(exo_plan.plan(t, listing, None, set(), set()).deletions, [])
        man = {"files": {"Content/old.pdf": 2}, "games": {"eXo/eXoDOS/Old (1990).zip": 1}}
        self.assertEqual(exo_plan.plan(t, listing, man, set(), set()).deletions,
                         ["dos/Old (1990).zip", "os/exo/eXoDOS/Content/old.pdf"])
        self.assertEqual(exo_plan.plan(t, listing, man, {"dos/Old (1990).zip"}, set()).deletions,
                         ["os/exo/eXoDOS/Content/old.pdf"])

    def test_plan_renames(self):
        man = {"files": {}, "games": {"eXo/eXoDOS/Foo (1989).zip": 1}}
        p = exo_plan.plan(dos(), {"dos/Foo (1989).zip": 1}, man, set(), set())
        self.assertEqual(p.renames, [("dos/Foo (1989).zip", "dos/Foo (1990).zip")])

    def test_match_renames(self):
        self.assertEqual(exo_plan.match_renames(["dos/Foo (1990).zip", "dos/Bar (1990).zip"],
                                                ["dos/Foo (1991).zip", "dos/Bar (1991).zip", "dos/Bar (1992).zip"]),
                         [("dos/Foo (1990).zip", "dos/Foo (1991).zip")])
        self.assertEqual(exo_plan.match_renames(["dos/(1).zip"], ["dos/(2).zip"]), [])
        self.assertEqual(exo_plan.title_key("Foo, The (1990) [v2].zip"), "foo, the")

    def test_moved_game_not_deleted(self):
        t = exo_torrent.parse(torrent("95-97", [("eXo/eXoWin9x/1997/X.zip", 10)]), "eXoWin9x")
        man = {"files": {}, "games": {"eXo/eXoWin9x/1996/X.zip": 10}}
        listing = {"windows9x/X.zip": 10}
        p = exo_plan.plan(t, listing, man, set(), set())
        self.assertEqual((p.deletions, p.games, p.renames), ([], [], []))
        m = exo_plan.manifest_after(t, listing, man, set())
        self.assertEqual(m["games"], {"eXo/eXoWin9x/1997/X.zip": 10})

    def test_win9x_name_collision_plans_the_first_only(self):
        t = exo_torrent.parse(torrent("95-97", [("eXo/eXoWin9x/1995/Same.zip", 10), ("eXo/eXoWin9x/1996/Same.zip", 20)]),
                              "eXoWin9x")
        self.assertEqual(exo_plan.collisions(t), [("eXo/eXoWin9x/1995/Same.zip", "eXo/eXoWin9x/1996/Same.zip")])
        p = exo_plan.plan(t, {}, None, set(), set())
        self.assertEqual([g[1] for g in p.games], ["eXo/eXoWin9x/1995/Same.zip"])
        p = exo_plan.plan(t, {"windows9x/Same.zip": 10}, None, set(), set())
        self.assertEqual((p.games, p.changed), ([], set()))
        m = exo_plan.manifest_after(t, {"windows9x/Same.zip": 20}, None, set())
        self.assertEqual(m["games"], {})

    def test_case_only_rename_is_the_same_file(self):
        t = exo_torrent.parse(torrent("eXoWin3x", [("eXo/eXoWin3x/Foo (1990).zip", 10)]), "eXoWin3x")
        man = {"files": {}, "games": {"eXo/eXoWin3x/foo (1990).zip": 3}}
        p = exo_plan.plan(t, {"windows3x/foo (1990).zip": 3}, man, set(), set())
        self.assertEqual((p.deletions, p.renames), ([], []))
        self.assertEqual([g[3] for g in p.games], ["windows3x/Foo (1990).zip"])
        self.assertEqual(p.changed, {"windows3x/Foo (1990).zip"})
        listing = {"windows3x/foo (1990).zip": 10}  # after the upload, storage keeps its own spelling
        self.assertEqual((exo_plan.plan(t, listing, man, set(), set()).games), [])
        self.assertEqual(exo_plan.manifest_after(t, listing, man, set()),
                         {"files": {}, "games": {"eXo/eXoWin3x/Foo (1990).zip": 10}})

    def test_ignored_game_recorded_and_deleted_when_dropped(self):
        t = dos()
        listing = {"dos/Ign (1990).zip": 12, "dos/Gone (1990).zip": 1}
        man = {"files": {}, "games": {"eXo/eXoDOS/Gone (1990).zip": 1}}
        p = exo_plan.plan(t, listing, man, set(), {"dos/Ign (1990).zip", "dos/Gone (1990).zip"})
        self.assertNotIn("dos/Ign (1990).zip", [g[3] for g in p.games])
        self.assertEqual(p.deletions, ["dos/Gone (1990).zip"])
        self.assertIn("eXo/eXoDOS/Ign (1990).zip", exo_plan.manifest_after(t, listing, man, set())["games"])

    def test_games_in_a_manifest_of_a_pack_without_games_are_ignored(self):
        t = exo_torrent.parse(torrent("eXoDREAMM", [("eXo/eXoDREAMM/a.zip", 3), ("Content/x.pdf", 1)]), "eXoDREAMM")
        man = {"files": {"Content/old.pdf": 2}, "games": {"eXo/eXoDREAMM/gone.zip": 3}}
        listing = {"os/exo/eXoDREAMM/Content/old.pdf": 2}
        p = exo_plan.plan(t, listing, man, set(), set())
        self.assertEqual(p.deletions, ["os/exo/eXoDREAMM/Content/old.pdf"])
        self.assertEqual(exo_plan.manifest_after(t, listing, man, set())["games"], {})

    def test_manifest_after_adopts_and_keeps(self):
        t = dos()
        listing = {"dos/Foo (1990).zip": 10, "dos/Bar (1990).zip": 99}
        old = {"files": {"Content/gone.pdf": 3}, "games": {}}
        m = exo_plan.manifest_after(t, listing, old, set())
        self.assertEqual(m, {"files": {"Content/gone.pdf": 3}, "games": {"eXo/eXoDOS/Foo (1990).zip": 10}})
        m = exo_plan.manifest_after(t, listing, old, {"os/exo/eXoDOS/Content/gone.pdf"})
        self.assertEqual(m["files"], {})


if __name__ == "__main__":
    unittest.main()
