import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402,F401  (imports isolate first)
from PIL import Image  # noqa: E402

import sync_roms  # noqa: E402
from sync_roms.custom_themes import zelda  # noqa: E402
from sync_roms.custom_themes.pixel import frames  # noqa: E402

DATA = os.path.join(os.path.dirname(sync_roms.__file__), "data", "themes", "zelda")


class ArtData(unittest.TestCase):
    def test_cards_present_and_sized(self):
        for cid in ("sidon", "riju", "mineru", "rauru"):
            for state in ("f", "n"):
                with Image.open(os.path.join(DATA, "cards", f"{cid}-{state}.png")) as im:
                    self.assertEqual(im.size, (156, 328))
                    self.assertEqual(im.mode, "RGBA")

    def test_title_size(self):
        for name in ("bg-title-james.png", "bg-title-kelsin.png"):
            with Image.open(os.path.join(DATA, name)) as im:
                self.assertEqual(im.size, (196, 51))


class SystemIcons(unittest.TestCase):
    def test_icons_and_selected_looks_match_and_are_sized(self):
        folder = os.path.join(DATA, "icons")
        normal = sorted(n for n in os.listdir(folder) if n.endswith(".png"))
        self.assertEqual(normal, sorted(os.listdir(os.path.join(folder, "sel"))))
        self.assertGreater(len(normal), 70)
        for sub in ("", "sel"):
            for name in normal:
                with Image.open(os.path.join(folder, sub, name)) as im:
                    self.assertEqual(im.size, (132, 143), name)
                    self.assertEqual(im.convert("RGBA").getpixel((0, 0))[3], 0, name)


    def test_every_icon_has_a_drawing_and_a_title(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
        import gen_zelda_icons as gen
        names = [n[:-4] for n in os.listdir(os.path.join(DATA, "icons")) if n.endswith(".png")]
        titles = gen.labels()
        self.assertEqual(sorted(n.lower() for n in names), sorted(gen.DRAW))
        for name in names:
            self.assertTrue(titles.get(name.lower()), name)
            self.assertLessEqual(len(titles[name.lower()]), 14, name)


def read(path):
    with open(path, "rb") as f:
        return f.read()


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.join(self.tmp.name, "base")
        self.out = os.path.join(self.tmp.name, "out")
        os.makedirs(os.path.join(self.base, "skin"))
        Image.new("RGBA", (196, 51), (0, 0, 0, 255)).save(os.path.join(self.base, "skin", "bg-title.png"))
        Image.new("RGBA", (4, 4)).save(os.path.join(self.base, "skin", "ic-game-f.png"))

    def config(self, text, encoding="utf-8"):
        with open(os.path.join(self.base, "config.json"), "w", encoding=encoding) as f:
            f.write(text)

    def test_build_lays_art_over_base(self):
        self.config(json.dumps({"name": "ToTK", "title": {"size": 30}}))
        dest = zelda.build(self.base, self.out)
        self.assertEqual(dest, os.path.join(self.out, "Zelda"))
        skin = os.path.join(dest, "skin")
        self.assertEqual(read(os.path.join(skin, "bg-title.png")), read(os.path.join(DATA, "bg-title-kelsin.png")))
        for state in ("f", "n"):
            self.assertEqual(read(os.path.join(skin, f"ic-collection-{state}.png")),
                             read(os.path.join(DATA, "cards", f"rauru-{state}.png")))
            for cid in zelda.CHARACTERS:
                self.assertTrue(os.path.exists(os.path.join(skin, f"ic-collection-{cid}-{state}.png")))
        self.assertTrue(os.path.exists(os.path.join(skin, "ic-game-f.png")))
        with open(os.path.join(dest, "config.json"), encoding="utf-8") as f:
            config = json.load(f)
        self.assertEqual((config["name"], config["mainMenuTitle"], config["title"]), ("Zelda", "", {"size": 30}))
        self.assertIs(config["collectionsEnabled"], True)
        self.assertNotIn("systemSelectViewType", config)
        self.assertIs(config["systemSelectShowTextGridMode"], False)
        self.assertEqual(config["loadingScreens"], zelda.LOADING)
        self.assertIs(config["hint"]["contextbuttons"], True)

    def loading(self, box, mode="RGBA"):
        """Five 640x480 frames with a white rectangle at box (frame 3's slightly off-white) and a black background frame."""
        skin = os.path.join(self.base, "skin")
        for n in range(1, 6):
            im = Image.new("RGBA", (640, 480), (0, 0, 0, 255))
            im.paste((250, 250, 250, 255) if n == 3 else (255, 255, 255, 255), box)
            im.convert(mode).save(os.path.join(skin, f"app_loading_0{n}.png"))
        Image.new("RGBA", (640, 480), (0, 0, 0, 255)).save(os.path.join(skin, "app_loading_bg.png"))

    def art_box(self, path):
        with Image.open(path) as im:
            return im.size, im.mode, im.convert("L").getbbox()

    def test_loading_art_fits_between_text_lines(self):
        self.config(json.dumps({"name": "ToTK"}))
        self.loading((253, 86, 388, 395))
        dest = zelda.build(self.base, self.out)
        top, bottom = round(zelda.LOADING_ART[0] * 480), round(zelda.LOADING_ART[1] * 480)
        boxes = set()
        for n in range(1, 6):
            size, mode, box = self.art_box(os.path.join(dest, "skin", f"app_loading_0{n}.png"))
            self.assertEqual((size, mode), ((640, 480), "RGBA"))
            self.assertTrue(top <= box[1] and box[3] <= bottom, box)
            boxes.add(box)
        self.assertEqual(len(boxes), 1)
        box = boxes.pop()
        self.assertLessEqual(abs((box[0] + box[2]) / 2 - 320), 1)
        self.assertEqual(read(os.path.join(dest, "skin", "app_loading_bg.png")),
                         read(os.path.join(self.base, "skin", "app_loading_bg.png")))

    def test_loading_art_already_in_band_is_untouched(self):
        self.config(json.dumps({"name": "ToTK"}))
        self.loading((280, 160, 360, 320))
        dest = zelda.build(self.base, self.out)
        for n in range(1, 6):
            name = f"app_loading_0{n}.png"
            self.assertEqual(read(os.path.join(dest, "skin", name)), read(os.path.join(self.base, "skin", name)))

    def test_loading_art_keeps_frame_mode(self):
        self.config(json.dumps({"name": "ToTK"}))
        self.loading((253, 86, 388, 395), mode="RGB")
        dest = zelda.build(self.base, self.out)
        size, mode, box = self.art_box(os.path.join(dest, "skin", "app_loading_01.png"))
        self.assertEqual((size, mode), ((640, 480), "RGB"))
        self.assertLessEqual(box[3], round(zelda.LOADING_ART[1] * 480))

    def test_screensaver_block(self):
        self.assertEqual(zelda.SCREENSAVER, {
            "bgImage": "screensaver.png", "bgColor": "#000000", "overlayOpacity": 0, "blur": 0, "screensaverTimeoutSec": 300,
            "widgets": [{"type": "clock", "style": "analog", "x": 0.5, "y": 0.40, "fontSize": 144, "color": "#FFE599", "font": "HYLIA.TTF"},
                        {"type": "date", "x": 0.5, "y": 0.82, "fontSize": 26, "color": "#FAF7DD", "font": "HYLIA.TTF"},
                        {"type": "battery", "style": "pill", "x": 0.5, "y": 0.91, "fontSize": 20, "color": "#FFE599"}],
            "clockLayouts": {"analog": [{"x": 0.5, "y": 0.40, "fontSize": 144}, {"x": 0.5, "y": 0.82, "fontSize": 26},
                                        {"x": 0.5, "y": 0.91, "fontSize": 20}],
                             "digital": [{"x": 0.5, "y": 0.42, "fontSize": 112}, {"x": 0.5, "y": 0.62, "fontSize": 28},
                                         {"x": 0.5, "y": 0.74, "fontSize": 20}]}})

    def test_screensaver_art_sizes(self):
        for w, h in zelda.SCREENSAVER_SIZES:
            with Image.open(os.path.join(DATA, "screensaver", f"screensaver-{w}x{h}.png")) as im:
                self.assertEqual(im.size, (w, h))

    def test_build_has_screensaver(self):
        self.config(json.dumps({"name": "ToTK"}))
        dest = zelda.build(self.base, self.out)
        configs = [os.path.join(dest, "config.json")] + [
            os.path.join(dest, "options", "variants", v[0], "config.json") for v in zelda.variants()]
        for path in configs:
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["screensaver"], zelda.SCREENSAVER, path)
        for w, h in zelda.SCREENSAVER_SIZES:
            name = f"screensaver-{w}x{h}.png"
            self.assertEqual(read(os.path.join(dest, name)), read(os.path.join(DATA, "screensaver", name)))
            for v in zelda.variants():
                self.assertFalse(os.path.exists(os.path.join(dest, "options", "variants", v[0], name)))
        self.assertFalse(os.path.exists(os.path.join(dest, "screensaver.png")))

    def test_build_replaces_previous_output(self):
        self.config("{}")
        stray = os.path.join(self.out, "Zelda", "stray.txt")
        os.makedirs(os.path.dirname(stray))
        open(stray, "w").close()
        zelda.build(self.base, self.out)
        self.assertFalse(os.path.exists(stray))

    def test_variants_carry_their_own_files(self):
        self.config(json.dumps({"name": "ToTK"}))
        for sub in ("", "sel"):
            os.makedirs(os.path.join(self.base, "icons", sub), exist_ok=True)
            for name in ("gba", "unknown"):
                Image.new("RGBA", (132, 143), (1, 2, 3, 255)).save(os.path.join(self.base, "icons", sub, f"{name}.png"))
        dest = zelda.build(self.base, self.out)
        options = os.path.join(dest, "options")
        with open(os.path.join(options, "manifest.json")) as f:
            manifest = json.load(f)
        self.assertEqual([v["name"] for v in manifest["variants"]["list"]],
                         ["Kelsin", "James", "Kelsin Fullscreen Grid", "James Fullscreen Grid", "Kelsin Carousel",
                          "James Carousel", "Kelsin Text & Image", "James Text & Image"])
        self.assertEqual(manifest["variants"]["default"], "kelsin")
        with open(os.path.join(options, "applied.json")) as f:
            self.assertEqual(json.load(f), {"variant": "kelsin"})
        for variant, _, person, view, large in zelda.variants():
            folder = os.path.join(options, "variants", variant)
            title = "bg-title-kelsin.png" if person == "kelsin" else "bg-title-james.png"
            self.assertEqual(read(os.path.join(folder, "skin", "bg-title.png")), read(os.path.join(DATA, title)))
            with open(os.path.join(folder, "config.json")) as f:
                config = json.load(f)
            self.assertEqual(config.get("systemSelectViewType"), view)
            # the art carries each system's name: PyUI draws no name under a Grid, Fullscreen Grid or Carousel picture
            self.assertIs(config["systemSelectShowTextGridMode"], False)
            if view == "FULLSCREEN_GRID":
                self.assertIs(config["systemSelectFullScreenGridTextOverlay"], False)
                self.assertEqual(config["fullScreenGridSystemSelectMenuResizeType"], "FIT")
            if view == "CAROUSEL":
                self.assertEqual(config["carouselSystemSelectPrimaryImgWidth"], 30)
            for key in ("systemSelectionSetTopBarText", "systemSelectionSetBottomBarText"):
                self.assertFalse(config.get(key, False))
            self.assertIs(config["systemSelectShowTextGridMode"], False)
            for sub in ("", "sel"):  # a large variant's icons are the 336x480 cards, the others' the small icons
                source = os.path.join(DATA, "systems" if large else os.path.join("icons", sub), "gba.png")
                if view == "TEXT_AND_IMAGE" and sub == "sel":  # a row's icon: blank, the card is drawn on the right only
                    with Image.open(os.path.join(folder, "icons", sub, "gba.png")) as blank:
                        self.assertEqual(blank.size, (1, 1))
                        self.assertEqual(blank.convert("RGBA").getpixel((0, 0))[3], 0)
                else:
                    self.assertEqual(read(os.path.join(folder, "icons", sub, "gba.png")), read(source))
        for sub in ("", "sel"):  # every icon drawn here is the theme's, the base's own only where none is drawn
            for name in sorted(os.listdir(os.path.join(DATA, "icons", sub))):
                if name.endswith(".png"):
                    self.assertEqual(read(os.path.join(dest, "icons", sub, name)), read(os.path.join(DATA, "icons", sub, name)))
            self.assertEqual(read(os.path.join(dest, "icons", sub, "gba.png")), read(os.path.join(DATA, "icons", sub, "gba.png")))
            self.assertEqual(read(os.path.join(dest, "icons", sub, "unknown.png")),
                             read(os.path.join(self.base, "icons", sub, "unknown.png")))

    def test_shutdown_source_is_rgba_and_fits(self):
        with Image.open(os.path.join(DATA, "shutdown.png")) as im:
            self.assertEqual((im.mode, im.size), ("RGBA", (180, 156)))
            self.assertTrue(any(p[3] > 200 and abs(p[0] - 255) < 8 and abs(p[1] - 229) < 8 and abs(p[2] - 153) < 8
                                for _, p in im.getcolors(maxcolors=1 << 20)))

    def _skin_sizes(self):
        for size, bar in (("", 40), ("_480x800", 40), ("_1280x720", 60), ("_720x720", 40)):
            os.makedirs(os.path.join(self.base, f"skin{size}"), exist_ok=True)
            Image.new("RGBA", (10, bar)).save(os.path.join(self.base, f"skin{size}", "tips-bar-bg.png"))

    def test_build_puts_shutdown_in_every_skin_folder(self):
        self.config(json.dumps({"name": "ToTK"}))
        self._skin_sizes()
        dest = zelda.build(self.base, self.out)
        folders = [n for n in os.listdir(dest) if n == "skin" or n.startswith("skin_")]
        self.assertEqual(len(folders), 4)
        for folder in folders:
            w, h = frames.screen(folder)
            with Image.open(os.path.join(dest, folder, "shutdown.png")) as im:
                self.assertLessEqual(im.height, h * 0.33, folder)
                self.assertLessEqual(im.width, w, folder)
                self.assertEqual(im.mode, "RGBA")
        with Image.open(os.path.join(dest, "skin", "shutdown.png")) as im:
            self.assertEqual(im.size, (180, 156))
        with Image.open(os.path.join(dest, "skin_1280x720", "shutdown.png")) as im:
            self.assertEqual(im.height, round(156 * 1.5) if round(156 * 1.5) <= 720 * 0.33 else int(720 * 0.33))
        for variant, *_ in zelda.variants():  # a variant only overlays its own files: the top level's shutdown stays
            for n in os.listdir(os.path.join(dest, "options", "variants", variant)):
                if n.startswith("skin"):
                    self.assertFalse(os.path.exists(os.path.join(dest, "options", "variants", variant, n, "shutdown.png")))

    def test_rebuild_keeps_one_shutdown(self):
        self.config(json.dumps({"name": "ToTK"}))
        self._skin_sizes()
        zelda.build(self.base, self.out)
        dest = zelda.build(self.base, self.out)
        for folder in os.listdir(dest):
            if folder == "skin" or folder.startswith("skin_"):
                self.assertEqual([n for n in os.listdir(os.path.join(dest, folder)) if "shutdown" in n], ["shutdown.png"])

    def test_bom_config(self):
        self.config(json.dumps({"name": "ToTK"}), "utf-8-sig")
        dest = zelda.build(self.base, self.out)
        with open(os.path.join(dest, "config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["mainMenuTitle"], "")

    def test_preview_gets_the_title(self):
        self.config("{}")
        Image.new("RGB", (640, 480), (9, 80, 7)).save(os.path.join(self.base, "preview.png"))
        dest = zelda.build(self.base, self.out)
        with Image.open(os.path.join(dest, "preview.png")) as preview, \
                Image.open(os.path.join(DATA, "bg-title-kelsin.png")) as title:
            self.assertEqual(preview.size, (640, 480))
            self.assertEqual(preview.convert("RGB").crop((0, 0, 196, 51)).tobytes(), title.convert("RGB").tobytes())
            self.assertEqual(preview.convert("RGB").getpixel((196, 0)), (9, 80, 7))
            self.assertEqual(preview.convert("RGB").getpixel((0, 51)), (9, 80, 7))

    def igm(self, dest, style):
        with open(os.path.join(dest, "igm.json"), encoding="utf-8") as f:
            igm = json.loads(f.read())
        self.assertEqual(igm["name"], style)
        for key, value in igm["colors"].items():
            self.assertRegex(value, r"^#[0-9A-Fa-f]{8}$", key)
        self.assertNotIn("layout", igm)
        return igm

    def test_igm_json_with_hylia(self):
        self.config("{}")
        open(os.path.join(self.base, "HYLIA.TTF"), "wb").close()
        for module in (zelda,):
            igm = self.igm(module.build(self.base, self.out), module.STYLE)
            self.assertEqual(igm["font"], {"path": "HYLIA.TTF"})

    def test_igm_json_without_hylia(self):
        self.config("{}")
        for module in (zelda,):
            self.assertNotIn("font", self.igm(module.build(self.base, self.out), module.STYLE))

    def test_no_preview_in_base(self):
        self.config("{}")
        dest = zelda.build(self.base, self.out)
        self.assertFalse(os.path.exists(os.path.join(dest, "preview.png")))


if __name__ == "__main__":
    unittest.main()
