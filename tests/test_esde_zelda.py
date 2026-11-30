import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402  (imports isolate first)

from sync_roms import esde_pixel, esde_theme, esde_zelda, frontend, ui  # noqa: E402
from sync_roms.custom_themes.zelda_esde import build as zelda_build  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def read(path):
    with open(path) as f:
        return f.read()


def files(folder):
    """{relative path with "/": bytes} of every file under folder."""
    out = {}
    for root, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(root, name)
            with open(path, "rb") as f:
                out[os.path.relpath(path, folder).replace(os.sep, "/")] = f.read()
    return out


TOTK = "os/spruceos/themes/ToTK/"


class Install(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        self.base = os.path.join(self.tmp.name, "card")
        os.makedirs(self.base)
        self.warned = []
        self.enterContext(mock.patch.object(ui, "warn", self.warned.append))
        self.out = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.out))

    def totk(self):
        """Storage gets the ToTK theme's font and its credits."""
        self.put(TOTK + "HYLIA.TTF", b"hylia")
        self.put(TOTK + "README.md", b"credits")
        self.put(TOTK + "config.json", b"{}")

    def copy(self, *rel):
        return os.path.join(self.base, "ES-DE", "themes", esde_zelda.THEME, *rel)

    def test_install_copies_theme_and_marker_last(self):
        self.totk()
        written = []
        real = esde_theme.store.replace_file

        def spy(path, data, **kwargs):
            written.append(os.path.basename(path))
            return real(path, data, **kwargs)
        with mock.patch.object(esde_theme.store, "replace_file", spy):
            self.assertTrue(esde_zelda.install("esde", self.base))
        self.assertEqual(written[-1], esde_theme.MARKER)
        self.assertEqual(esde_zelda.THEME, "zelda-sync-roms")
        self.assertEqual(esde_zelda.dest("esde", self.base), self.copy())
        got = files(self.copy())
        cached = files(esde_zelda.cached())
        self.assertEqual(got.keys(), cached.keys())
        self.assertIn("theme.xml", got)
        self.assertEqual(got["font/HYLIA.TTF"], b"hylia")
        self.assertEqual(got["font/README.md"], b"credits")  # ToTK's credits name HYLIA's author
        self.assertEqual(got[esde_zelda.MARKER].decode().strip(), esde_zelda.key())
        self.assertTrue(esde_zelda.key().endswith("hylia"))

    def test_second_install_changes_nothing(self):
        esde_zelda.install("esde", self.base)
        before = {p: os.stat(os.path.join(self.copy(), p)).st_mtime_ns for p in files(self.copy())}
        self.assertFalse(esde_zelda.install("esde", self.base))
        after = {p: os.stat(os.path.join(self.copy(), p)).st_mtime_ns for p in files(self.copy())}
        self.assertEqual(before, after)

    def test_a_source_change_changes_the_key(self):
        src = os.path.join(self.tmp.name, "src")
        write(os.path.join(src, "a.py"), "a")
        with mock.patch.object(esde_zelda, "SPEC", esde_zelda.SPEC._replace(sources=(src,))):
            first = esde_zelda.key()
            write(os.path.join(src, "a.py"), "b")
            self.assertNotEqual(esde_zelda.key(), first)

    def test_sources(self):
        root = os.path.dirname(esde_zelda.__file__)
        sources = {os.path.normpath(p) for p in esde_zelda.SOURCES}
        for rel in (("custom_themes", "zelda_esde"), ("custom_themes", "esde", "build.py"),
                    ("custom_themes", "esde", "systems.py"), ("custom_themes", "zelda.py"),
                    ("custom_themes", "pixel", "build.py"), ("data", "themes", "fusion-pixel"),
                    ("data", "themes", "zelda"), ("data", "systems.json")):
            path = os.path.normpath(os.path.join(root, *rel))
            self.assertIn(path, sources)
            self.assertTrue(os.path.exists(path), path)

    def test_a_change_to_an_added_input_changes_the_key(self):
        """Every input of the build counts: a copy of each newly listed source, changed, changes the key."""
        root = os.path.dirname(esde_zelda.__file__)
        for rel in (("custom_themes", "esde", "systems.py"), ("custom_themes", "zelda.py"),
                    ("custom_themes", "pixel", "build.py"), ("data", "themes", "fusion-pixel", "OFL.txt")):
            with self.subTest(rel=rel):
                copy = os.path.join(self.tmp.name, "inputs", *rel)
                os.makedirs(os.path.dirname(copy), exist_ok=True)
                with open(os.path.join(root, *rel), "rb") as f, open(copy, "wb") as g:
                    g.write(f.read())
                sources = [s if os.path.normpath(s) != os.path.normpath(os.path.join(root, *rel[:3])) else
                           os.path.join(self.tmp.name, "inputs", *rel[:3]) for s in esde_zelda.SOURCES]
                self.assertNotEqual(sources, list(esde_zelda.SOURCES), "the input is a source")
                with mock.patch.object(esde_zelda, "SPEC", esde_zelda.SPEC._replace(sources=tuple(sources))):
                    first = esde_zelda.key()
                    with open(copy, "ab") as f:
                        f.write(b"\n# changed\n")
                    self.assertNotEqual(esde_zelda.key(), first)

    def test_stale_file_removed_but_collection_art_kept(self):
        esde_zelda.install("esde", self.base)
        write(self.copy("old", "gone.xml"), "<theme/>")
        write(self.copy("systems", "OLD.png"), "x")
        write(self.copy(esde_zelda.OWNED), "my shmups\n")
        write(self.copy("systems", "My Shmups.png"), "art")  # cards ignore case
        write(self.copy("My Shmups", "theme.xml"), "<theme/>")
        os.remove(self.copy(esde_zelda.MARKER))
        self.assertTrue(esde_zelda.install("esde", self.base))
        self.assertFalse(os.path.exists(self.copy("old")))
        self.assertFalse(os.path.exists(self.copy("systems", "OLD.png")))
        self.assertEqual(read(self.copy(esde_zelda.OWNED)), "my shmups\n")
        self.assertEqual(read(self.copy("systems", "My Shmups.png")), "art")
        self.assertEqual(read(self.copy("My Shmups", "theme.xml")), "<theme/>")
        self.assertEqual(esde_zelda.ART_FOLDERS, ("",))

    def test_emudeck_problem_skips(self):
        roms = os.path.join(self.base, "Emulation", "roms")
        os.makedirs(roms)
        problem = frontend.emudeck_problem(self.base, roms)
        skips = []
        for dry_run in (True, False):
            self.assertFalse(esde_zelda.step("emudeck", self.base, {}, dry_run, problem, skips.append))
        self.assertEqual(skips, [esde_zelda.LABEL] * 2)
        self.assertEqual(os.listdir(self.base), ["Emulation"])

    def test_dry_run_writes_nothing(self):
        self.assertFalse(esde_zelda.step("esde", self.base, {}, True))
        self.assertIn("🎨 would install Zelda for ES-DE into ES-DE/themes/zelda-sync-roms", self.out.getvalue())
        self.assertFalse(os.path.exists(os.path.join(self.base, "ES-DE")))
        self.assertTrue(esde_zelda.step("esde", self.base, {}, False))
        self.assertIn("🎨 Installed Zelda for ES-DE", self.out.getvalue())
        self.out.truncate(0)
        self.out.seek(0)
        self.assertFalse(esde_zelda.step("esde", self.base, {}, True))
        self.assertEqual(self.out.getvalue(), "")

    def test_theme_flag_off_or_other_layout_installs_nothing(self):
        self.assertFalse(esde_zelda.step("esde", self.base, {"theme": False}, False))
        self.assertFalse(esde_zelda.step("spruce", self.base, {}, False))
        self.assertEqual(os.listdir(self.base), [])

    def test_both_themes_on_one_card(self):
        self.assertTrue(esde_pixel.step("esde", self.base, {}, False))
        pixel = files(esde_pixel.dest("esde", self.base))
        self.assertTrue(esde_zelda.step("esde", self.base, {}, False))
        self.assertEqual(files(esde_pixel.dest("esde", self.base)), pixel)
        zelda = files(self.copy())
        self.assertFalse(esde_pixel.step("esde", self.base, {}, False))
        self.assertFalse(esde_zelda.step("esde", self.base, {}, False))
        self.assertEqual(files(self.copy()), zelda)
        self.assertEqual(files(esde_pixel.dest("esde", self.base)), pixel)

    def test_fallback_font_warns_then_hylia_reinstalls(self):
        self.assertTrue(esde_zelda.step("esde", self.base, {}, False))
        self.assertEqual(zelda_build.font_used(self.copy()), "fusion-pixel")
        self.assertTrue(read(self.copy(esde_zelda.MARKER)).strip().endswith("fusion-pixel"))
        self.assertEqual(self.warned, [esde_zelda.FALLBACK_NOTE])
        self.assertFalse(esde_zelda.step("esde", self.base, {}, False))  # up to date: no note
        self.assertEqual(len(self.warned), 1)
        self.totk()
        self.assertTrue(esde_zelda.step("esde", self.base, {}, False))
        self.assertEqual(zelda_build.font_used(self.copy()), "hylia")
        self.assertEqual(len(self.warned), 1)
        self.assertIn("🎨 Updated Zelda for ES-DE", self.out.getvalue())

    def test_a_font_dir_without_hylia_falls_back(self):
        self.put(TOTK + "config.json", b"{}")  # ToTK without its font
        self.assertTrue(esde_zelda.step("esde", self.base, {}, False))
        self.assertEqual(zelda_build.font_used(self.copy()), "fusion-pixel")

    def test_a_mirror_without_totk_still_gets_hylia_from_storage(self):
        """With a local mirror in use (which holds only what the cards reference), ToTK is read from storage itself, so
        the build has HYLIA and a second build check doesn't rebuild it."""
        self.totk()
        mirror = os.path.join(self.tmp.name, "mirror")
        os.makedirs(mirror)
        builds = []
        real = esde_zelda.build.build

        def counted(*a, **kw):
            builds.append(a)
            return real(*a, **kw)
        with mock.patch.object(esde_zelda.runtime, "_mirror_root", mirror), \
                mock.patch.object(esde_zelda.build, "build", counted):
            path = esde_zelda.cached()
            self.assertEqual(zelda_build.font_used(path), "hylia")
            esde_zelda.cached()
        self.assertEqual(len(builds), 1)
        self.assertEqual(self.warned, [])

    def test_fallback_note_on_a_cache_rebuild_with_an_up_to_date_card(self):
        """A sync that rebuilds the cached theme with the fallback font says so, even when the card's copy is already
        that build; one that builds nothing stays silent."""
        self.assertTrue(esde_zelda.step("esde", self.base, {}, False))
        self.assertEqual(self.warned, [esde_zelda.FALLBACK_NOTE])
        os.remove(os.path.join(esde_zelda.cached(), esde_zelda.MARKER))  # the next check rebuilds it
        self.assertFalse(esde_zelda.step("esde", self.base, {}, False))
        self.assertEqual(self.warned, [esde_zelda.FALLBACK_NOTE] * 2)
        self.assertFalse(esde_zelda.step("esde", self.base, {}, False))
        self.assertEqual(len(self.warned), 2)

    def test_fallback_note_names_why(self):
        self.assertEqual(esde_zelda.FALLBACK_NOTE, "HYLIA from the ToTK theme couldn't be used, so the Zelda ES-DE "
                                                   "theme uses the bundled font")

    def test_storage_error_keeps_the_built_font(self):
        self.totk()
        esde_zelda.install("esde", self.base)
        with mock.patch.object(esde_zelda.inventory, "files", side_effect=OSError("gone")):
            self.assertFalse(esde_zelda.install("esde", self.base))
        self.assertEqual(zelda_build.font_used(self.copy()), "hylia")


if __name__ == "__main__":
    unittest.main()
