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
from sync_roms.custom_themes.pixel import app_icons  # noqa: E402

DATA = os.path.join(os.path.dirname(sync_roms.__file__), "data", "themes", "zelda")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))


def pixel_apps():
    return sorted(k[len("icons/app/"):-len(".png")] for k in app_icons.ICONS)


class AppData(unittest.TestCase):
    def test_apps_are_the_pixel_apps(self):
        self.assertEqual(sorted(zelda.APPS), pixel_apps())

    def test_every_app_has_a_70x70_picture_and_none_extra(self):
        folder = os.path.join(DATA, "apps")
        have = sorted(n[:-4] for n in os.listdir(folder) if n.endswith(".png"))
        self.assertEqual(have, sorted(zelda.APPS))
        for name in have:
            with Image.open(os.path.join(folder, f"{name}.png")) as im:
                self.assertEqual(im.size, (70, 70), name)
                self.assertIsNotNone(im.convert("RGBA").getchannel("A").getbbox(), name)

    def test_every_drawing_is_an_app(self):
        from zelda_apps import DRAWINGS
        self.assertLessEqual(set(DRAWINGS), {n.lower() for n in zelda.APPS})

    def test_render(self):
        import gen_zelda_apps as gen
        for look in ("n", "s"):
            im = gen.render("SSH", look)
            self.assertEqual((im.size, im.mode), ((70, 70), "RGBA"))
            self.assertEqual(im.getpixel((0, 0))[3], 0)


def read(path):
    with open(path, "rb") as f:
        return f.read()


class Build(unittest.TestCase):
    def build(self, base_apps):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = os.path.join(tmp.name, "base")
        os.makedirs(os.path.join(base, "skin"))
        Image.new("RGBA", (196, 51)).save(os.path.join(base, "skin", "bg-title.png"))
        with open(os.path.join(base, "config.json"), "w") as f:
            json.dump({"name": "ToTK"}, f)
        if base_apps:
            os.makedirs(os.path.join(base, "icons", "app"))
            Image.new("RGBA", (70, 70), (1, 2, 3, 255)).save(os.path.join(base, "icons", "app", "backup.png"))
        return zelda.build(base, os.path.join(tmp.name, "out"))

    def check(self, dest):
        folder = os.path.join(dest, "icons", "app")
        for name in zelda.APPS:
            self.assertEqual(read(os.path.join(folder, f"{name}.png")), read(os.path.join(DATA, "apps", f"{name}.png")), name)

    def test_build_puts_every_app_in_icons_app(self):
        self.check(self.build(True))

    def test_build_creates_icons_app(self):
        self.check(self.build(False))
