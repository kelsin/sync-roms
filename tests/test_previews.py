import io
import os
import shutil
import sys
import tarfile
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import mirroring, previews, runtime, s3, store, themeart  # noqa: E402


def listing(*keys):
    return {k: None for k in keys}


class PreviewsTests(unittest.TestCase):
    def setUp(self):
        previews.reset()
        self.addCleanup(previews.reset)

    def files(self, *keys):
        return mock.patch.object(previews.inventory, "files", return_value=listing(*keys))

    def isfile(self):
        return mock.patch.object(previews.os.path, "isfile", return_value=True)

    def root(self, value):
        return mock.patch.object(s3, "read_root", return_value=value)

    def test_collection_art_path(self):
        self.assertEqual(previews.collection("shmup"), themeart.art_png("shmup"))
        self.assertIsNone(previews.collection(None))

    def test_card_collection_is_the_art_the_cards_frontend_gets(self):
        box = os.path.join(themeart.THEME_DATA, "art-box", "Imgs", "favorites.png")
        self.assertEqual(previews.card_collection("favorites", {"layout": "spruce"}), box)
        self.assertEqual(previews.card_collection("favorites", {"layout": "spruce", "spruce_theme": "Zelda"}), box)
        self.assertEqual(previews.card_collection("favorites", {"layout": "esde", "spruce_theme": "Zelda"}), themeart.art_png("favorites"))
        self.assertEqual(previews.card_collection("favorites", {}), themeart.art_png("favorites"))
        self.assertTrue(os.path.isfile(box))
        self.assertIsNone(previews.card_collection("nope", {"layout": "spruce"}))
        self.assertIsNone(previews.card_collection(None, {"layout": "spruce"}))

    def test_game_prefers_covers_then_mix_title_screenshot(self):
        with self.files("scrapes/gba/screenshots/G.png", "scrapes/gba/miximages/G.png"), self.root("/r"), self.isfile():
            self.assertTrue(previews.game("gba/G.zip").endswith("scrapes/gba/miximages/G.png"))

    def test_game_with_subfolder_and_dots(self):
        with self.files("scrapes/ps2/covers/USA/Dr. Mario.jpg"), self.root("/r"), self.isfile():
            self.assertEqual(previews.game("ps2/USA/Dr. Mario.chd"),
                             s3.safe_join("/r", "scrapes/ps2/covers/USA/Dr. Mario.jpg"))

    def test_game_without_art_is_none(self):
        with self.files("scrapes/gba/covers/Other.png"), self.root("/r"):
            self.assertIsNone(previews.game("gba/G.zip"))

    def test_folder_storage_returns_file_in_place(self):
        key = "scrapes/gba/covers/G.png"
        with self.files(key), self.root("/r"), self.isfile(), mock.patch.object(s3, "download") as dl:
            self.assertEqual(previews.game("gba/G.zip"), s3.safe_join("/r", key))
        dl.assert_not_called()

    def test_listed_but_missing_file_in_folder_mode_is_none(self):
        with self.files("scrapes/gba/covers/G.png"), self.root("/nowhere"):
            self.assertIsNone(previews.game("gba/G.zip"))

    def test_mirror_miss_falls_back_to_the_storage_folder(self):
        key = "scrapes/gba/covers/G.png"
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "storage", os.path.dirname(key)))
            want = os.path.join(tmp, "storage", key)
            with open(want, "wb") as f:
                f.write(b"x")
            with self.files(key), self.root(os.path.join(tmp, "mirror")), \
                    mock.patch.object(runtime, "_mirror_root", os.path.join(tmp, "mirror")), \
                    mock.patch.object(runtime, "ROOT", os.path.join(tmp, "storage")):
                self.assertEqual(previews.game("gba/G.zip"), want)

    def test_mirror_miss_with_a_bucket_downloads(self):
        key = "scrapes/gba/covers/G.png"
        path = os.path.join(store.cache_dir(), "previews", key)
        shutil.rmtree(os.path.join(store.cache_dir(), "previews"), ignore_errors=True)
        self.addCleanup(shutil.rmtree, os.path.join(store.cache_dir(), "previews"), ignore_errors=True)

        def fake(job, storage=False):
            os.makedirs(os.path.dirname(job[1]), exist_ok=True)
            with open(job[1], "wb") as f:
                f.write(b"x")

        with tempfile.TemporaryDirectory() as tmp:
            with self.files(key), self.root(tmp), mock.patch.object(runtime, "_mirror_root", tmp), \
                    mock.patch.object(runtime, "ROOT", None), \
                    mock.patch.object(s3, "download", side_effect=fake) as dl:
                self.assertEqual(previews.game("gba/G.zip"), path)
                self.assertEqual(runtime._mirror_root, tmp)
        dl.assert_called_once_with((key, path, None), storage=True)  # read past the mirror

    def test_a_preview_download_never_switches_the_mirror_for_other_threads(self):
        key = "scrapes/gba/covers/G.png"
        shutil.rmtree(os.path.join(store.cache_dir(), "previews"), ignore_errors=True)
        self.addCleanup(shutil.rmtree, os.path.join(store.cache_dir(), "previews"), ignore_errors=True)
        started, release = threading.Event(), threading.Event()

        def fake(job, storage=False):
            started.set()
            release.wait(5)
            os.makedirs(os.path.dirname(job[1]), exist_ok=True)
            with open(job[1], "wb") as f:
                f.write(b"x")

        with tempfile.TemporaryDirectory() as tmp:
            with self.files(key), mock.patch.object(runtime, "_mirror_root", tmp), \
                    mock.patch.object(runtime, "ROOT", None), mock.patch.object(s3, "download", side_effect=fake):
                thread = threading.Thread(target=previews.game, args=("gba/G.zip",))
                thread.start()
                self.assertTrue(started.wait(5))
                seen = runtime._mirror_root  # the main thread's reads while the preview downloads
                with mirroring.storage_reads():  # e.g. reload_changes, overlapping the download
                    release.set()
                    thread.join(5)
                self.assertEqual(seen, tmp)
                self.assertEqual(runtime._mirror_root, tmp)

    def test_bucket_downloads_once_into_previews(self):
        key = "scrapes/gba/covers/G.png"
        path = os.path.join(store.cache_dir(), "previews", key)

        def fake(job, storage=False):
            os.makedirs(os.path.dirname(job[1]), exist_ok=True)
            with open(job[1], "wb") as f:
                f.write(b"x")

        with self.files(key), self.root(None), mock.patch.object(s3, "download", side_effect=fake) as dl:
            self.assertEqual(previews.game("gba/G.zip"), path)
            self.assertEqual(previews.game("gba/G.zip"), path)
        dl.assert_called_once_with((key, path, None), storage=False)

    def test_bucket_download_error_is_none(self):
        with self.files("scrapes/gba/covers/G.png"), self.root(None), \
                mock.patch.object(s3, "download", side_effect=OSError("boom")):
            self.assertIsNone(previews.game("gba/G.zip"))

    def test_index_read_once_per_system(self):
        with self.files("scrapes/gba/covers/G.png", "scrapes/gba/covers/H.png") as files, self.root("/r"):
            previews.game("gba/G.zip")
            previews.game("gba/H.zip")
        files.assert_called_once_with("scrapes/gba/", sizes=False)



