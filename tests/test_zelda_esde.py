import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402,F401  (imports isolate first)

from PIL import Image  # noqa: E402

from sync_roms.custom_themes.esde import build as esde_build  # noqa: E402
from sync_roms.custom_themes.esde import systems as esde_systems  # noqa: E402
from sync_roms.custom_themes.pixel import build as pixel_build  # noqa: E402
from sync_roms.custom_themes.zelda_esde import build as zelda_build  # noqa: E402
from sync_roms.custom_themes.zelda_esde import systems as zelda_systems  # noqa: E402


class Cards(unittest.TestCase):
    def test_every_esde_system_has_a_card(self):
        for name in esde_systems.theme_names():
            path = zelda_systems.card_path(name)
            self.assertTrue(os.path.isfile(path), name)
            with Image.open(path) as img:
                self.assertEqual(img.size, (336, 480), name)

    def test_missing_card_names_the_system(self):
        with self.assertRaises(KeyError) as ctx:
            zelda_systems.card_path("nosuchsystem")
        self.assertIn("nosuchsystem", str(ctx.exception))


class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dest = zelda_build.build(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def layout(self, ratio):
        return ET.parse(os.path.join(self.dest, *esde_build.layout_file(ratio).split("/"))).getroot()

    def test_build_returns_the_theme_folder(self):
        self.assertEqual(self.dest, os.path.join(self.tmp.name, zelda_build.THEME))
        self.assertEqual(zelda_build.THEME, "zelda-sync-roms")

    def test_capabilities_lists_the_ratios_only(self):
        root = ET.parse(os.path.join(self.dest, "capabilities.xml")).getroot()
        self.assertEqual(root.findtext("themeName"), "Zelda")
        self.assertEqual([el.text for el in root.findall("aspectRatio")], list(esde_build.RATIOS))
        self.assertEqual(root.findall("variant") + root.findall("colorScheme"), [])
        self.assertEqual([el.text for el in root.findall("fontSize")], list(esde_build.FONT_SIZES))

    def test_build_writes_layout_per_ratio(self):
        for ratio in esde_build.RATIOS:
            carousel = self.layout(ratio).find("view[@name='system']/carousel")
            self.assertIsNotNone(carousel, ratio)
            if ratio != "5:3_vertical":
                self.assertEqual(carousel.findtext("type"), "horizontal", ratio)
        for name in esde_systems.theme_names():
            path = os.path.join(self.dest, "systems", f"{name}.png")
            self.assertTrue(os.path.isfile(path), name)
            with Image.open(path) as img:
                self.assertEqual(img.size, (336, 480), name)

    def test_vertical_ratio_carousel_is_vertical(self):
        carousel = self.layout("5:3_vertical").find("view[@name='system']/carousel")
        self.assertEqual(carousel.findtext("type"), "vertical")

    def test_carousel_uses_card_art(self):
        root = ET.parse(os.path.join(self.dest, "theme.xml")).getroot()
        carousel = root.find("view[@name='system']/carousel")
        self.assertEqual(carousel.findtext("staticImage"), "./systems/${system.theme}.png")
        self.assertLess(float(carousel.findtext("unfocusedItemDimming")), 1)

    def test_items_keep_the_card_aspect(self):
        for ratio in esde_build.RATIOS:
            width, height = esde_build.SYSTEM_LAYOUTS[ratio].screen
            w, h = map(float, self.layout(ratio).find("view[@name='system']/carousel/itemSize").text.split())
            self.assertAlmostEqual(w * width / (h * height), 336 / 480, places=3, msg=ratio)

    def test_selected_card_fits_with_neighbours(self):
        for ratio in esde_build.RATIOS:
            width, height = esde_build.SYSTEM_LAYOUTS[ratio].screen
            carousel = self.layout(ratio).find("view[@name='system']/carousel")
            w, h = map(float, carousel.find("itemSize").text.split())
            scale = float(carousel.findtext("itemScale"))
            cw, ch = map(float, carousel.find("size").text.split())
            self.assertLessEqual(h * height * scale, ch * height + 1e-6, ratio)
            self.assertLessEqual(w * width * scale, cw * width + 1e-6, ratio)
            self.assertGreaterEqual(float(carousel.findtext("maxItemCount")), 2, ratio)

    def test_no_text_overlay_or_tile(self):
        root = ET.parse(os.path.join(self.dest, "theme.xml")).getroot()
        system = root.find("view[@name='system']")
        self.assertEqual(system.findall("text") + system.findall("image"), [])
        self.assertFalse(os.path.exists(os.path.join(self.dest, "art")))

    def test_gamelist_has_pixel_metadata_rows_in_zelda_colours(self):
        root = ET.parse(os.path.join(self.dest, "theme.xml")).getroot()
        gamelist = root.find("view[@name='gamelist']")
        for field, kind, metadata in esde_build.METADATA:
            self.assertEqual(gamelist.find(f"{kind}[@name='zelda{field}']").findtext("metadata"), metadata)
            self.assertIsNotNone(gamelist.find(f"text[@name='zelda{field}Label']"))
        variables = root.find("variables")
        self.assertEqual(variables.findtext("zeldaAccent"), "FFA800FF")
        self.assertEqual(variables.findtext("zeldaText"), "FFFFFFFF")
        for ratio in esde_build.RATIOS:
            view = self.layout(ratio).find("view[@name='gamelist']")
            for field, kind, _metadata in esde_build.METADATA:
                self.assertIsNotNone(view.find(f"{kind}[@name='zelda{field}']"), (ratio, field))

    def test_list_font_size_follows_the_theme_font_size(self):
        caps = ET.parse(os.path.join(self.dest, "capabilities.xml")).getroot()
        self.assertEqual([el.text for el in caps.findall("fontSize")], list(esde_build.FONT_SIZES))
        theme = ET.parse(os.path.join(self.dest, "theme.xml")).getroot()
        for ratio in esde_build.RATIOS:
            variable = esde_build.list_size_variable(ratio, "zelda")
            textlist = self.layout(ratio).find("view[@name='gamelist']/textlist[@name='zeldaList']")
            self.assertEqual(textlist.findtext("fontSize"), "${%s}" % variable)
            ref = esde_build.font_reference(ratio)
            medium = float(theme.find("fontSize[@name='medium']/variables").findtext(variable)) * ref
            large = float(theme.find("fontSize[@name='large']/variables").findtext(variable)) * ref
            self.assertAlmostEqual(medium, esde_build.GAMELIST_LAYOUTS[ratio].list, delta=0.01)
            self.assertAlmostEqual(large, esde_build.LARGE_LIST[ratio], delta=0.01)

    def test_font_paths_exist(self):
        for path in (self.dest + "/theme.xml",):
            for el in ET.parse(path).getroot().iter("fontPath"):
                self.assertTrue(os.path.isfile(os.path.join(self.dest, el.text)), el.text)

    def test_every_xml_parses(self):
        for dirpath, _dirs, files in os.walk(self.dest):
            for file in files:
                if file.endswith(".xml"):
                    ET.parse(os.path.join(dirpath, file))


class Font(unittest.TestCase):
    def test_font_fallback_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = zelda_build.build(tmp)
            self.assertEqual(zelda_build.font_used(dest), "fusion-pixel")
            self.assertTrue(os.path.isfile(os.path.join(dest, "font", pixel_build.FONT)))
            self.assertTrue(os.path.isfile(os.path.join(dest, "font", "OFL.txt")))

    def test_hylia_from_font_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            fonts = os.path.join(tmp, "totk")
            os.makedirs(fonts)
            for file in ("HYLIA.TTF", "LICENSE.txt", "config.json"):
                with open(os.path.join(fonts, file), "w") as f:
                    f.write(file)
            dest = zelda_build.build(os.path.join(tmp, "out"), font_dir=fonts)
            self.assertEqual(zelda_build.font_used(dest), "hylia")
            files = set(os.listdir(os.path.join(dest, "font")))
            self.assertEqual(files, {"HYLIA.TTF", "LICENSE.txt", "FONT"})
            with open(os.path.join(dest, "theme.xml"), encoding="utf-8") as f:
                self.assertIn("./font/HYLIA.TTF", f.read())

    def test_hylia_credits_from_the_totk_readme(self):
        """The ToTK theme ships no license file: its README.md credits HYLIA's author, so it goes with the font."""
        with tempfile.TemporaryDirectory() as tmp:
            fonts = os.path.join(tmp, "totk")
            os.makedirs(fonts)
            for file in ("HYLIA.TTF", "README.md", "config.json", "nunwen.ttf"):
                with open(os.path.join(fonts, file), "w") as f:
                    f.write(file)
            dest = zelda_build.build(os.path.join(tmp, "out"), font_dir=fonts)
            self.assertEqual(set(os.listdir(os.path.join(dest, "font"))), {"HYLIA.TTF", "README.md", "FONT"})

    def test_build_replaces_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = zelda_build.build(tmp)
            stray = os.path.join(dest, "stray.txt")
            with open(stray, "w") as f:
                f.write("x")
            zelda_build.build(tmp)
            self.assertFalse(os.path.exists(stray))


if __name__ == "__main__":
    unittest.main()
