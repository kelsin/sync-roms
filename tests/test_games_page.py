import contextlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
import isolate  # noqa: E402
from sync_roms import collections, collections_page, games_page, inventory, names, s3, scrape_plan, store, tags, usersettings  # noqa: E402

SEIKEN = "snes/Seiken Densetsu 3 (Japan) [T-En by X].zip"
TAGS = {"rpg": {"name": "RPG", "emoji": "🗡️"}, "action": {"name": "Action", "emoji": "💥"}}
DISCS = ["psx/G.m3u", "psx/G (Disc 1).chd", "psx/G (Disc 2).chd"]


def tag_data():
    return {"tags": TAGS, "declined": {}, "games": {SEIKEN: {"tags": ["rpg"]}}}


class GamesPage(helpers.DataDir):

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(tags, "load", tag_data))
        self.metadata = {}
        self.enterContext(mock.patch.object(scrape_plan, "load_metadata",
                                            lambda system, fresh=False: self.metadata.get(system, {})))
        self.enterContext(mock.patch.object(names, "_resolve", lambda system, entry: ({}, None, False, None)))
        names.reset()
        self.addCleanup(isolate.reset_names)
        self.listing([])

    def listing(self, keys):
        self.enterContext(mock.patch.object(inventory, "files", lambda prefix, sizes=True: {
            k: 1 for k in keys if k.startswith(prefix)}))

    def save(self, cid, games):
        collections.save_collection({"id": cid, "name": cid.upper(), "description": "", "games": games})

    def rows(self, **kwargs):
        return games_page.page_data(**kwargs)["games"]

    def test_rows_fold_discs_and_skip_extras(self):
        self.listing([*DISCS, "psvita/1001 Spikes [PCSE00349] [USA] [PATCH] [v1.02] [NoNpDRM].zip", "ports/p.zip"])
        data = games_page.page_data()
        self.assertEqual(data["systems"], [["psx", "PlayStation"]])
        self.assertEqual(data["games"], [{"t": "G", "s": 0, "g": [0], "f": ["G.m3u", "G (Disc 1).chd", "G (Disc 2).chd"]}])

    def test_preloads_the_names_of_every_system_but_ports(self):
        self.listing(["snes/Kept.zip"])
        with mock.patch.object(names, "preload") as preload:
            games_page.page_data()
        preload.assert_called_once_with([s["bucket"] for s in store.repo_json("systems") if s["bucket"] != "ports"])

    def test_ignored_left_out(self):
        self.listing(["snes/Kept.zip"])  # inventory.files already left the ignored snes/Gone.zip out
        self.enterContext(mock.patch.object(s3, "list_sizes", side_effect=AssertionError("storage listed again")))
        self.assertEqual([g["t"] for g in self.rows()], ["Kept"])

    def test_bios_rom_files_left_out(self):
        self.listing(["fbneo/neogeo.zip", "fbneo/mslug.zip", "fbneo/sub/"])
        self.assertEqual([g["t"] for g in self.rows()], ["mslug"])

    def test_malformed_metadata_keeps_the_page(self):
        self.listing([SEIKEN, "psx/Other (USA).chd"])
        real = {"psx": {"Other (USA).chd": {"name": "Other Scraped"}}}

        def load(system, fresh=False):
            if system == "snes":
                raise ValueError("snes/metadata.json is not a JSON object")
            return real.get(system, {})

        self.enterContext(mock.patch.object(scrape_plan, "load_metadata", load))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            data = games_page.page_data()
        self.assertEqual(sorted(g["t"] for g in data["games"]), ["Other Scraped", "Seiken Densetsu 3 (Japan) [T-En by X]"])
        self.assertIn("snes: metadata.json is malformed", err.getvalue())

    def test_fields(self):
        self.listing([SEIKEN, "psx/Other (USA).chd"])
        self.metadata = {"snes": {SEIKEN.partition("/")[2]: {
            "releasedate": "1995-09-30", "genre": "Role Playing / Action", "name": "Seiken Densetsu 3"}},
            "psx": {"Other (USA).chd": {"genre": "Action"}}}
        self.save("aa", [])
        self.save("jp", [{"system": "snes", "bucket": SEIKEN, "title": "Saved"}])
        data = games_page.page_data()
        self.assertEqual(data["systems"], [["psx", "PlayStation"], ["snes", "SNES"]])
        self.assertEqual(data["sprites"], collections_page.system_sprites({"psx", "snes"}))
        self.assertEqual(data["tags"], [["gen-4", "Generation 4", "4️⃣"], ["gen-5", "Generation 5", "5️⃣"],
                                         ["rpg", "RPG", "🗡️"]])
        self.assertEqual(data["collections"], [["aa", "AA"], ["jp", "JP"]])
        self.assertEqual(data["genres"], ["Action", "Role Playing"])
        self.assertEqual(data["flags"]["En"], "\U0001F1FA\U0001F1F8")
        self.assertEqual(data["flags"]["Ja"], "\U0001F1EF\U0001F1F5")
        row = next(g for g in data["games"] if g["s"] == 1)
        self.assertEqual(row, {"t": "Seiken Densetsu 3", "s": 1, "y": "1995", "g": [0, 2], "c": [1],
                               "l": ["En", "Ja"], "lr": 1, "tr": 1, "n": 1,
                               "f": ["Seiken Densetsu 3 (Japan) [T-En by X].zip"]})

    def test_genres_dedup_case(self):
        self.listing(["snes/A.zip", "snes/B.zip", "snes/C.zip"])
        self.metadata = {"snes": {"A.zip": {"genre": "Shooter"}, "B.zip": {"genre": "shooter"},
                                  "C.zip": {"genre": "Shooter"}}}
        data = games_page.page_data()
        self.assertEqual(data["genres"], ["Shooter"])
        self.assertEqual([g["n"] for g in data["games"]], [0, 0, 0])

    def test_title_falls_back_to_saved_collection_title(self):
        self.listing(["snes/x1.zip"])
        self.save("c", [{"system": "snes", "bucket": "snes/x1.zip", "title": "Saved Name"}])
        self.assertEqual(self.rows()[0]["t"], "Saved Name")

    def test_bare_row(self):
        self.listing(["snes/Game.zip"])
        self.assertEqual(self.rows(), [{"t": "Game", "s": 0, "g": [0], "f": ["Game.zip"]}])

    def test_games_sorted_by_title(self):
        self.listing(["snes/The Zebra.zip", "psx/Apple.chd", "snes/banana.zip"])
        self.assertEqual([g["t"] for g in self.rows()], ["Apple", "banana", "The Zebra"])

    def test_collection_through_disc(self):
        self.listing(DISCS)
        self.save("c", [{"system": "psx", "bucket": "psx/G (Disc 1).chd"}])
        self.assertEqual(self.rows(), [{"t": "G", "s": 0, "g": [0], "c": [0], "f": ["G.m3u", "G (Disc 1).chd", "G (Disc 2).chd"]}])

    def test_collection_through_files(self):
        self.listing(["snes/A.zip"])
        self.save("c", [{"system": "snes", "bucket": "snes/Other.zip", "files": ["snes/A.zip"]}])
        self.assertEqual(self.rows()[0]["c"], [0])

    def test_no_paths(self):
        keys = [*DISCS, SEIKEN, "snes/Game (USA).sfc"]
        self.listing(keys)
        self.save("c", [{"system": "snes", "bucket": SEIKEN}])
        text = json.dumps(games_page.page_data(), ensure_ascii=False)
        for key in keys:
            self.assertNotIn(key, text)  # file names only, never the folder
        self.assertNotIn("psx/", text)
        self.assertNotIn("snes/", text)

    def test_unreachable_raises(self):
        self.enterContext(mock.patch.object(inventory, "files", side_effect=SystemExit(3)))
        with self.assertRaises(SystemExit) as raised:
            games_page.page_data()
        self.assertEqual(raised.exception.code, 3)

    def test_art_both_sizes(self):
        self.listing(["snes/A.zip", "snes/B.zip"])
        art_dir = str(pathlib.Path(self.tmp.name) / "art")
        seen = {}

        def arts(buckets, folder):
            seen.update(buckets=sorted(buckets), folder=folder)
            return {b: None if b == "snes/B.zip" else {"s": "art/games/h-s.webp", "l": "art/games/h-l.webp"} for b in buckets}

        self.enterContext(mock.patch.object(collections_page, "_game_arts", arts))
        rows = {g["t"]: g for g in self.rows(art_dir=art_dir)}
        self.assertEqual(seen, {"buckets": ["snes/A.zip", "snes/B.zip"], "folder": art_dir})
        self.assertEqual(rows["A"], {"t": "A", "s": 0, "g": [0], "img": {"s": "art/games/h-s.webp", "l": "art/games/h-l.webp"},
                                      "f": ["A.zip"]})
        self.assertEqual(rows["B"], {"t": "B", "s": 0, "g": [0], "f": ["B.zip"]})

    def test_without_art_dir_no_img(self):
        self.listing(["snes/A.zip"])
        self.assertNotIn("img", self.rows()[0])

    def test_tags_only_carried(self):
        self.listing([SEIKEN, "snes/B.zip"])
        self.enterContext(mock.patch.object(tags, "load", lambda: {
            "tags": {**TAGS, "zz": {"name": "Aardvark", "emoji": "🐜"}}, "declined": {},
            "games": {SEIKEN: {"tags": ["rpg", "zz"]}, "snes/Gone.zip": {"tags": ["action"]}}}))
        data = games_page.page_data()
        self.assertEqual(data["tags"], [["zz", "Aardvark", "🐜"], ["gen-4", "Generation 4", "4️⃣"],
                                         ["rpg", "RPG", "🗡️"]])
        rows = {g["t"]: g for g in data["games"]}
        self.assertEqual(rows["Seiken Densetsu 3 (Japan) [T-En by X]"]["g"], [0, 1, 2])
        self.assertEqual(rows["B"]["g"], [1])

    def test_generation_tag_only_when_a_game_has_it(self):
        self.listing(["nes/A.zip", "snes/B.zip"])
        self.assertEqual(games_page.page_data()["tags"], [["gen-3", "Generation 3", "3️⃣"], ["gen-4", "Generation 4", "4️⃣"]])
        self.listing(["nes/A.zip"])
        data = games_page.page_data()
        self.assertEqual(data["tags"], [["gen-3", "Generation 3", "3️⃣"]])
        self.assertEqual(data["games"][0]["g"], [0])

    def test_no_generation_tag_for_systems_without_one(self):
        self.listing(["mame/A.zip"])
        data = games_page.page_data()
        self.assertEqual(data["tags"], [])
        self.assertNotIn("g", data["games"][0])