class GameThumbTests(unittest.TestCase):
    KEY = "scrapes/gba/covers/G.png"

    def setUp(self):
        previews.reset()
        self.addCleanup(previews.reset)
        cache = os.path.join(store.cache_dir(), "preview-cache")
        shutil.rmtree(cache, ignore_errors=True)
        self.addCleanup(shutil.rmtree, cache, ignore_errors=True)
        self.root = self.enterContext(tempfile.TemporaryDirectory())
        self.source = os.path.join(self.root, self.KEY)
        os.makedirs(os.path.dirname(self.source))
        self.write((600, 900), "RGBA")

    def write(self, size, mode="RGB"):
        from PIL import Image
        Image.new(mode, size, (255, 0, 0, 128) if mode == "RGBA" else "red").save(self.source)
        return os.path.getsize(self.source)

    def thumb(self, size=None, etag=None):
        size = os.path.getsize(self.source) if size is None else size
        with mock.patch.object(previews.inventory, "files", return_value={self.KEY: size}), \
                mock.patch.object(previews.inventory, "known", return_value=(size, etag) if etag else None), \
                mock.patch.object(s3, "read_root", return_value=self.root):
            previews.reset()
            return previews.game_thumb("gba/G.zip")

    def test_makes_a_300_px_wide_webp_keeping_alpha(self):
        from PIL import Image
        path = self.thumb()
        size = os.path.getsize(self.source)
        self.assertEqual(path, os.path.join(store.cache_dir(), "preview-cache", "scrapes/gba/covers", f"G.s{size}.webp"))
        with Image.open(path) as image:
            self.assertEqual((image.format, image.size, image.mode), ("WEBP", (300, 450), "RGBA"))

    def test_etag_names_the_thumbnail_when_known(self):
        self.assertTrue(self.thumb(etag='"abc-2"').endswith("/G.abc-2.webp"))

    def test_a_cached_thumbnail_never_touches_the_source(self):
        size = os.path.getsize(self.source)
        first = self.thumb()
        os.remove(self.source)
        with mock.patch.object(previews.os.path, "isfile", side_effect=AssertionError("stat")):
            self.assertEqual(self.thumb(size), first)

    def test_a_changed_tag_makes_a_new_thumbnail_and_removes_the_old(self):
        old = self.thumb()
        self.write((300, 300))
        new = self.thumb()
        self.assertNotEqual(new, old)
        self.assertTrue(os.path.exists(new))
        self.assertFalse(os.path.exists(old))
        etag = self.thumb(etag='"e1"')
        self.assertFalse(os.path.exists(new))
        self.assertTrue(os.path.exists(etag))

    def test_other_games_thumbnails_with_a_similar_name_stay(self):
        other = os.path.join(store.cache_dir(), "preview-cache", "scrapes/gba/covers", "G. Two.s1.webp")
        os.makedirs(os.path.dirname(other))
        open(other, "wb").close()
        self.thumb()
        self.assertTrue(os.path.exists(other))

    def test_old_versions_files_go_and_the_folder_is_listed_once(self):
        folder = os.path.join(store.cache_dir(), "preview-cache", "scrapes/gba/covers")
        old = self.thumb()
        old_finished = old[:-len(".webp")] + ".pg-s96q80.webp"
        other = os.path.join(folder, "H.s1.webp")
        other_finished = os.path.join(folder, "H.s1.pg-s96q80.webp")
        for path in (old_finished, other, other_finished):
            open(path, "wb").close()
        self.write((300, 300))
        size = os.path.getsize(self.source)
        with mock.patch.object(previews.inventory, "files", return_value={self.KEY: size}), \
                mock.patch.object(previews.inventory, "known", return_value=None), \
                mock.patch.object(s3, "read_root", return_value=self.root), \
                mock.patch.object(previews.os, "listdir", wraps=os.listdir) as listdir:
            previews.reset()
            new = previews.game_thumb("gba/G.zip")
            previews.remove_older(folder, {os.path.basename(new)}, "G.", lambda n: n.startswith("G.") and ".pg-" in n)
            listdir.assert_called_once_with(folder)
        for gone in (old, old_finished):
            self.assertFalse(os.path.exists(gone))
        for stay in (new, other, other_finished):
            self.assertTrue(os.path.exists(stay))

    def test_remove_older_checks_only_the_names_under_its_prefix(self):
        folder = os.path.join(store.cache_dir(), "preview-cache", "scrapes/gba/many")
        os.makedirs(folder)
        stems = [f"Game {i:03}" for i in range(200)] + ["Game", "Game. Deluxe"]
        for stem in stems:
            for name in (f"{stem}.s1.webp", f"{stem}.s1.pg-s96q80.webp"):
                open(os.path.join(folder, name), "wb").close()
        checked = []

        def is_old(name):
            checked.append(name)
            return name.startswith("Game.") and name[len("Game."):].count(".") == 1

        previews.remove_older(folder, set(), "Game 150.", lambda n: checked.append(n) or False)
        self.assertEqual(sorted(checked), ["Game 150.s1.pg-s96q80.webp", "Game 150.s1.webp"])
        checked.clear()
        previews.remove_older(folder, {"Game.s2.webp"}, "Game.", is_old)
        self.assertEqual(sorted(checked), ["Game. Deluxe.s1.pg-s96q80.webp", "Game. Deluxe.s1.webp",
                                           "Game.s1.pg-s96q80.webp", "Game.s1.webp"])
        names = set(os.listdir(folder))
        self.assertNotIn("Game.s1.webp", names)
        self.assertIn("Game.s1.pg-s96q80.webp", names)
        self.assertIn("Game. Deluxe.s1.webp", names)
        self.assertEqual(len(names), 2 * len(stems) - 1)

    def test_corrupt_or_missing_source_is_none(self):
        with open(self.source, "wb") as f:
            f.write(b"not a picture")
        self.assertIsNone(self.thumb())
        os.remove(self.source)
        self.assertIsNone(self.thumb(5))
        self.assertFalse(os.path.exists(os.path.join(store.cache_dir(), "preview-cache")))

    def test_a_source_missing_from_the_storage_folder_is_none_without_a_stat(self):
        os.remove(self.source)
        with mock.patch.object(previews.os.path, "isfile", return_value=True) as isfile:
            self.assertIsNone(self.thumb(5))
        isfile.assert_not_called()  # game_thumb swallows errors, so a raising stat would pass unseen

    def test_a_source_missing_from_the_mirror_is_read_from_the_storage_folder_without_a_stat(self):
        from PIL import Image
        mirror = os.path.join(self.root, "mirror")
        with mock.patch.object(runtime, "_mirror_root", mirror), mock.patch.object(runtime, "ROOT", self.root), \
                mock.patch.object(previews.inventory, "files", return_value={self.KEY: 7}), \
                mock.patch.object(previews.inventory, "known", return_value=None), \
                mock.patch.object(s3, "read_root", return_value=mirror), \
                mock.patch.object(previews.os.path, "isfile", return_value=False) as isfile:
            path = previews.game_thumb("gba/G.zip")
        isfile.assert_not_called()
        with Image.open(path) as image:
            self.assertEqual(image.size, (300, 450))

    def test_a_bucket_image_is_read_current_not_from_the_download_cache(self):
        import io
        from PIL import Image
        stale = os.path.join(store.cache_dir(), "previews", "scrapes/gba/covers/G.png")
        os.makedirs(os.path.dirname(stale))
        Image.new("RGB", (600, 900), "red").save(stale)  # an earlier download of the replaced cover
        blue = io.BytesIO()
        Image.new("RGB", (300, 300), "blue").save(blue, "PNG")
        client = mock.Mock()
        client.get_object.return_value = {"Body": io.BytesIO(blue.getvalue())}
        with mock.patch.object(runtime, "ROOT", None), mock.patch.object(runtime, "_mirror_root", None), \
                mock.patch.object(previews.inventory, "files", return_value={self.KEY: 9}), \
                mock.patch.object(previews.inventory, "known", return_value=(9, '"new"')), \
                mock.patch.object(s3, "s3_client", return_value=client):
            previews.reset()
            path = previews.game_thumb("gba/G.zip")
        with Image.open(path) as image:
            self.assertEqual((image.size, image.convert("RGB").getpixel((0, 0))[2] > 200), ((300, 300), True))

    def test_no_art_is_none(self):
        with mock.patch.object(previews.inventory, "files", return_value={}):
            self.assertIsNone(previews.game_thumb("gba/G.zip"))

    def test_without_a_tag_the_thumbnail_is_kept_under_the_source_file_version(self):
        with mock.patch.object(previews.inventory, "files", return_value={self.KEY: None}), \
                mock.patch.object(previews.inventory, "known", return_value=None), \
                mock.patch.object(s3, "read_root", return_value=self.root):
            path = previews.game_thumb("gba/G.zip")
            self.assertTrue(path.startswith(os.path.join(store.cache_dir(), "preview-cache")))
            self.assertRegex(os.path.basename(path), r"^G\.m[0-9-]+\.webp$")
            with mock.patch.object(previews, "_source_bytes", side_effect=AssertionError("read")):
                self.assertEqual(previews.game_thumb("gba/G.zip"), path)


