import json
import os
import re
import tempfile
import unittest

import helpers  # noqa: F401

from sync_roms import devices_page, store, systems_page


def build(module):
    tmp = tempfile.TemporaryDirectory()
    out = os.path.join(tmp.name, "out")
    module.write(out)
    with open(os.path.join(out, "index.html"), encoding="utf-8") as f:
        html = f.read()
    return tmp, out, html, json.loads(re.search(r'id="page-data">(.*?)</script>', html, re.S).group(1))


class DevicesPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.out, cls.html, cls.data = build(devices_page)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_files_written(self):
        self.assertEqual(sorted(os.listdir(self.out)), ["index.html", "page.css", "page.js"])
        self.assertNotIn("http://", self.html.replace("http://www.w3.org", ""))

    def test_every_device_with_its_systems(self):
        devices = store.repo_json("devices")
        self.assertEqual([d["id"] for d in self.data["devices"]], [d["id"] for d in devices])
        known = {s["bucket"] for s in store.repo_json("systems")}
        defaults = store.device_defaults()
        for d in self.data["devices"]:
            self.assertEqual([s["id"] for s in d["systems"]], defaults[d["id"]]["systems"])
            self.assertLessEqual({s["id"] for s in d["systems"]}, known)
            self.assertEqual({s["id"] for s in d["systems"] if s["match"]},
                             store.recommended_systems(next(x for x in devices if x["id"] == d["id"]), store.repo_json("systems")))

    def test_flags_and_screens(self):
        by_id = {d["id"]: d for d in self.data["devices"]}
        self.assertIn("Dual screen", by_id["anbernic-rg-ds"]["flags"])
        self.assertEqual(by_id["anbernic-rg-ds"]["resolution2"], "640x480")
        self.assertIn("PortMaster", by_id["anbernic-rg-cubexx"]["flags"])
        self.assertIn("WiFi 2.4 GHz only", by_id["anbernic-rg-cubexx"]["flags"])
        self.assertTrue(set(self.data["layouts"]) >= {f for d in self.data["devices"] for f in d["firmwares"]})

    def test_personal_overlay_ignored(self):
        overlay = {"anbernic-rg-cube": {"add": [], "remove": ["gba"]}}
        path = os.path.join(store.data_dir(), "device-systems.json")
        os.makedirs(store.data_dir(), exist_ok=True)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        store.write_json(path, overlay)
        self.assertEqual(devices_page.page_data()["devices"][0]["systems"], self.data["devices"][0]["systems"])


class SystemsPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp, cls.out, cls.html, cls.data = build(systems_page)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_files_written(self):
        self.assertEqual(sorted(os.listdir(self.out)), ["index.html", "page.css", "page.js"])

    def test_every_system_and_links(self):
        systems = store.repo_json("systems")
        self.assertEqual([s["id"] for s in self.data["systems"]], [s["bucket"] for s in systems])
        devices = {d["id"] for d in store.repo_json("devices")}
        layouts = set(self.data["layouts"])
        for s in self.data["systems"]:
            self.assertEqual(set(s["folders"]), layouts)
            self.assertLessEqual({d["id"] for d in s["devices"]}, devices)
        gba = next(s for s in self.data["systems"] if s["id"] == "gba")
        self.assertTrue(gba["devices"])

    def test_device_links_match_recommendations(self):
        defaults = store.device_defaults()
        for s in self.data["systems"]:
            want = [d for d, e in defaults.items() if s["id"] in e["systems"]]
            self.assertEqual(sorted(d["id"] for d in s["devices"]), sorted(want))


if __name__ == "__main__":
    unittest.main()
