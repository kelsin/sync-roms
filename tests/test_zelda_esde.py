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
from sync_roms.custom_themes.zelda_esde import characters  # noqa: E402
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

    def test_game_picture_falls_back_to_cover_then_screenshot(self):
        root = ET.parse(os.path.join(self.dest, "theme.xml")).getroot()
        self.assertIn("miximage,cover,screenshot", [el.text for el in root.iter("imageType")])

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

    def test_hylia_from_base_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            fonts = os.path.join(tmp, "totk")
            os.makedirs(fonts)
            for file in ("HYLIA.TTF", "LICENSE.txt", "config.json"):
                with open(os.path.join(fonts, file), "w") as f:
                    f.write(file)
            dest = zelda_build.build(os.path.join(tmp, "out"), base_dir=fonts)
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
            dest = zelda_build.build(os.path.join(tmp, "out"), base_dir=fonts)
            self.assertEqual(set(os.listdir(os.path.join(dest, "font"))), {"HYLIA.TTF", "README.md", "FONT"})

    def test_build_replaces_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = zelda_build.build(tmp)
            stray = os.path.join(dest, "stray.txt")
            with open(stray, "w") as f:
                f.write("x")
            zelda_build.build(tmp)
            self.assertFalse(os.path.exists(stray))


SKINS = {"game": (200, 40, 40), "recent": (40, 200, 40), "favorite": (40, 40, 200), "app": (200, 200, 40),
         "retroarch": (40, 200, 200)}


def fake_base(folder, size=(156, 328)):
    """A ToTK folder with HYLIA.TTF and the five lit menu cards, each a solid colour inside characters.INNER."""
    os.makedirs(os.path.join(folder, "skin"))
    with open(os.path.join(folder, "HYLIA.TTF"), "w") as f:
        f.write("hylia")
    for name, colour in SKINS.items():
        img = Image.new("RGBA", size, (0, 0, 0, 0))
        img.paste(colour + (255,), characters.INNER)
        img.save(os.path.join(folder, "skin", f"ic-{name}-f.png"))
    return folder


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


class Characters(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.base = fake_base(os.path.join(self.tmp, "ToTK"))

    def built(self, name, base_dir):
        dest = zelda_build.build(os.path.join(self.tmp, "out"), base_dir=base_dir)
        return os.path.join(dest, "systems", f"{name}.png")

    def assert_line_art(self, base_dir):
        dest = zelda_build.build(os.path.join(self.tmp, "out"), base_dir=base_dir)
        for name in esde_systems.SPECIAL:
            self.assertEqual(read_bytes(os.path.join(dest, "systems", f"{name}.png")),
                             read_bytes(zelda_systems.card_path(name)), name)

    def test_templates_cover_the_characters(self):
        self.assertEqual(set(zelda_systems.CHARACTERS), set(esde_systems.SPECIAL))
        for name in zelda_systems.CHARACTERS:
            with Image.open(os.path.join(zelda_systems.TEMPLATES, f"{name}.png")) as img:
                self.assertEqual(img.size, (336, 480), name)

    def test_character_cards_with_base(self):
        dest = zelda_build.build(os.path.join(self.tmp, "out"), base_dir=self.base)
        sources = zelda_systems.character_sources(self.base)
        for name in esde_systems.SPECIAL:
            with Image.open(os.path.join(dest, "systems", f"{name}.png")) as img:
                self.assertEqual((img.size, img.mode), ((336, 480), "RGBA"), name)
                card = img.copy()
            kind, art = zelda_systems.CHARACTERS[name]
            if kind == "totk":
                want = SKINS[art]
            else:  # the repo card's inner art, scaled as the composition scales it
                with Image.open(sources[name]) as src:
                    inner = src.convert("RGB").crop(characters.INNER)
                scale = (characters.PIC[2] - characters.PIC[0]) / inner.width
                inner = inner.resize((round(inner.width * scale), round(inner.height * scale)), Image.LANCZOS)
                top = round(zelda_systems.TOP.get(art, 0) * scale)
                want = inner.getpixel((168 - characters.PIC[0], 100 - characters.PIC[1] + top))
            self.assertEqual(card.getpixel((168, 100))[:3], tuple(want), name)
            with Image.open(os.path.join(zelda_systems.TEMPLATES, f"{name}.png")) as tpl:
                self.assertEqual(card.getpixel((60, 370)), tpl.convert("RGBA").getpixel((60, 370)), name)

    def test_card_top_offset_crops_lower(self):
        src = os.path.join(self.tmp, "src.png")
        img = Image.new("RGB", (156, 328), (0, 0, 0))
        x0, y0, x1, y1 = characters.INNER
        img.paste((200, 0, 0), (x0, y0, x1, y0 + 25))
        img.paste((0, 0, 200), (x0, y0 + 25, x1, y1))
        img.save(src)
        tpl = os.path.join(zelda_systems.TEMPLATES, "androidgames.png")
        self.assertEqual(characters.card(tpl, src).getpixel((168, 20))[:3], (200, 0, 0))
        self.assertEqual(characters.card(tpl, src, top=25).getpixel((168, 20))[:3], (0, 0, 200))

    def test_androidgames_uses_riju_offset(self):
        dest = zelda_build.build(os.path.join(self.tmp, "out"), base_dir=self.base)
        sources = zelda_systems.character_sources(self.base)
        tpl = os.path.join(zelda_systems.TEMPLATES, "androidgames.png")
        want = characters.card(tpl, sources["androidgames"], top=40)
        with Image.open(os.path.join(dest, "systems", "androidgames.png")) as got:
            self.assertEqual(got.convert("RGBA").tobytes(), want.tobytes())

    def test_corners_stay_outside_the_art(self):
        for name in esde_systems.SPECIAL:
            with Image.open(self.built(name, self.base)) as img:
                card = img.convert("RGBA")
            with Image.open(os.path.join(zelda_systems.TEMPLATES, f"{name}.png")) as tpl:
                tpl = tpl.convert("RGBA")
            self.assertEqual(card.getpixel((2, 2))[3], 0, name)
            self.assertEqual(card.getpixel((12, 12)), tpl.getpixel((12, 12)), name)

    def test_line_art_without_base(self):
        self.assert_line_art(None)

    def test_line_art_when_a_source_is_missing(self):
        os.remove(os.path.join(self.base, "skin", "ic-recent-f.png"))
        self.assertIsNone(zelda_systems.character_sources(self.base))
        self.assert_line_art(self.base)

    def test_wrong_size_source_falls_back(self):
        Image.new("RGBA", (100, 100), (1, 2, 3, 255)).save(os.path.join(self.base, "skin", "ic-app-f.png"))
        self.assertIsNone(zelda_systems.character_sources(self.base))
        self.assert_line_art(self.base)

    def test_truncated_source_falls_back(self):
        path = os.path.join(self.base, "skin", "ic-app-f.png")
        with open(path, "rb") as f:
            data = f.read()
        with open(path, "wb") as f:
            f.write(data[:len(data) // 2])
        self.assertIsNone(zelda_systems.character_sources(self.base))
        self.assert_line_art(self.base)


if __name__ == "__main__":
    unittest.main()