class PreviewImageTests(unittest.TestCase):
    def test_reads_the_file_in_one_go(self):
        from PIL import Image
        from sync_roms import picker
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.png")
            Image.new("RGB", (600, 900), "red").save(path)
            real = open
            with mock.patch("builtins.open", side_effect=real) as opened:
                image = picker._preview_image(path, 300)
            self.assertEqual(opened.call_count, 1)
            self.assertEqual(image.size, (300, 450))
            image = picker._preview_image(path)
            self.assertEqual((image.size, image.filename), ((533, 800), path))


class SystemOutlineTests(unittest.TestCase):
    TOP = "art-book-next-es-de-abc/"
    OUT = "_inc/systems/artwork-outline/"

    def setUp(self):
        previews.reset()
        self.addCleanup(previews.reset)
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.root = os.path.join(tmp, "root")
        self.archive = os.path.join(self.root, themeart.ESDE_ARCHIVE)
        os.makedirs(os.path.dirname(self.archive))
        with tarfile.open(self.archive, "w:gz") as t:
            for name in (self.OUT + "gba.png", self.OUT + "mame.png", "theme.xml"):
                data = b"png"
                info = tarfile.TarInfo(self.TOP + name)
                info.size = len(data)
                t.addfile(info, io.BytesIO(data))
        self.base = os.path.join(store.cache_dir(), "theme-art")
        shutil.rmtree(self.base, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)

    def commit(self, value="abc"):
        return mock.patch.object(themeart, "_stored_commit", return_value=value)

    def root_patch(self, value="default"):
        return mock.patch.object(s3, "read_root", return_value=self.root if value == "default" else value)

    def test_system_outline_from_folder_archive(self):
        with self.commit(), self.root_patch():
            path = previews.system({"folders": {"esde": "gba"}})
        self.assertEqual(path, os.path.join(self.base, "abc", "gba.png"))
        self.assertTrue(os.path.exists(path))
        self.assertFalse(os.path.exists(os.path.join(self.base, "abc", "theme.xml")))

    def test_outline_unpacked_once(self):
        with self.commit(), self.root_patch():
            previews.system({"folders": {"esde": "gba"}})
            previews.reset()
            with mock.patch.object(previews.tarfile, "open", side_effect=AssertionError("opened")):
                self.assertTrue(previews.system({"folders": {"esde": "mame"}}).endswith("mame.png"))

    def test_new_commit_replaces_old_folder(self):
        os.makedirs(os.path.join(self.base, "old"))
        with self.commit(), self.root_patch():
            previews.system({"folders": {"esde": "gba"}})
        self.assertEqual(os.listdir(self.base), ["abc"])

    def test_no_archive_is_none_and_not_retried(self):
        with self.commit(None) as c, self.root_patch():
            self.assertIsNone(previews.system({"folders": {"esde": "gba"}}))
            self.assertIsNone(previews.system({"folders": {"esde": "gba"}}))
        self.assertEqual(c.call_count, 1)

    def test_failure_is_not_retried(self):
        with self.commit(), self.root_patch(), \
                mock.patch.object(previews.tarfile, "open", side_effect=tarfile.TarError("bad")) as opened:
            self.assertIsNone(previews.system({"folders": {"esde": "gba"}}))
            self.assertIsNone(previews.system({"folders": {"esde": "gba"}}))
        self.assertEqual(opened.call_count, 1)

    def test_interrupted_unpack_is_not_complete(self):
        with self.commit(), self.root_patch(), mock.patch.object(previews.shutil, "copyfileobj", side_effect=OSError("x")):
            self.assertIsNone(previews.system({"folders": {"esde": "gba"}}))
        self.assertFalse(os.path.exists(os.path.join(self.base, "abc")))

    def test_bucket_archive_downloaded_to_temp(self):
        seen = []

        def fake(job):
            seen.append(job[1])
            shutil.copy(self.archive, job[1])

        with self.commit(), self.root_patch(None), mock.patch.object(s3, "download", side_effect=fake) as dl:
            path = previews.system({"folders": {"esde": "gba"}})
        self.assertEqual(dl.call_args[0][0][0], themeart.ESDE_ARCHIVE)
        self.assertTrue(path.endswith("gba.png") and os.path.exists(path))
        self.assertFalse(os.path.exists(seen[0]))

    def test_bucket_temp_removed_when_unpack_fails(self):
        seen = []

        def fake(job):
            seen.append(job[1])
            shutil.copy(self.archive, job[1])

        with self.commit(), self.root_patch(None), mock.patch.object(s3, "download", side_effect=fake), \
                mock.patch.object(previews.shutil, "copyfileobj", side_effect=OSError("x")):
            self.assertIsNone(previews.system({"folders": {"esde": "gba"}}))
        self.assertFalse(os.path.exists(seen[0]))

    def test_unpack_lost_to_another_process_uses_its_folder(self):
        folder = os.path.join(self.base, "abc")

        def lose(src, dst):
            os.makedirs(dst)
            raise OSError("exists")

        with self.commit(), self.root_patch(), mock.patch.object(previews.os, "rename", side_effect=lose):
            self.assertEqual(previews._resolve_outlines(), folder)

    def test_system_without_esde_folder_is_none(self):
        with self.commit(), self.root_patch():
            self.assertIsNone(previews.system({"folders": {}}))
            self.assertIsNone(previews.system({"folders": {"esde": "nes"}}))


if __name__ == "__main__":
    unittest.main()
