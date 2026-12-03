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
from test_exo_torrent import torrent  # noqa: E402
from sync_roms import scummvm_exo_meta  # noqa: E402
from sync_roms import collections, commands, edit, exo_tags, exo_torrent, ignore, inventory, s3, store, tags, ui  # noqa: E402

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
        self.addCleanup(setattr, ignore, "_keys", frozenset())  # back to isolate's empty ignore list
        inventory.reset()
        self.enterContext(mock.patch.object(
            store, "repo_json", lambda name: MAPPING if name == "exo-tags" else []))

    def put_torrent(self, pack="eXoDOS", xml=XML):
        """Store os/exo/<pack>.torrent and the pack's metadata zip (xml None: no zip); the Torrent."""
        helpers.touch(os.path.join(self.root, f"os/exo/{pack}.torrent"),
                      torrent(pack, [(f"eXo/{pack}/A.zip", 1)]))
        if xml is not None:
            name, member = (("XODOSMetadata.zip", "xml/all/MS-DOS.xml") if pack == "eXoDOS"
                            else ("XOScummVMMetadata.zip", scummvm_exo_meta.XMLS[0]))
            zipped(os.path.join(self.root, f"os/exo/{pack}/Content/{name}"), {member: xml})
        inventory.reset()
        return exo_torrent.read_stored(pack)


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
        found, missing = exo_tags.pack_games(self.put_torrent(xml=xml))
        self.assertIn("dos/BETA RUN (1992).zip", found)
        self.assertNotIn("dos/Ignored (1995).zip", found)
        self.assertEqual(missing, 3)  # No Zip, Mystery, Ignored (ignored zips aren't in storage's listing)
        self.assertEqual(set(found), {"dos/Alpha Quest (1990).zip", "dos/BETA RUN (1992).zip", "dos/Owned (1990).zip",
                                      "dos/Declined (1991).zip"})

    def test_xml_source_dos_and_scummvm(self):
        dos = self.put_torrent(xml=None)
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()), exo_tags.xml_source(dos):
            pass
        self.assertEqual(cm.exception.code, 2)
        dos = self.put_torrent(xml="<LaunchBox/>")
        with exo_tags.xml_source(dos) as (path, members):
            self.assertEqual(path, os.path.normpath(os.path.join(self.root, "os/exo/eXoDOS/Content/XODOSMetadata.zip")))
            self.assertEqual(members, ("xml/all/MS-DOS.xml",))
        svm = self.put_torrent("eXoScummVM", SVM_XML)
        with exo_tags.xml_source(svm) as (path, members):
            self.assertEqual(path, os.path.normpath(os.path.join(self.root, "os/exo/eXoScummVM/Content/XOScummVMMetadata.zip")))
            self.assertEqual(members, scummvm_exo_meta.XMLS)

    def test_xml_source_reads_a_zip_the_stale_cache_lacks(self):
        dos = self.put_torrent(xml=None)
        with contextlib.redirect_stdout(io.StringIO()):
            inventory.update(True)  # a cache without the metadata zip
        zipped(os.path.join(self.root, "os/exo/eXoDOS/Content/XODOSMetadata.zip"), {"xml/all/MS-DOS.xml": XML})
        with exo_tags.xml_source(dos) as (path, _):
            self.assertEqual(path, os.path.normpath(os.path.join(self.root, "os/exo/eXoDOS/Content/XODOSMetadata.zip")))

    def test_pack_games_bad_zip_fails_naming_it(self):
        t = self.put_torrent(xml=None)
        path = os.path.join(self.root, "os/exo/eXoDOS/Content/XODOSMetadata.zip")
        os.makedirs(os.path.dirname(path))
        with open(path, "wb") as f:
            f.write(b"garbage")
        inventory.reset()
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(err):
            exo_tags.pack_games(t)
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("eXoDOS", err.getvalue())
        zipped(path, {"xml/all/MS-DOS.xml": "<LaunchBox><Game>"})
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
            exo_tags.pack_games(t)
        self.assertEqual(cm.exception.code, 2)

    def test_declined_picks_wrong_shape_fails(self):
        path = os.path.join(store.data_dir(), "exo-declined.json")
        for bad in ('[1]', '{"a": "b"}', '{"a": [1]}', '{"a": null}'):
            with open(path, "w", encoding="utf-8") as f:
                f.write(bad)
            with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
                exo_tags.load_declined_picks()
            self.assertEqual(cm.exception.code, 1, bad)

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

    def test_empty_variants_series_never_matches_a_collection(self):
        mapping = {**MAPPING, "series": {**MAPPING["series"], "Foo variants": []}}
        games = {"dos/F.zip": {"stem": "F", "series": ["Foo variants"], "genres": [], "genre": ""}}
        col = {"id": "foo", "name": "Foo", "games": []}
        self.assertEqual(exo_tags.suggest(games, mapping, [col], {})["picks"], {})
        mapping["series"]["Foo variants"] = ["quest"]
        self.assertEqual(exo_tags.suggest(games, mapping, [col], {})["picks"], {"foo": ["dos/F.zip"]})

    def test_collection_picks(self):
        col = {"id": "quest-col", "name": "Quest",
               "games": [{"system": "dos", "bucket": "dos/Owned (1990).zip"}]}
        out = self.run_suggest(collections=[col])
        self.assertEqual(out["picks"], {"quest-col": ["dos/Alpha Quest (1990).zip"]})
        out = self.run_suggest(collections=[col], declined_picks={"quest-col": ["dos/Alpha Quest (1990).zip"]})
        self.assertEqual(out["picks"], {})


