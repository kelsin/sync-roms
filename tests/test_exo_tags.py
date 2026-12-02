import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
from sync_roms import exo_import, exo_tags, ignore, inventory, store  # noqa: E402

MAPPING = {
    "tags": {"quest": {"name": "Quest", "emoji": "🗡️", "description": "Quests"}},
    "series": {"Quest series": ["quest"], "Skip me": [], "Hero series": []},
    "genres": {"Role-Playing": ["rpg"], "Shooter": ["fps"]},
}


def game(path, title, series="", genre=""):
    return (f"<Game><ApplicationPath>{path}</ApplicationPath><Title>{title}</Title><Series>{series}</Series>"
            f"<Genre>{genre}</Genre></Game>")


XML = "<LaunchBox>" + "".join([
    game(r"eXo\eXoDOS\!dos\alpha\Alpha Quest (1990).bat", "Alpha Quest", "Quest series; Playlist: Roland MT-32",
         "Role-Playing; Shooter"),
    game(r"eXo\eXoDOS\!dos\beta\Beta Run (1992).bat", "Beta Run", "Hero series", "Role-Playing"),
    game(r"eXo\eXoDOS\!dos\own\Owned (1990).bat", "Owned", "Quest series", "Role-Playing"),
    game(r"eXo\eXoDOS\!dos\dec\Declined (1991).bat", "Declined", "", "Shooter"),
    game(r"eXo\eXoDOS\!dos\nozip\No Zip (1993).bat", "No Zip", "", "Shooter"),
    game(r"eXo\eXoDOS\!dos\mys\Mystery (1994).bat", "Mystery", "Mystery series", "Bowling"),
    game(r"eXo\eXoDOS\!dos\x.exe", "Not a bat", "Quest series", "Shooter"),
]) + "</LaunchBox>"
SVM_XML = "<LaunchBox>" + game(r"eXo\eXoScummVM\Gamma\Gamma.bat", "Gamma", "", "Role-Playing") + "</LaunchBox>"


def zipped(path, members):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for name, text in members.items():
            z.writestr(name, text)


class Base(unittest.TestCase):
    def setUp(self):
        data_dir = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(store, "data_dir", return_value=data_dir))
        self.root = helpers.storage_tags(self, {
            "tags": {"rpg": {"name": "RPG", "emoji": "🧙"}, "fps": {"name": "FPS", "emoji": "🔫"}},
            "games": {"dos/Owned (1990).zip": {"tags": ["rpg"]}},
            "declined": {"dos/Declined (1991).zip": ["fps"]}})
        for key in ("dos/Alpha Quest (1990).zip", "dos/BETA RUN (1992).zip", "dos/Owned (1990).zip",
                    "dos/Declined (1991).zip", "dos/Ignored (1995).zip", "scummvm/Gamma.zip"):
            helpers.touch(os.path.join(self.root, key))
        helpers.touch(os.path.join(self.root, "scrapes/dos/metadata.json"),
                      json.dumps({"BETA RUN (1992).zip": {"genre": "Action"}}))
        helpers.touch(os.path.join(self.root, "scrapes/scummvm/metadata.json"),
                      json.dumps({"Gamma.zip": {"genre": "Role-Playing"}}))
        helpers.touch(os.path.join(self.root, "ignored.json"), json.dumps({"dos": ["Ignored (1995).zip"]}))
        ignore.reset()
        self.addCleanup(ignore.reset)
        inventory.reset()
        self.enterContext(mock.patch.object(
            store, "repo_json", lambda name: MAPPING if name == "exo-tags" else []))


