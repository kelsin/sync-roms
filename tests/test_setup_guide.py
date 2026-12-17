import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import update_setup_guide  # noqa: E402


class SetupGuideTest(unittest.TestCase):
    def test_device_list_matches_devices_json(self):
        with open(update_setup_guide.GUIDE) as f:
            html = f.read()
        self.assertEqual(update_setup_guide.embedded(html), update_setup_guide.devices_json(),
                         "run tools/update_setup_guide.py")

    def test_device_systems_match_device_systems_json(self):
        with open(update_setup_guide.GUIDE) as f:
            html = f.read()
        self.assertEqual(update_setup_guide.embedded(html, update_setup_guide.SYSTEMS_BLOCK),
                         update_setup_guide.systems_json(), "run tools/update_setup_guide.py")

    def test_guide_knows_nextui_layout_on_linux(self):
        with open(update_setup_guide.GUIDE) as f:
            html = f.read()
        self.assertIn('nextui: "NextUI"', html)
        platform_of = html.split("function platformOf", 1)[1].split("\n}\n", 1)[0]
        self.assertNotIn("nextui", platform_of)  # falls through to the "linux" default
        self.assertTrue(platform_of.rstrip().endswith('return "linux";'))

    def test_every_layout_is_known_and_hotkeys_cover_their_layouts(self):
        import json
        import re
        with open(update_setup_guide.GUIDE) as f:
            html = f.read()

        def keys(name):
            block = html.split(f"const {name} = {{", 1)[1].split("\n};", 1)[0]
            return set(re.findall(r"^  (\w+): ", block, re.M))

        with open(os.path.join(os.path.dirname(update_setup_guide.GUIDE), "layouts.json")) as f:
            layouts = set(json.load(f))
        self.assertLessEqual(layouts, keys("LAYOUTS"))
        hotkey = set(re.findall(r"(\w+): \"", html.split("const HOTKEY = {", 1)[1].split("};", 1)[0]))
        self.assertEqual(hotkey, keys("HOTKEY_LAYOUT"))
        # The Hotkeys section indexes both tables by layout, so it must be limited to layouts they have.
        hotkeys = html.split('id: "hotkeys",', 1)[1].split("items:", 1)[0]
        self.assertIn("when: { layout: Object.keys(HOTKEY_LAYOUT) }", hotkeys)

    def test_hotkey_scheme_matches_data(self):
        import json
        import re
        with open(update_setup_guide.GUIDE) as f:
            html = f.read()
        block = html.split("const HOTKEY_SCHEME = [", 1)[1].split("];", 1)[0]
        with open(os.path.join(os.path.dirname(update_setup_guide.GUIDE), "hotkeys.json")) as f:
            scheme = json.load(f)["scheme"]
        self.assertEqual(re.findall(r'\["([^"]+)", "([^"]+)"\]', block),
                         [(e["action"], e["button"]) for e in scheme])

    def test_no_unverified_hotkey_text(self):
        with open(update_setup_guide.GUIDE) as f:
            html = f.read()
        hotkeys = html.split("// Hotkeys:", 1)[1].split("const SECTIONS", 1)[0]
        for word in ("unverified", "unconfirmed", "couldn't", "weren't documented"):
            self.assertNotIn(word, hotkeys)

    def test_cores_section_matches_spruce_syncthing(self):
        import json
        with open(update_setup_guide.GUIDE) as f:
            html = f.read()
        with open(os.path.join(os.path.dirname(update_setup_guide.GUIDE), "syncthing.json")) as f:
            cores = json.load(f)["cores"]
        ra_cores = html.split("const RA_CORES = [", 1)[1].split("\n];", 1)[0]
        for core in set(cores.values()):
            self.assertIn(f'core: "{core}"', ra_cores)
        self.assertIn("jkx7j-mnlfo", html)
        self.assertIn("w5nqg-xmpq6", html)

    def test_cores_are_alphabetical(self):
        import re
        with open(update_setup_guide.GUIDE) as f:
            html = f.read()
        ra_cores = html.split("const RA_CORES = [", 1)[1].split("\n];", 1)[0]
        names = re.findall(r'name: "([^"]+)"', ra_cores)
        self.assertEqual(names, sorted(names, key=str.casefold))

    def test_guide_command_opens_a_copy_with_your_cards(self):
        import json
        import re
        from unittest import mock
        from sync_roms import commands, store
        store.write_cards({"Main": {"device": "trimui-brick-pro", "layout": "spruce"},
                           "Friend": {"device": "trimui-brick-pro", "layout": "spruce", "guest": True}})
        with mock.patch("webbrowser.open", return_value=True) as opened:
            self.assertEqual(commands.run(["guide"]), 0)
        url = opened.call_args[0][0]
        self.assertTrue(url.startswith("file://") and url.endswith("/cache/setup-guide.html"))
        with open(os.path.join(store.cache_dir(), "setup-guide.html")) as f:
            html = f.read()
        cards = json.loads(re.search(r'id="cards-data">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(cards, [{"name": "Main", "device": "trimui-brick-pro", "layout": "spruce", "systems": []}])

    def test_guide_cards_list_the_systems_they_have_games_for(self):
        import json
        import re
        from unittest import mock
        from sync_roms import collections, commands, store
        collections.save_collection({"id": "rpgs", "name": "RPGs", "games": [{"title": "Golden Sun", "system": "gba", "bucket": "gba/gs.zip"}]})
        store.write_cards({"Main": {"device": "retroid-pocket-5", "layout": "esde", "collections": ["rpgs"],
                                    "systems_off": ["snes"],
                                    "games": {"nes": [{"title": "Zelda", "bucket": "nes/zelda.zip"}],
                                              "psx": {"full_system": True}, "n64": [],
                                              "snes": [{"title": "Mario", "bucket": "snes/mario.zip"}]}}})
        with mock.patch("webbrowser.open", return_value=True):
            self.assertEqual(commands.run(["guide"]), 0)
        with open(os.path.join(store.cache_dir(), "setup-guide.html")) as f:
            html = f.read()
        cards = json.loads(re.search(r'id="cards-data">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(sorted(cards[0]["systems"]), ["gba", "nes", "psx"])

    def _guide_bezels(self, devices):
        import contextlib
        import io
        import json
        import re
        from unittest import mock
        from sync_roms import commands, store
        with mock.patch("webbrowser.open", return_value=True), \
                mock.patch("sync_roms.bezels.devices", **devices), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(commands.run(["guide"]), 0)
        with open(os.path.join(store.cache_dir(), "setup-guide.html")) as f:
            return json.loads(re.search(r'id="bezels-data">(.*?)</script>', f.read(), re.S).group(1))

    def test_guide_command_lists_devices_with_bezels(self):
        self.assertEqual(self._guide_bezels({"return_value": ["magicx-zero40"]}), ["magicx-zero40"])

    def test_guide_command_lists_devices_with_overlays(self):
        from unittest import mock
        listing = {"os/overlays/640x480/germantacos/gb/a.cfg": 1}
        with mock.patch("sync_roms.overlays.listing", return_value=listing):
            got = self._guide_bezels({"return_value": ["magicx-zero40"]})
        self.assertEqual(got, sorted(set(got)))
        for device in ("magicx-zero40", "miyoo-a30", "anbernic-rg-28xx"):  # bezels, then the two 640x480 devices
            self.assertIn(device, got)
        for device in ("anbernic-rg-cube", "retroid-pocket-5"):  # 720x720 and 1920x1080
            self.assertNotIn(device, got)

    def test_guide_bezels_section_explains_overlay_setup(self):
        with open(update_setup_guide.GUIDE) as f:
            html = f.read()
        sec = html[html.index('id: "bezels"'):html.index('id: "hotkeys"')]
        for word in ("Save Core Overrides", "int-", "off-"):
            self.assertIn(word, sec)

    def test_guide_command_survives_unreadable_storage(self):
        self.assertEqual(self._guide_bezels({"side_effect": OSError("unmounted")}), [])

    def test_packaged_page_names_no_bezel_devices(self):
        with open(update_setup_guide.GUIDE) as f:
            self.assertIn('id="bezels-data">[]</script>', f.read())

    def test_packaged_page_holds_no_cards(self):
        with open(update_setup_guide.GUIDE) as f:
            self.assertIn('id="cards-data">[]</script>', f.read())


if __name__ == "__main__":
    unittest.main()
