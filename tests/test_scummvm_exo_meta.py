import io
import json
import os
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import exo_import, inventory, scrape_plan, scrape_state, scummvm_exo_meta, upload  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "exoscummvm", "launchbox.xml")
BRAIN, FANTASY, CHEST = "Island of Dr. Brain (Floppy DOS).zip", "Fantasy Quest (Macintosh).zip", "Inside the Chest (DOS).zip"
IMAGES = {
    "Images/ScummVM/Box - Front/Fantasy Quest-01.png": b"box",
    "Images/ScummVM/Screenshot - Game Title/Fantasy Quest-01.png": b"title",
    "Images/ScummVM/Screenshot - Game Title/Inside the Chest-01.png": b"chest",
    "Images/ScummVM/Box - Front/United States/The Island of Dr. Brain-01.jpg": b"brain",
}


def xml_text():
    with open(FIXTURE, encoding="utf-8") as f:
        return f.read()


class GamesTest(unittest.TestCase):
    def test_games_by_zip_stem(self):
        found = scummvm_exo_meta.games(xml_text())
        self.assertEqual(set(found), {"island of dr. brain (floppy dos)", "fantasy quest (macintosh)", "inside the chest (dos)"})
        chest = found["inside the chest (dos)"]
        self.assertEqual((chest["name"], chest["developer"], chest["publisher"], chest["genre"], chest["releasedate"]),
                         ("Inside the Chest", "Sierra On-Line, Inc.", "Sierra On-Line, Inc.", "Adventure", "1994-01-01"))
        self.assertIn("King's Quest", chest["desc"])
        brain = found["island of dr. brain (floppy dos)"]
        self.assertEqual((brain["name"], brain["genre"]), ("The Island of Dr. Brain", "Adventure / Point & Click; Education"))

    def test_empty_fields_left_out(self):
        text = ("<LaunchBox><Game><ApplicationPath>x\\y\\Z (DOS).bat</ApplicationPath><Title>Z</Title><Notes /></Game>"
                "<Game><Title>no path</Title></Game></LaunchBox>")
        self.assertEqual(scummvm_exo_meta.games(text), {"z (dos)": {"name": "Z"}})


class CoverTest(unittest.TestCase):
    def test_box_front_before_screenshot(self):
        names = [*IMAGES, "Images/ScummVM SVN/Box - Front/Fantasy Quest-01.png"]
        self.assertEqual(scummvm_exo_meta.cover(names, "Fantasy Quest (Macintosh)", "Fantasy Quest"),
                         "Images/ScummVM/Box - Front/Fantasy Quest-01.png")

    def test_screenshot_when_no_box_and_region_folder(self):
        names = list(IMAGES)
        self.assertEqual(scummvm_exo_meta.cover(names, "Inside the Chest (DOS)", "Inside the Chest"),
                         "Images/ScummVM/Screenshot - Game Title/Inside the Chest-01.png")
        self.assertEqual(scummvm_exo_meta.cover(names, "Island of Dr. Brain (Floppy DOS)", "The Island of Dr. Brain"),
                         "Images/ScummVM/Box - Front/United States/The Island of Dr. Brain-01.jpg")

    def test_launchbox_character_replacements_and_case(self):
        names = ["Images/ScummVM SVN/Box - Front/living books_ the berenstain bears-01.jpg"]
        self.assertEqual(scummvm_exo_meta.cover(names, "Living Books (CD)", "Living Books: The Berenstain Bears"), names[0])

    def test_prebuilt_index_gives_the_same_answers(self):
        names = list(IMAGES)
        pictures = scummvm_exo_meta.index(names)
        for stem, title in (("Fantasy Quest (Macintosh)", "Fantasy Quest"), ("Inside the Chest (DOS)", "Inside the Chest"),
                            ("Island of Dr. Brain (Floppy DOS)", "The Island of Dr. Brain"), ("Nope (DOS)", "Nope")):
            self.assertEqual(scummvm_exo_meta.cover(names, stem, title, pictures=pictures),
                             scummvm_exo_meta.cover(names, stem, title))

    def test_unknown(self):
        self.assertIsNone(scummvm_exo_meta.cover(list(IMAGES), "Nope (DOS)", "Nope"))


class FillTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        scrape_state.reset()
        path = os.path.join(self.tmp.name, "meta.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xml/all/ScummVM.xml", xml_text())
            z.writestr("xml/all/ScummVM SVN.xml", "<LaunchBox></LaunchBox>")
            for name, data in IMAGES.items():
                z.writestr(name, data)
        self.pack = exo_import.Pack("scummvm", "", "", path)
        self.brain = {"name": "Island of Dr. Brain", "desc": "from ScreenScraper"}
        self.put("scrapes/scummvm/metadata.json", json.dumps({BRAIN: self.brain}).encode())
        scrape_state.mark_notgame("scummvm", CHEST, {"name": "x", "genre": "", "year": "", "desc": ""})

    def test_fills_only_what_screenscraper_missed(self):
        before = self.read_json("scrapes/scummvm/metadata.json")[BRAIN]
        self.assertEqual(scummvm_exo_meta.fill(self.pack, [BRAIN, FANTASY, CHEST], False), 3)
        meta = self.read_json("scrapes/scummvm/metadata.json")
        self.assertEqual(meta[BRAIN], before)
        self.assertEqual(meta[FANTASY]["name"], "Fantasy Quest")
        self.assertEqual(meta[CHEST]["name"], "Inside the Chest")
        self.assertEqual(meta[CHEST]["releasedate"], "1994-01-01")
        with open(os.path.join(self.root, "scrapes/scummvm/covers/Fantasy Quest (Macintosh).png"), "rb") as f:
            self.assertEqual(f.read(), b"box")
        with open(os.path.join(self.root, "scrapes/scummvm/covers/Inside the Chest (DOS).png"), "rb") as f:
            self.assertEqual(f.read(), b"chest")
        with open(os.path.join(self.root, "scrapes/scummvm/covers/Island of Dr. Brain (Floppy DOS).jpg"), "rb") as f:
            self.assertEqual(f.read(), b"brain")
        scrape_state.reset()
        self.assertNotIn(f"scummvm/{CHEST}", scrape_state.notgames())

    def test_dry_run_writes_nothing(self):
        self.assertEqual(scummvm_exo_meta.fill(self.pack, [BRAIN, FANTASY, CHEST], True), 3)
        self.assertEqual(list(self.read_json("scrapes/scummvm/metadata.json")), [BRAIN])
        self.assertFalse(os.path.exists(os.path.join(self.root, "scrapes/scummvm/covers")))
        scrape_state.reset()
        self.assertIn(f"scummvm/{CHEST}", scrape_state.notgames())

    def test_fill_adds_cover_to_existing_entry(self):
        self.assertEqual(scummvm_exo_meta.fill(self.pack, [BRAIN], False), 1)
        self.assertEqual(self.read_json("scrapes/scummvm/metadata.json")[BRAIN], {"name": "Island of Dr. Brain", "desc": "from ScreenScraper"})
        with open(os.path.join(self.root, "scrapes/scummvm/covers/Island of Dr. Brain (Floppy DOS).jpg"), "rb") as f:
            self.assertEqual(f.read(), b"brain")

    def test_fill_keeps_existing_cover(self):
        self.put("scrapes/scummvm/covers/Island of Dr. Brain (Floppy DOS).png", b"mine")
        inventory.reset()
        self.assertEqual(scummvm_exo_meta.fill(self.pack, [BRAIN], False), 0)
        self.assertFalse(os.path.exists(os.path.join(self.root, "scrapes/scummvm/covers/Island of Dr. Brain (Floppy DOS).jpg")))
        with open(os.path.join(self.root, "scrapes/scummvm/covers/Island of Dr. Brain (Floppy DOS).png"), "rb") as f:
            self.assertEqual(f.read(), b"mine")

    def test_fill_existing_entry_without_exo_cover_is_left(self):
        xml = "<LaunchBox><Game><Title>Bare</Title><ApplicationPath>x\\Bare (DOS).bat</ApplicationPath></Game></LaunchBox>"
        path = os.path.join(self.tmp.name, "bare.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xml/all/ScummVM.xml", xml)
            z.writestr("Images/ScummVM/Box - Front/Other-01.png", b"other")
        pack = exo_import.Pack("scummvm", "", "", path)
        self.put("scrapes/scummvm/metadata.json", json.dumps({"Bare (DOS).zip": {"name": "SS Name"}}).encode())
        inventory.reset()
        key = os.path.join(self.root, "scrapes/scummvm/metadata.json")
        before = os.stat(key).st_mtime_ns
        self.assertEqual(scummvm_exo_meta.fill(pack, ["Bare (DOS).zip"], False), 0)
        self.assertEqual(os.stat(key).st_mtime_ns, before)
        self.assertFalse(os.path.exists(os.path.join(self.root, "scrapes/scummvm/covers")))

    def test_known_game_gets_no_title_screen_as_cover(self):
        xml = "<LaunchBox><Game><Title>Bare</Title><ApplicationPath>x\\Bare (DOS).bat</ApplicationPath></Game></LaunchBox>"
        path = os.path.join(self.tmp.name, "bare.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xml/all/ScummVM.xml", xml)
            z.writestr("Images/ScummVM/Screenshot - Game Title/Bare-01.png", b"title")
        pack = exo_import.Pack("scummvm", "", "", path)
        self.put("scrapes/scummvm/metadata.json", json.dumps({"Bare (DOS).zip": {"name": "SS Name"}}).encode())
        inventory.reset()
        self.assertEqual(scummvm_exo_meta.fill(pack, ["Bare (DOS).zip"], False), 0)
        self.assertFalse(os.path.exists(os.path.join(self.root, "scrapes/scummvm/covers")))

    def test_failed_cover_uploads_are_reported(self):
        failures = []
        with mock.patch.object(upload, "run_uploads", return_value=1), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            scummvm_exo_meta.fill(self.pack, [BRAIN], False, failures=failures)
        self.assertEqual(failures, ["scrapes/scummvm/covers/Island of Dr. Brain (Floppy DOS).jpg"])

    def test_fill_keeps_entries_written_meanwhile(self):
        real, calls = scrape_plan.load_metadata, []

        def load(system, fresh=False):
            calls.append(system)
            if len(calls) == 2:  # another machine scrapes during the extraction
                self.put("scrapes/scummvm/metadata.json", json.dumps({BRAIN: self.brain, "New.zip": {"name": "New"}}).encode())
            return real(system, fresh)
        with mock.patch.object(scrape_plan, "load_metadata", load):
            scummvm_exo_meta.fill(self.pack, [FANTASY], False)
        self.assertEqual(set(self.read_json("scrapes/scummvm/metadata.json")), {BRAIN, FANTASY, "New.zip"})

    def test_fill_never_overwrites_cover_of_non_game(self):
        self.put("scrapes/scummvm/covers/Inside the Chest (DOS).png", b"mine")
        inventory.reset()
        self.assertEqual(scummvm_exo_meta.fill(self.pack, [CHEST], False), 1)
        self.assertEqual(self.read_json("scrapes/scummvm/metadata.json")[CHEST]["name"], "Inside the Chest")
        with open(os.path.join(self.root, "scrapes/scummvm/covers/Inside the Chest (DOS).png"), "rb") as f:
            self.assertEqual(f.read(), b"mine")

    def test_dos_exo_meta(self):
        self.assertEqual(exo_import.EXO_META["dos"], exo_import.ExoMeta(
            ("Content", "XODOSMetadata.zip"), ("xml/all/MS-DOS.xml",),
            ("Images/MS-DOS/Box - Front/", "Images/MS-DOS/Screenshot - Game Title/")))

    def test_zip_unknown_to_exo_is_left_alone(self):
        self.assertEqual(scummvm_exo_meta.fill(self.pack, ["Other (DOS).zip"], False), 0)
        self.assertEqual(list(self.read_json("scrapes/scummvm/metadata.json")), [BRAIN])

