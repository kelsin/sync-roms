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
import isolate  # noqa: E402,F401
from sync_roms import collections_page, inventory, quests_history, quests_page, scrape_plan, store  # noqa: E402

DATA_BLOCK = re.compile(r'id="page-data">(.*?)</script>', re.S)


def record(id, completed, type="game_time", game="Roms/GBA/Alpha (USA).gba", system="GBA", title="Alpha",
           card="card-1", device="pocket", credited=None, target=600, **kw):
    out = {"v": 2, "id": id, "card": card, "device": device, "type": type, "system": system, "game": game,
           "title": title, "assigned_at": completed - 100, "completed_at": completed, "target": target,
           "credited": credited if credited is not None else (
               [{"game": game, "system": system, "seconds": 600}] if game else [])}
    out.update(kw)
    return out


class QuestsPage(helpers.DataDir):

    def setUp(self):
        super().setUp()
        self.metadata = {}
        self.enterContext(mock.patch.object(scrape_plan, "load_metadata",
                                            lambda system, fresh=False: self.metadata.get(system, {})))
        self.listing([])

    def listing(self, keys):
        self.enterContext(mock.patch.object(inventory, "files", lambda prefix, sizes=True: {
            k: 1 for k in keys if k.startswith(prefix)}))

    def history(self, *records):
        os.makedirs(os.path.dirname(quests_history.PATH()), exist_ok=True)
        with open(quests_history.PATH(), "w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r) + "\n")

    def data(self, **kwargs):
        return quests_page.page_data(**kwargs)


class Mapping(QuestsPage):

    def test_storage_key_maps_spruce_folder(self):
        folders = quests_page.folder_buckets()
        key = quests_page.storage_key
        self.assertEqual(key("Roms/GBA/a.gba", folders), "gba/a.gba")
        self.assertEqual(key("Roms/gba/a.gba", folders), "gba/a.gba")  # the esde folder (Android)
        self.assertEqual(key("Roms/SFC/b.sfc", folders), "snes/b.sfc")
        self.assertEqual(key("Roms/MAME2003PLUS/c.zip", folders), "mame/c.zip")
        self.assertEqual(key("Roms/GBA/sub/d.gba", folders), "gba/sub/d.gba")
        self.assertEqual(key("Roms/arcade/x.zip", folders), "arcade/x.zip")  # esde's arcade system
        self.assertEqual(key("Roms/ARCADE/x.zip", folders), "fbneo/x.zip")  # spruce's ARCADE folder is fbneo
        self.assertEqual(key("Roms/msx/x.rom", folders), "msx/x.rom")
        self.assertEqual(key("roms/GBA/a.gba", folders), "gba/a.gba")  # the Roms part in any case
        for game in (None, "", "Roms/PORTS/p.sh", "Roms/ports/p.sh", "Roms/NOPE/x.zip", "Other/GBA/x.gba", "Roms/GBA",
                     "Roms/GBA/", 5):
            self.assertIsNone(key(game, folders), game)

    def test_unmapped_game_has_no_img_and_title_from_file(self):
        self.listing(["gba/Alpha (USA).gba"])
        self.history(record("a", 1000, game="Roms/NOPE/Beta Game (USA).zip", system="NOPE", title=None,
                            credited=[]))
        art_dir = str(pathlib.Path(self.tmp.name) / "art")
        self.enterContext(mock.patch.object(collections_page, "_game_arts",
                                            lambda keys, folder: {k: {"s": "s", "l": "l"} for k in keys}))
        quest = self.data(art_dir=art_dir)["quests"][0]
        self.assertEqual(quest["t"], "Beta Game (USA)")
        self.assertNotIn("img", quest)

    def test_img_is_first_credited_game_even_without_own_game(self):
        self.listing(["gba/Alpha (USA).gba", "gba/Beta (USA).gba"])
        self.history(record("a", 1000, type="play_time", game=None, system=None, title=None, target=1800,
                            credited=[{"game": "Roms/GBA/Beta (USA).gba", "system": "GBA", "seconds": 900},
                                      {"game": "Roms/GBA/Alpha (USA).gba", "system": "GBA", "seconds": 5}]))
        art_dir = str(pathlib.Path(self.tmp.name) / "art")
        self.enterContext(mock.patch.object(collections_page, "_game_arts",
                                            lambda keys, folder: {k: {"s": k, "l": k} for k in keys}))
        quest = self.data(art_dir=art_dir)["quests"][0]
        self.assertEqual(quest["img"], {"s": "gba/Beta (USA).gba", "l": "gba/Beta (USA).gba"})

    def test_title_scraped_then_record_title(self):
        self.listing(["gba/Alpha (USA).gba"])
        self.metadata = {"gba": {"Alpha (USA).gba": {"name": "Alpha Scraped"}}}
        self.history(record("a", 1000), record("b", 2000, game="Roms/GBA/Missing.gba", title="Saved Title"))
        art_dir = str(pathlib.Path(self.tmp.name) / "art")
        seen = {}

        def arts(keys, folder):
            seen["keys"] = sorted(keys)
            return {k: {"s": "art/games/x-s.webp", "l": "art/games/x-l.webp"} for k in keys}

        self.enterContext(mock.patch.object(collections_page, "_game_arts", arts))
        quests = {q["id"]: q for q in self.data(art_dir=art_dir, local=True)["quests"]}
        self.assertEqual(seen["keys"], ["gba/Alpha (USA).gba"])  # only what storage holds
        self.assertEqual(quests["a"]["t"], "Alpha Scraped")
        self.assertEqual(quests["a"]["img"], {"s": "art/games/x-s.webp", "l": "art/games/x-l.webp"})
        self.assertEqual(quests["b"]["t"], "Saved Title")
        self.assertNotIn("img", quests["b"])

    def test_null_title_and_null_game(self):
        self.history(record("a", 1000, type="play_time", game=None, system=None, title=None, target=1800,
                            credited=[{"game": "Roms/GBA/Alpha (USA).gba", "system": "GBA", "seconds": 900},
                                      {"game": None, "system": "", "seconds": 5}]),
                     {"type": "game_time", "assigned_at": 1, "completed_at": 500, "game": "Roms/SFC/Old.sfc",
                      "system": "SFC", "title": None})
        data = self.data(local=True)
        new, old = data["quests"]
        self.assertEqual(new["t"], None)
        self.assertNotIn("s", new)
        self.assertEqual(new["cr"], [["Alpha (USA)", 900]])
        self.assertEqual(new["tg"], 1800)
        self.assertEqual(old["t"], "Old")
        self.assertEqual(data["systems"][old["s"]], ["snes", "SNES"])
        self.assertNotIn("d", old)  # v1: no card, no device
        self.assertEqual(old["cr"], [])
        self.assertIsNone(old["id"])  # local

    def test_system_quest_without_game_uses_its_folder(self):
        self.history(record("a", 1000, type="system_time", game=None, system="GBA", title=None, target=1200,
                            credited=[]))
        data = self.data()
        self.assertEqual(data["systems"], [["gba", "Game Boy Advance"]])
        self.assertEqual(data["quests"][0]["s"], 0)


class Data(QuestsPage):

    def test_summary_counts_and_play_time(self):
        self.history(record("a", 1000, credited=[{"game": "Roms/GBA/A.gba", "system": "GBA", "seconds": 600}]),
                     record("b", 3000, type="variety", target={"count": 3, "per_game_s": 600},
                            credited=[{"game": "Roms/GBA/A.gba", "system": "GBA", "seconds": 600},
                                      {"game": "Roms/SFC/B.sfc", "system": "SFC", "seconds": 700}]),
                     record("c", 2000, card="card-2", device="nova", type="play_time", target=1800,
                            credited=[{"game": "Roms/GBA/A.gba", "system": "GBA", "seconds": 1800}]))
        data = self.data(local=True)
        summary = data["summary"]
        self.assertEqual(summary["done"], 3)
        self.assertEqual(summary["seconds"], 600 + 1300 + 1800)
        self.assertEqual(summary["first"], 1000)
        self.assertEqual(summary["last"], 3000)
        types = [t for t, _ in data["types"]]
        self.assertEqual(types, ["play_time", "game_time", "variety"])  # spec order, only those done
        self.assertEqual(summary["types"], [[1, 1800], [1, 600], [1, 1300]])
        devices = [n for _, n in data["devices"]]
        self.assertEqual(summary["devices"], [[2, 1900] if n == "pocket" else [1, 1800] for n in devices])
        self.assertEqual([q["id"] for q in data["quests"]], ["b", "c", "a"])  # newest first
        b = data["quests"][0]
        self.assertEqual((b["at"], b["from"], b["tg"], types[b["ty"]]), (3000, 2900, {"count": 3, "per_game_s": 600},
                                                                         "variety"))

    def test_device_is_latest_per_card(self):
        self.history(record("a", 1000, device="old-name"), record("b", 3000, device="new-name"),
                     record("c", 2000, device="middle"), record("d", 1500, card="card-2", device="other"))
        data = self.data(local=True)
        self.assertEqual(sorted(data["devices"]), [["0", "new-name"], ["1", "other"]])
        names = {q["id"]: data["devices"][q["d"]][1] for q in data["quests"]}
        self.assertEqual(names, {"a": "new-name", "b": "new-name", "c": "new-name", "d": "other"})

    def test_comeback_and_new_game_kept(self):
        self.history(record("a", 1000, type="comeback", target=1200), record("b", 2000, type="new_game", target=1200))
        data = self.data(local=True)
        self.assertEqual(data["types"], [["comeback", "Comeback"], ["new_game", "New game"]])
        self.assertEqual(sorted(q["id"] for q in data["quests"]), ["a", "b"])

    def test_credited_time_labelled_as_summed_over_quests(self):
        js = (pathlib.Path(quests_page.TEMPLATE_DIR) / "page.js").read_text(encoding="utf-8")
        html = (pathlib.Path(quests_page.TEMPLATE_DIR) / "page.html").read_text(encoding="utf-8")
        self.assertIn("summed over quests", js)
        self.assertEqual(html.count(">Time credited (summed over quests)<"), 3)  # the games and both breakdown tables

    def test_unknown_type_ignored(self):
        self.history(record("a", 1000), record("b", 2000, type="weird", card="card-9", system="SFC",
                                               game="Roms/SFC/X.sfc"))
        data = self.data(local=True)
        self.assertEqual([q["id"] for q in data["quests"]], ["a"])
        self.assertEqual(data["summary"]["done"], 1)
        self.assertEqual(data["devices"], [["0", "pocket"]])
        self.assertEqual(data["systems"], [["gba", "Game Boy Advance"]])

    def test_per_game_totals(self):
        self.listing(["gba/A.gba"])
        self.history(record("a", 1000, game="Roms/GBA/A.gba", credited=[{"game": "Roms/GBA/A.gba", "seconds": 600}]),
                     record("b", 3000, type="play_time", game=None, system=None, title=None,
                            credited=[{"game": "Roms/GBA/A.gba", "seconds": 100},
                                      {"game": "Roms/gba/A.gba", "seconds": 50},  # the same game from Android
                                      {"game": "Roms/NOPE/C.zip", "seconds": 300}]),
                     record("c", 2000, game="Roms/SFC/B.sfc", title="Bee", credited=[]))
        data = self.data()
        games = data["games"]
        self.assertEqual([g["t"] for g in games], ["Alpha", "C", "Bee"])  # by credited time; the record's title
        a, c, bee = games
        self.assertEqual((a["n"], a["sec"], a["last"]), (2, 750, 3000))
        self.assertEqual((c["n"], c["sec"], c["last"]), (1, 300, 3000))
        self.assertEqual((bee["n"], bee["sec"], bee["last"]), (1, 0, 2000))
        self.assertEqual(data["systems"][c["s"]], ["NOPE", "NOPE"])  # an unknown folder is shown as it is
        self.assertNotIn("img", c)

    def test_public_page_has_no_rom_paths(self):
        self.history(record("a", 1000, game="Roms/GBA/Alpha (USA).gba"))
        text = json.dumps(self.data(), ensure_ascii=False)
        self.assertNotIn("Roms/", text)
        self.assertNotIn("Alpha (USA).gba", text)
        local = json.dumps(self.data(local=True), ensure_ascii=False)
        self.assertIn("Roms/GBA/Alpha (USA).gba", local)  # the local page's tooltip

    def test_public_page_has_no_card_ids_or_quest_ids(self):
        self.history(record("quest-uuid-1", 1000, card="card-uuid-9"))
        text = json.dumps(self.data(), ensure_ascii=False)
        self.assertNotIn("card-uuid-9", text)
        self.assertNotIn("quest-uuid-1", text)
        self.assertEqual(self.data()["devices"], [["0", "pocket"]])
        self.assertEqual(self.data()["quests"][0]["d"], 0)

    def test_unreachable_raises(self):
        self.history(record("a", 1000))
        self.enterContext(mock.patch.object(inventory, "files", side_effect=SystemExit(3)))
        with self.assertRaises(SystemExit):
            self.data()

    def test_no_history_file_raises_or_have_history_false(self):
        self.assertFalse(quests_page.have_history())
        out = pathlib.Path(self.tmp.name) / "quests"
        out.mkdir()
        (out / "index.html").write_text("old")
        with self.assertRaises(FileNotFoundError):
            quests_page.write_public(str(out))
        self.assertEqual((out / "index.html").read_text(), "old")
        self.history(record("a", 1000))
        self.assertTrue(quests_page.have_history())


class Template(QuestsPage):

    def build(self):
        self.listing(["gba/Alpha (USA).gba"])
        self.history(record("a", 1000, game="Roms/GBA/Alpha (USA).gba"))
        out = pathlib.Path(self.tmp.name) / "site" / "quests"
        out.mkdir(parents=True, exist_ok=True)
        (out / "stale.txt").write_text("old")
        with contextlib.redirect_stdout(io.StringIO()):
            quests_page.write_public(str(out))
        return out

    def page(self, out):
        return json.loads(DATA_BLOCK.search((out / "index.html").read_text(encoding="utf-8")).group(1))

    def test_template_data_block_empty(self):
        html = (pathlib.Path(quests_page.TEMPLATE_DIR) / "page.html").read_text(encoding="utf-8")
        self.assertIn('id="page-data">{}<', html)

    def test_write_public_files_and_art(self):
        from PIL import Image
        thumb = pathlib.Path(self.tmp.name) / "t.png"
        Image.new("RGB", (400, 200), "red").save(thumb)
        self.enterContext(mock.patch.object(collections_page.previews, "game_thumb", return_value=str(thumb)))
        out = self.build()
        self.assertEqual(sorted(os.listdir(out)), ["art", "index.html", "page.css", "page.js"])
        data = self.page(out)
        self.assertEqual(data["credit"], {"text": collections_page.CREDIT_TEXT, "url": collections_page.CREDIT_URL})
        quest = data["quests"][0]
        self.assertEqual(set(quest["img"]), {"s", "l"})
        for path in quest["img"].values():
            self.assertRegex(path, r"^art/games/[0-9a-f]{16}-[sl]\.webp$")
            self.assertTrue((out / path).is_file(), path)
        self.assertEqual(data["games"][0]["img"], quest["img"])
        self.assertEqual(sorted(os.listdir(out.parent)), ["quests"])  # no staging folder left beside it

    def test_unreachable_keeps_old_page(self):
        self.history(record("a", 1000))
        out = pathlib.Path(self.tmp.name) / "quests"
        out.mkdir()
        (out / "index.html").write_text("old")
        self.enterContext(mock.patch.object(inventory, "files", side_effect=SystemExit(3)))
        with self.assertRaises(SystemExit):
            quests_page.write_public(str(out))
        self.assertEqual((out / "index.html").read_text(), "old")

    def test_local_page_has_no_credit_and_marker(self):
        self.history(record("a", 1000))
        out = pathlib.Path(self.tmp.name) / "share" / "quests"
        with contextlib.redirect_stdout(io.StringIO()):
            quests_page.write_local(str(out), collections_url="../collections/index.html")
        data = self.page(out)
        self.assertNotIn("credit", data)
        self.assertEqual(data["collections_page"], "../collections/index.html")
        self.assertNotIn("games_page", data)
        self.assertTrue((out / collections_page.MARKER).exists())

    def test_update_local_writes_only_when_the_page_differs(self):
        self.history(record("a", 1000))
        out = pathlib.Path(self.tmp.name) / "share" / "quests"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(quests_page.update_local(str(out)))
            (out / "marker.txt").write_text("x")
            self.assertFalse(quests_page.update_local(str(out)))
            self.assertTrue((out / "marker.txt").exists())
            self.history(record("a", 1000), record("b", 2000))
            self.assertTrue(quests_page.update_local(str(out)))

    def test_script_escaped(self):
        self.metadata = {"gba": {"Alpha (USA).gba": {"name": "A </script> B"}}}
        html = (self.build() / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("A </script> B", html)
        self.assertEqual(self.page(self.build())["quests"][0]["t"], "A </script> B")

    def test_no_external_urls(self):
        out = self.build()
        html = (out / "index.html").read_text(encoding="utf-8")
        block = DATA_BLOCK.search(html).group(1)
        self.assertNotIn("http", html.replace(block, ""))
        self.assertNotIn("http", block.replace(collections_page.CREDIT_URL, ""))
        for name in ("page.css", "page.js"):
            self.assertNotIn("http", (out / name).read_text(encoding="utf-8"), name)

    def test_no_inner_html(self):
        js = (pathlib.Path(quests_page.TEMPLATE_DIR) / "page.js").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("insertAdjacentHTML", js)

    def test_title_card_same_as_games_page(self):
        def functions(page):
            js = (pathlib.Path(store.REPO_DATA) / page / "page.js").read_text(encoding="utf-8")
            start = js.index("  // A title's last word as a sequel number")
            return js[start:js.index("  function titleCard(", start)]
        self.assertEqual(functions("quests-page"), functions("games-page"))
        self.assertIn(".thumb.card", (pathlib.Path(quests_page.TEMPLATE_DIR) / "page.css").read_text(encoding="utf-8"))

    def test_page_script_parses(self):
        node = shutil.which("node")
        if not node or subprocess.run([node, "--version"], capture_output=True).returncode:
            self.skipTest("no working node on PATH")
        script = pathlib.Path(quests_page.TEMPLATE_DIR) / "page.js"
        result = subprocess.run([node, "--check", str(script)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
