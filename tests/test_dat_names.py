import helpers  # noqa: F401  (isolate first)
import contextlib
import io
import os
import unittest
import zipfile
import zlib
from unittest import mock

from sync_roms import inventory, ui, upload, usersettings

dn = helpers.load_script(os.path.join(os.path.dirname(__file__), "..", "tools", "dat_names.py"))

DAT = '<?xml version="1.0"?>\n<datafile><header><name>GB</name></header>\n{games}</datafile>\n'


def game(name, data, upper=False, size=None):
    crc = "%08x" % zlib.crc32(data)
    crc = crc.upper() if upper else crc
    return f'<game name="{name}"><rom name="{name}.gb" size="{size or len(data)}" crc="{crc}"/></game>\n'


def machine(name, *files):
    roms = "".join(f'<rom name="{n}" size="{len(d)}" crc="%08x"/>' % zlib.crc32(d) for n, d in files)
    return f'<machine name="{name}">{roms}</machine>\n'


class Pure(unittest.TestCase):
    def test_split_name(self):
        self.assertEqual(dn.split_name("Astro Robo Sasa (Japan) (Rev 1)"), ("Astro Robo Sasa", ["Japan", "Rev 1"]))
        self.assertEqual(dn.split_name("Deadeus"), ("Deadeus", []))

    def test_qualifies(self):
        self.assertTrue(dn.qualifies("Deadeus", "Deadeus (World) (v1.3.8) (Aftermarket) (Unl)"))
        self.assertTrue(dn.qualifies("Astro Robo Sasa (Japan)", "Astro Robo Sasa (Japan) (En)"))
        for stem, dat in (("Deadeus", "Deadeus"),
                          ("Megaman Zero (USA, Europe)", "Mega Man Zero (USA, Europe)"),
                          ("Crates 3D (World) (v1.0)", "Crates 3D (World)"),
                          ("Dancing Plate (USA)", "Dancing Plate (Europe) (Puzzy)"),
                          ("Bedlam (USA, Europe)", "Bedlam (World)"),
                          ("Zelda (China) [T-En by X]", "Zelda (China) (En)")):
            self.assertFalse(dn.qualifies(stem, dat), (stem, dat))


