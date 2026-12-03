import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from helpers import touch  # noqa: E402
from sync_roms import convert, inventory, runtime  # noqa: E402

LAYOUTS = {
    "knulli": {"roms_dir": "roms", "bios_dir": "bios",
               "retroarch": {"dir": "saves", "saves": "{system}", "states": "{system}"}},
    "nextui": {"roms_dir": "Roms", "bios_dir": "Bios", "bios_by_tag": True, "disc_folders": True,
               "save_naming": "minui",
               "retroarch": {"dir": "", "saves": "Saves/{tag}", "states": ".userdata/shared/{tag}-{core}"}},
    "onion": {"roms_dir": "Roms", "bios_dir": "BIOS", "disc_dir": ".multi-disc"},
    "emudeck": {"roms_dir": "Emulation/roms", "bios_dir": "Emulation/bios"},
    "esde": {"roms_dir": "ROMs", "bios_dir": "BIOS",
             "retroarch": {"dir": "RetroArch", "saves": "saves/{core}", "states": "states/{core}"}},
}
SYSTEMS = [
    {"bucket": "gba", "folders": {"knulli": "gba", "nextui": "Game Boy Advance (GBA)", "onion": "GBA", "esde": "gba", "emudeck": "gba"},
     "nextui_bios_tags": ["MGBA"], "bios": {"files": ["gba_bios.bin"]}},
    {"bucket": "psx", "folders": {"knulli": "psx", "nextui": "PlayStation (PS)", "onion": "PS"},
     "bios": {"files": []}},
    {"bucket": "arcade", "folders": {"knulli": "mame", "nextui": None}, "bios": {"files": []}},
]
K, N, O = LAYOUTS["knulli"], LAYOUTS["nextui"], LAYOUTS["onion"]