DATA_BLOCK = re.compile(r'id="page-data">(.*?)</script>', re.S)


class RomLinks(GamesPage):
    BASE = "https://192.168.68.98:5006/roms"

    def test_rows_have_urls_only_with_a_base(self):
        self.listing([*DISCS, "snes/Game (USA).sfc"])
        rows = {r["t"]: r for r in games_page.page_data(base=self.BASE)["games"]}
        self.assertEqual(rows["G"]["u"], [f"{self.BASE}/psx/G.m3u", f"{self.BASE}/psx/G%20(Disc%201).chd",
                                          f"{self.BASE}/psx/G%20(Disc%202).chd"])
        self.assertEqual(rows["Game (USA)"]["u"], [f"{self.BASE}/snes/Game%20(USA).sfc"])
        for row in games_page.page_data()["games"]:
            self.assertNotIn("u", row)

    def test_file_names_for_the_tooltip(self):
        self.listing(["snes/Game (USA).sfc"])
        self.assertEqual(games_page.page_data()["games"][0]["f"], ["Game (USA).sfc"])
        self.assertEqual(games_page.page_data(local=True)["games"][0]["f"], ["snes/Game (USA).sfc"])
        self.assertEqual(games_page.page_data(base=self.BASE)["games"][0]["f"], ["snes/Game (USA).sfc"])

    def test_public_page_never_has_urls(self):
        usersettings.save_settings({"rom_base": self.BASE})
        self.listing(["snes/Game (USA).sfc"])
        out = pathlib.Path(self.tmp.name) / "pub"
        with contextlib.redirect_stdout(io.StringIO()):
            games_page.write_public(str(out))
        self.assertNotIn("5006", (out / "index.html").read_text(encoding="utf-8"))

    def test_write_local_next_to_the_collections_page(self):
        self.listing(["snes/Game (USA).sfc"])
        page = pathlib.Path(self.tmp.name) / "share" / "collections" / "index.html"
        with contextlib.redirect_stdout(io.StringIO()):
            games_page.write_local(str(page))
        data = json.loads(DATA_BLOCK.search((page.parent / "games" / "index.html").read_text(encoding="utf-8")).group(1))
        self.assertNotIn("u", data["games"][0])  # no rom_base: no links to the files
        usersettings.save_settings({"rom_base": self.BASE + "/"})
        with contextlib.redirect_stdout(io.StringIO()):
            games_page.write_local(str(page))
        data = json.loads(DATA_BLOCK.search((page.parent / "games" / "index.html").read_text(encoding="utf-8")).group(1))
        self.assertEqual(data["games"][0]["u"], [f"{self.BASE}/snes/Game%20(USA).sfc"])
        self.assertEqual(data["collections_page"], "../")
        self.assertNotIn("credit", data)
        self.assertNotIn("home", data)  # the local page has no list of users to go back to

    def test_write_local_in_the_share_site(self):
        self.listing(["snes/Game (USA).sfc"])
        usersettings.save_settings({"rom_base": self.BASE + "/"})
        site = pathlib.Path(self.tmp.name) / "site"
        page = site / "collections" / "index.html"
        with contextlib.redirect_stdout(io.StringIO()):
            games_page.write_local(str(page), str(site / "games"), "../collections/")
        data = json.loads(DATA_BLOCK.search((site / "games" / "index.html").read_text(encoding="utf-8")).group(1))
        self.assertEqual(data["collections_page"], "../collections/")
        self.assertNotIn("home", data)

    def test_write_local_links_the_quests_page_only_when_given(self):
        self.listing(["snes/Game (USA).sfc"])
        site = pathlib.Path(self.tmp.name) / "site"
        page = site / "collections" / "index.html"
        with contextlib.redirect_stdout(io.StringIO()):
            games_page.write_local(str(page), str(site / "games"), "../collections/")
        data = json.loads(DATA_BLOCK.search((site / "games" / "index.html").read_text(encoding="utf-8")).group(1))
        self.assertNotIn("quests_page", data)
        with contextlib.redirect_stdout(io.StringIO()):
            games_page.write_local(str(page), str(site / "games"), "../collections/", quests_url="../quests/index.html")
        data = json.loads(DATA_BLOCK.search((site / "games" / "index.html").read_text(encoding="utf-8")).group(1))
        self.assertEqual(data["quests_page"], "../quests/index.html")

    def test_page_script_links_the_quests_page_only_off_the_site(self):
        script = (pathlib.Path(games_page.TEMPLATE_DIR) / "page.js").read_text(encoding="utf-8")
        self.assertIn("data.quests_page", script)

    def test_update_local_writes_only_when_the_page_differs(self):
        self.listing(["snes/Game (USA).sfc"])
        page = pathlib.Path(self.tmp.name) / "share" / "collections" / "index.html"
        games = pathlib.Path(self.tmp.name) / "share" / "games"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(games_page.update_local(str(page), str(games), "../collections/"))
            (games / "marker.txt").write_text("x")
            self.assertFalse(games_page.update_local(str(page), str(games), "../collections/"))
            self.assertTrue((games / "marker.txt").exists())  # untouched: the folder wasn't emptied
            self.listing(["snes/Game (USA).sfc", "snes/New (USA).sfc"])  # only storage changed
            self.assertTrue(games_page.update_local(str(page), str(games), "../collections/"))
        self.assertIn("New", (games / "index.html").read_text(encoding="utf-8"))

    def test_update_local_rewrites_when_a_sprite_changes(self):
        self.listing(["snes/Game (USA).sfc"])
        page = pathlib.Path(self.tmp.name) / "share" / "collections" / "index.html"
        games = pathlib.Path(self.tmp.name) / "share" / "games"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(games_page.update_local(str(page), str(games), "../collections/"))
            sprite = games / "art" / "systems" / "sfc.png"
            sprite.write_bytes(b"old drawing")
            self.assertTrue(games_page.update_local(str(page), str(games), "../collections/"))
        self.assertNotEqual(sprite.read_bytes(), b"old drawing")

    def test_update_local_rewrites_when_a_game_picture_changes(self):
        from PIL import Image
        from sync_roms import store
        self.listing(["snes/Game (USA).sfc"])
        folder = pathlib.Path(store.cache_dir()) / "preview-cache" / "snes"
        folder.mkdir(parents=True)
        thumb = self.enterContext(mock.patch.object(collections_page.previews, "game_thumb"))
        page = pathlib.Path(self.tmp.name) / "share" / "collections" / "index.html"
        games = pathlib.Path(self.tmp.name) / "share" / "games"

        def pictures():
            data = json.loads(DATA_BLOCK.search((games / "index.html").read_text(encoding="utf-8")).group(1))
            return {k: (games / v).read_bytes() for k, v in data["games"][0]["img"].items()}

        with contextlib.redirect_stdout(io.StringIO()):
            for tag, colour in (("one", "red"), ("two", "blue")):
                thumb.return_value = str(folder / f"Game (USA).{tag}.webp")
                Image.new("RGB", (300, 150), colour).save(thumb.return_value)
                self.assertTrue(games_page.update_local(str(page), str(games), "../collections/"))
                with Image.open(io.BytesIO(pictures()["l"])) as large:
                    self.assertEqual(large.convert("RGB").getpixel((0, 0))[2] > 200, colour == "blue")
                self.assertFalse(games_page.update_local(str(page), str(games), "../collections/"))

    def test_update_local_leaves_the_old_page_when_storage_fails(self):
        games = pathlib.Path(self.tmp.name) / "share" / "games"
        games.mkdir(parents=True)
        (games / "index.html").write_text("old")
        self.enterContext(mock.patch.object(games_page, "page_data", side_effect=OSError("down")))
        with self.assertRaises(OSError):
            games_page.update_local(str(games.parent / "c" / "index.html"), str(games))
        self.assertEqual((games / "index.html").read_text(), "old")


