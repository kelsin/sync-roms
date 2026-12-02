import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402,F401  (imports isolate first)
from sync_roms import saves_emulators  # noqa: E402
from sync_roms.saves_emulators import dolphin, watermelonds  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "emulator-saves", "dolphin", "8P-GFZE-f_zero.dat.gci")
GCI = "8P-GFZE-f_zero.dat.gci"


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


class WatermelonDSTests(Base):
    def test_watermelonds_scan(self):
        for name in ("Puyo.sav", "Puyo.ml0", "Puyo.ml3"):
            self.put(f"NDS/{name}")
        found = watermelonds.scan(self.root)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].stem, "Puyo")
        self.assertEqual(found[0].ids, ())
        self.assertEqual(found[0].systems, ("nds",))
        self.assertEqual(sorted(found[0].files),
                         [("NDS/Puyo.ml0", "state"), ("NDS/Puyo.ml3", "state"), ("NDS/Puyo.sav", "save")])

    def test_watermelonds_place_unchanged(self):
        self.assertEqual(watermelonds.place("NDS/Puyo.sav", (), self.root), "NDS/Puyo.sav")


class RegistryTests(unittest.TestCase):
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
