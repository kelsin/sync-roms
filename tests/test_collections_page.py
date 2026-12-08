import base64
import contextlib
import hashlib
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
from sync_roms import collections, collections_page, games_page, inventory, names, previews, quests_history, quests_page, scrape_plan, store, tags, usersettings  # noqa: E402

SMW = "snes/Super Mario World (USA).zip"
TAGS = {"mario": {"name": "Mario", "emoji": "🍄"}, "platformers": {"name": "Platformers", "emoji": "🏃"}}


def tag_data():
    return {"tags": TAGS, "declined": {},
            "games": {SMW: {"tags": ["mario", "platformers", "ghost"]}}}


class PageSetup(helpers.DataDir):
    """Tags from tag_data, an empty storage listing and save() for one collection; no tests of its own."""

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(tags, "load", tag_data))
        self.enterContext(mock.patch.object(scrape_plan, "load_metadata", lambda system, fresh=False: {}))
        self.listing({})

    def save(self, **fields):
        collections.save_collection({"id": "mario", "name": "Mario", "description": "d", "games": [], **fields})

    def listing(self, files):
        return self.enterContext(mock.patch.object(inventory, "files", lambda prefix, sizes=True: {
            k: v for k, v in files.items() if k.startswith(prefix)}))


class Page(PageSetup):

    def test_games_sorted_by_title_not_system(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "b"},
                         {"system": "zzz", "bucket": "zzz/x.zip", "title": "A"}])
        games = collections_page.page_data()["collections"][0]["games"]
        self.assertEqual([g["title"] for g in games], ["A", "b"])

    def test_games_titles_tags_paths(self):
        self.save(games=[
            {"system": "snes", "bucket": SMW, "title": "Super </script> World"},
            {"system": "zzz", "bucket": "zzz/x.zip", "files": ["zzz/x2.zip"], "title": "X"}])
        data = collections_page.page_data()
        games = data["collections"][0]["games"]
        self.assertEqual(games[0], {"title": "Super </script> World", "system": "snes", "paths": [SMW],
                                    "tags": ["gen-4", "mario", "platformers"]})
        self.assertEqual(games[1]["paths"], ["zzz/x.zip", "zzz/x2.zip"])
        self.assertEqual(data["systems"]["snes"], "SNES")
        self.assertEqual(data["tags"], {"gen-4": {"name": "Generation 4", "emoji": "4️⃣"},
                                        "mario": {"name": "Mario", "emoji": "🍄"},
                                        "platformers": {"name": "Platformers", "emoji": "🏃"}})

    def test_generation_tags_only_when_a_listed_game_has_one(self):
        self.save(games=[{"system": "nes", "bucket": "nes/A.zip", "title": "A"},
                         {"system": "mame", "bucket": "mame/B.zip", "title": "B"}])
        for public in (True, False):
            data = collections_page.page_data(public=public)
            self.assertEqual({i: t for i, t in data["tags"].items() if i.startswith("gen-")},
                             {"gen-3": {"name": "Generation 3", "emoji": "3️⃣"}})
            games = {g["title"]: g for g in data["collections"][0]["games"]}
            self.assertEqual(games["A"]["tags"], ["gen-3"])
            self.assertEqual(games["B"]["tags"], [])

    def test_translated_rom_gets_a_flag(self):
        self.save(games=[{"system": "gba", "bucket": "gba/Mother 3 [T-En by Aeon Genesis].gba", "title": "M"},
                         {"system": "gba", "bucket": "gba/Mother 3 (Japan).gba", "title": "J"},
                         {"system": "snes", "bucket": SMW, "title": "S"}])
        games = {g["title"]: g for g in collections_page.page_data()["collections"][0]["games"]}
        self.assertEqual(games["M"]["flag"], "\U0001F1FA\U0001F1F8")
        self.assertNotIn("flag", games["J"])
        self.assertNotIn("flag", games["S"])

    def test_title_falls_back_to_names_title(self):
        self.save(games=[{"system": "snes", "bucket": SMW}])
        with mock.patch.object(names, "title", return_value="Scraped"):
            data = collections_page.page_data()
        self.assertEqual(data["collections"][0]["games"][0]["title"], "Scraped")

    def test_art_uris(self):
        self.save(art="mario")
        art = collections_page.page_data()["collections"][0]["art"]
        self.assertEqual(set(art), {"band", "box", "zelda"})
        for uri in art.values():
            self.assertTrue(uri.startswith("data:image/webp;base64,"))
        self.save(art="nope")
        self.assertEqual(collections_page.page_data()["collections"][0]["art"], {})

    def test_band_is_shrunk(self):
        from PIL import Image
        self.save(art="mario")
        uri = collections_page.page_data()["collections"][0]["art"]["band"]
        image = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))
        self.assertEqual(image.size, (150, 230))

    def test_band_is_cropped(self):
        from PIL import Image
        self.save(art="mario")
        uri = collections_page.page_data()["collections"][0]["art"]["band"]
        image = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))).convert("RGBA")
        top_left, bottom_left = image.getpixel((0, 0)), image.getpixel((0, image.height - 1))
        self.assertEqual(top_left[3], 255)
        self.assertEqual(bottom_left[3], 255)
        # WebP is lossy, so the colours match within a few levels rather than exactly.
        self.assertTrue(all(abs(a - b) <= 8 for a, b in zip(top_left[:3], bottom_left[:3])))

    def test_no_storage_means_no_tags(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "T"}])
        with mock.patch.object(tags, "load", side_effect=SystemExit(2)), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            data = collections_page.page_data()
        self.assertEqual(data["tags"], {})
        self.assertEqual(data["collections"][0]["games"][0]["tags"], [])
        self.assertEqual(err.getvalue().count("⚠️"), 1)

    def test_every_system_has_a_short_name_and_the_page_uses_it(self):
        systems = store.repo_json("systems")
        self.assertTrue(all(isinstance(s.get("short"), str) and s["short"].strip() for s in systems))
        self.assertEqual(store.short_name({"name": "Full Name"}), "Full Name")
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "S"}])
        self.assertEqual(collections_page.page_data()["systems"], {"snes": "SNES"})

    def test_release_year_from_metadata(self):
        meta = {"Super Mario World (USA).zip": {"releasedate": "19901121"}, "x.sfc": {"releasedate": "unknown"}}
        self.enterContext(mock.patch.object(scrape_plan, "load_metadata", lambda system, fresh=False: meta))
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "S"},
                         {"system": "snes", "bucket": "snes/x.sfc", "title": "X"}])
        games = {g["title"]: g for g in collections_page.page_data()["collections"][0]["games"]}
        self.assertEqual(games["S"]["year"], "1990")
        self.assertNotIn("year", games["X"])

    def test_title_is_the_scraped_name(self):
        meta = {"Super Mario World (USA).zip": {"name": "Super Mario World"}}
        self.enterContext(mock.patch.object(scrape_plan, "load_metadata", lambda system, fresh=False: meta))
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "Super Mario World (USA)"},
                         {"system": "snes", "bucket": "snes/x.sfc", "title": "X"}])
        self.assertEqual([g["title"] for g in collections_page.page_data()["collections"][0]["games"]],
                         ["Super Mario World", "X"])

    def test_malformed_metadata_drops_only_its_system(self):
        def load(system, fresh=False):
            return scrape_plan.parse_metadata('["x"]' if system == "gba" else json.dumps(
                {"Super Mario World (USA).zip": {"name": "Super Mario World"}}), f"scrapes/{system}/metadata.json")
        self.enterContext(mock.patch.object(scrape_plan, "load_metadata", load))
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "Super Mario World (USA)"},
                         {"system": "gba", "bucket": "gba/x.gba", "title": "X"}])
        for strict in (False, True):
            with mock.patch.object(collections_page.ui, "warn") as warn:
                meta = collections_page._metadata(["snes", "gba"], strict=strict)
            self.assertEqual(meta["snes"]["Super Mario World (USA).zip"]["name"], "Super Mario World")
            self.assertEqual(meta["gba"], {})
            self.assertIn("gba: metadata.json is malformed", warn.call_args.args[0])
        games = {g["title"] for g in collections_page.page_data()["collections"][0]["games"]}
        self.assertEqual(games, {"Super Mario World", "X"})

    def test_unreachable_storage_means_no_years(self):
        self.enterContext(mock.patch.object(scrape_plan, "load_metadata", side_effect=SystemExit(2)))
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "S"}])
        data = collections_page.page_data()
        self.assertNotIn("year", data["collections"][0]["games"][0])

    def test_sizes_rom_and_art(self):
        self.listing({SMW: 1000, "snes/other.zip": 5,
                      "scrapes/snes/covers/Super Mario World (USA).png": 40,
                      "scrapes/snes/videos/Super Mario World (USA).mp4": 200,
                      "scrapes/snes/onion/Super Mario World (USA).png": 9999,
                      "scrapes/snes/spruce/Super Mario World (USA).qoi": 9999,
                      "scrapes/snes/metadata.json": 7777, "scrapes/snes/matches.json": 7777,
                      "scrapes/snes/covers/Other.png": 3})
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "S"}])
        c = collections_page.page_data()["collections"][0]
        self.assertEqual(c["games"][0]["size"], {"rom": 1000, "art": 240})
        self.assertEqual(c["size"], {"rom": 1000, "art": 240})

    def test_sizes_multi_disc_and_unknown(self):
        self.listing({"psx/a (Disc 1).chd": 100, "psx/a (Disc 2).chd": 150, "psx/a.m3u": 1,
                      "scrapes/psx/covers/a.png": 10, "scrapes/psx/covers/a (Disc 2).png": 5,
                      "BIOS/psx/x.bin": 99999})
        self.save(games=[
            {"system": "psx", "bucket": "psx/a.m3u", "files": ["psx/a (Disc 1).chd", "psx/a (Disc 2).chd"], "title": "A"},
            {"system": "psx", "bucket": "psx/missing.chd", "title": "M"}])
        games = {g["title"]: g for g in collections_page.page_data()["collections"][0]["games"]}
        self.assertEqual(games["A"]["size"], {"rom": 251, "art": 15})
        self.assertNotIn("size", games["M"])
        self.assertEqual(collections_page.page_data()["collections"][0]["size"], {"rom": 251, "art": 15})

    def test_zero_byte_media_not_counted(self):
        self.listing({SMW: 10, "scrapes/snes/covers/Super Mario World (USA).png": 0})
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "S"}])
        self.assertEqual(collections_page.page_data()["collections"][0]["games"][0]["size"], {"rom": 10, "art": 0})

    def test_unreachable_storage_means_no_sizes(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "S"}])
        with mock.patch.object(inventory, "files", side_effect=SystemExit(2)), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            data = collections_page.page_data()
        self.assertNotIn("size", data["collections"][0]["games"][0])
        self.assertEqual(data["collections"][0]["size"], {"rom": 0, "art": 0})
        self.assertEqual(err.getvalue().count("⚠️"), 1)

    def test_unknown_system_name_falls_back(self):
        self.save(games=[{"system": "zzz", "bucket": "zzz/x.zip", "title": "X"}])
        self.assertEqual(collections_page.page_data()["systems"]["zzz"], "zzz")


