import os
import sys
import unittest

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import gen_theme_art  # noqa: E402
import zelda_systems  # noqa: E402
from zelda_systems.names import ALIASES, NAMES  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "sync_roms", "data", "themes", "zelda",
                   "systems")
SIZES = {"Imgs": (336, 480), "Imgs_med": (210, 300), "Imgs_small": (140, 200)}


class ZeldaSystemsTest(unittest.TestCase):
    def test_every_system_has_a_drawing_and_aliases_point_at_drawn_systems(self):
        found = zelda_systems.drawings(strict=True)
        self.assertEqual(set(found), set(NAMES) - set(ALIASES))
        for system, target in ALIASES.items():
            self.assertIn(system, NAMES)
            self.assertNotIn(target, ALIASES, system)
            self.assertIn(target, found, system)

    def test_every_drawing_has_strokes(self):
        for system, draw in zelda_systems.drawings(strict=True).items():
            pen = gen_theme_art.Pen()
            draw(pen)
            self.assertTrue(pen.strokes, system)

    def test_every_spruce_system_has_an_outline_id(self):
        self.assertEqual([s for s in zelda_systems.spruce() if s not in NAMES], [])

    def test_every_spruce_system_has_art_in_three_sizes_and_nothing_else(self):
        spruce = zelda_systems.spruce()
        for size, dims in SIZES.items():
            self.assertEqual(sorted(os.listdir(os.path.join(OUT, size))), sorted(f"{s}.png" for s in spruce), size)
            for system in spruce:
                with Image.open(os.path.join(OUT, size, f"{system}.png")) as im:
                    self.assertEqual(im.size, dims, (system, size))
                    self.assertEqual(im.mode, "P", (system, size))
                    self.assertEqual(im.convert("RGBA").getpixel((0, 0))[3], 0, (system, size))


if __name__ == "__main__":
    unittest.main()
