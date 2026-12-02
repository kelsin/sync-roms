import unittest

import helpers  # noqa: F401
from sync_roms import store


def row(bucket):
    return next(r for r in store.repo_json("systems") if r["bucket"] == bucket)


class ExoSystems(unittest.TestCase):
    def test_apple2gs_row(self):
        r = row("apple2gs")
        self.assertEqual(r["screenscraper"], 217)
        self.assertEqual(r["folders"]["esde"], "apple2gs")
        self.assertEqual(r["folders"]["emudeck"], "apple2gs")
        self.assertIsNone(r["folders"]["spruce"])
        self.assertEqual(r["bios"]["libretro_cores"], ["mame"])

    def test_windows3x_row(self):
        r = row("windows3x")
        self.assertEqual(r["screenscraper"], 136)
        self.assertEqual(r["folders"]["esde"], "windows3x")
        self.assertIsNone(r["folders"]["spruce"])
        self.assertEqual(r["bios"]["libretro_cores"], ["dosbox_pure"])

    def test_every_layout_has_a_key(self):
        layouts = store.repo_json("layouts")
        for bucket in ("apple2gs", "windows3x"):
            for layout in layouts:
                self.assertIn(layout, row(bucket)["folders"])


if __name__ == "__main__":
    unittest.main()
