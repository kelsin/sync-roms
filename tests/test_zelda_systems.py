import os
import sys
import unittest

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import gen_theme_art  # noqa: E402
import zelda_systems  # noqa: E402
from zelda_systems.names import ALIASES, ESDE_SYSTEMS, ICON_SYSTEMS, NAMES  # noqa: E402
from sync_roms.custom_themes.esde import systems as esde_systems  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "sync_roms", "data", "themes", "zelda",
                   "systems")
ESDE_OUT = os.path.join(OUT, "..", "esde-systems")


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

    def test_every_card_is_drawn_from_a_named_drawing(self):
        for icon, drawing in ICON_SYSTEMS.items():
            self.assertIn(drawing, NAMES, icon)

    def test_every_icon_has_a_card(self):
        icons = {n[:-4] for n in os.listdir(os.path.join(OUT, "..", "icons")) if n.endswith(".png")}
        self.assertEqual(icons, set(ICON_SYSTEMS))

    def test_cards_are_named_like_the_icons_and_nothing_else_is_there(self):
        self.assertEqual(sorted(os.listdir(OUT)), sorted(f"{s}.png" for s in zelda_systems.cards()))
        for system in zelda_systems.cards():
            with Image.open(os.path.join(OUT, f"{system}.png")) as im:
                self.assertEqual(im.size, (336, 480), system)
                self.assertEqual(im.mode, "P", system)
                self.assertEqual(im.convert("RGBA").getpixel((0, 0))[3], 0, system)

    def test_esde_systems_cover_every_card_less_system(self):
        cards = {n[:-4].lower() for n in os.listdir(OUT) if n.endswith(".png")}
        lacking = {n for n in esde_systems.esde_names() if esde_systems.ICONS.get(n, "").lower() not in cards}
        self.assertEqual(lacking, set(ESDE_SYSTEMS))

    def test_esde_systems_have_drawings(self):
        found = zelda_systems.drawings(strict=True)
        UNDRAWN = ("mark3", "xboxone")  # Task 2 draws these and removes this tuple
        for name, drawing in ESDE_SYSTEMS.items():
            if name in UNDRAWN:
                continue
            self.assertTrue(drawing in found or drawing in ALIASES, name)
            self.assertIn(drawing, NAMES, name)

    def test_esde_cards_folder_matches(self):
        if not os.path.isdir(ESDE_OUT):
            self.skipTest("Task 3 creates esde-systems/")
        self.assertEqual(sorted(os.listdir(ESDE_OUT)), sorted(f"{s}.png" for s in ESDE_SYSTEMS))
        for name in ESDE_SYSTEMS:
            with Image.open(os.path.join(ESDE_OUT, f"{name}.png")) as im:
                self.assertEqual(im.size, (336, 480), name)


if __name__ == "__main__":
    unittest.main()