APPLE_XML = """<LaunchBox><Game><Title>Bouncin' Ferno II</Title><Notes>A bouncy game.</Notes><Developer>Dev</Developer>
<Publisher>Pub</Publisher><ReleaseDate>1992-03-04T00:00:00-05:00</ReleaseDate>
<ApplicationPath>eXo\\eXoAppleIIGS\\!appleiigs\\Bouncin' Ferno II (1992)\\Bouncin' Ferno II (1992).bat</ApplicationPath></Game>
<Game><Title>Known</Title><ApplicationPath>eXo\\x\\Known (1990).bat</ApplicationPath></Game></LaunchBox>"""


class FillAppleTest(helpers.StorageDir):
    def test_fill_apple2gs(self):
        inventory.reset()
        self.addCleanup(inventory.reset)
        scrape_state.reset()
        path = os.path.join(self.tmp.name, "apple.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xml/all/Apple IIGS.xml", APPLE_XML)
            z.writestr("Images/Apple IIGS/Box - Front/North America/Bouncin_ Ferno II-01.png", b"box")
        pack = exo_import.Pack("apple2gs", "", "", path, "apple2gs")
        ferno, known = "Bouncin' Ferno II (1992).zip", "Known (1990).zip"
        self.put("scrapes/apple2gs/metadata.json", json.dumps({known: {"name": "From ScreenScraper"}}).encode())
        kind = exo_import.EXO_META["apple2gs"]
        n = scummvm_exo_meta.fill(pack, [ferno, known], False, kind.xmls, kind.folders, system="apple2gs")
        self.assertEqual(n, 1)
        meta = self.read_json("scrapes/apple2gs/metadata.json")
        self.assertEqual(meta[known], {"name": "From ScreenScraper"})
        self.assertEqual(meta[ferno]["name"], "Bouncin' Ferno II")
        self.assertEqual(meta[ferno]["desc"], "A bouncy game.")
        with open(os.path.join(self.root, "scrapes/apple2gs/covers/Bouncin' Ferno II (1992).png"), "rb") as f:
            self.assertEqual(f.read(), b"box")


if __name__ == "__main__":
    unittest.main()