class Template(GamesPage):

    def build(self, keys=("snes/Game.zip",)):
        self.listing(list(keys))
        out = pathlib.Path(self.tmp.name) / "site" / "games"
        out.mkdir(parents=True)
        (out / "stale.txt").write_text("old")
        with contextlib.redirect_stdout(io.StringIO()):
            games_page.write_public(str(out))
        return out

    def test_template_data_block_empty(self):
        html = (pathlib.Path(games_page.TEMPLATE_DIR) / "page.html").read_text(encoding="utf-8")
        self.assertIn('id="page-data">{}<', html)

    def test_write_public_files(self):
        out = self.build()
        self.assertEqual(sorted(os.listdir(out)), ["art", "index.html", "page.css", "page.js"])
        self.assertEqual(os.listdir(out / "art"), ["systems"])  # no game has a picture: only the sprite
        data = json.loads(DATA_BLOCK.search((out / "index.html").read_text(encoding="utf-8")).group(1))
        self.assertNotIn("art", data)
        self.assertNotIn("home", data)
        self.assertEqual(data["collections_page"], "../")
        self.assertEqual(data["credit"], {"text": collections_page.CREDIT_TEXT, "url": collections_page.CREDIT_URL})
        self.assertEqual([g["t"] for g in data["games"]], ["Game"])

    def test_unreachable_keeps_old_page(self):
        out = pathlib.Path(self.tmp.name) / "games"
        out.mkdir()
        (out / "index.html").write_text("old")
        before = sorted(os.listdir(self.tmp.name))
        self.enterContext(mock.patch.object(inventory, "files", side_effect=SystemExit(3)))
        with self.assertRaises(SystemExit):
            games_page.write_public(str(out))
        self.assertEqual((out / "index.html").read_text(), "old")
        self.assertEqual(sorted(os.listdir(self.tmp.name)), before)  # no staging folder left

    def test_write_public_writes_art_beside_the_page(self):
        from PIL import Image
        thumb = pathlib.Path(self.tmp.name) / "t.png"
        Image.new("RGB", (400, 200), "red").save(thumb)
        self.enterContext(mock.patch.object(collections_page.previews, "game_thumb", return_value=str(thumb)))
        out = self.build()
        game = json.loads(DATA_BLOCK.search((out / "index.html").read_text(encoding="utf-8")).group(1))["games"][0]
        self.assertEqual(set(game["img"]), {"s", "l"})
        for path in game["img"].values():
            self.assertRegex(path, r"^art/games/[0-9a-f]{16}-[sl]\.webp$")
            self.assertTrue((out / path).is_file(), path)
        self.assertEqual(sorted(os.listdir(out.parent)), ["games"])  # no staging folder left beside it

    def test_script_escaped(self):
        self.metadata = {"snes": {"Game.zip": {"name": "A </script> B"}}}
        html = (self.build() / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("A </script> B", html)
        self.assertIn("A \\u003c/script> B", html)
        self.assertEqual(json.loads(DATA_BLOCK.search(html).group(1))["games"][0]["t"], "A </script> B")

    def test_no_external_urls(self):
        out = self.build()
        html = (out / "index.html").read_text(encoding="utf-8")
        block = DATA_BLOCK.search(html).group(1)
        self.assertNotIn("http", html.replace(block, ""))
        self.assertNotIn("http", block.replace(collections_page.CREDIT_URL, ""))
        for name in ("page.css", "page.js"):
            self.assertNotIn("http", (out / name).read_text(encoding="utf-8"), name)

    def test_games_without_art_get_a_title_card(self):
        js = (pathlib.Path(games_page.TEMPLATE_DIR) / "page.js").read_text(encoding="utf-8")
        for text in ("titleCard(game.t, (systems[game.s] || [])[0])", "data.sprites", "card-initials", "card-sprite"):
            self.assertIn(text, js)
        self.assertNotIn("thumb none", js)
        self.assertIn(".thumb.card", (pathlib.Path(games_page.TEMPLATE_DIR) / "page.css").read_text(encoding="utf-8"))

    def test_page_script_parses(self):
        node = shutil.which("node")
        if not node or subprocess.run([node, "--version"], capture_output=True).returncode:
            self.skipTest("no working node on PATH")
        script = pathlib.Path(games_page.TEMPLATE_DIR) / "page.js"
        result = subprocess.run([node, "--check", str(script)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


INITIALS = {
    "Wizardry VI - Bane of the Cosmic Forge (1990)": "W6",
    "Final Fantasy VII": "FF7",
    "Street Fighter II": "SF2",
    "Dragon Quest XI": "DQ11",
    "Super Mario Bros. 3": "SM3",
    "The Elder Scrolls V": "ES5",
    "Mega Man X": "MMX",
    "Zork I: The Great Underground Empire": "Z1",
    "Mario Kart 64": "MK",
    "FIFA 98": "F9",  # 98 is no sequel number: its first two words
    "Why Am I Dead at Sea": "WA",
    "I Have No Mouth": "IH",
    "Sonic CD": "SC",
    "Wizardry - Inochi No Kusabi - Translated": "W",
    "4roses": "4",
    "(Unknown)": "U",
}


class TitleCardInitials(unittest.TestCase):
    """The title card's initials (initials() in both page scripts, kept identical), run in node."""

    def functions(self, page):
        js = (pathlib.Path(store.REPO_DATA) / page / "page.js").read_text(encoding="utf-8")
        start = js.index("  // A title's last word as a sequel number")
        return js[start:js.index("  function titleCard(", start)]

    def test_both_pages_share_the_function(self):
        self.assertEqual(self.functions("games-page"), self.functions("collections-page"))

    def test_initials(self):
        node = shutil.which("node")
        if not node or subprocess.run([node, "--version"], capture_output=True).returncode:
            self.skipTest("no working node on PATH")
        script = self.functions("games-page") + "\nconsole.log(JSON.stringify(%s.map(initials)));" % json.dumps(list(INITIALS))
        result = subprocess.run([node, "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(dict(zip(INITIALS, json.loads(result.stdout))), INITIALS)