class Sprites(PageSetup):

    def test_system_sprite_is_the_pixel_console_sprite(self):
        from PIL import Image
        from sync_roms.custom_themes.pixel import build
        from sync_roms.custom_themes.pixel.sprite import render
        sprites = collections_page.system_sprites({"snes", "zzz"})
        self.assertEqual(list(sprites), ["snes"])  # zzz isn't a system, so it has no sprite
        prefix = "data:image/png;base64,"
        self.assertTrue(sprites["snes"].startswith(prefix))
        with Image.open(io.BytesIO(base64.b64decode(sprites["snes"][len(prefix):]))) as got:
            want = render(build.systems("CONSOLES")["sfc"](), 1, "sel")
            self.assertEqual(got.size, want.size)
            self.assertEqual(got.convert("RGBA").tobytes(), want.tobytes())

    def test_every_system_has_a_sprite(self):
        buckets = {s["bucket"] for s in store.repo_json("systems")}
        self.assertEqual(set(collections_page.system_sprites(buckets)), buckets)

    def test_sprite_files_are_the_pixel_pages(self):
        from sync_roms import pixel_art_page
        tmp = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        sprites = collections_page.system_sprites({"snes", "msx", "msx2"}, str(tmp / "art"))
        # one file per sprite, named as the pixel page names it, so the CDN key is the pixel page's
        self.assertEqual(sprites, {"msx": "art/systems/msx.png", "msx2": "art/systems/msx.png",
                                   "snes": "art/systems/sfc.png"})
        self.assertEqual(sorted(os.listdir(tmp / "art" / "systems")), ["msx.png", "sfc.png"])
        pixel_art_page.sprite_sections(str(tmp / "pixel"))
        for name in ("msx.png", "sfc.png"):
            ours = (tmp / "art" / "systems" / name).read_bytes()
            self.assertIn(ours, [f.read_bytes() for f in (tmp / "pixel").rglob(name)], name)

    def test_page_data_has_one_sprite_per_used_system(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "A"},
                         {"system": "snes", "bucket": "snes/b.zip", "title": "B"},
                         {"system": "gba", "bucket": "gba/c.zip", "title": "C"}])
        sprites = collections_page.page_data()["sprites"]
        self.assertEqual(sorted(sprites), ["gba", "snes"])


