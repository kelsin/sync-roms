import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402,F401  (imports isolate first)
from sync_roms import saves_emulators  # noqa: E402
from sync_roms.saves_emulators import armsx2, azahar, dolphin, duckstation, m64plus, ppsspp, watermelonds  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "emulator-saves", "dolphin", "8P-GFZE-f_zero.dat.gci")
GCI = "8P-GFZE-f_zero.dat.gci"
FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "emulator-saves")
SFO = os.path.join(FIXTURES, "ppsspp", "PARAM.SFO")
ICON_SYS = os.path.join(FIXTURES, "armsx2", "icon.sys")


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def put(self, rel, data=b"x"):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path


class DolphinTests(Base):
    def test_dolphin_scan_fixture(self):
        shutil.copy(FIXTURE, self.put(f"GC/USA/Card A/{GCI}"))
        found = dolphin.scan(self.root)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].emulator, "dolphin")
        self.assertEqual(found[0].systems, ("gc",))
        self.assertEqual(found[0].ids, ("GFZE",))
        self.assertEqual(found[0].title, "F-ZERO GX")
        self.assertEqual(found[0].files, [(f"GC/USA/Card A/{GCI}", "save")])

    def test_dolphin_ignores_sram_and_states(self):
        self.put("GC/SRAM.raw")
        self.put("StateSaves/GFZE01.s01")
        self.assertEqual(dolphin.scan(self.root), [])

    def test_dolphin_place_region(self):
        self.assertEqual(dolphin.place(f"GC/EUR/Card A/{GCI}", ("GFZE",), self.root), f"GC/USA/Card A/{GCI}")
        self.assertEqual(dolphin.place(f"GC/USA/Card B/{GCI}", ("GFZP",), self.root), f"GC/EUR/Card B/{GCI}")
        self.assertEqual(dolphin.place(f"GC/USA/Card A/{GCI}", ("GFZJ",), self.root), f"GC/JAP/Card A/{GCI}")
        self.assertEqual(dolphin.place(f"GC/EUR/Card A/{GCI}", ("GFZD",), self.root), f"GC/EUR/Card A/{GCI}")
        self.assertEqual(dolphin.place(f"GC/EUR/Card A/{GCI}", ("",), self.root), f"GC/EUR/Card A/{GCI}")
        self.assertEqual(dolphin.place(f"GC/EUR/Card A/{GCI}", (), self.root), f"GC/EUR/Card A/{GCI}")


class WatermelonDSTests(Base):
    def test_watermelonds_scan(self):
        for name in ("Puyo.sav", "Puyo.ml0", "Puyo.ml3"):
            self.put(name)
        found = watermelonds.scan(self.root)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].stem, "Puyo")
        self.assertEqual(found[0].ids, ())
        self.assertEqual(found[0].systems, ("nds",))
        self.assertEqual(sorted(found[0].files),
                         [("Puyo.ml0", "state"), ("Puyo.ml3", "state"), ("Puyo.sav", "save")])

    def test_watermelonds_place_unchanged(self):
        self.assertEqual(watermelonds.place("Puyo.sav", (), self.root), "Puyo.sav")


class DuckStationTests(Base):
    def test_title_card_two_slots(self):
        self.put("memcards/Final Fantasy VII_1.mcd")
        self.put("memcards/Final Fantasy VII_2.mcd")
        found = duckstation.scan(self.root)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].systems, ("psx",))
        self.assertEqual(found[0].ids, ())
        self.assertEqual(found[0].title, "Final Fantasy VII")
        self.assertEqual(found[0].stem, "Final Fantasy VII")
        self.assertEqual(found[0].files, [("memcards/Final Fantasy VII_1.mcd", "save"),
                                          ("memcards/Final Fantasy VII_2.mcd", "save")])

    def test_serial_card(self):
        self.put("memcards/SCUS-94163_1.mcd")
        found = duckstation.scan(self.root)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].ids, ("SCUS94163",))
        self.assertIsNone(found[0].title)
        self.assertIsNone(found[0].stem)

    def test_name_with_underscore_digit(self):
        self.put("memcards/Game_2_1.mcd")
        self.assertEqual(duckstation.scan(self.root)[0].stem, "Game_2")

    def test_shared_and_global_skipped(self):
        self.put("memcards/shared_card_1.mcd")
        self.put("savestates/savestate_3.sav")
        self.assertEqual(duckstation.scan(self.root), [])

    def test_states_grouped_by_serial(self):
        self.put("savestates/SCUS-94163_1.sav")
        self.put("savestates/SCUS-94163_resume.sav")
        found = duckstation.scan(self.root)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].ids, ("SCUS94163",))
        self.assertEqual(found[0].files, [("savestates/SCUS-94163_1.sav", "state"),
                                          ("savestates/SCUS-94163_resume.sav", "state")])

    def test_root_and_registry(self):
        self.assertEqual(duckstation.root("V"), "/storage/emulated/0/Android/data/com.github.stenzek.duckstation/files")
        self.assertIs(saves_emulators.EMULATORS["duckstation"], duckstation)

    def test_place_keeps_rel(self):
        self.assertEqual(duckstation.place("memcards/SCUS-94163_1.mcd", ("SCUS94163",), self.root),
                         "memcards/SCUS-94163_1.mcd")