class Dats(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.enterContext(mock.patch.object(usersettings, "apply_settings"))
        self.put("os/dats/index.json", b'{"os/dats/no-intro/GB.dat": {"source": "no-intro", "systems": ["gb"], '
                 b'"version": "1"}, "os/dats/no-intro/V.dat": {"source": "no-intro", "systems": ["psvita"], '
                 b'"version": "1"}}')

    def zip(self, key, files):
        path = self.put(key, b"")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(name, data)

    def dat(self, *games):
        self.put("os/dats/no-intro/GB.dat", DAT.format(games="".join(games)).encode())
        return dn.load_dat("os/dats/no-intro/GB.dat")

    def t_en(self, *machines):
        self.put("os/dats/t-en/GB.dat", DAT.format(games="".join(machines)).encode())
        return dn.load_t_en(["os/dats/t-en/GB.dat"])

    def tplan(self, *machines):
        t_en = self.t_en(*machines)
        inventory.reset()
        return dn.plan("gb", self.dat(), t_en)

    def plan(self, *games):
        inventory.reset()
        return dn.plan("gb", self.dat(*games))

    def test_no_intro_dats_leaves_out_psvita(self):
        self.assertEqual(dn.no_intro_dats(), {"gb": ["os/dats/no-intro/GB.dat"]})

    def test_no_intro_dats_lists_every_dat_of_a_system(self):
        self.put("os/dats/index.json", b'{"os/dats/no-intro/B.dat": {"source": "no-intro", "systems": ["gb"]}, '
                 b'"os/dats/no-intro/A.dat": {"source": "no-intro", "systems": ["gb"]}}')
        self.assertEqual(dn.no_intro_dats(), {"gb": ["os/dats/no-intro/A.dat", "os/dats/no-intro/B.dat"]})

    def test_load_dats_merges_names_per_rom(self):
        self.put("os/dats/no-intro/A.dat", DAT.format(games=game("X (World)", b"x")).encode())
        self.put("os/dats/no-intro/B.dat", DAT.format(games=game("X (World) (En)", b"x")).encode())
        merged = dn.load_dats(["os/dats/no-intro/A.dat", "os/dats/no-intro/B.dat"])
        self.assertEqual(list(merged.values()), [{"X (World)", "X (World) (En)"}])

    def test_plan_leaves_a_name_that_is_one_of_the_dat_names(self):
        self.zip("gb/X (USA).zip", {"x.gb": b"x"})
        self.assertEqual(self.plan(game("X (USA)", b"x"), game("X (USA) (Virtual Console)", b"x")), ([], []))
        self.zip("gb/y (usa).zip", {"y.gb": b"y"})
        self.assertEqual(self.plan(game("Y (USA)", b"y"), game("Y (USA) (Virtual Console)", b"y"),
                                   game("X (USA)", b"x"))[0], [])

    def test_plan_skips_a_stem_shared_with_another_file(self):
        self.zip("gb/Deadeus.zip", {"d.gb": b"d"})
        self.put("gb/Deadeus.gb", b"d")
        renames, skipped = self.plan(game("Deadeus (World)", b"d"))
        self.assertEqual(renames, [])
        self.assertEqual(skipped, [("Deadeus.zip", "stem shared with Deadeus.gb")])

    def test_plan_treats_a_target_stem_of_another_file_as_taken(self):
        self.zip("gb/D.zip", {"d.gb": b"d"})
        self.put("gb/D (World).gb", b"other")
        renames, skipped = self.plan(game("D (World)", b"d"))
        self.assertEqual(renames, [])
        self.assertEqual(skipped, [("D.zip", "already in storage: D (World).zip")])

    def test_plan_taken_check_folds_unicode_form(self):
        self.zip("gb/Caf\u00e9.zip", {"c.gb": b"c"})
        self.zip("gb/Cafe\u0301 (World).zip", {"o.gb": b"other"})
        renames, skipped = self.plan(game("Caf\u00e9 (World)", b"c"))
        self.assertEqual(renames, [])
        self.assertTrue(skipped[0][1].startswith("already in storage"))

    def test_load_dat_and_members_agree(self):
        self.zip("gb/a.zip", {"a.gb": b"rom"})
        dat = self.dat(game("Game (World)", b"rom", upper=True))
        size = os.path.getsize(os.path.join(self.root, "gb/a.zip"))
        (member,) = dn.members("gb/a.zip", size)
        self.assertEqual(dat[member], {"Game (World)"})

    def test_plan_renames_bare_and_missing_tags(self):
        self.zip("gb/Deadeus.zip", {"d.gb": b"d"})
        self.zip("gb/Astro (Japan).zip", {"a.gb": b"a"})
        renames, skipped = self.plan(game("Deadeus (World) (Aftermarket)", b"d"), game("Astro (Japan) (En)", b"a"))
        self.assertEqual(renames, [("Astro (Japan).zip", "Astro (Japan) (En).zip"),
                                   ("Deadeus.zip", "Deadeus (World) (Aftermarket).zip")])
        self.assertEqual(skipped, [])

    def test_plan_leaves_exact_retitled_and_translated_names_alone(self):
        self.zip("gb/Exact (World).zip", {"a.gb": b"a"})
        self.zip("gb/Megaman (USA).zip", {"b.gb": b"b"})
        self.zip("gb/Zelda (China) [T-En by X].zip", {"c.gb": b"c"})
        self.assertEqual(self.plan(game("Exact (World)", b"a"), game("Mega Man (USA)", b"b"),
                                   game("Zelda (China) (En)", b"c")), ([], []))

    def test_plan_needs_every_member_to_match(self):
        self.zip("gb/Deadeus.zip", {"d.gb": b"d", "extra.gb": b"other"})
        self.assertEqual(self.plan(game("Deadeus (World)", b"d")), ([], []))

    def test_plan_skips_ambiguous(self):
        self.zip("gb/X (USA).zip", {"x.gb": b"x"})
        renames, skipped = self.plan(game("X (USA) (En)", b"x"), game("X (USA) (Rev 1)", b"x"))
        self.assertEqual(renames, [])
        self.assertEqual(skipped[0][0], "X (USA).zip")
        self.assertIn("X (USA) (En)", skipped[0][1])
        self.assertIn("X (USA) (Rev 1)", skipped[0][1])
        renames, skipped = self.plan(game("X (USA) (En)", b"x"), game("X (Europe) (Rev 1)", b"x"))
        self.assertEqual(renames, [("X (USA).zip", "X (USA) (En).zip")])

    def test_plan_skips_a_taken_target(self):
        self.zip("gb/x (world) (en).zip", {"other.gb": b"unrelated"})
        self.zip("gb/X (World).zip", {"x.gb": b"x"})
        renames, skipped = self.plan(game("X (World) (En)", b"x"))
        self.assertEqual(renames, [])
        self.assertTrue(skipped[0][1].startswith("already in storage"))
        self.zip("gb/A.zip", {"a.gb": b"a"})
        self.zip("gb/A (World).zip", {"a.gb": b"a"})
        renames, skipped = self.plan(game("A (World) (En)", b"a"))
        self.assertEqual(renames, [("A (World).zip", "A (World) (En).zip")])
        self.assertEqual(skipped[0][0], "A.zip")
        self.assertTrue(skipped[0][1].startswith("already in storage"))

    def test_plan_lists_unreadable_zips(self):
        self.put("gb/Bad.zip", b"not a zip")
        self.zip("gb/Deadeus.zip", {"d.gb": b"d"})
        renames, skipped = self.plan(game("Deadeus (World)", b"d"))
        self.assertEqual(renames, [("Deadeus.zip", "Deadeus (World).zip")])
        self.assertEqual(skipped[0][0], "Bad.zip")
        self.assertTrue(skipped[0][1].startswith("can't read"))

    def test_plan_ignores_non_zips_and_subfolders(self):
        self.zip("gb/sub/Deadeus.zip", {"d.gb": b"d"})
        self.put("gb/Deadeus.gb", b"d")
        self.assertEqual(self.plan(game("Deadeus (World)", b"d")), ([], []))

    def test_load_dat_reads_machines(self):
        self.put("os/dats/no-intro/M.dat", DAT.format(games=machine("X (USA)", ("x.gb", b"x"))).encode())
        self.assertEqual(list(dn.load_dat("os/dats/no-intro/M.dat").values()), [{"X (USA)"}])

    def test_load_t_en_leaves_out_docs_and_empty(self):
        got = self.t_en(machine("_GB [T-En] Docs", ("d.txt", b"d")), '<machine name="Discs"/>\n',
                        machine("X [T-En by A v1] [n]", ("a.gb", b"a"), ("b.gb", b"bb")))
        self.assertEqual(got, {frozenset({(zlib.crc32(b"a"), 1), (zlib.crc32(b"bb"), 2)}):
                               {"X [T-En by A v1] [n]"}})

    def test_load_t_en_reads_game_entries(self):
        got = self.t_en(game("X [T-En by A v1] [n]", b"a"))
        self.assertEqual(got, {frozenset({(zlib.crc32(b"a"), 1)}): {"X [T-En by A v1] [n]"}})

    def test_zip_that_cannot_match_is_not_opened(self):
        self.put("gb/Plain (USA).zip", b"not a zip")
        t_en = self.t_en(machine("X [T-En by A v1] [n]", ("x.gb", b"x")))
        inventory.reset()
        self.assertEqual(dn.plan("gb", {}, t_en), ([], []))

    def test_t_en_renames_relocalized(self):
        self.zip("gb/X (USA) [T-En by A v1.0] [Relocalized].zip", {"x.gb": b"x"})
        self.assertEqual(self.tplan(machine("X (USA) [T-En by A v1.0] [Retranslated]", ("x.gb", b"x"))),
                         ([("X (USA) [T-En by A v1.0] [Relocalized].zip",
                            "X (USA) [T-En by A v1.0] [Retranslated].zip")], []))

    def test_t_en_needs_the_whole_file_set(self):
        self.zip("gb/X [T-En by A v1].zip", {"x.gb": b"x"})
        self.assertEqual(self.tplan(machine("X [T-En by A v1] [n]", ("x.gb", b"x"), ("y.gb", b"y"))), ([], []))
        os.remove(os.path.join(self.root, "gb/X [T-En by A v1].zip"))
        self.zip("gb/Y [T-En by A v1].zip", {"x.gb": b"x", "y.gb": b"y"})
        self.assertEqual(self.tplan(machine("Y [T-En by A v1] [n]", ("x.gb", b"x"))), ([], []))

    def test_t_en_exact_name_kept(self):
        self.zip("gb/x (usa) [t-en by a v1.0].zip", {"x.gb": b"x"})
        self.assertEqual(self.tplan(machine("X (USA) [T-En by A v1.0]", ("x.gb", b"x"))), ([], []))

    def test_t_en_several_names_skipped(self):
        self.zip("gb/X [T-En by A v1].zip", {"x.gb": b"x"})
        renames, skipped = self.tplan(machine("X [T-En by A v1] [p]", ("x.gb", b"x")),
                                      machine("X [T-En by A v1] [q]", ("x.gb", b"x")))
        self.assertEqual(renames, [])
        self.assertEqual(skipped[0][0], "X [T-En by A v1].zip")
        self.assertIn("X [T-En by A v1] [p]", skipped[0][1])
        self.assertIn("X [T-En by A v1] [q]", skipped[0][1])

    def test_t_en_ignores_names_without_bracket(self):
        self.zip("gb/X.zip", {"x.gb": b"x"})
        self.assertEqual(self.tplan(machine("X [T-En by A v1]", ("x.gb", b"x"))), ([], []))

    def test_t_en_two_zips_one_name(self):
        self.zip("gb/A [T-En by Z v1] [B].zip", {"a.gb": b"a"})
        self.zip("gb/A [T-En by Z v1] [C].zip", {"a.gb": b"a"})
        renames, skipped = self.tplan(machine("A [T-En by Z v1] [D]", ("a.gb", b"a")))
        self.assertEqual(renames, [("A [T-En by Z v1] [B].zip", "A [T-En by Z v1] [D].zip")])
        self.assertEqual(skipped, [("A [T-En by Z v1] [C].zip", "already in storage: A [T-En by Z v1] [D].zip")])

    def test_t_en_dats_and_system_with_only_t_en(self):
        self.put("os/dats/index.json", b'{"os/dats/no-intro/GB.dat": {"source": "no-intro", "systems": ["gb"]}, '
                 b'"os/dats/t-en/C.dat": {"source": "t-en", "systems": ["gbc"]}}')
        self.dat()
        self.put("os/dats/t-en/C.dat", DAT.format(games=machine("X [T-En by A v1] [n]", ("x.gb", b"x"))).encode())
        self.assertEqual(dn.t_en_dats(), {"gbc": ["os/dats/t-en/C.dat"]})
        self.zip("gbc/X [T-En by A v1].zip", {"x.gb": b"x"})
        code, out = self.cmd("plan")
        self.assertEqual(code, 0)
        self.assertIn("gbc/", out)
        self.assertIn("gbc/X [T-En by A v1].zip → X [T-En by A v1] [n].zip", out)
        self.assertIn("gb/", out)

    def test_unknown_system_names_both_sources(self):
        self.dat()
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                inventory.reset()
                dn.main(["plan", "nes"])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("No No-Intro or T-En DAT in storage for: nes", err.getvalue())

    def cmd(self, *argv, confirm=None):
        """(exit code, stdout) of main(argv); a SystemExit's code stands for the return value."""
        inventory.reset()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(ui, "confirm", return_value=confirm) as asked, \
                mock.patch.object(upload, "move_references") as moved:
            try:
                code = dn.main(list(argv))
            except SystemExit as e:
                code = e.code
        self.asked, self.moved = asked, moved
        return code, out.getvalue()

    def two_zips(self):
        self.zip("gb/Deadeus.zip", {"d.gb": b"d"})
        self.zip("gb/Bad.zip", {"x.gb": b"x", "y.gb": b"y"})
        self.dat(game("Deadeus (World) (Aftermarket)", b"d"))

    def test_plan_command_prints_and_changes_nothing(self):
        self.two_zips()
        self.put("gb/Odd.zip", b"not a zip")
        code, out = self.cmd("plan")
        self.assertEqual(code, 0)
        self.assertIn("gb/Deadeus.zip → Deadeus (World) (Aftermarket).zip", out)
        self.assertIn("Odd.zip", out)
        self.assertIn("can't read", out)
        self.assertTrue(os.path.exists(os.path.join(self.root, "gb/Deadeus.zip")))
        self.moved.assert_not_called()
        self.asked.assert_not_called()

    def test_apply_asks_and_does_nothing_on_no(self):
        self.two_zips()
        code, _ = self.cmd("apply", confirm=False)
        self.assertEqual(code, 0)
        self.asked.assert_called_once()
        self.assertTrue(os.path.exists(os.path.join(self.root, "gb/Deadeus.zip")))
        self.moved.assert_not_called()

    def test_apply_moves_files_and_references(self):
        self.two_zips()
        old = open(os.path.join(self.root, "gb/Deadeus.zip"), "rb").read()
        code, _ = self.cmd("apply", confirm=True)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(os.path.join(self.root, "gb/Deadeus.zip")))
        with open(os.path.join(self.root, "gb/Deadeus (World) (Aftermarket).zip"), "rb") as f:
            self.assertEqual(f.read(), old)
        self.moved.assert_called_once_with("gb", [("Deadeus.zip", "Deadeus (World) (Aftermarket).zip")],
                                           same_bytes=True)

    def test_apply_saves_its_changes_to_the_storage_cache(self):
        self.two_zips()
        with contextlib.redirect_stdout(io.StringIO()):
            inventory.update(full=True)
        code, _ = self.cmd("apply", confirm=True)
        self.assertEqual(code, 0)
        inventory.reset()
        files = inventory.current().files
        self.assertNotIn("gb/Deadeus.zip", files)
        self.assertIn("gb/Deadeus (World) (Aftermarket).zip", files)

    def test_apply_never_overwrites_a_target_added_after_planning(self):
        self.zip("gb/Deadeus.zip", {"d.gb": b"d"})
        self.dat(game("Deadeus (World)", b"d"))
        real = dn.plan

        def late(system, dat, t_en=None):
            result = real(system, dat, t_en)
            self.put("gb/Deadeus (World).zip", b"someone else's")  # ignored or added since the cache was built
            return result
        with mock.patch.object(dn, "plan", late):
            code, _ = self.cmd("apply", confirm=True)
        self.assertEqual(code, 0)
        with open(os.path.join(self.root, "gb/Deadeus (World).zip"), "rb") as f:
            self.assertEqual(f.read(), b"someone else's")
        self.assertTrue(os.path.exists(os.path.join(self.root, "gb/Deadeus.zip")))
        self.moved.assert_not_called()

    def test_unreadable_dat_fails_with_one_line_before_any_move(self):
        self.zip("gb/Deadeus.zip", {"d.gb": b"d"})
        self.put("os/dats/no-intro/GB.dat", b"<datafile><game")
        code, _ = self.cmd("apply", confirm=True)
        self.assertEqual(code, 1)
        self.moved.assert_not_called()
        self.assertTrue(os.path.exists(os.path.join(self.root, "gb/Deadeus.zip")))
        os.remove(os.path.join(self.root, "os/dats/no-intro/GB.dat"))
        code, _ = self.cmd("plan")
        self.assertEqual(code, 1)
        self.put("os/dats/no-intro/GB.dat", DAT.format(games='<game name="X"><rom name="x" size="1" crc="zz"/></game>')
                 .encode())
        code, _ = self.cmd("plan")
        self.assertEqual(code, 1)

    def test_apply_counts_a_target_check_error_as_a_failure(self):
        self.zip("gb/Deadeus.zip", {"d.gb": b"d"})
        self.dat(game("Deadeus (World)", b"d"))
        with mock.patch.object(inventory, "tag", side_effect=PermissionError("denied")):
            code, _ = self.cmd("apply", confirm=True)
        self.assertEqual(code, 1)
        self.moved.assert_not_called()
        self.assertTrue(os.path.exists(os.path.join(self.root, "gb/Deadeus.zip")))

    def test_systems_argument_limits_and_rejects_unknown(self):
        self.two_zips()
        code, out = self.cmd("plan", "gb")
        self.assertEqual(code, 0)
        self.assertIn("gb/", out)
        code, _ = self.cmd("plan", "snes")
        self.assertEqual(code, 2)

    def test_nothing_to_do(self):
        self.zip("gb/Exact (World).zip", {"a.gb": b"a"})
        self.dat(game("Exact (World)", b"a"))
        code, out = self.cmd("apply", confirm=True)
        self.assertEqual(code, 0)
        self.assertIn("Nothing to rename", out)
        self.asked.assert_not_called()


if __name__ == "__main__":
    unittest.main()