class LocalSprites(PageSetup):

    def setUp(self):
        super().setUp()
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(mock.patch.object(previews, "game_thumb", return_value=None))
        self.path = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), "collections", "index.html")
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "A"}])

    def test_sprites_are_files_beside_the_page(self):
        collections_page.write_page(self.path)
        self.assertEqual(page_json(self.path)["sprites"], {"snes": "art/systems/sfc.png"})
        self.assertTrue(os.path.exists(os.path.join(os.path.dirname(self.path), "art", "systems", "sfc.png")))

    def test_a_changed_sprite_rewrites_the_local_page(self):
        collections_page.write_page(self.path)
        sprite = os.path.join(os.path.dirname(self.path), "art", "systems", "sfc.png")
        with open(sprite, "wb") as f:
            f.write(b"old drawing")
        self.assertTrue(collections_page.update_page(self.path))
        with open(sprite, "rb") as f:
            self.assertNotEqual(f.read(), b"old drawing")


def art_name(bucket, thumb):
    """The 16 hex digits a game's pictures are named with."""
    return hashlib.sha1((bucket + "\0" + os.path.basename(thumb)).encode()).hexdigest()[:16]


def page_json(path):
    """The parsed page-data block of a written page."""
    with open(path, encoding="utf-8") as f:
        html = f.read()
    return json.loads(html.split('id="page-data">', 1)[1].split("</script>", 1)[0])