class M64PlusTests(Base):
    MD5 = "57A9719AD547C516342E1A15D5C28C3D"
    GAME = f"GameData/THE LEGEND OF ZELDA (U) {MD5}"

    def test_scan_nova_layout(self):
        sra = "Legend of Zelda, The - Ocarina of Time (U) (V1.2) [!].sra"
        self.put(f"{self.GAME}/SramData/{sra}")
        for stamp in ("2026-12-16-16-17-24", "2026-12-16-16-24-33"):
            self.put(f"{self.GAME}/AutoSaves/{stamp}.v2.sav")
            self.put(f"{self.GAME}/AutoSaves/{stamp}.v2.sav.complete")
        os.makedirs(os.path.join(self.root, *self.GAME.split("/"), "SlotSaves"))
        os.makedirs(os.path.join(self.root, *self.GAME.split("/"), "UserSaves"))
        self.put(f"{self.GAME}/CoreConfig/mupen64plus.cfg")
        found = m64plus.scan(self.root)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].emulator, "m64plus")
        self.assertEqual(found[0].systems, ("n64",))
        self.assertEqual(found[0].ids, (self.MD5,))
        self.assertEqual(found[0].title, "Legend of Zelda, The - Ocarina of Time (U) (V1.2) [!]")
        self.assertIsNone(found[0].stem)
        self.assertEqual(found[0].files, [
            (f"{self.GAME}/SramData/{sra}", "save"),
            (f"{self.GAME}/AutoSaves/2026-12-16-16-24-33.v2.sav", "state"),
            (f"{self.GAME}/AutoSaves/2026-12-16-16-24-33.v2.sav.complete", "state")])

    def test_slot_saves_and_user_saves(self):
        self.put(f"{self.GAME}/UserSaves/b.sra")
        self.put(f"{self.GAME}/SlotSaves/x.st0")
        found = m64plus.scan(self.root)
        self.assertEqual(found[0].title, "b")
        self.assertEqual(found[0].files, [(f"{self.GAME}/UserSaves/b.sra", "save"),
                                          (f"{self.GAME}/SlotSaves/x.st0", "state")])

    def test_states_only_title_from_header(self):
        self.put(f"{self.GAME}/SlotSaves/x.st0")
        found = m64plus.scan(self.root)
        self.assertEqual(found[0].title, "THE LEGEND OF ZELDA")
        self.assertEqual(found[0].files, [(f"{self.GAME}/SlotSaves/x.st0", "state")])

    def test_md5_only_folder(self):
        self.put(f"GameData/{self.MD5}/SramData/a.sra")
        found = m64plus.scan(self.root)
        self.assertEqual(found[0].title, "a")
        self.assertEqual(found[0].ids, (self.MD5,))
        shutil.rmtree(os.path.join(self.root, "GameData"))
        self.put(f"GameData/{self.MD5}/SlotSaves/x.st0")
        self.assertIsNone(m64plus.scan(self.root)[0].title)

    def test_nothing_to_stash(self):
        self.put(f"{self.GAME}/CoreConfig/mupen64plus.cfg")
        self.assertEqual(m64plus.scan(self.root), [])

    def test_root_and_registry(self):
        self.assertEqual(m64plus.root("ABCD-1234"), "/storage/ABCD-1234/N64")
        self.assertIs(saves_emulators.EMULATORS["m64plus"], m64plus)
        rel = f"{self.GAME}/SramData/a.sra"
        self.assertEqual(m64plus.place(rel, (self.MD5,), self.root), rel)


class PPSSPPTests(Base):
    def test_parse_sfo_fixture(self):
        with open(SFO, "rb") as f:
            sfo = ppsspp.parse_sfo(f.read())
        self.assertEqual(sfo["TITLE"], "WipEout\u00ae Pulse")
        self.assertEqual(sfo["SAVEDATA_DIRECTORY"], "UCES00465P0000")

    def test_ppsspp_scan(self):
        shutil.copy(SFO, self.put("SAVEDATA/UCES00465P0000/PARAM.SFO"))
        self.put("SAVEDATA/UCES00465P0000/PROFILE.BIN")
        self.put("PPSSPP_STATE/UCUS98712_1.00_0.ppst")
        self.put("PPSSPP_STATE/UCUS98712_1.00_0.jpg")
        found = {f.ids: f for f in ppsspp.scan(self.root)}
        self.assertEqual(len(found), 2)
        save = found[("UCES00465",)]
        self.assertEqual(save.title, "WipEout\u00ae Pulse")
        self.assertEqual(save.systems, ("psp",))
        self.assertEqual(sorted(save.files), [("SAVEDATA/UCES00465P0000/PARAM.SFO", "save"),
                                              ("SAVEDATA/UCES00465P0000/PROFILE.BIN", "save")])
        state = found[("UCUS98712",)]
        self.assertEqual(sorted(state.files), [("PPSSPP_STATE/UCUS98712_1.00_0.jpg", "state"),
                                               ("PPSSPP_STATE/UCUS98712_1.00_0.ppst", "state")])

    def test_parse_sfo_malformed_raises_value_error(self):
        with open(SFO, "rb") as f:
            sfo = f.read()
        for data in (b"", b"nope", b"\0PSF", sfo[:24], sfo[:40]):
            with self.subTest(size=len(data)), self.assertRaisesRegex(ValueError, "PARAM.SFO"):
                ppsspp.parse_sfo(data)
        for n in range(len(sfo)):  # any cut: a ValueError or the pairs it holds, never another error
            try:
                ppsspp.parse_sfo(sfo[:n])
            except ValueError:
                pass

    def test_ppsspp_empty_save_folder_is_no_save(self):
        os.makedirs(os.path.join(self.root, "SAVEDATA", "UCES00465P0000"))
        self.assertEqual(ppsspp.scan(self.root), [])

    def test_ppsspp_place_unchanged(self):
        self.assertEqual(ppsspp.place("SAVEDATA/X/PARAM.SFO", ("UCES00465",), self.root), "SAVEDATA/X/PARAM.SFO")


