import contextlib
import io
import os
import shutil
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import inventory, runtime, s3, spruce_screensaver, store  # noqa: E402

HD = {"id": "hd", "resolution": "1280x720"}
VGA = {"id": "vga", "resolution": "640x480"}


class Pick(unittest.TestCase):
    def test_pick(self):
        sizes = {(640, 480): "a", (1280, 720): "b", (752, 560): "c"}
        self.assertEqual(spruce_screensaver.pick(sizes, (1280, 720)), "b")
        self.assertEqual(spruce_screensaver.pick(sizes, (750, 560)), "c")  # the Mini Flip renders at 752x560
        mixed = {(640, 480): "vga", (960, 720): "4:3", (1024, 768): "xga", (1280, 720): "hd", (854, 480): "wide"}
        self.assertEqual(spruce_screensaver.pick(mixed, (640, 480)), "vga")
        del mixed[(640, 480)]
        self.assertEqual(spruce_screensaver.pick(mixed, (640, 480)), "4:3")  # aspect first, then pixel count
        self.assertIsNone(spruce_screensaver.pick({}, (640, 480)))


class Write(helpers.CardDir):
    FIELD = "spruce_screensavers"

    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        store.update_card("c", layout="spruce")
        self.theme = self.cp("Themes", "Zelda")
        os.makedirs(self.theme)
        self.target = os.path.join(self.theme, "screensaver.png")

    def sized(self, size, data):
        self.put(f"{runtime.SPRUCE_THEMES_PREFIX}Zelda/screensaver-{size}.png", data)
        inventory.reset()

    def rm_sized(self):
        for size in ("640x480", "1280x720"):
            os.remove(os.path.join(self.root, f"{runtime.SPRUCE_THEMES_PREFIX}Zelda/screensaver-{size}.png"))
        inventory.reset()

    def run_write(self, device=HD, dry_run=False, names=("Zelda",), **kw):
        out, self.err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(self.err):
            self.failures = spruce_screensaver.write("c", self.card, list(names), device, dry_run, **kw)
        return out.getvalue()

    def read(self):
        with open(self.target, "rb") as f:
            return f.read()

    def both(self):
        self.sized("640x480", b"vga")
        self.sized("1280x720", b"hd")

    def test_writes_card_size_and_records(self):
        self.both()
        self.put(f"{runtime.SPRUCE_THEMES_PREFIX}Zelda/screensaver/pixel-1280x720.png", b"nested")  # not top level
        wrote = []
        out = self.run_write(wrote=wrote)
        self.assertEqual(self.read(), b"hd")
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})
        self.assertEqual(self.failures, 0)
        self.assertEqual(wrote, [self.target])
        self.assertIn("Screensaver: Zelda → 1280x720", out)

    def test_unchanged_writes_nothing(self):
        self.both()
        self.run_write()
        os.utime(self.target, (1, 1))
        out = self.run_write()
        self.assertEqual(out, "")
        self.assertEqual(os.stat(self.target).st_mtime, 1)
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})

    def test_device_change_replaces(self):
        self.both()
        self.run_write()
        self.run_write(device=VGA)
        self.assertEqual(self.read(), b"vga")
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})

    def test_never_touches_unrecorded(self):
        self.both()
        helpers.touch(self.target, b"mine")
        out = self.run_write()
        self.assertEqual(self.read(), b"mine")
        self.assertIn("Themes/Zelda/screensaver.png isn't sync-roms's; left as it is", out)
        self.assertEqual(out.count("\n"), 1)
        self.assertIsNone(self.recorded())
        self.assertEqual(self.failures, 0)

    def test_theme_without_sizes_removes_recorded(self):
        self.both()
        self.run_write()
        self.rm_sized()
        self.run_write()
        self.assertFalse(os.path.exists(self.target))
        self.assertIsNone(self.recorded())

    def test_theme_left_names_keeps_file_while_on_card(self):
        self.both()
        self.run_write()
        self.sized("1280x720", b"newer")  # not refreshed while the theme isn't synced
        out = self.run_write(names=("Other",))
        self.assertEqual((out, self.failures), ("", 0))
        self.assertEqual(self.read(), b"hd")
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})
        shutil.rmtree(self.theme)  # the theme left the card
        self.run_write(names=("Other",))
        self.assertIsNone(self.recorded())

    def test_no_names_removes_nothing(self):
        self.both()
        self.run_write()
        out = self.run_write(names=())
        self.assertEqual((out, self.failures), ("", 0))
        self.assertEqual(self.read(), b"hd")
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})

    def test_no_delete_keeps(self):
        self.both()
        self.run_write()
        self.rm_sized()
        self.run_write(keep=True)
        self.assertEqual(self.read(), b"hd")
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})
        shutil.rmtree(self.theme)
        self.run_write(names=(), keep=True)
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})

    def test_dry_run(self):
        self.both()
        out = self.run_write(dry_run=True)
        self.assertIn("would write Themes/Zelda/screensaver.png (1280x720)", out)
        self.assertFalse(os.path.exists(self.target))
        self.assertIsNone(self.recorded())

    def test_dry_run_removal(self):
        self.both()
        self.run_write()
        self.rm_sized()
        out = self.run_write(dry_run=True)
        self.assertIn("would remove Themes/Zelda/screensaver.png", out)
        self.assertTrue(os.path.exists(self.target))
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})

    def test_no_resolution_or_not_spruce(self):
        self.both()
        for device in (None, {"id": "x"}):
            with self.subTest(device=device):
                out = self.run_write(device=device)
                self.assertEqual((out, self.failures), ("", 0))
                self.assertFalse(os.path.exists(self.target))
                self.assertIsNone(self.recorded())

    def test_storage_error_counts_failure(self):
        self.both()
        self.run_write(device=VGA)
        with mock.patch("sync_roms.s3.get_bytes", side_effect=OSError("share gone")):
            self.run_write()
        self.assertEqual(self.failures, 1)
        self.assertIn("share gone", self.err.getvalue())
        self.assertEqual(self.read(), b"vga")
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})

    def test_listing_error_removes_nothing(self):
        self.both()
        self.run_write()
        with mock.patch("sync_roms.inventory.files", side_effect=s3.ERRORS[-1]("unmounted")):
            self.run_write()
        self.assertEqual(self.failures, 1)
        self.assertEqual(self.read(), b"hd")
        self.assertEqual(self.recorded(), {"Zelda": "screensaver.png"})

    def test_theme_not_on_card_is_skipped(self):
        self.both()
        os.rmdir(self.theme)
        out = self.run_write()
        self.assertEqual((out, self.failures), ("", 0))
        self.assertFalse(os.path.exists(self.theme))
        self.assertIsNone(self.recorded())


if __name__ == "__main__":
    unittest.main()
