import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402,F401
import isolate  # noqa: E402
from helpers import StorageFolder  # noqa: E402
from sync_roms import inventory, names, shared, store  # noqa: E402


class Names(StorageFolder):
    def setUp(self):
        super().setUp()
        names.reset()
        self.addCleanup(setattr, names, "_scraped", isolate.NO_SCRAPED)

    def metadata(self, data, system="mame", mtime=None):
        path = os.path.join(self.root.name, "scrapes", system, "metadata.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(data, f)
        if mtime is not None:
            os.utime(path, ns=(mtime, mtime))

    def lookup(self, key):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            return names.title(key), err.getvalue()


class TitleTest(Names):
    def test_arcade_set_with_scraped_metadata_gets_scraped_name(self):
        self.metadata({"1942.zip": {"name": "1942"}}, system="fbneo")
        self.assertEqual(names.title("fbneo/1942.zip"), "1942")

    def test_arcade_folder_gets_scraped_name(self):
        self.metadata({"1942.zip": {"name": "1942"}}, system="arcade")
        self.assertEqual(names.title("arcade/1942.zip"), "1942")

    def test_arcade_set_without_metadata_gets_file_name(self):
        self.assertEqual(names.title("fbneo/1941j.zip"), "1941j")

    def test_scraped_name_for_standalone_set(self):
        self.metadata({"zzstand.zip": {"name": "Stand Alone"}})
        self.assertEqual(names.title("mame/zzstand.zip"), "Stand Alone")

    def test_falls_back_to_set_name(self):
        self.assertEqual(names.title("mame/zzstand.zip"), "zzstand")

    def test_every_system_gets_scraped_name(self):
        self.metadata({"Kaeru.zip": {"name": "For the Frog the Bell Tolls"}}, system="gb")
        self.assertEqual(names.title("gb/Kaeru.zip"), "For the Frog the Bell Tolls")

    def test_other_system_without_metadata_gets_stem(self):
        self.assertEqual(names.title("gba/Some Game.zip"), "Some Game")

    def test_key_without_system_folder_is_untouched(self):
        with mock.patch.object(inventory, "tag", side_effect=AssertionError("storage")):
            self.assertEqual(names.title("Some Game.zip"), "Some Game")

    def test_malformed_entries_skipped(self):
        self.metadata({"a.zip": "x", "b.zip": {"name": 3}, "c.zip": {"name": "C"}})
        self.assertEqual([names.title(f"mame/{r}.zip") for r in "abc"], ["a", "b", "C"])

    def test_subfolder_path(self):
        self.metadata({"zzfolder": {"name": "Killer Instinct"}})
        self.assertEqual(names.title("mame/zzfolder"), "Killer Instinct")


class PreloadTest(Names):
    def setUp(self):
        super().setUp()
        for system in ("gb", "gba", "snes"):
            self.metadata({"a.zip": {"name": f"{system} A"}}, system=system)

    def test_names_json_read_once_across_systems(self):
        with mock.patch.object(names, "_load_local", wraps=names._load_local) as read:
            for system in ("gb", "gba", "snes"):
                names.title(f"{system}/a.zip")
        self.assertEqual(read.call_count, 1)

    def test_preload_loads_systems_and_writes_once(self):
        with mock.patch.object(names, "_save_local", wraps=names._save_local) as save:
            names.preload(["gb", "gba", "snes"])
        self.assertEqual(save.call_count, 1)
        with mock.patch.object(inventory, "tag", side_effect=AssertionError("storage")):
            self.assertEqual([names.title(f"{s}/a.zip") for s in ("gb", "gba", "snes")], ["gb A", "gba A", "snes A"])
        with open(names._local_path()) as f:
            self.assertEqual(set(json.load(f)), {"gb", "gba", "snes"})

    def test_preload_skips_loaded_systems_and_empty_list(self):
        names.preload(["gb"])
        with mock.patch.object(names, "_save_local") as save, \
                mock.patch.object(inventory, "tag", side_effect=AssertionError("storage")):
            names.preload(["gb"])
            names.preload([])
        save.assert_not_called()

    def test_failing_tag_check_still_loads_the_others(self):
        real = inventory.tag

        def tag(key):
            if key.startswith("scrapes/gba/"):
                raise OSError("down")
            return real(key)

        err = io.StringIO()
        with mock.patch.object(inventory, "tag", side_effect=tag), contextlib.redirect_stderr(err):
            names.preload(["gb", "gba", "snes"])
        self.assertEqual(err.getvalue().count("Couldn't check scraped names for gba"), 1)
        self.assertEqual(names.title("gb/a.zip"), "gb A")
        self.assertEqual(names.title("snes/a.zip"), "snes A")
        self.assertEqual(names.title("gba/a.zip"), "a")

    def test_reset_during_preload_discards_results(self):
        real = names._resolve

        def resolve(system, entry):
            names.reset()
            return real(system, entry)

        with mock.patch.object(names, "_resolve", side_effect=resolve), \
                mock.patch.object(names, "_save_local") as save:
            names.preload(["gb", "gba"])
        save.assert_not_called()

    def test_reset_rereads_names_json(self):
        names.preload(["gb"])
        names.reset()
        with mock.patch.object(names, "_load_local", wraps=names._load_local) as read:
            names.title("gb/a.zip")
        self.assertEqual(read.call_count, 1)


class DisplayTest(Names):
    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, names, "SHOW_FILES", False)
        self.addCleanup(setattr, names, "SHOW_EXT", False)
        self.metadata({"Kaeru.zip": {"name": "For the Frog the Bell Tolls"}}, system="gb")

    def test_scraped_returns_name_or_none(self):
        self.assertEqual(names.scraped("gb/Kaeru.zip"), "For the Frog the Bell Tolls")
        self.assertIsNone(names.scraped("gb/Other.zip"))

    def test_display_modes(self):
        self.assertEqual(names.display("gb/Kaeru.zip"), "For the Frog the Bell Tolls")
        self.assertEqual(names.display("gb/Other.zip"), "Other")
        names.toggle_files()
        self.assertEqual(names.display("gb/Kaeru.zip"), "Kaeru")
        names.toggle_ext()
        self.assertEqual(names.display("gb/Kaeru.zip"), "Kaeru.zip")
        self.assertEqual(names.display("gb/Other.zip"), "Other.zip")

    def test_extension_applies_to_unscraped_in_scraped_mode(self):
        names.toggle_ext()
        self.assertEqual(names.display("gb/Other.zip"), "Other.zip")
        self.assertEqual(names.display("gb/Kaeru.zip"), "For the Frog the Bell Tolls")

    def test_file_name_keeps_subfolders(self):
        self.assertEqual(names.file_name("gb/Hacks/Kaeru.zip"), "Hacks/Kaeru")
        names.toggle_ext()
        self.assertEqual(names.file_name("gb/Hacks/Kaeru.zip"), "Hacks/Kaeru.zip")

    def test_pico8_extension_is_p8_png(self):
        self.assertEqual(names.file_name("pico8/celeste.p8.png"), "celeste")
        names.toggle_ext()
        self.assertEqual(names.file_name("pico8/celeste.p8.png"), "celeste.p8.png")

    def test_search_text_has_both(self):
        text = names.search_text("gb/Kaeru.zip")
        self.assertEqual(text, "For the Frog the Bell Tolls\nKaeru.zip")
        self.assertEqual(names.search_text("gb/Other.zip"), "Other.zip")

    def test_toggles_flip(self):
        names.toggle_files()
        names.toggle_ext()
        self.assertTrue(names.SHOW_FILES and names.SHOW_EXT)
        names.toggle_files()
        names.toggle_ext()
        self.assertFalse(names.SHOW_FILES or names.SHOW_EXT)


