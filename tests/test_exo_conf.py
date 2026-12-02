import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import exo_conf  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "exo-conf")


def fixture(short):
    with open(os.path.join(FIXTURES, short + ".conf"), newline="", encoding="utf-8") as f:
        return f.read()


class ConvertTest(unittest.TestCase):
    def conv(self, short):
        return exo_conf.convert(short, fixture(short))

    def test_plain_game_drops_mount_and_cds_into_its_folder(self):
        r = self.conv("brixII")
        self.assertEqual(r.kind, "clean")
        auto = r.text.split("[autoexec]\r\n", 1)[1]
        self.assertNotIn("mount c", auto.lower())
        self.assertTrue(auto.startswith("@echo off\r\nc:\r\ncd \\brixII\r\n"))
        self.assertIn("@BRIX2\r\nexit\r\n", auto)

    def test_cd_images_become_paths_on_c(self):
        auto = self.conv("11thHour").text.split("[autoexec]\r\n", 1)[1]
        for n, d in zip("1234", "defg"):
            self.assertIn(f'imgmount {d} "C:\\11thHour\\discs\\{n}.cue" -t iso\r\n', auto)

    def test_settings_kept_and_host_lines_dropped(self):
        t = self.conv("11thHour").text
        for kept in ("machine=svga_s3\r\n", "memsize=32\r\n", "cycles=40000\r\n", "oplmode=opl3\r\n"):
            self.assertIn(kept, t)
        for dropped in ("[sdl]", "[render]", "mapperfile", "romdir", "soundfont", "windowresolution", "#"):
            self.assertNotIn(dropped, t)

    def test_folder_mount_on_another_drive_becomes_subst(self):
        r = self.conv("AirBucks")
        self.assertEqual(r.kind, "subst")
        self.assertIn("subst a: C:\\AirBucks\\floppy\r\n", r.text)

    def test_c_on_exodos_root_mounts_nothing_and_keeps_its_cd(self):
        r = self.conv("$takes")
        self.assertEqual(r.kind, "clean")
        self.assertNotIn("mount", r.text.lower().split("[autoexec]")[1])

    def test_c_on_a_subfolder_is_approximate(self):
        r = self.conv("Arcticfo")
        self.assertEqual(r.kind, "approximate")
        self.assertIn("cd \\Arcticfo\\tandy\r\n", r.text)

    def test_another_games_folder_is_skipped_with_the_line(self):
        r = self.conv("bardtal2")
        self.assertEqual((r.kind, r.text), ("skipped", None))
        self.assertIn("bardtal1", r.reason)

    def test_deterministic_and_crlf(self):
        a, b = self.conv("11thHour").text, self.conv("11thHour").text
        self.assertEqual(a, b)
        self.assertNotIn("\n", a.replace("\r\n", ""))


class EdgeCaseTest(unittest.TestCase):
    @staticmethod
    def conv(short, autoexec):
        return exo_conf.convert(short, "[autoexec]\r\n" + autoexec)

    def test_program_named_like_mount_is_kept(self):
        r = self.conv("MoonMoun", "@mount c .\\eXoDOS\\MoonMoun\r\nc:\r\n@mountain\r\nexit\r\n")
        self.assertEqual(r.kind, "clean")
        self.assertIn("@mountain\r\n", r.text)

    def test_exodos_root_without_trailing_backslash(self):
        r = self.conv("bludbowl", "@mount c .\\eXoDOS\r\nc:\r\nexit\r\n")
        self.assertEqual(r.kind, "clean")
        self.assertNotIn("mount", r.text.lower())

    def test_own_folder_without_trailing_backslash_and_any_case(self):
        r = self.conv("brixII", "mount c .\\eXoDOS\\BRIXII\r\nc:\r\nexit\r\n")
        self.assertEqual(r.kind, "clean")
        self.assertIn("c:\r\ncd \\brixII\r\n", r.text)

    def test_parent_and_util_paths_are_skipped(self):
        for line in ("call ..\\other\\x.bat", "call .\\util\\x.bat"):
            r = self.conv("brixII", f"c:\r\n{line}\r\n")
            self.assertEqual((r.kind, r.text, r.reason), ("skipped", None, line))


class PackTest(unittest.TestCase):
    def test_win3x_mount_and_imgmount(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "exowin3x", "101Dalma.conf")
        with open(path, newline="", encoding="utf-8") as f:
            source = f.read()
        r = exo_conf.convert("101Dalma", source, pack="eXoWin3x")
        self.assertIn("\r\n", source)
        self.assertEqual(r.kind, "clean")
        self.assertNotIn("eXoWin3x", r.text)
        self.assertNotIn("\n", r.text.replace("\r\n", ""))
        self.assertIn("c:", r.text)
        self.assertIn("cd \\101Dalma", r.text)
        self.assertIn('imgmount d "C:\\101Dalma\\cd\\101_ESCAPE.img" -t iso', r.text)

    def test_default_pack_is_exodos(self):
        r = exo_conf.convert("brixII", fixture("brixII"))
        self.assertEqual(r.kind, "clean")
        self.assertIn("cd \\brixII\r\n", r.text)
