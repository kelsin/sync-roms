import contextlib
import io
import os
import sys
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import inventory, pico8, store  # noqa: E402

NO_EXEC_BITS = sys.platform == "win32"  # Windows files have no execute bits to check

NEW = "pico-8_0.2.10_raspi.zip"
OLD = "pico-8_0.2.9_raspi.zip"


def zip_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in ("pico8_dyn", "pico8.dat", "pico8_64"):
            z.writestr(f"pico-8/{name}", name.encode())
    return buf.getvalue()


class Remind(unittest.TestCase):
    def test_remind_knulli_only(self):
        for layout, shown in (("knulli", True), ("spruce", False)):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                pico8.remind(layout, ["/x/roms/pico8/pico-8_0.2.6b_raspi.zip"])
                pico8.remind(layout, [])
            self.assertEqual("Install Pico-8" in out.getvalue(), shown)
            if shown:
                self.assertIn("pico-8_0.2.6b_raspi.zip", out.getvalue())


class Pico8(helpers.CardDir):
    FIELD = "pico8"
    card_path = helpers.CardDir.cp

    def run_setup(self, layout, dry_run=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            failures = pico8.run("c", layout, self.card, dry_run)
        self.assertEqual(failures, 0)
        return out.getvalue()

    def test_newest_zip_natural_sort(self):
        for v in ("0.2.7", "0.2.10", "0.2.9"):
            self.put(f"os/pico8/pico-8_{v}_raspi.zip")
        self.put("os/pico8/pico-8_0.2.11_windows.zip")
        listing = inventory.files("os/pico8/", sizes=False)
        self.assertEqual(inventory.newest(listing, "os/pico8/", pico8.PATTERN), "os/pico8/pico-8_0.2.10_raspi.zip")

    def test_newest_zip_letter_revision_is_above_the_plain_version(self):
        listing = {f"os/pico8/pico-8_{v}_raspi.zip": 1 for v in ("0.2.6", "0.2.6b", "0.2.5g")}
        self.assertEqual(inventory.newest(listing, "os/pico8/", pico8.PATTERN), "os/pico8/pico-8_0.2.6b_raspi.zip")

    def test_no_zip_does_nothing(self):
        self.assertEqual(pico8.run("c", "knulli", self.card, False), 0)
        self.assertEqual(os.listdir(self.card), [])
        self.assertEqual(store.load_cards(), {})

    def test_knulli_copies_zip_and_records(self):
        self.put(f"os/pico8/{NEW}")
        self.run_setup("knulli")
        self.assertTrue(os.path.isfile(self.card_path("roms", "pico8", NEW)))
        self.assertEqual(self.recorded(), NEW)

    def test_recorded_name_skips_copy(self):
        self.put(f"os/pico8/{NEW}")
        store.update_card("c", pico8=NEW)
        self.run_setup("knulli")
        self.assertFalse(os.path.exists(self.card_path("roms", "pico8", NEW)))

    def test_layout_change_puts_the_zip_where_the_new_layout_looks(self):
        self.put(f"os/pico8/{NEW}")
        store.save_card("c", None, "esde")
        self.run_setup("esde")
        self.assertEqual(self.recorded(), NEW)
        store.save_card("c", None, "knulli")
        self.assertIsNone(self.recorded())
        self.run_setup("knulli")
        self.assertTrue(os.path.isfile(self.card_path("roms", "pico8", NEW)))
        self.assertEqual(self.recorded(), NEW)

    def test_device_change_and_same_layout_keep_the_record(self):
        store.update_card("c", device="full", layout="knulli", pico8=NEW)
        store.save_card("c", {"id": "x"}, "knulli")
        self.assertEqual(store.load_cards()["c"], {"device": "x", "layout": "knulli", "pico8": NEW})
        store.update_card("c", device="y")
        self.assertEqual(self.recorded(), NEW)

    def test_newer_zip_replaces_old(self):
        self.put(f"os/pico8/{NEW}")
        old = self.card_path("roms", "pico8", OLD)
        os.makedirs(os.path.dirname(old))
        open(old, "wb").close()
        store.update_card("c", pico8=OLD)
        self.run_setup("knulli")
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.isfile(self.card_path("roms", "pico8", NEW)))
        self.assertEqual(self.recorded(), NEW)

    def test_muos_extracts_the_64_bit_binary_into_bios_pico8(self):
        self.put(f"os/pico8/{NEW}", zip_bytes())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.run_setup("muos")
        folder = self.card_path("MUOS", "bios", "pico8")
        self.assertEqual(sorted(os.listdir(folder)), ["pico8.dat", "pico8_64"])
        self.assertTrue(NO_EXEC_BITS or os.stat(os.path.join(folder, "pico8_64")).st_mode & 0o111)
        self.assertEqual(self.recorded(), NEW)
        self.assertEqual(err.getvalue(), "")

    def test_onion_extracts_two_files(self):
        self.put(f"os/pico8/{NEW}", zip_bytes())
        self.run_setup("onion")
        folder = self.card_path("RApp", "PICO-8", "bin")
        self.assertEqual(sorted(os.listdir(folder)), ["pico8.dat", "pico8_dyn"])
        self.assertTrue(NO_EXEC_BITS or os.stat(os.path.join(folder, "pico8_dyn")).st_mode & 0o111)
        self.assertEqual(self.recorded(), NEW)

    def test_wrote_lists_what_was_put_on_the_card(self):
        self.put(f"os/pico8/{NEW}", zip_bytes())
        wrote = []
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pico8.run("c", "onion", self.card, False, wrote), 0)
            self.assertEqual(wrote, [self.card_path("RApp", "PICO-8", "bin")])
            wrote.clear()
            self.assertEqual(pico8.run("c", "onion", self.card, False, wrote), 0)
        self.assertEqual(wrote, [])

    def test_allium_extracts_two_files(self):
        self.put(f"os/pico8/{NEW}", zip_bytes())
        self.run_setup("allium")
        self.assertEqual(sorted(os.listdir(self.card_path("Apps", "pico.pak", "bin"))), ["pico8.dat", "pico8_dyn"])

    def test_spruce_extracts_into_bios_with_the_64_bit_binary(self):
        self.put(f"os/pico8/{NEW}", zip_bytes())
        self.run_setup("spruce")
        folder = self.card_path("BIOS")
        self.assertEqual(sorted(os.listdir(folder)), ["pico8.dat", "pico8_64", "pico8_dyn"])
        self.assertTrue(NO_EXEC_BITS or os.stat(os.path.join(folder, "pico8_64")).st_mode & 0o111)

    def test_rocknix_extracts_into_pico_8_with_the_64_bit_binary(self):
        self.put(f"os/pico8/{NEW}", zip_bytes())
        self.run_setup("rocknix")
        folder = self.card_path("roms", "pico-8")
        self.assertEqual(sorted(os.listdir(folder)), ["pico8.dat", "pico8_64", "pico8_dyn"])
        self.assertTrue(NO_EXEC_BITS or os.stat(os.path.join(folder, "pico8_64")).st_mode & 0o111)

    def test_onion_reextracts_missing_file(self):
        self.put(f"os/pico8/{NEW}", zip_bytes())
        self.run_setup("onion")
        dat = self.card_path("RApp", "PICO-8", "bin", "pico8.dat")
        os.remove(dat)
        self.run_setup("onion")
        self.assertTrue(os.path.isfile(dat))

    def test_emudeck_gets_nothing(self):
        self.put(f"os/pico8/{NEW}")
        self.run_setup("emudeck")
        self.assertEqual(os.listdir(self.card), [])
        self.assertIsNone(self.recorded())

    def test_dry_run_writes_nothing(self):
        self.put(f"os/pico8/{NEW}")
        out = self.run_setup("knulli", dry_run=True)
        self.assertIn(os.path.join("roms", "pico8", NEW), out)
        self.assertEqual(os.listdir(self.card), [])
        self.assertIsNone(self.recorded())

    def test_keep_in(self):
        dest = os.path.join(self.card, "roms", "pico8")
        os.makedirs(dest)
        for name in ("Splore.png", "~Run PICO-8 with Splore.png", NEW, "game.p8.png"):
            open(os.path.join(dest, name), "wb").close()
        store.update_card("c", pico8=NEW)
        self.assertEqual(pico8.keep_in(dest, "c"), {"Splore.png", "~Run PICO-8 with Splore.png", NEW})

    def test_rocknix_runtime_files_are_kept_in_the_rom_folder(self):
        from sync_roms import downloads
        self.put(f"os/pico8/{NEW}", zip_bytes())
        self.run_setup("rocknix")
        dest = self.card_path("roms", "pico-8")
        open(os.path.join(dest, "game.p8.png"), "wb").close()
        keep = pico8.keep_in(dest, "c", "rocknix")
        self.assertEqual(downloads.find_extras(dest, [], keep=keep), [os.path.join(dest, "game.p8.png")])
        self.assertNotIn("pico8_64", pico8.keep_in(dest, "c", "onion"))

    def test_rocknix_zip_without_the_64_bit_binary_warns(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name in ("pico8_dyn", "pico8.dat"):
                z.writestr(f"pico-8/{name}", name)
        self.put(f"os/pico8/{NEW}", buf.getvalue())
        with mock.patch.object(pico8.ui, "warn") as warn:
            self.assertEqual(pico8.run("c", "rocknix", self.card, False), 1)
        self.assertIn("Couldn't put PICO-8", warn.call_args[0][0])
        self.assertIsNone(self.recorded())


if __name__ == "__main__":
    unittest.main()