class RomLinks(PageSetup):
    def games(self, bases, public=False):
        usersettings.save_settings({"rom_base": bases} if bases else {})
        return collections_page.page_data(public=public)["collections"][0]["games"]

    def test_no_urls_without_rom_base(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        self.assertNotIn("urls", self.games(None)[0])

    def test_urls_encode_each_segment_and_ignore_trailing_slash(self):
        bucket = "gba/It's [a] game #1 (USA).gba"
        self.save(games=[{"system": "gba", "bucket": bucket, "title": "x"}])
        self.assertEqual(self.games("https://192.168.68.98:5006/roms/")[0]["urls"],
                         ["https://192.168.68.98:5006/roms/gba/It%27s%20%5Ba%5D%20game%20%231%20(USA).gba"])

    def test_urls_parallel_to_paths_for_multi_file_games(self):
        self.save(games=[{"system": "psx", "bucket": "psx/G.m3u", "files": ["psx/G (Disc 1).chd"], "title": "G"}])
        game = self.games("http://nas:5005/roms")[0]
        self.assertEqual(game["paths"], ["psx/G.m3u", "psx/G (Disc 1).chd"])
        self.assertEqual(game["urls"], ["http://nas:5005/roms/psx/G.m3u", "http://nas:5005/roms/psx/G%20(Disc%201).chd"])

    def test_render_links_to_the_local_games_page(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        usersettings.save_settings({})
        self.assertIn('"games": "games/index.html"', collections_page.render())
        self.assertIn('"games": "../games/index.html"', collections_page.render(games="../games/index.html"))

    def test_render_links_to_the_local_quests_page_only_when_given(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        usersettings.save_settings({})
        self.assertNotIn('"quests"', collections_page.render())
        self.assertIn('"quests": "../quests/index.html"', collections_page.render(quests="../quests/index.html"))
        self.assertIn("data.quests", collections_page.template_files()["page.js"])

    def test_public_data_has_no_urls(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        game = self.games("https://nas/roms", public=True)[0]
        self.assertNotIn("urls", game)
        self.assertNotIn("paths", game)

    def test_a_base_that_is_not_http_is_ignored_with_a_warning(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            games = self.games("javascript:alert(1)//")
        self.assertNotIn("urls", games[0])
        self.assertIn("rom_base", out.getvalue())


class Public(PageSetup):
    def setUp(self):
        super().setUp()
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.thumb = self.enterContext(mock.patch.object(previews, "game_thumb", return_value=None))

    def png(self, width=400):
        from PIL import Image
        path = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), "t.png")
        Image.new("RGB", (width, width // 2), "red").save(path)
        return path

    def test_game_art_written_small_and_large(self):
        from PIL import Image
        self.thumb.return_value = self.png()
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        out = self.enterContext(tempfile.TemporaryDirectory())
        collections_page.write_public(out)
        h = art_name(SMW, self.thumb.return_value)
        data = page_json(os.path.join(out, "index.html"))
        self.assertEqual(data["collections"][0]["games"][0]["img"],
                         {"s": f"art/games/{h}-s.webp", "l": f"art/games/{h}-l.webp"})
        with Image.open(os.path.join(out, "art", "games", f"{h}-s.webp")) as small:
            self.assertEqual(small.width, 96)
        with Image.open(os.path.join(out, "art", "games", f"{h}-l.webp")) as large:
            self.assertLessEqual(large.width, 300)
        for root, _, files in os.walk(out):
            for f in files:
                self.assertNotIn("Super Mario", f)
        with open(os.path.join(out, "index.html"), encoding="utf-8") as f:
            self.assertNotIn("Super Mario World (USA).zip", f.read())

    def test_local_page_has_game_art_files_beside_it(self):
        self.thumb.return_value = self.png()
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        page = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), "collections", "index.html")
        collections_page.write_page(page)
        h = art_name(SMW, self.thumb.return_value)
        self.assertEqual(page_json(page)["collections"][0]["games"][0]["img"],
                         {"s": f"art/games/{h}-s.webp", "l": f"art/games/{h}-l.webp"})
        self.assertTrue(os.path.exists(os.path.join(os.path.dirname(page), "art", "games", f"{h}-l.webp")))
        self.assertFalse(collections_page.update_page(page))  # nothing changed
        self.thumb.return_value = None
        self.assertTrue(collections_page.update_page(page))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(page), "art", "games")))

    def test_never_replaces_folders_it_did_not_make(self):
        self.thumb.return_value = self.png()
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        out = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("art", "games"):
            (out / name).mkdir()
            (out / name / "my-photo.jpg").write_text("mine")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            collections_page.write_page(str(out / "x.html"))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            games_page.write_local(str(out / "x.html"))
        for name in ("art", "games"):
            self.assertEqual((out / name / "my-photo.jpg").read_text(), "mine")
        self.assertFalse((out / "x.html").exists())
        (out / "art" / "my-photo.jpg").unlink()
        (out / "games" / "my-photo.jpg").unlink()
        for _ in range(2):  # its own folders (empty, then marked) are replaced
            collections_page.write_page(str(out / "x.html"))
            games_page.write_local(str(out / "x.html"))
        self.assertTrue((out / "art" / collections_page.MARKER).exists())
        self.assertTrue((out / "games" / collections_page.MARKER).exists())

    def test_replaces_unmarked_folders_holding_only_page_files(self):
        out = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        (out / "art" / "games").mkdir(parents=True)
        (out / "art" / "mario-box.webp").write_bytes(b"x")
        (out / "art" / "games" / "0123-s.webp").write_bytes(b"x")
        (out / "games" / "art" / "games").mkdir(parents=True)
        for name in ("index.html", "page.css", "page.js", "art/games/0123-l.webp"):
            (out / "games" / name).write_text("old")
        collections_page.write_page(str(out / "x.html"))
        games_page.write_local(str(out / "x.html"))
        self.assertFalse((out / "art").exists())  # no art now: the old folder went
        self.assertNotEqual((out / "games" / "index.html").read_text(), "old")

    def encodes(self, encode):
        return sum(1 for c in encode.call_args_list if c.args[0] == self.thumb.return_value)

    def cached_thumb(self, tag="abc", colour="red"):
        from PIL import Image
        folder = os.path.join(store.cache_dir(), "preview-cache", "snes")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"smw.{tag}.webp")
        Image.new("RGB", (300, 150), colour).save(path)
        return path

    def test_finished_pictures_are_kept_and_not_encoded_again(self):
        self.thumb.return_value = self.cached_thumb()
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        with mock.patch.object(collections_page, "webp_bytes", wraps=collections_page.webp_bytes) as encode:
            collections_page.write_public(self.enterContext(tempfile.TemporaryDirectory()))
            self.assertEqual(self.encodes(encode), 2)
            out = self.enterContext(tempfile.TemporaryDirectory())
            collections_page.write_public(out)
            self.assertEqual(self.encodes(encode), 2)
        h = art_name(SMW, self.thumb.return_value)
        self.assertTrue(os.path.exists(os.path.join(out, "art", "games", f"{h}-l.webp")))

    def test_a_replaced_image_is_encoded_again_and_old_pictures_go(self):
        folder = os.path.dirname(self.cached_thumb("one"))
        self.thumb.return_value = os.path.join(folder, "smw.one.webp")
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        collections_page.write_public(self.enterContext(tempfile.TemporaryDirectory()))
        self.thumb.return_value = self.cached_thumb("two")
        with mock.patch.object(collections_page, "webp_bytes", wraps=collections_page.webp_bytes) as encode:
            collections_page.write_public(self.enterContext(tempfile.TemporaryDirectory()))
        self.assertEqual(self.encodes(encode), 2)
        self.assertEqual([f for f in os.listdir(folder) if ".pg-" in f and f.startswith("smw.one.")], [])

    def test_a_new_picture_version_rewrites_the_local_page(self):
        self.thumb.return_value = self.cached_thumb("one")
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        page = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), "index.html")
        collections_page.write_page(page)
        self.assertFalse(collections_page.update_page(page))
        self.thumb.return_value = self.cached_thumb("two", "blue")
        self.assertTrue(collections_page.update_page(page))
        img = page_json(page)["collections"][0]["games"][0]["img"]
        self.assertEqual(img["l"], f"art/games/{art_name(SMW, self.thumb.return_value)}-l.webp")
        with open(os.path.join(os.path.dirname(page), img["l"]), "rb") as f, \
                open(self.thumb.return_value[:-len(".webp")] + ".pg-l300q80.webp", "rb") as kept:
            self.assertEqual(f.read(), kept.read())
        self.assertFalse(collections_page.update_page(page))

    def test_changed_collection_art_rewrites_the_local_page(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        page = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), "index.html")
        with mock.patch.object(collections_page, "_art", lambda art_id, art_dir: self.collection_art(art_dir, b"one")):
            collections_page.write_page(page)
            self.assertFalse(collections_page.update_page(page))
        with mock.patch.object(collections_page, "_art", lambda art_id, art_dir: self.collection_art(art_dir, b"two")):
            self.assertTrue(collections_page.update_page(page))
        with open(os.path.join(os.path.dirname(page), "art", "c-box.webp"), "rb") as f:
            self.assertEqual(f.read(), b"two")

    @staticmethod
    def collection_art(art_dir, data):
        os.makedirs(art_dir, exist_ok=True)
        with open(os.path.join(art_dir, "c-box.webp"), "wb") as f:
            f.write(data)
        return {"box": "art/c-box.webp"}

    def test_unreadable_art_is_skipped(self):
        bad = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), "bad.png")
        with open(bad, "wb") as f:
            f.write(b"not an image")
        self.thumb.return_value = bad
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        out = self.enterContext(tempfile.TemporaryDirectory())
        collections_page.write_public(out)
        self.assertNotIn("img", page_json(os.path.join(out, "index.html"))["collections"][0]["games"][0])

    def test_game_without_art_has_no_img(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        out = self.enterContext(tempfile.TemporaryDirectory())
        collections_page.write_public(out)
        self.assertNotIn("img", page_json(os.path.join(out, "index.html"))["collections"][0]["games"][0])

    def test_bucket_in_two_collections_made_once(self):
        self.thumb.return_value = self.png()
        game = {"system": "snes", "bucket": SMW, "title": "x"}
        self.save(games=[game])
        collections.save_collection({"id": "other", "name": "Other", "description": "d", "games": [game]})
        out = self.enterContext(tempfile.TemporaryDirectory())
        collections_page.write_public(out)
        imgs = [c["games"][0]["img"] for c in page_json(os.path.join(out, "index.html"))["collections"]]
        self.assertEqual(imgs[0], imgs[1])
        self.thumb.assert_called_once_with(SMW)

    def test_page_data_without_art_dir_has_no_img(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        data = collections_page.page_data()
        self.assertNotIn("img", data["collections"][0]["games"][0])
        self.thumb.assert_not_called()

    def test_credit_only_in_public(self):
        self.save(games=[])
        out = self.enterContext(tempfile.TemporaryDirectory())
        collections_page.write_public(out)
        self.assertEqual(page_json(os.path.join(out, "index.html"))["credit"]["url"], collections_page.CREDIT_URL)
        self.assertNotIn("credit", collections_page.page_data())

    def test_public_data_has_no_paths_and_no_links(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        out = self.enterContext(tempfile.TemporaryDirectory())
        collections_page.write_public(out)
        data = page_json(os.path.join(out, "index.html"))
        self.assertNotIn("home", data)
        self.assertNotIn("games", data)
        self.assertNotIn("paths", data["collections"][0]["games"][0])
        with open(os.path.join(out, "index.html"), encoding="utf-8") as f:
            self.assertNotIn("Super Mario World (USA).zip", f.read())

    def test_public_writes_separate_files(self):
        self.save(art="mario")
        out = self.enterContext(tempfile.TemporaryDirectory())
        collections_page.write_public(out)
        self.assertEqual(sorted(f for f in os.listdir(out) if os.path.isfile(os.path.join(out, f))),
                         ["index.html", "page.css", "page.js"])
        art = page_json(os.path.join(out, "index.html"))["collections"][0]["art"]
        self.assertEqual(art["band"], "art/mario-band.webp")
        self.assertTrue(os.path.isfile(os.path.join(out, "art", "mario-band.webp")))
        with open(os.path.join(out, "index.html"), encoding="utf-8") as f:
            self.assertNotIn("data:image", f.read())

    def test_public_shared_art_written_once(self):
        self.save(art="mario")
        collections.save_collection({"id": "other", "name": "Other", "description": "d", "games": [], "art": "mario"})
        out = self.enterContext(tempfile.TemporaryDirectory())
        collections_page.write_public(out)
        arts = [c["art"] for c in page_json(os.path.join(out, "index.html"))["collections"]]
        self.assertEqual(arts[0], arts[1])
        written = sorted(os.listdir(os.path.join(out, "art")))
        self.assertEqual(written, sorted(path.split("/", 1)[1] for path in arts[0].values()))

    def test_public_removes_stale_files(self):
        out = self.enterContext(tempfile.TemporaryDirectory())
        os.makedirs(os.path.join(out, "art"))
        open(os.path.join(out, "art", "gone-band.webp"), "wb").close()
        collections_page.write_public(out)
        self.assertFalse(os.path.exists(os.path.join(out, "art", "gone-band.webp")))

    def test_local_data_unchanged(self):
        self.save(games=[{"system": "snes", "bucket": SMW, "title": "x"}])
        data = collections_page.page_data()
        self.assertNotIn("home", data)
        self.assertNotIn("games", data)
        self.assertEqual(data["collections"][0]["games"][0]["paths"], [SMW])


class Export(PageSetup):
    GAMES = [{"system": "snes", "bucket": "snes/a.sfc", "title": "A", "note": "n"}]

    def saved(self):
        collections.save_collection({"id": "couch", "name": "Couch", "games": self.GAMES})

    def test_private_page_embeds_export(self):
        self.saved()
        self.assertEqual(collections_page.page_data()["collections"][0]["export"],
                         {"name": "Couch", "games": self.GAMES})

    def test_public_page_has_no_export(self):
        self.saved()
        self.assertNotIn("export", collections_page.page_data(public=True)["collections"][0])

    def test_export_button_is_conditional(self):
        js = collections_page.template_files()["page.js"]
        for text in ("c.export", '"Export"', "download", "application/json"):
            self.assertIn(text, js)


DATA_BLOCK = '<script type="application/json" id="page-data">{}</script>'


class TemplateTest(unittest.TestCase):
    def setUp(self):
        self.files = collections_page.template_files()
        self.html = "\n".join(self.files.values())

    def test_empty_data_block(self):
        self.assertEqual(self.files["page.html"].count(DATA_BLOCK), 1)

    def test_page_html_links_its_files(self):
        html = self.files["page.html"]
        self.assertIn('<link rel="stylesheet" href="page.css">', html)
        self.assertIn('<script src="page.js"></script>', html)

    def test_no_closing_script_in_js(self):
        self.assertNotIn("</script>", self.files["page.js"])

    def test_render_is_self_contained(self):
        html = collections_page.render({"tags": {}, "systems": {}, "collections": []})
        self.assertNotIn('href="page.css"', html)
        self.assertNotIn('src="page.js"', html)
        self.assertIn(self.files["page.css"].strip()[:40], html)
        self.assertIn("<style>", html)

    def test_back_link_and_copy_column_are_conditional(self):
        js = self.files["page.js"]
        self.assertIn("data.games", js)
        self.assertIn("hasPaths", js)

    def test_box_art_column_popover_and_credit(self):
        js = self.files["page.js"]
        for text in ("hasArt", "art-pop", "game.img.s", "game.img.l", "data.credit"):
            self.assertIn(text, js)

    def test_games_without_art_get_a_title_card(self):
        js = self.files["page.js"]
        for text in ("titleCard(game.title, game.system)", "data.sprites", "card-initials", "card-sprite"):
            self.assertIn(text, js)
        self.assertNotIn("thumb none", js)
        self.assertIn(".thumb.card", self.files["page.css"])
        self.assertIn('id="credit"', self.files["page.html"])

    def test_no_external_urls(self):
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)

    def test_no_innerhtml(self):
        self.assertNotIn("innerHTML", self.html)

    def test_one_open_row_with_sticky_header(self):
        self.assertIn("position: sticky; top: var(--bar-h", self.html)
        self.assertIn("overflow: clip", self.html)
        self.assertNotIn("<details", self.html)
        self.assertNotIn("overflow: hidden; min-width", self.html)

    def test_size_column_and_sort(self):
        for needle in ('["year", "Year", "col-year"]', '["size", "Size", "col-size"]', "col[0] === \"size\" ? -1 : 1", "Art data", "formatSize", "pills"):
            self.assertIn(needle, self.html)

    def test_reads_and_writes_hash(self):
        for needle in ("replaceState", "hashchange", "URLSearchParams"):
            self.assertIn(needle, self.html)


class CommandTest(helpers.Cmd):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(tags, "load", tag_data))
        self.opened = self.enterContext(mock.patch("webbrowser.open", return_value=True))

        self.games_links = []
        self.games_quests = []
        self.quests_calls = []

        def quests_write_local(out_dir, collections_url=None, games_url=None):
            self.quests_calls.append((out_dir, collections_url, games_url))
        self.enterContext(mock.patch.object(quests_page, "write_local", quests_write_local))

        def write_local(page, games_dir=None, collections_url="../", quests_url=None):
            games_dir = games_dir or os.path.join(os.path.dirname(page), "games")
            self.games_links.append((games_dir, collections_url))
            self.games_quests.append(quests_url)
            os.makedirs(games_dir, exist_ok=True)
            with open(os.path.join(games_dir, "index.html"), "w") as f:
                f.write("games")
        self.enterContext(mock.patch.object(games_page, "write_local", write_local))

    def save(self, name):
        collections.save_collection({"id": "mario", "name": name, "description": "d", "games": []})

    def page(self, *args):
        return self.run_cmd("site", "page", *args)[0]

    def test_writes_and_opens(self):
        self.save("Plumber Picks")
        self.assertEqual(self.page(), 0)
        path = collections_page.DEFAULT_PATH()
        self.assertEqual(path, os.path.join(store.data_dir(), "share", "collections", "collections", "index.html"))
        site = os.path.dirname(os.path.dirname(path))
        with open(os.path.join(site, "index.html"), encoding="utf-8") as f:
            self.assertIn('url=games/index.html"', f.read())
        self.assertTrue(os.path.exists(os.path.join(site, "games", "index.html")))
        self.assertEqual(self.games_links, [(os.path.join(site, "games"), "../collections/index.html")])
        with open(path, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("Plumber Picks", html)
        self.assertIn('"games": "../games/index.html"', html)
        self.assertNotIn('id="page-data">{}<', html)
        self.opened.assert_called_once_with(pathlib.Path(os.path.join(site, "index.html")).as_uri())

    def test_site_page_builds_the_quests_page_with_history(self):
        self.save("Plumber Picks")
        os.makedirs(os.path.dirname(quests_history.PATH()), exist_ok=True)
        with open(quests_history.PATH(), "w") as f:
            f.write("{}\n")
        self.assertEqual(self.page(), 0)
        path = collections_page.DEFAULT_PATH()
        site = os.path.dirname(os.path.dirname(path))
        self.assertEqual(self.quests_calls, [(os.path.join(site, "quests"), "../collections/index.html", "../games/index.html")])
        self.assertEqual(self.games_quests, ["../quests/index.html"])
        with open(path, encoding="utf-8") as f:
            self.assertIn('"quests": "../quests/index.html"', f.read())

    def test_site_page_without_history_links_no_quests_page(self):
        self.save("Plumber Picks")
        self.assertEqual(self.page(), 0)
        self.assertEqual(self.quests_calls, [])
        self.assertEqual(self.games_quests, [None])
        with open(collections_page.DEFAULT_PATH(), encoding="utf-8") as f:
            self.assertNotIn('"quests"', f.read())

    def test_out_writes_elsewhere(self):
        self.save("Plumber Picks")
        out = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), "x", "page.html")
        self.assertEqual(self.page("--out", out), 0)
        with open(out, encoding="utf-8") as f:
            self.assertIn("Plumber Picks", f.read())
        self.assertFalse(os.path.exists(collections_page.DEFAULT_PATH()))
        self.opened.assert_called_once_with(pathlib.Path(out).as_uri())

    def test_out_links_the_pages_to_their_index_files(self):
        self.save("Plumber Picks")
        out = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), "my page.html")
        self.assertEqual(self.page("--out", out), 0)
        self.assertEqual(self.games_links, [(os.path.join(os.path.dirname(out), "games"), "../my%20page.html")])
        with open(out, encoding="utf-8") as f:
            self.assertIn('"games": "games/index.html"', f.read())

    def test_script_tag_escaped(self):
        self.save("</script><b>")
        self.page()
        with open(collections_page.DEFAULT_PATH(), encoding="utf-8") as f:
            html = f.read()
        empty = collections_page.render({"tags": {}, "systems": {}, "collections": []})
        self.assertEqual(html.count("</script>"), empty.count("</script>"))
        self.assertNotIn("<b>", html.split('id="page-data">')[1].split("</script>")[0])

    def test_dry_run_refused(self):
        self.assertEqual(self.page("--dry-run"), 2)


if __name__ == "__main__":
    unittest.main()