class Command(Base):
    def setUp(self):
        super().setUp()
        self.pack = "eXoDOS"
        self.put_torrent()
        self.col = {"id": "quest-col", "name": "Quest", "games": [{"system": "dos", "bucket": "dos/Owned (1990).zip"}]}
        collections.save_collection(self.col)
        self.enterContext(mock.patch.object(ui, "ASSUME_YES", False))
        self.enterContext(mock.patch.object(ui, "has_terminal", return_value=True))
        self.declined_path = os.path.join(store.data_dir(), "exo-declined.json")
        helpers.touch(os.path.join(self.root, "dos/Mystery (1994).zip"))  # unknown series and genre, no suggestion
        inventory.reset()

    def run_cmd(self, *flags, uncheck=(), confirm=True, pack=...):
        """`exo tags PACK` with the rows whose Tag cell contains one of uncheck switched off: (code, stdout, stderr,
        the Tag cells shown)."""
        shown = []

        def fake(title, rows, **kw):
            for row, cells in zip(rows, kw["extra_cells"]):
                shown.append(cells[0][0].strip())
                if any(u in cells[0][0] for u in uncheck):
                    row[0]["games"] = []
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(edit, "toggle_games", fake), mock.patch.object(ui, "confirm", return_value=confirm), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = commands.run(["exo", "tags", *([self.pack] if pack is ... else []), *flags])
        tags.reset()
        return code, out.getvalue(), err.getvalue(), shown

    def state(self):
        with open(os.path.join(self.root, tags.KEY), encoding="utf-8") as f:
            text = f.read()
        with open(os.path.join(collections.collections_dir(), "quest-col.json"), encoding="utf-8") as f:
            return text, f.read(), os.path.exists(self.declined_path)

    def col_keys(self):
        return [g["bucket"] for g in next(c for c in collections.load_collections() if c["id"] == "quest-col")["games"]]

    def test_dry_run_writes_nothing(self):
        before = self.state()
        code, out, _, shown = self.run_cmd("--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(shown, [])
        self.assertEqual(self.state(), before)
        self.assertFalse(before[2])
        self.assertIn("Mystery series", out)
        self.assertIn("Bowling", out)

    def test_yes_accepts_all(self):
        with mock.patch.object(ui, "has_terminal", return_value=False):
            code, _, _, shown = self.run_cmd("--yes")
        self.assertEqual(code, 0)
        self.assertEqual(shown, [])
        self.assertEqual(tags.tags_of("dos/Alpha Quest (1990).zip"), ["fps", "quest", "rpg"])
        self.assertEqual(tags.all_tags()["quest"], MAPPING["tags"]["quest"])
        self.assertIn("dos/Alpha Quest (1990).zip", self.col_keys())
        entry = next(c for c in collections.load_collections() if c["id"] == "quest-col")["games"][-1]
        self.assertEqual(entry, {"title": "Alpha Quest (1990)", "system": "dos", "bucket": "dos/Alpha Quest (1990).zip"})

    def test_list_rows_and_columns(self):
        _, _, _, shown = self.run_cmd(confirm=False)
        self.assertEqual(shown, ["🔫 FPS", "🗡️ Quest (new)", "🗡️ Quest (new)", "📚 Quest", "🧙 RPG"])

    def test_collection_reloaded_before_saving_picks(self):
        def edited(*a, **k):  # the collection changes on disk while the question is open
            col = {**self.col, "games": self.col["games"] + [
                {"title": "Mine", "system": "dos", "bucket": "dos/Mine.zip"},
                {"title": "A", "system": "dos", "bucket": "dos/Alpha Quest (1990).zip"}]}
            collections.save_collection(col)
            return True
        with mock.patch.object(ui, "has_terminal", return_value=True):
            self.run_cmd(confirm=False)
            with mock.patch.object(edit, "toggle_games", lambda *a, **k: None), \
                    mock.patch.object(ui, "confirm", edited), contextlib.redirect_stdout(io.StringIO()):
                commands.run(["exo", "tags", self.pack])
        keys = self.col_keys()
        self.assertIn("dos/Mine.zip", keys)
        self.assertEqual(keys.count("dos/Alpha Quest (1990).zip"), 1)

    def test_existing_tag_definition_kept_when_added_meanwhile(self):
        def edited(*a, **k):
            tags.define_tag("quest", {"name": "Mine", "emoji": "🐝"})
            return True
        with mock.patch.object(edit, "toggle_games", lambda *a, **k: None), mock.patch.object(ui, "confirm", edited), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            commands.run(["exo", "tags", self.pack])
        tags.reset()
        self.assertEqual(tags.all_tags()["quest"], {"name": "Mine", "emoji": "🐝"})

    def test_no_args_reads_both_packs(self):
        self.put_torrent("eXoScummVM", SVM_XML)
        with mock.patch.object(ui, "has_terminal", return_value=False):
            code, out, _, _ = self.run_cmd("--yes", pack=None)
        self.assertEqual(code, 0)
        self.assertIn("eXoDOS", out)
        self.assertIn("eXoScummVM", out)
        self.assertEqual(tags.tags_of("scummvm/Gamma.zip"), ["rpg"])
        self.assertIn("dos/Alpha Quest (1990).zip", self.col_keys())

    def test_missing_metadata_zip_exits_2(self):
        os.remove(os.path.join(self.root, "os/exo/eXoDOS/Content/XODOSMetadata.zip"))
        inventory.reset()
        with self.assertRaises(SystemExit) as cm:
            self.run_cmd("--dry-run")
        self.assertEqual(cm.exception.code, 2)

    def test_not_confirmed_saves_nothing(self):
        before = self.state()
        self.run_cmd(confirm=False)
        self.assertEqual(self.state(), before)

    def test_unchecked_rows_declined_and_not_offered_again(self):
        code, out, _, _ = self.run_cmd(uncheck=("RPG", "📚"))
        self.assertEqual(code, 0)
        self.assertEqual(tags.tags_of("dos/Alpha Quest (1990).zip"), ["fps", "quest"])
        self.assertIn("Added 3 tag(s)", out)
        self.assertEqual(tags.load()["declined"]["dos/Alpha Quest (1990).zip"], ["rpg"])
        with open(self.declined_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"quest-col": ["dos/Alpha Quest (1990).zip"]})
        self.assertNotIn("dos/Alpha Quest (1990).zip", self.col_keys())
        games, _ = exo_tags.pack_games(exo_torrent.read_stored(self.pack))
        again = exo_tags.suggest(games, MAPPING, collections.load_collections(), exo_tags.load_declined_picks())
        self.assertNotIn("dos/Alpha Quest (1990).zip", again["tags"])
        self.assertEqual(again["picks"], {})

    def test_rerun_after_accepting_suggests_nothing(self):
        self.run_cmd("--yes")
        code, out, _, shown = self.run_cmd()
        self.assertEqual(code, 0)
        self.assertEqual(shown, [])
        self.assertIn("No new eXo suggestions", out)

    def test_new_tag_with_taken_emoji_not_created(self):
        helpers.storage_tags(self, {"tags": {"rpg": {"name": "RPG", "emoji": "🧙"}, "fps": {"name": "FPS", "emoji": "🔫"},
                                             "sword": {"name": "Sword", "emoji": "🗡️"}},
                                    "games": {}, "declined": {}}, root=self.root)
        code, _, err, shown = self.run_cmd("--yes")
        self.assertEqual(code, 0)
        self.assertNotIn("quest", tags.all_tags())
        self.assertEqual(tags.tags_of("dos/Alpha Quest (1990).zip"), ["fps", "rpg"])
        self.assertIn("quest", err)

    def test_no_terminal_without_yes_fails(self):
        before = self.state()
        with mock.patch.object(ui, "has_terminal", return_value=False), self.assertRaises(SystemExit) as cm:
            self.run_cmd()
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(self.state(), before)

    def test_storage_error_fails(self):
        with mock.patch.object(s3, "check_root", side_effect=FileNotFoundError("share gone")), \
                self.assertRaises(SystemExit) as cm:
            self.run_cmd()
        self.assertEqual(cm.exception.code, 3)

    def test_collection_with_empty_normalized_name_gets_no_picks(self):
        col = {"id": "dots", "name": "...", "games": []}
        games = {"dos/X.zip": {"stem": "X", "series": ["Series"], "genres": [], "genre": ""}}
        self.assertEqual(exo_tags.suggest(games, MAPPING, [col], {})["picks"], {})


if __name__ == "__main__":
    unittest.main()
