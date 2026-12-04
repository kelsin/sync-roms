import json
import os
import re
import tempfile
import unittest

import helpers  # noqa: F401
from PIL import Image

from sync_roms import zelda_art_page
from sync_roms.custom_themes import zelda


def count(*parts):
    return len([f for f in os.listdir(os.path.join(zelda.DATA, *parts)) if f.endswith(".png")])


class ZeldaArtPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = os.path.join(cls.tmp.name, "out")
        zelda_art_page.write(cls.out)
        with open(os.path.join(cls.out, "index.html"), encoding="utf-8") as f:
            cls.html = f.read()
        block = re.search(r'id="page-data">(.*?)</script>', cls.html, re.S).group(1)
        cls.data = json.loads(block)
        cls.sec = {s["id"]: s for s in cls.data["sections"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def items(self, sid):
        return {i["label"]: i for i in self.sec[sid]["items"]}

    def test_section_ids_and_counts(self):
        self.assertEqual([s["id"] for s in self.data["sections"]],
                         ["icons", "systems", "menu", "collections", "apps", "titles", "screensaver"])
        want = {"icons": count("icons"), "systems": count("systems"), "collections": count("collections", "Imgs"),
                "apps": len(zelda.APPS), "menu": len(zelda.CHARACTERS) * 2, "titles": len(zelda.PEOPLE),
                "screensaver": len(zelda.SCREENSAVER_SIZES)}
        self.assertEqual({k: len(v["items"]) for k, v in self.sec.items()}, want)

    def test_icon_item_lists_both_files(self):
        item = self.items("icons")["gba"]
        small = [v[0] for v in zelda.variants() if not v[4]]
        self.assertEqual([f["path"] for f in item["files"]],
                         ["icons/gba.png", "icons/sel/gba.png"]
                         + [f"options/variants/{v}/icons/{d}gba.png" for v in small for d in ("", "sel/")])
        self.assertEqual(small, ["kelsin", "james"])
        self.assertEqual(item["files"][0]["size"], [132, 143])
        self.assertTrue(os.path.isfile(os.path.join(self.out, item["sel"])))

    def test_collection_item_lists_three_sizes(self):
        item = self.sec["collections"]["items"][0]
        cid = item["label"]
        self.assertEqual([f["path"] for f in item["files"]],
                         [f"Collections/Zelda/{d}/{cid}.png" for d in ("Imgs", "Imgs_med", "Imgs_small")])
        self.assertEqual([f["size"] for f in item["files"]], [[336, 480], [210, 300], [140, 200]])

    def test_card_previews_are_shrunk_and_full_kept(self):
        item = self.sec["systems"]["items"][0]
        self.assertAlmostEqual(item["w"], 112, delta=1)
        with Image.open(os.path.join(self.out, item["full"])) as im:
            self.assertEqual(im.size, (336, 480))

    def test_files_match_the_variants_the_build_writes(self):
        text = [v[0] for v in zelda.variants() if v[3] == "TEXT_AND_IMAGE"]
        paths = [f["path"] for i in self.sec["systems"]["items"] for f in i["files"]]
        self.assertTrue(paths)
        for vid in text:
            self.assertFalse([p for p in paths if p.startswith(f"options/variants/{vid}/icons/sel/")])
            self.assertTrue([p for p in paths if p.startswith(f"options/variants/{vid}/icons/")])
        james = [f["path"] for f in self.items("titles")["James"]["files"]]
        self.assertIn("options/variants/james/skin/bg-title.png", james)
        self.assertFalse([p for p in james if "*" in p])

    def test_write_empties_folder_and_writes_page(self):
        stale = os.path.join(self.out, "stale.txt")
        open(stale, "w").close()
        zelda_art_page.write(self.out)
        self.assertFalse(os.path.exists(stale))
        for name in ("index.html", "page.css", "page.js", "img"):
            self.assertTrue(os.path.exists(os.path.join(self.out, name)))
        self.assertEqual(len(self.data["variants"]), 8)
        self.assertNotIn("http", re.sub(r'id="page-data">.*?</script>', "", self.html, flags=re.S))
        self.assertEqual(self.data["base"]["url"], "https://github.com/spruceUI/PyUI-Themes")
        self.assertTrue(self.data["base"]["credit"])

    def test_every_item_has_a_status(self):
        for s in self.data["sections"]:
            for item in s["items"]:
                self.assertIn(item["status"], ("added", "replaces", "either"))

    def test_extra_icons_are_added_others_replace(self):
        icons = self.items("icons")
        for icon in zelda.EXTRA_ICONS:
            self.assertEqual(icons[icon]["status"], "added")
        self.assertEqual(icons["gba"]["status"], "replaces")

    def test_cards_collections_systems_added(self):
        for sid in ("menu", "systems", "collections"):
            self.assertTrue(all(i["status"] == "added" for i in self.sec[sid]["items"]), sid)

    def test_title_replaces(self):
        self.assertTrue(all(i["status"] == "replaces" for i in self.sec["titles"]["items"]))

    def test_screensaver_items_are_added(self):
        items = self.sec["screensaver"]["items"]
        for (w, h), item in zip(zelda.SCREENSAVER_SIZES, items):
            self.assertEqual(item["status"], "added")
            self.assertEqual(item["files"], [{"path": f"screensaver-{w}x{h}.png", "size": [w, h]}])

    def test_apps_either(self):
        self.assertTrue(all(i["status"] == "either" for i in self.sec["apps"]["items"]))

    def test_menu_is_character_art(self):
        self.assertEqual(self.sec["menu"]["title"], "Character art")
        self.assertEqual(set(self.items("menu")),
                         {f"{c}-{s}" for c in zelda.CHARACTERS for s in ("f", "n")})


if __name__ == "__main__":
    unittest.main()