class ARMSX2Tests(Base):
    def test_armsx2_scan(self):
        self.put("memcards/mcd001.ps2/_pcsx2_superblock")
        shutil.copy(ICON_SYS, self.put("memcards/mcd001.ps2/BASCUS-97258freqs/icon.sys"))
        self.put("sstates/SCUS-97258 (2F7B4DB8).00.p2s")
        found = armsx2.scan(self.root)
        self.assertEqual(len(found), 2)
        for f in found:
            self.assertEqual(f.ids, ("SCUS97258",))
            self.assertEqual(f.systems, ("ps2",))
        save = next(f for f in found if f.files[0][1] == "save")
        self.assertEqual(save.title, "Amplitude Data")
        self.assertEqual(save.files, [("memcards/mcd001.ps2/BASCUS-97258freqs/icon.sys", "save")])
        state = next(f for f in found if f.files[0][1] == "state")
        self.assertEqual(state.files, [("sstates/SCUS-97258 (2F7B4DB8).00.p2s", "state")])

    def test_armsx2_skips_folders_not_named_as_saves(self):
        self.put("memcards/mcd001.ps2/notasave/icon.sys")
        self.put("memcards/mcd001.ps2/BXSCUS/icon.sys")
        self.assertEqual(armsx2.scan(self.root), [])

    def test_armsx2_skips_file_cards(self):
        self.put("memcards/mcd001.ps2")
        self.put("memcards/mcd002.ps2")
        self.assertEqual(armsx2.scan(self.root), [])


class AzaharTests(Base):
    def test_azahar_scan_and_place(self):
        a, b = "0" * 32, "1" * 32
        rel = f"sdmc/Nintendo 3DS/{a}/{b}/title/00040000/0f700100/data/00000001/monado01"
        self.put(rel)
        self.put(f"sdmc/Nintendo 3DS/{a}/{b}/title/00040000/0f700100/data/00000001.metadata")
        self.put("states/000400000F700100.01.cst")
        found = azahar.scan(self.root)
        self.assertEqual(len(found), 2)
        self.assertTrue(all(f.ids == ("000400000F700100",) for f in found))
        self.assertEqual(sorted(k for f in found for _, k in f.files), ["save", "save", "state"])
        target = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, target)
        os.makedirs(os.path.join(target, "sdmc", "Nintendo 3DS", "A" * 32, "B" * 32))
        self.assertEqual(azahar.place(rel, ("000400000F700100",), target),
                         f"sdmc/Nintendo 3DS/{'A' * 32}/{'B' * 32}/title/00040000/0f700100/data/00000001/monado01")
        self.assertEqual(azahar.place("states/000400000F700100.01.cst", (), target), "states/000400000F700100.01.cst")
        empty = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, empty)
        self.assertEqual(azahar.place(rel, (), empty), rel)


class RegistryTests(unittest.TestCase):
    def test_registry_order(self):
        self.assertEqual(list(saves_emulators.EMULATORS), ["dolphin", "ppsspp", "armsx2", "azahar", "watermelonds", "duckstation", "m64plus"])

    def test_registry_ids_unique(self):
        self.assertEqual(list(saves_emulators.EMULATORS), [m.ID for m in saves_emulators.EMULATORS.values()])
        self.assertEqual(len({m.PACKAGE for m in saves_emulators.EMULATORS.values()}), len(saves_emulators.EMULATORS))

    def test_every_module_has_interface(self):
        for module in saves_emulators.EMULATORS.values():
            for name in ("ID", "NAME", "PACKAGE", "SYSTEMS", "PULL", "root", "scan", "place"):
                self.assertTrue(hasattr(module, name), f"{module.__name__}.{name}")
            self.assertTrue(module.root("abcd-1234").startswith("/storage/"))


if __name__ == "__main__":
    unittest.main()