class Read(Base):
    def test_read_games_splits_and_drops_playlists(self):
        games = exo_tags.read_games(XML)
        self.assertEqual(games["alpha quest (1990)"], {
            "stem": "Alpha Quest (1990)", "series": ["Quest series"], "genres": ["Role-Playing", "Shooter"],
            "genre": "Role-Playing; Shooter"})
        self.assertNotIn("x", games)
        self.assertEqual(len(games), 6)

    def test_pack_games_matches_case_and_keeps_storage_spelling(self):
        xml = XML.replace("</LaunchBox>", game(r"a\Beta Run (1992).bat", "x") + game(r"a\Ignored (1995).bat", "i")
                          + "</LaunchBox>")
        top = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, top)
        pack = exo_import.Pack("dos", os.path.join(top, "eXo", "eXoDOS"), "m")
        zipped(os.path.join(top, "Content", "XODOSMetadata.zip"), {"xml/all/MS-DOS.xml": xml})
        found, missing = exo_tags.pack_games(pack)
        self.assertIn("dos/BETA RUN (1992).zip", found)
        self.assertNotIn("dos/Ignored (1995).zip", found)
        self.assertEqual(missing, 3)  # No Zip, Mystery, Ignored (ignored zips aren't in storage's listing)
        self.assertEqual(set(found), {"dos/Alpha Quest (1990).zip", "dos/BETA RUN (1992).zip", "dos/Owned (1990).zip",
                                      "dos/Declined (1991).zip"})

    def test_xml_source_dos_and_scummvm(self):
        top = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, top)
        dos = exo_import.Pack("dos", os.path.join(top, "eXo", "eXoDOS"), "m")
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
            exo_tags.xml_source(dos)
        self.assertEqual(cm.exception.code, 2)
        zipped(os.path.join(top, "Content", "XODOSMetadata.zip"), {})
        self.assertEqual(exo_tags.xml_source(dos), (os.path.join(top, "Content", "XODOSMetadata.zip"),
                                                    ("xml/all/MS-DOS.xml",)))
        zipped(os.path.join(top, "i.zip"), {})
        svm = exo_import.Pack("scummvm", os.path.join(top, "eXo", "eXoScummVM"), "m", os.path.join(top, "i.zip"))
        self.assertEqual(exo_tags.xml_source(svm)[0], os.path.join(top, "i.zip"))
        self.assertEqual(exo_tags.xml_source(svm)[1], exo_tags.scummvm_exo_meta.XMLS)
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
            exo_tags.xml_source(svm._replace(images=None))
        self.assertEqual(cm.exception.code, 2)

    def test_norm(self):
        self.assertEqual(exo_tags.norm("Ghost 'N Goblins series", exo=True), exo_tags.norm("Ghosts'n Goblins"))
        self.assertEqual(exo_tags.norm("Double Dragon series", exo=True), exo_tags.norm("Double Dragon"))
        self.assertEqual(exo_tags.norm("Star Trek universe", exo=True), exo_tags.norm("Star Trek"))


class Suggest(Base):
    def games(self, **extra):
        games = {
            "dos/Alpha Quest (1990).zip": {"stem": "Alpha Quest (1990)", "series": ["Quest series"],
                                           "genres": ["Role-Playing"], "genre": "Role-Playing"},
            "dos/BETA RUN (1992).zip": {"stem": "Beta Run (1992)", "series": [], "genres": ["Shooter"],
                                        "genre": "Shooter"},
            "dos/Owned (1990).zip": {"stem": "Owned (1990)", "series": ["Quest series"],
                                     "genres": ["Role-Playing"], "genre": "Role-Playing"},
            "dos/Declined (1991).zip": {"stem": "Declined (1991)", "series": [], "genres": ["Shooter"],
                                        "genre": "Shooter"},
            "scummvm/Gamma.zip": {"stem": "Gamma", "series": [], "genres": ["Role-Playing"], "genre": "Role-Playing"},
        }
        games.update(extra)
        return games

    def run_suggest(self, games=None, mapping=MAPPING, collections=(), declined_picks=None):
        return exo_tags.suggest(games or self.games(), mapping, list(collections), declined_picks or {})

    def test_series_and_genre_tags(self):
        out = self.run_suggest()
        self.assertEqual(out["tags"]["dos/Alpha Quest (1990).zip"], ["quest", "rpg"])
        self.assertEqual(out["new_tags"], ["quest"])

    def test_genre_skipped_when_screenscraper_has_one(self):
        self.assertNotIn("dos/BETA RUN (1992).zip", self.run_suggest()["tags"])

    def test_genre_kept_when_scraped_genre_is_exos(self):
        self.assertEqual(self.run_suggest()["tags"]["scummvm/Gamma.zip"], ["rpg"])

    def test_existing_and_declined_left_out(self):
        out = self.run_suggest()
        self.assertNotIn("dos/Declined (1991).zip", out["tags"])
        self.assertEqual(out["tags"].get("dos/Owned (1990).zip"), ["quest"])

    def test_unknown_values_counted(self):
        extra = {"dos/Mystery (1994).zip": {"stem": "Mystery (1994)", "series": ["Mystery series"],
                                            "genres": ["Bowling"], "genre": "Bowling"}}
        out = self.run_suggest(self.games(**extra))
        self.assertEqual(out["unknown_series"], {"Mystery series": 1})
        self.assertEqual(out["unknown_genres"], {"Bowling": 1})

    def test_bad_id_dropped(self):
        extra = {"dos/Hero (1999).zip": {"stem": "Hero (1999)", "series": ["Hero series"], "genres": [], "genre": ""}}
        mapping = {**MAPPING, "series": {**MAPPING["series"], "Hero series": ["nope"]}}
        out = self.run_suggest(self.games(**extra), mapping)
        self.assertNotIn("dos/Hero (1999).zip", out["tags"])
        self.assertEqual(out["bad_ids"], ["nope"])

    def test_collection_picks(self):
        col = {"id": "quest-col", "name": "Quest",
               "games": [{"system": "dos", "bucket": "dos/Owned (1990).zip"}]}
        out = self.run_suggest(collections=[col])
        self.assertEqual(out["picks"], {"quest-col": ["dos/Alpha Quest (1990).zip"]})
        out = self.run_suggest(collections=[col], declined_picks={"quest-col": ["dos/Alpha Quest (1990).zip"]})
        self.assertEqual(out["picks"], {})


if __name__ == "__main__":
    unittest.main()