class LocalCopyTest(Names):
    def test_local_copy_is_in_the_cache_folder(self):
        self.assertEqual(names._local_path(), os.path.join(store.cache_dir(), names.KEY))

    def test_saves_local_copy_and_reuses_it_on_same_tag(self):
        self.metadata({"zzstand.zip": {"name": "Stand Alone"}})
        names.title("mame/zzstand.zip")
        self.assertEqual(self.read(f"cache/{names.KEY}")["mame"]["names"], {"zzstand.zip": "Stand Alone"})
        names.reset()
        with mock.patch.object(shared, "read", side_effect=AssertionError("read again")):
            self.assertEqual(names.title("mame/zzstand.zip"), "Stand Alone")

    def test_rereads_on_tag_change(self):
        self.metadata({"zzstand.zip": {"name": "Old"}}, mtime=1_000_000_000_000_000_000)
        self.assertEqual(names.title("mame/zzstand.zip"), "Old")
        self.metadata({"zzstand.zip": {"name": "New"}}, mtime=1_000_000_001_000_000_000)
        names.reset()
        self.assertEqual(names.title("mame/zzstand.zip"), "New")

    def test_removed_metadata_drops_names(self):
        self.metadata({"zzstand.zip": {"name": "Stand Alone"}})
        names.title("mame/zzstand.zip")
        os.remove(os.path.join(self.root.name, "scrapes", "mame", "metadata.json"))
        names.reset()
        self.assertEqual(names.title("mame/zzstand.zip"), "zzstand")
        self.assertNotIn("mame", self.read(f"cache/{names.KEY}"))

    def test_storage_error_uses_local_copy_with_warning(self):
        self.metadata({"zzstand.zip": {"name": "Stand Alone"}})
        names.title("mame/zzstand.zip")
        names.reset()
        with mock.patch.object(inventory, "tag", side_effect=OSError("share offline")):
            title, err = self.lookup("mame/zzstand.zip")
        self.assertEqual(title, "Stand Alone")
        self.assertIn("names", err)

    def test_metadata_that_is_not_an_object_uses_local_copy_with_warning(self):
        self.metadata({"zzstand.zip": {"name": "Stand Alone"}}, mtime=1_000_000_000)
        names.title("mame/zzstand.zip")
        for bad in (["zzstand.zip"], "zzstand.zip", 5, None):
            with self.subTest(bad=bad):
                names.reset()
                self.metadata(bad, mtime=2_000_000_000)
                title, err = self.lookup("mame/zzstand.zip")
                self.assertEqual(title, "Stand Alone")
                self.assertIn("Couldn't check scraped names for mame (scrapes/mame/metadata.json isn't a JSON object); "
                              "using the local copy", err)

    def test_metadata_read_once_per_run(self):
        self.metadata({"zzstand.zip": {"name": "Stand Alone"}})
        with mock.patch.object(shared, "read", wraps=shared.read) as read:
            for _ in range(20):
                names.title("mame/zzstand.zip")
        read.assert_called_once()


class Pico8Title(Names):
    def test_pico8_uses_scraped_name(self):
        self.metadata({"molemole-1.p8.png": {"name": "Mole Mole"}}, system="pico8")
        self.assertEqual(self.lookup("pico8/molemole-1.p8.png")[0], "Mole Mole")

    def test_pico8_fallback_drops_p8(self):
        self.assertEqual(self.lookup("pico8/molemole-1.p8.png")[0], "molemole-1")
        self.assertEqual(self.lookup("pico8/celeste.p8")[0], "celeste")


if __name__ == "__main__":
    unittest.main()
