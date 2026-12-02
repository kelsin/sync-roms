import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import isolate  # noqa: E402,F401
from sync_roms import scummvm_compat, store  # noqa: E402
import update_scummvm_compat  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "exoscummvm", "compat-page.html")


class ParsePage(unittest.TestCase):
    def test_ids_and_levels(self):
        with open(FIXTURE, encoding="utf-8") as f:
            got = update_scummvm_compat.parse_page(f.read())
        self.assertEqual(got, {
            "cine:os": "Good", "cruise:cruise": "Excellent", "wintermute:awakening": "Broken",
            "director:fukuokagoround": "Bugged", "gob:crousti": "Untested"})


class Runs(unittest.TestCase):
    def setUp(self):
        self.data = scummvm_compat.data()

    def of(self, release, level):
        return next(k for k, v in sorted(self.data[release].items()) if v == level)

    def test_versions_are_in_the_data(self):
        versions = store.repo_json("systems")
        versions = next(s for s in versions if s["bucket"] == "scummvm")["versions"]
        self.assertTrue(versions)
        for layout, release in versions.items():
            self.assertIn(release, self.data, layout)
        self.assertEqual(set(self.data) - {"note"}, set(versions.values()))

    def test_release(self):
        self.assertEqual(scummvm_compat.release("knulli"), "2.9.0")
        self.assertIsNone(scummvm_compat.release("full"))
        self.assertIsNone(scummvm_compat.release("nextui"))

    def test_listed_broken_and_unlisted(self):
        self.assertTrue(scummvm_compat.runs("knulli", self.of("2.9.0", "Excellent")))
        self.assertTrue(scummvm_compat.runs("knulli", self.of("2.9.0", "Bugged")))
        self.assertFalse(scummvm_compat.runs("esde", self.of("2026.4.0", "Broken")))  # only the newest page lists Broken games
        self.assertFalse(scummvm_compat.runs("knulli", "nosuch:game"))

    def test_no_version_hides_nothing(self):
        self.assertTrue(scummvm_compat.runs("full", "x:y"))
        self.assertTrue(scummvm_compat.runs("nextui", "x:y"))


if __name__ == "__main__":
    unittest.main()