class ConvertTest(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(self.enterContext(tempfile.TemporaryDirectory()))
        self.storage = self.enterContext(tempfile.TemporaryDirectory())  # empty storage folder, as runtime.ROOT
        for name, value in (("ROOT", self.storage), ("BUCKET", None), ("ENDPOINT", None)):
            self.enterContext(mock.patch.object(runtime, name, value))
        inventory.reset()
        self.addCleanup(inventory.reset)

    def p(self, *parts):
        return os.path.join(self.base, *parts)

    def roms(self, old=("knulli", K), new=("nextui", N)):
        return convert.plan_roms(self.base, SYSTEMS, old[0], old[1], new[0], new[1])

    def bios(self, old=("knulli", K), new=("nextui", N)):
        return convert.plan_bios(self.base, SYSTEMS, old[0], old[1], new[0], new[1])

    def test_roms_move_to_new_folder(self):
        touch(self.p("roms", "gba", "Game.zip"))
        moves, skipped = self.roms()
        self.assertEqual(moves, [(self.p("roms", "gba", "Game.zip"), self.p("Roms", "Game Boy Advance (GBA)", "Game.zip"))])
        self.assertEqual(skipped, [])

    def test_disc_game_gets_its_own_folder(self):
        names = ["Game (Disc 1).cue", "Game (Disc 2).cue", "Game.m3u"]
        for n in names:
            touch(self.p("roms", "psx", n))
        moves, _ = self.roms()
        self.assertEqual(sorted(moves), sorted(
            (self.p("roms", "psx", n), self.p("Roms", "PlayStation (PS)", "Game", n)) for n in names))

    def test_disc_folders_flatten_when_leaving(self):
        names = ["Game (Disc 1).cue", "Game (Disc 2).cue", "Game.m3u"]
        for n in names:
            touch(self.p("Roms", "PlayStation (PS)", "Game", n))
        moves, _ = self.roms(("nextui", N), ("knulli", K))
        self.assertEqual(sorted(moves), sorted(
            (self.p("Roms", "PlayStation (PS)", "Game", n), self.p("roms", "psx", n)) for n in names))

    def test_system_without_new_folder_is_skipped(self):
        touch(self.p("roms", "mame", "x.zip"))
        moves, skipped = self.roms()
        self.assertEqual(moves, [])
        self.assertEqual([s[0] for s in skipped], ["arcade"])

    def test_bios_goes_into_tag_folder(self):
        touch(self.p("bios", "gba_bios.bin"))
        moves, skipped = self.bios()
        self.assertEqual(moves, [(self.p("bios", "gba_bios.bin"), self.p("Bios", "GBA", "gba_bios.bin"))])
        self.assertEqual(skipped, [("gba_bios.bin", "extra tag folder; sync will add it")])

    def test_dotfiles_ignored(self):
        for n in ("._x", ".DS_Store"):
            touch(self.p("roms", "gba", n))
            touch(self.p("bios", n))
        self.assertEqual(self.roms()[0], [])
        self.assertEqual(self.bios()[0], [])

    def test_playlist_paths_differ_is_reported_and_left(self):
        touch(self.p("roms", "psx", "Game.m3u"))
        moves, skipped = self.roms(("knulli", K), ("onion", O))
        self.assertEqual(moves, [])
        self.assertEqual(skipped[0][1], "playlist paths differ between layouts; sync rewrites it")

    def test_case_only_rename_is_a_move(self):
        touch(self.p("roms", "gba", "Game.zip"), b"abc")
        src, dst = self.p("roms", "gba", "Game.zip"), self.p("Roms", "gba", "Game.zip")
        done, conflicts, _ = convert.apply_moves([(src, dst)])
        self.assertEqual((done, conflicts), ([(src, dst)], []))
        self.assertEqual(os.listdir(self.base), ["Roms"])
        self.assertEqual(os.listdir(self.p("Roms")), ["gba"])
        self.assertEqual(os.listdir(self.p("Roms", "gba")), ["Game.zip"])

    def test_existing_destination_is_a_conflict(self):
        src, dst = self.p("roms", "gba", "Game.zip"), self.p("Roms", "Game Boy Advance (GBA)", "Game.zip")
        touch(src, b"a")
        touch(dst, b"b")
        done, conflicts, _ = convert.apply_moves([(src, dst)])
        self.assertEqual((done, conflicts), ([], [(src, dst)]))
        with open(src, "rb") as f:
            self.assertEqual(f.read(), b"a")

    def test_rerun_plans_nothing(self):
        touch(self.p("roms", "gba", "Game.zip"))
        touch(self.p("bios", "gba_bios.bin"))
        done, conflicts, _ = convert.apply_moves(self.roms()[0] + self.bios()[0])
        self.assertEqual(len(done), 2)
        self.assertEqual(self.roms()[0], [])
        self.assertEqual(self.bios()[0], [])
        self.assertFalse(os.path.exists(self.p("roms", "gba")))

    def test_case_rename_to_missing_spelling_does_not_crash(self):
        src, dst = self.p("roms", "gba", "Game.zip"), self.p("Roms", "gba", "Game.zip")
        touch(src)
        real = os.path.samefile

        def same(a, b):
            if os.path.isdir(a):
                raise FileNotFoundError(b)
            return real(a, b)
        with mock.patch.object(convert.os.path, "samefile", side_effect=same):
            done, conflicts, _ = convert.apply_moves([(src, dst)])
        self.assertEqual((done, conflicts), ([(src, dst)], []))
        self.assertTrue(os.path.exists(dst))

    def test_source_gone_is_not_a_crash(self):
        src, dst = self.p("roms", "gba", "Game.zip"), self.p("Roms", "x", "Game.zip")
        touch(dst)
        self.assertEqual(convert.apply_moves([(src, dst)]), ([], [], []))

    def test_real_subfolder_stays_and_game_folder_flattens(self):
        touch(self.p("Roms", "Game Boy Advance (GBA)", "Foo", "bar.zip"))
        for n in ("G (Disc 1).cue", "G (Disc 2).cue", "G.m3u"):
            touch(self.p("Roms", "PlayStation (PS)", "G", n))
        moves, _ = self.roms(("nextui", N), ("knulli", K))
        self.assertIn((self.p("Roms", "Game Boy Advance (GBA)", "Foo", "bar.zip"), self.p("roms", "gba", "Foo", "bar.zip")), moves)
        self.assertIn((self.p("Roms", "PlayStation (PS)", "G", "G.m3u"), self.p("roms", "psx", "G.m3u")), moves)

    def test_bios_with_a_path(self):
        systems = [{"bucket": "x", "folders": {"knulli": "x", "nextui": "X (X)"}, "bios": {"files": ["fbneo/neogeo.zip"]}}]
        touch(self.p("bios", "fbneo", "neogeo.zip"))
        moves, _ = convert.plan_bios(self.base, systems, "knulli", K, "nextui", N)
        self.assertEqual(moves, [(self.p("bios", "fbneo", "neogeo.zip"), self.p("Bios", "X", "fbneo", "neogeo.zip"))])
        done, _, _ = convert.apply_moves(moves)
        self.assertTrue(os.path.isfile(self.p("Bios", "X", "fbneo", "neogeo.zip")))

    def test_shared_rom_folder_moves_once(self):
        systems = [{"bucket": "a", "folders": {"knulli": "s", "nextui": "S (S)"}, "bios": {"files": []}},
                   {"bucket": "b", "folders": {"knulli": "s", "nextui": "S (S)"}, "bios": {"files": []}}]
        touch(self.p("roms", "s", "g.zip"))
        moves, _ = convert.plan_roms(self.base, systems, "knulli", K, "nextui", N)
        self.assertEqual(len(moves), 1)

    def test_shared_old_folder_sends_each_rom_to_its_own_system(self):
        """Onion keeps NGP and NGPC in one folder; spruce splits them, by which storage folder holds each ROM."""
        systems = [{"bucket": "ngp", "folders": {"onion": "NGP", "spruce": "NGP"}, "bios": {"files": []}},
                   {"bucket": "ngpc", "folders": {"onion": "NGP", "spruce": "NGPC"}, "bios": {"files": []}}]
        for key in ("ngp/a.ngp", "ngpc/b.ngc"):
            touch(os.path.join(self.storage, *key.split("/")))
        for f in ("a.ngp", "b.ngc"):
            touch(self.p("Roms", "NGP", f))
        moves, skipped = convert.plan_roms(self.base, systems, "onion", O, "spruce", {"roms_dir": "Roms", "bios_dir": "BIOS"})
        self.assertEqual(moves, [(self.p("Roms", "NGP", "b.ngc"), self.p("Roms", "NGPC", "b.ngc"))])
        self.assertEqual(skipped, [])

    def test_shared_bios_tag_moves_once(self):
        systems = [{"bucket": "a", "folders": {"knulli": "a", "nextui": "A (T)"}, "bios": {"files": ["b.bin"]}},
                   {"bucket": "b", "folders": {"knulli": "b", "nextui": "B (T)"}, "bios": {"files": ["b.bin"]}}]
        touch(self.p("bios", "b.bin"))
        moves, _ = convert.plan_bios(self.base, systems, "knulli", K, "nextui", N)
        self.assertEqual(len(moves), 1)

    def test_dotfiles_in_game_folders_ignored(self):
        touch(self.p("Roms", "PlayStation (PS)", "G", "._G.m3u"))
        touch(self.p("Roms", "PlayStation (PS)", "G", ".DS_Store"))
        self.assertEqual(self.roms(("nextui", N), ("knulli", K))[0], [])

    def test_extra_old_bios_copies_are_reported(self):
        touch(self.p("Bios", "GBA", "gba_bios.bin"))
        touch(self.p("Bios", "MGBA", "gba_bios.bin"))
        moves, skipped = self.bios(("nextui", N), ("knulli", K))
        self.assertEqual(moves, [(self.p("Bios", "GBA", "gba_bios.bin"), self.p("bios", "gba_bios.bin"))])
        self.assertEqual(len(skipped), 1)
        self.assertIn("another copy", skipped[0][1])

    def saves(self, old=("knulli", K), new=("nextui", N), rom_moves=()):
        return convert.plan_saves(self.base, SYSTEMS, old[0], old[1], new[0], new[1], rom_moves)

    def test_knulli_save_to_nextui_gets_rom_name(self):
        touch(self.p("saves", "gba", "Game.srm"))
        touch(self.p("roms", "gba", "Game.gba"))
        rom_moves = self.roms()[0]
        moves, skipped = self.saves(rom_moves=rom_moves)
        self.assertEqual(moves, [(self.p("saves", "gba", "Game.srm"), self.p("Saves", "GBA", "Game.gba.sav"))])
        self.assertEqual(skipped, [])

    def test_knulli_state_has_no_core_for_nextui(self):
        touch(self.p("saves", "gba", "Game.srm"))
        touch(self.p("saves", "gba", "Game.state"))
        touch(self.p("roms", "gba", "Game.gba"))
        moves, skipped = self.saves(rom_moves=self.roms()[0])
        self.assertEqual(len(moves), 1)
        self.assertEqual(len(skipped), 1)
        self.assertIn("core", skipped[0][1])

    def test_save_without_rom_is_left_alone(self):
        touch(self.p("saves", "gba", "Game.srm"))
        self.assertEqual(self.saves(), ([], []))

    def test_nextui_to_esde_save_needs_a_core(self):
        touch(self.p("Saves", "GBA", "Game.gba.sav"))
        touch(self.p("Roms", "Game Boy Advance (GBA)", "Game.gba"))
        moves, skipped = self.saves(("nextui", N), ("esde", LAYOUTS["esde"]))
        self.assertEqual(moves, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("needs a core", skipped[0][1])

    def test_core_save_keeps_name_between_core_layouts(self):
        touch(self.p("RetroArch", "saves", "mGBA", "Game.srm"))
        touch(self.p("ROMs", "gba", "Game.gba"))
        esde = LAYOUTS["esde"]
        moves, _ = self.saves(("esde", esde), ("esde", esde))
        self.assertEqual(moves, [])

    def test_romless_save_left_alone_for_non_minui_target(self):
        touch(self.p("saves", "gba", "Game.srm"))
        self.assertEqual(self.saves(new=("esde", LAYOUTS["esde"])), ([], []))

    def test_esde_to_nextui_plans_with_rom_only_in_old_location(self):
        touch(self.p("RetroArch", "saves", "mGBA", "Game.srm"))
        touch(self.p("RetroArch", "states", "mGBA", "Game.state"))
        touch(self.p("ROMs", "gba", "Game.gba"))
        esde = LAYOUTS["esde"]
        rom_moves = self.roms(("esde", esde), ("nextui", N))[0]
        moves, skipped = self.saves(("esde", esde), ("nextui", N), rom_moves)
        self.assertEqual(sorted(moves), sorted([
            (self.p("RetroArch", "saves", "mGBA", "Game.srm"), self.p("Saves", "GBA", "Game.gba.sav")),
            (self.p("RetroArch", "states", "mGBA", "Game.state"),
             self.p(".userdata", "shared", "GBA-mGBA", "Game.state"))]))
        self.assertEqual(skipped, [])

    def test_nextui_to_esde_with_rom_only_in_old_location_needs_core_for_saves(self):
        touch(self.p("Saves", "GBA", "Game.gba.sav"))
        touch(self.p(".userdata", "shared", "GBA-mGBA", "Game.state"))
        touch(self.p("Roms", "Game Boy Advance (GBA)", "Game.gba"))
        esde = LAYOUTS["esde"]
        rom_moves = self.roms(("nextui", N), ("esde", esde))[0]
        moves, skipped = self.saves(("nextui", N), ("esde", esde), rom_moves)
        self.assertEqual(moves, [(self.p(".userdata", "shared", "GBA-mGBA", "Game.state"),
                                  self.p("RetroArch", "states", "mGBA", "Game.state"))])
        self.assertEqual(len(skipped), 1)
        self.assertIn("needs a core", skipped[0][1])

    def test_psx_save_keeps_srm_name_for_minui(self):
        touch(self.p("saves", "psx", "Game.srm"))
        touch(self.p("roms", "psx", "Game.cue"))
        moves, _ = self.saves(rom_moves=self.roms()[0])
        self.assertEqual(moves, [(self.p("saves", "psx", "Game.srm"), self.p("Saves", "PS", "Game.srm"))])

    def test_two_roms_sharing_a_stem_are_reported(self):
        touch(self.p("saves", "gba", "Game.srm"))
        touch(self.p("roms", "gba", "Game.gba"))
        touch(self.p("roms", "gba", "Game.zip"))
        moves, skipped = self.saves(rom_moves=self.roms()[0])
        self.assertEqual(moves, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("several ROMs", skipped[0][1])

    def test_apple_double_files_not_planned(self):
        touch(self.p("saves", "gba", "._Game.srm"))
        touch(self.p("roms", "gba", "Game.gba"))
        self.assertEqual(self.saves(rom_moves=self.roms()[0]), ([], []))



class RocknixSavesTest(ConvertTest):
    """ROCKNIX keeps RetroArch saves beside the ROMs: they move as saves (or stay), never as ROMs."""
    R = {"roms_dir": "roms", "bios_dir": "roms/bios",
         "retroarch": {"dir": "roms", "saves": "{system}", "states": "savestates/{system}"}}
    SYSTEMS = [{**SYSTEMS[0], "folders": {**SYSTEMS[0]["folders"], "rocknix": "gba"}}]

    def test_saves_beside_roms_are_not_roms(self):
        for name in ("Game.gba", "Game.srm", "Game.state1", "Game.state1.png", "Old.srm"):
            touch(self.p("roms", "gba", name))
        moves, _ = convert.plan_roms(self.base, self.SYSTEMS, "rocknix", self.R, "esde", LAYOUTS["esde"])
        self.assertEqual(moves, [(self.p("roms", "gba", "Game.gba"), self.p("ROMs", "gba", "Game.gba"))])

    def test_a_stray_save_in_another_layouts_rom_folder_still_moves_with_the_roms(self):
        touch(self.p("roms", "gba", "Game.srm"))
        moves, _ = convert.plan_roms(self.base, self.SYSTEMS, "knulli", K, "esde", LAYOUTS["esde"])
        self.assertEqual(moves, [(self.p("roms", "gba", "Game.srm"), self.p("ROMs", "gba", "Game.srm"))])

    def test_pico8_runtime_is_not_moved_as_roms(self):
        system = {"bucket": "pico8", "folders": {"rocknix": "pico-8", "onion": "PICO"}, "bios": {"files": []}}
        for name in ("pico8_dyn", "pico8.dat", "pico8_64", "cart.p8.png"):
            touch(self.p("roms", "pico-8", name))
        moves, _ = convert.plan_roms(self.base, [system], "rocknix", self.R, "onion", O)
        self.assertEqual(moves, [(self.p("roms", "pico-8", "cart.p8.png"), self.p("Roms", "PICO", "cart.p8.png"))])


class MuosSavesTest(ConvertTest):
    """muOS uses Pickles' saves and states, not RetroArch's: a convert to or from it leaves both kinds in place."""
    M = {"roms_dir": "ROMS", "bios_dir": "MUOS/bios", "pickles": {"dir": "MUOS/pickles"}}
    SYSTEMS = [{**SYSTEMS[0], "folders": {**SYSTEMS[0]["folders"], "muos": "gba"}}]

    def test_knulli_to_muos_leaves_retroarch_files_and_reports_them(self):
        for name in ("Game.srm", "Game.state", "Old.srm"):
            touch(self.p("saves", "gba", name))
        touch(self.p("roms", "gba", "Game.gba"))
        moves, skipped = convert.plan_saves(self.base, self.SYSTEMS, "knulli", K, "muos", self.M)
        self.assertEqual(moves, [])
        self.assertEqual(skipped, [(os.path.join("saves", "gba", name), convert.PICKLES_NOTE)
                                   for name in ("Game.srm", "Game.state")])

    def test_muos_to_knulli_leaves_pickles_files_and_reports_them(self):
        files = [("sram", "mGBA", "gba", "Game.srm"), ("state", "mGBA", "gba", "Game", "slot_1.state"),
                 ("state", "mGBA", "gba", "Game", "states.ini")]
        for parts in files + [("sram", "mGBA", "gba", "Old.srm")]:
            touch(self.p("MUOS", "pickles", *parts))
        touch(self.p("ROMS", "gba", "Game.gba"))
        moves, skipped = convert.plan_saves(self.base, self.SYSTEMS, "muos", self.M, "knulli", K)
        self.assertEqual(moves, [])
        self.assertEqual(skipped, [(os.path.join("MUOS", "pickles", *parts), convert.PICKLES_NOTE) for parts in files])

    def test_muos_to_muos_plans_nothing(self):
        touch(self.p("MUOS", "pickles", "sram", "mGBA", "gba", "Game.srm"))
        touch(self.p("ROMS", "gba", "Game.gba"))
        self.assertEqual(convert.plan_saves(self.base, self.SYSTEMS, "muos", self.M, "muos", self.M), ([], []))


class FixesTest(ConvertTest):
    def test_frontend_metadata_is_not_moved_and_is_listed(self):
        for f in ("Game.zip", "gamelist.xml", "images/a.png", "videos/a.mp4", "Game.zip.part"):
            touch(self.p("roms", "gba", f))
        moves, _ = self.roms()
        self.assertEqual([m[0] for m in moves], [self.p("roms", "gba", "Game.zip")])
        self.assertEqual(sorted(convert._leftovers(self.base, SYSTEMS, "knulli", K)),
                         ["roms/gba/Game.zip.part", "roms/gba/gamelist.xml", "roms/gba/images", "roms/gba/videos"])

    def test_shared_old_folder_moves_once_and_is_scanned_for_each_system(self):
        """Two systems with one old ROM folder: its files move once, for the first system, while the files sync-roms
        put there are listed as left in place whichever of the two systems they belong to."""
        systems = [{"bucket": "other", "folders": {"rocknix": "ports", "nextui": "Other"}, "bios": {"files": []}},
                   {"bucket": "ports", "folders": {"rocknix": "ports", "nextui": "Ports"}, "bios": {"files": []}}]
        own = convert.downloads.ROCKNIX_PORTS_FILES[0]
        for f in ("Game.sh", own):
            touch(self.p("roms", "ports", f))
        moves, _ = convert.plan_roms(self.base, systems, "rocknix", K, "nextui", N)
        self.assertEqual(moves, [(self.p("roms", "ports", f), self.p("Roms", "Other", f)) for f in sorted(("Game.sh", own))])
        self.assertEqual(convert._leftovers(self.base, systems, "rocknix", K), [f"roms/ports/{own}"])

    def test_onion_metadata_is_not_moved_and_is_listed(self):
        for f in ("Game.zip", "miyoogamelist.xml", "Imgs/a.png", "cache6.db"):
            touch(self.p("Roms", "GBA", f))
        moves, _ = self.roms(old=("onion", O), new=("knulli", K))
        self.assertEqual([m[0] for m in moves], [self.p("Roms", "GBA", "Game.zip")])
        self.assertEqual(sorted(convert._leftovers(self.base, SYSTEMS, "onion", O)),
                         ["Roms/GBA/Imgs", "Roms/GBA/cache6.db", "Roms/GBA/miyoogamelist.xml"])

    def test_emudeck_both_ways(self):
        E = LAYOUTS["emudeck"]
        touch(self.p("Emulation", "roms", "gba", "Game.zip"))
        moves, _ = self.roms(old=("emudeck", E), new=("esde", LAYOUTS["esde"]))
        self.assertEqual(moves, [(self.p("Emulation", "roms", "gba", "Game.zip"), self.p("ROMs", "gba", "Game.zip"))])
        touch(self.p("ROMs", "gba", "Other.zip"))
        moves, _ = self.roms(old=("esde", LAYOUTS["esde"]), new=("emudeck", E))
        self.assertIn((self.p("ROMs", "gba", "Other.zip"), self.p("Emulation", "roms", "gba", "Other.zip")), moves)

    def test_old_knulli_media_is_planned_for_deletion(self):
        for f in ("gamelist.xml", "images/a.png", "videos/a.mp4", "manuals/a.pdf", "Game.zip"):
            touch(self.p("roms", "gba", f))
        self.assertEqual(convert.plan_media(self.base, SYSTEMS, "knulli", K, "nextui", N),
                         [self.p("roms", "gba", n) for n in ("gamelist.xml", "images", "manuals", "videos")])

    def test_rocknix_media_folders_are_the_same_as_knulli(self):
        self.assertEqual(convert._media_names("rocknix"), convert._media_names("knulli"))
        for f in ("gamelist.xml", "images/a.png", "videos/a.mp4", "manuals/a.pdf"):
            touch(self.p("roms", "gba", f))
        systems = [{**SYSTEMS[0], "folders": {**SYSTEMS[0]["folders"], "rocknix": "gba"}}]
        self.assertEqual(convert.plan_media(self.base, systems, "rocknix", K, "nextui", N),
                         [self.p("roms", "gba", n) for n in ("gamelist.xml", "images", "manuals", "videos")])
        self.assertEqual(convert.plan_media(self.base, systems, "knulli", K, "rocknix", K), [])

    def test_media_the_new_layout_also_uses_stays(self):
        for f in ("miyoogamelist.xml", "Imgs/a.png"):
            touch(self.p("Roms", "GBA", f))
        self.assertEqual(convert.plan_media(self.base, SYSTEMS, "onion", O, "onion", O), [])

    def test_media_in_a_folder_the_new_layout_uses_for_another_system_stays(self):
        A = {"roms_dir": "Roms"}
        systems = [{"bucket": "mame", "folders": {"allium": "ARCADE", "rocknix": "mame"}},
                   {"bucket": "arcade", "folders": {"allium": None, "rocknix": "arcade"}}]
        touch(self.p("roms", "arcade", "gamelist.xml"))
        self.assertEqual(convert.plan_media(self.base, systems, "allium", A, "rocknix", K), [])
        self.assertEqual(convert.plan_media(self.base, systems, "rocknix", K, "allium", A), [])

    def test_remove_media_prunes_emptied_folder(self):
        for f in ("gamelist.xml", "images/a.png"):
            touch(self.p("roms", "gba", f))
        paths = convert.plan_media(self.base, SYSTEMS, "knulli", K, "nextui", N)
        self.assertEqual(convert.remove_media(paths, self.base), [])
        self.assertFalse(os.path.exists(self.p("roms", "gba")))

    def test_prune_stops_at_base(self):
        os.makedirs(self.p("a", "b"))
        convert._prune(self.p("a", "b"), self.p("a"))
        self.assertTrue(os.path.isdir(self.p("a")))
        self.assertFalse(os.path.exists(self.p("a", "b")))

    def test_oserror_is_a_failure_and_the_rest_go_on(self):
        touch(self.p("a"))
        touch(self.p("b"))
        real = os.rename
        def rename(src, dst):
            if src.endswith("a"):
                raise OSError("boom")
            return real(src, dst)
        with mock.patch("os.rename", rename):
            done, conflicts, failures = convert.apply_moves([(self.p("a"), self.p("x", "a")), (self.p("b"), self.p("x", "b"))])
        self.assertEqual(len(done), 1)
        self.assertEqual([f[0] for f in failures], [self.p("a")])

    def test_partial_run_can_be_finished(self):
        for n in ("A.zip", "B.zip"):
            touch(self.p("roms", "gba", n))
        touch(self.p("bios", "gba_bios.bin"))
        touch(self.p("saves", "gba", "A.srm"))
        rom, _ = self.roms()
        bios, _ = self.bios()
        sav, _ = convert.plan_saves(self.base, SYSTEMS, "knulli", K, "nextui", N, rom)
        convert.apply_moves(sav)
        convert.apply_moves(bios)
        convert.apply_moves(rom[:1])  # stopped after the first ROM
        rom2, _ = self.roms()
        bios2, _ = self.bios()
        sav2, _ = convert.plan_saves(self.base, SYSTEMS, "knulli", K, "nextui", N, rom2)
        self.assertEqual(len(rom2), 1)
        self.assertEqual((bios2, sav2), ([], []))
        self.assertTrue(os.path.exists(self.p("Saves", "GBA", "A.zip.sav")))
        convert.apply_moves(rom2)
        self.assertEqual(self.roms()[0], [])

    def test_case_only_rename_done_halfway_is_still_found(self):
        for n in ("A.zip", "B.zip"):
            touch(self.p("roms", "gba", n))
        convert.apply_moves(self.roms()[0][:1])  # roms -> Roms renamed
        if os.path.exists(self.p("ROMS")):  # a case-insensitive filesystem: the folder itself was respelled
            self.assertNotIn("roms", os.listdir(self.base))
        moves, _ = self.roms()
        self.assertEqual(len(moves), 1)


class ConvertCommandTest(unittest.TestCase):
    def setUp(self):
        import argparse
        import contextlib
        import io
        import json
        from sync_roms import store
        self.argparse, self.json, self.store = argparse, json, store
        root = os.path.realpath(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = os.path.join(root, "data")
        os.makedirs(self.data)
        self.enterContext(mock.patch.object(store, "data_dir", lambda: self.data))
        self.base = os.path.join(root, "SD")
        os.makedirs(self.base)
        self.set_card({"device": "anbernic-rg-34xxsp", "layout": "knulli"})
        touch(os.path.join(self.base, "roms", "gba", "Game.zip"))
        self.out, self.err = io.StringIO(), io.StringIO()
        self.redirect = contextlib.redirect_stdout
        self.redirect_err = contextlib.redirect_stderr

    def set_card(self, entry):
        with open(os.path.join(self.data, "cards.json"), "w") as f:
            self.json.dump({"SD": entry} if entry is not None else {}, f)

    def layout(self):
        with open(os.path.join(self.data, "cards.json")) as f:
            return self.json.load(f)["SD"].get("layout")

    def test_both_commands_list_the_media_by_folder(self):
        for f in ("gba/gamelist.xml", "gba/images/a.png", "psx/gamelist.xml"):
            touch(os.path.join(self.base, "roms", f))
        listed = " (deleted)\n  roms/gba: gamelist.xml, images\n  roms/psx: gamelist.xml\n"
        self.assertEqual(self.run_cmd(dry_run=True, yes=False), 0)
        self.assertIn("Old knulli media" + listed, self.out.getvalue())
        self.set_card({"device": "anbernic-rg-34xxsp", "layout": "nextui"})
        self.assertEqual(self.run_clean(), 0)
        self.assertIn("SD (nextui): media from other layouts" + listed, self.out.getvalue())
        self.assertIn("deleted media in 2 folders", self.out.getvalue())

    def run_cmd(self, layout="nextui", dry_run=False, yes=True, terminal=False):
        args = self.argparse.Namespace(card=self.base, layout=layout, dry_run=dry_run, yes=yes)
        with mock.patch("sync_roms.ui.has_terminal", return_value=terminal), self.redirect(self.out), self.redirect_err(self.err):
            try:
                return convert.convert_command(args)
            except SystemExit as e:
                return e.code

    def moved(self):
        return os.path.exists(os.path.join(self.base, "Roms", "Game Boy Advance (GBA)", "Game.zip"))

    def test_dry_run_moves_nothing_and_keeps_layout(self):
        self.assertEqual(self.run_cmd(dry_run=True, yes=False), 0)
        self.assertFalse(self.moved())
        self.assertTrue(os.path.exists(os.path.join(self.base, "roms", "gba", "Game.zip")))
        self.assertEqual(self.layout(), "knulli")
        self.assertIn("gba: 1 to move", self.out.getvalue())

    def test_convert_moves_files_and_saves_layout(self):
        self.assertEqual(self.run_cmd(), 0)
        self.assertTrue(self.moved())
        self.assertFalse(os.path.exists(os.path.join(self.base, "roms", "gba", "Game.zip")))
        self.assertEqual(self.layout(), "nextui")

    def convert_with_clock(self, out, step):
        """Convert with a gamelist to delete, each clock reading step seconds after the last, printing to out."""
        import itertools
        touch(os.path.join(self.base, "roms", "gba", "gamelist.xml"))
        self.out = out
        with mock.patch.object(convert.time, "monotonic", side_effect=itertools.count(0, step)), \
                mock.patch("shutil.get_terminal_size", return_value=os.terminal_size((80, 24))):
            self.assertEqual(self.run_cmd(), 0)
        self.assertTrue(self.moved())
        return out.getvalue()

    def test_convert_draws_a_progress_bar_on_a_terminal(self):
        import io

        class Tty(io.StringIO):
            def isatty(self):
                return True
        out = self.convert_with_clock(Tty(), convert.ui.POLL)
        self.assertIn("1/2 files done   50%", out)
        self.assertNotIn("files done", out.split("\r\033[J")[-1])  # cleared before the last line

    def test_convert_prints_plain_progress_off_a_terminal(self):
        import io
        out = self.convert_with_clock(io.StringIO(), convert.ui.PLAIN_INTERVAL)
        self.assertIn("progress: 1/2 files done, 50%", out)
        self.assertNotIn("\033", out)

    def test_convert_drops_the_pico8_record(self):
        self.set_card({"device": "anbernic-rg-34xxsp", "layout": "knulli", "pico8": "pico-8_0.2.7_raspi.zip"})
        self.assertEqual(self.run_cmd(dry_run=True, yes=False), 0)
        with open(os.path.join(self.data, "cards.json")) as f:
            self.assertIn("pico8", self.json.load(f)["SD"])
        self.assertEqual(self.run_cmd(), 0)
        with open(os.path.join(self.data, "cards.json")) as f:
            self.assertEqual(self.json.load(f)["SD"], {"device": "anbernic-rg-34xxsp", "layout": "nextui"})

    def test_convert_deletes_old_media(self):
        touch(os.path.join(self.base, "roms", "gba", "gamelist.xml"))
        touch(os.path.join(self.base, "roms", "gba", "images", "Game-image.png"))
        touch(os.path.join(self.base, "roms", "psx", "gamelist.xml"))
        self.assertEqual(self.run_cmd(dry_run=True, yes=False), 0)
        self.assertTrue(os.path.exists(os.path.join(self.base, "roms", "gba", "images")))
        self.assertEqual(self.run_cmd(), 0)
        for rel in (("gba", "gamelist.xml"), ("gba", "images"), ("psx", "gamelist.xml"), ("psx",)):
            self.assertFalse(os.path.exists(os.path.join(self.base, "roms", *rel)), rel)
        self.assertTrue(self.moved())

    def run_clean(self, dry_run=False):
        args = self.argparse.Namespace(card=self.base, dry_run=dry_run, yes=True)
        with mock.patch("sync_roms.ui.has_terminal", return_value=False), self.redirect(self.out), self.redirect_err(self.err):
            return convert.clean_command(args)

    def test_clean_deletes_other_layouts_media_only(self):
        self.set_card({"device": "anbernic-rg-34xxsp", "layout": "nextui"})
        touch(os.path.join(self.base, "Roms", "Game Boy Advance (GBA)", "Game.zip"))
        touch(os.path.join(self.base, "Roms", "Game Boy Advance (GBA)", ".media", "Game.png"))
        for f in ("gamelist.xml", "images/a.png", "videos/a.mp4"):
            touch(os.path.join(self.base, "roms", "gb", f))
        self.assertEqual(self.run_clean(dry_run=True), 0)
        self.assertTrue(os.path.exists(os.path.join(self.base, "roms", "gb", "images")))
        self.assertEqual(self.run_clean(), 0)
        self.assertFalse(os.path.exists(os.path.join(self.base, "roms", "gb")))
        self.assertTrue(os.path.exists(os.path.join(self.base, "Roms", "Game Boy Advance (GBA)", ".media", "Game.png")))
        self.assertTrue(self.moved())

    def test_save_follows_its_rom(self):
        touch(os.path.join(self.base, "saves", "gba", "Game.srm"))
        self.assertEqual(self.run_cmd(), 0)
        self.assertTrue(os.path.exists(os.path.join(self.base, "Saves", "GBA", "Game.zip.sav")))

    def test_to_muos_leaves_retroarch_saves_and_says_so(self):
        save = os.path.join(self.base, "saves", "gba", "Game.srm")
        touch(save)
        self.assertEqual(self.run_cmd(layout="muos"), 0)
        self.assertTrue(os.path.exists(save))
        self.assertIn("ROMS", os.listdir(self.base))
        self.assertEqual(self.layout(), "muos")
        self.assertIn(f"{os.path.join('saves', 'gba', 'Game.srm')} ", self.out.getvalue())
        self.assertIn(convert.PICKLES_NOTE, self.out.getvalue())

    def test_from_muos_leaves_pickles_saves_and_says_so(self):
        import shutil
        shutil.rmtree(os.path.join(self.base, "roms"))
        self.set_card({"device": "anbernic-rg-34xxsp", "layout": "muos"})
        touch(os.path.join(self.base, "ROMS", "gba", "Game.zip"))
        save = os.path.join(self.base, "MUOS", "pickles", "sram", "mGBA", "gba", "Game.srm")
        touch(save)
        self.assertEqual(self.run_cmd(layout="knulli"), 0)
        self.assertTrue(os.path.exists(save))
        self.assertIn("roms", os.listdir(self.base))
        self.assertEqual(self.layout(), "knulli")
        self.assertIn(f"{os.path.relpath(save, self.base)} ", self.out.getvalue())
        self.assertIn(convert.PICKLES_NOTE, self.out.getvalue())

    def test_unsupported_layout_fails(self):
        self.assertEqual(self.run_cmd(layout="windows-pc-nope"), 2)
        self.assertEqual(self.run_cmd(layout="onion"), 2)
        self.assertFalse(self.moved())
        self.assertEqual(self.layout(), "knulli")

    def test_unsaved_card_fails(self):
        self.set_card({})
        self.assertEqual(self.run_cmd(), 2)
        self.assertIn("cards set", self.err.getvalue())
        self.assertFalse(self.moved())

    def test_card_checks_come_in_order_for_both_commands(self):
        """An unknown card is reported before its unusable layout, and that before a missing folder."""
        os.rename(self.base, self.base + "-gone")
        checks = ((None, "No card named 'SD'"), ({}, "'SD' has no usable layout"),
                  ({"device": "anbernic-rg-34xxsp", "layout": "knulli"}, f"No folder {self.base}"))
        for command in (convert.convert_command, convert.clean_command):
            for i, (entry, said) in enumerate(checks):
                self.set_card(entry)
                self.err.truncate(0)
                self.err.seek(0)
                args = self.argparse.Namespace(card=self.base, layout="nextui", dry_run=False, yes=True)
                with self.redirect_err(self.err), self.assertRaises(SystemExit) as caught:
                    command(args)
                self.assertEqual(caught.exception.code, 2)
                self.assertIn(said, self.err.getvalue())
                for _, later in checks[i + 1:]:
                    self.assertNotIn(later, self.err.getvalue())

    def test_card_name_resolves_to_its_mounted_folder(self):
        with open(os.path.join(self.data, "cards.json"), "w") as f:
            self.json.dump({"NOSUCHCARD7": {"device": "anbernic-rg-34xxsp", "layout": "knulli"}}, f)
        for command in (convert.convert_command, convert.clean_command):
            self.err.truncate(0)
            self.err.seek(0)
            args = self.argparse.Namespace(card="NOSUCHCARD7", layout="nextui", dry_run=False, yes=True)
            with self.redirect_err(self.err), self.assertRaises(SystemExit) as caught, \
                    mock.patch("sync_roms.store.sys.platform", "darwin"):  # the /Volumes lookup is macOS's
                command(args)
            self.assertEqual(caught.exception.code, 2)
            folder = os.path.join("/Volumes", "NOSUCHCARD7")
            self.assertIn(f"No folder {folder}: give the card's mounted folder, e.g. `{folder}`", self.err.getvalue())

    def test_conflicts_reported_and_layout_still_saved(self):
        touch(os.path.join(self.base, "Roms", "Game Boy Advance (GBA)", "Game.zip"), b"other")
        self.assertEqual(self.run_cmd(), 0)
        self.assertIn("already exists", self.out.getvalue() + self.err.getvalue())
        self.assertTrue(os.path.exists(os.path.join(self.base, "roms", "gba", "Game.zip")))
        self.assertEqual(self.layout(), "nextui")

    def test_rerun_is_noop(self):
        self.run_cmd()
        self.out.truncate(0)
        self.out.seek(0)
        self.assertEqual(self.run_cmd(layout="nextui"), 0)
        self.assertIn("Nothing to move", self.out.getvalue())

    def test_failed_move_keeps_layout_and_exits_3(self):
        real = os.rename
        def rename(src, dst):
            if src.endswith("Game.zip"):
                raise OSError("boom")
            return real(src, dst)
        with mock.patch("os.rename", rename):
            self.assertEqual(self.run_cmd(), 3)
        self.assertEqual(self.layout(), "knulli")
        self.assertIn("run cards layout again", self.err.getvalue())

    def decline(self, command):
        with mock.patch("sync_roms.ui.has_terminal", return_value=True), mock.patch("sync_roms.ui.confirm", return_value=False), \
                self.redirect(self.out), self.redirect_err(self.err):
            return command()

    def test_declining_the_convert_keeps_everything_and_exits_0(self):
        args = self.argparse.Namespace(card=self.base, layout="nextui", dry_run=False, yes=False)
        self.assertEqual(self.decline(lambda: convert.convert_command(args)), 0)
        self.assertIn("Kept", self.out.getvalue())
        self.assertFalse(self.moved())
        self.assertEqual(self.layout(), "knulli")

    def test_declining_the_clean_keeps_the_media_and_exits_0(self):
        self.set_card({"device": "anbernic-rg-34xxsp", "layout": "nextui"})
        touch(os.path.join(self.base, "roms", "gb", "images", "a.png"))
        args = self.argparse.Namespace(card=self.base, dry_run=False, yes=False)
        self.assertEqual(self.decline(lambda: convert.clean_command(args)), 0)
        self.assertIn("Kept", self.out.getvalue())
        self.assertTrue(os.path.exists(os.path.join(self.base, "roms", "gb", "images", "a.png")))

    def test_no_yes_and_no_terminal_fails(self):
        self.assertEqual(self.run_cmd(yes=False), 2)
        self.assertFalse(self.moved())


if __name__ == "__main__":
    unittest.main()
