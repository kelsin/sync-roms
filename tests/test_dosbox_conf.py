import contextlib
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import dosbox_conf  # noqa: E402

DOS = {"bucket": "dos"}
GBA = {"bucket": "gba"}
OPTIONS = 'dosbox_pure_conf = "outside"\ndosbox_pure_menu_time = "0"\n'


class OptionsTest(unittest.TestCase):
    def test_empty_file_gets_both_lines(self):
        self.assertEqual(dosbox_conf.edit_options(""), OPTIONS)

    def test_other_lines_and_crlf_kept(self):
        text = 'dosbox_pure_cycles = "auto"\r\ndosbox_pure_conf = "false"\r\n'
        self.assertEqual(dosbox_conf.edit_options(text),
                         'dosbox_pure_cycles = "auto"\r\ndosbox_pure_conf = "outside"\r\ndosbox_pure_menu_time = "0"\r\n')

    def test_already_right_is_unchanged(self):
        self.assertEqual(dosbox_conf.edit_options(OPTIONS), OPTIONS)

    def test_option_entries(self):
        got = dosbox_conf.option_entries("x.opt", 'dosbox_pure_conf = "inside"\n')
        self.assertEqual([(e.where, e.key, e.old, e.new) for e in got],
                         [("x.opt", "dosbox_pure_conf", "inside", "outside"), ("x.opt", "dosbox_pure_menu_time", None, "0")])

    def test_names(self):
        self.assertEqual(dosbox_conf.conf_key("dos/11th Hour, The (1995).zip"), "os/dosbox/conf/11th Hour, The (1995).conf")
        self.assertEqual(dosbox_conf.conf_key("windows3x/Clue (1996).zip"), "os/dosbox/conf/windows3x/Clue (1996).conf")
        self.assertEqual(dosbox_conf.conf_key("dos/Clue (1996).zip"), "os/dosbox/conf/Clue (1996).conf")
        self.assertEqual(dosbox_conf.conf_rel("Brix II (1988).zip"), "Brix II (1988).conf")

    def test_conf_names_are_the_sorted_card_file_names(self):
        jobs = [("os/dosbox/conf/B.conf", "/c/Roms/DOS/B.conf", 1), ("os/dosbox/conf/A (1990).conf", "/c/Roms/DOS/sub/A (1990).conf", 2)]
        self.assertEqual(dosbox_conf.names(jobs), ["A (1990).conf", "B.conf"])


class JobsTest(unittest.TestCase):
    def test_jobs_only_for_dos_on_conf_layouts(self):
        confs = {"os/dosbox/conf/A (1990).conf": 400}
        self.assertEqual(dosbox_conf.jobs("spruce", DOS, ["dos/A (1990).zip", "dos/B (1991).zip"], confs, "/c/Roms/DOS"),
                         [("os/dosbox/conf/A (1990).conf", os.path.join("/c/Roms/DOS", "A (1990).conf"), 400)])
        self.assertEqual(dosbox_conf.jobs("muos", DOS, ["dos/A (1990).zip"], confs, "/c/x"), [])
        self.assertEqual(dosbox_conf.jobs("spruce", GBA, ["gba/A (1990).zip"], confs, "/c/x"), [])

    def test_windows3x_jobs_use_their_own_folder(self):
        key = "os/dosbox/conf/windows3x/Clue (1996).conf"
        confs = {key: 10, "os/dosbox/conf/Clue (1996).conf": 99}
        self.assertEqual(dosbox_conf.jobs("esde", {"bucket": "windows3x"}, ["windows3x/Clue (1996).zip"], confs, "/c/W"),
                         [(key, os.path.join("/c/W", "Clue (1996).conf"), 10)])
        self.assertEqual(dosbox_conf.jobs("onion", {"bucket": "windows3x"}, ["windows3x/Clue (1996).zip"], confs, "/c/W"), [])

    def test_conf_beside_its_zip_is_card_only(self):
        from sync_roms import downloads
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "Clue (1996).zip"), "w").close()
            self.assertTrue(downloads.card_only(d, "Clue (1996).conf"))

    def test_hidden_confs_stay_in_their_own_system(self):
        jobs = [("os/dosbox/conf/A.conf", "/c/Roms/DOS/A.conf", 1),
                ("os/dosbox/conf/sub/B.conf", "/c/Roms/DOS/sub/B.conf", 1),
                ("os/dosbox/conf/windows3x/X.conf", "/c/Roms/WIN3X/X.conf", 1)]
        dests = {"dos": "/c/Roms/DOS", "windows3x": "/c/Roms/WIN3X"}
        self.assertEqual(dosbox_conf.hidden_confs(jobs, dests), {"dos": ["A.conf", "sub/B.conf"], "windows3x": ["X.conf"]})
        self.assertEqual(dosbox_conf.hidden_confs(jobs, {"dos": "/c/Roms/DOS"}), {"dos": ["A.conf", "sub/B.conf"]})
        self.assertEqual(dosbox_conf.hidden_confs(jobs, {"windows3x": "/c/Roms/WIN3X"}), {"windows3x": ["X.conf"]})


class SpruceInstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = tmp.name
        self.path = os.path.join(self.base, dosbox_conf.SPRUCE_OPT)

    def run_install(self, layout, dry_run):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            failed = dosbox_conf.install("c", layout, self.base, dry_run)
        return failed, out.getvalue() + err.getvalue()

    def test_creates_the_opt_file(self):
        os.makedirs(os.path.join(self.base, "RetroArch"))
        self.assertEqual(self.run_install("spruce", False)[0], 0)
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), dosbox_conf.edit_options(""))
        self.assertEqual([e.new for e in dosbox_conf.entries(self.base)], ["outside", "0"])

    def test_dry_run_writes_nothing(self):
        os.makedirs(os.path.join(self.base, "RetroArch"))
        self.assertEqual(self.run_install("spruce", True)[0], 0)
        self.assertFalse(os.path.exists(self.path))

    def test_other_layouts_untouched(self):
        os.makedirs(os.path.join(self.base, "RetroArch"))
        self.assertEqual(self.run_install("onion", False)[0], 0)
        self.assertFalse(os.path.exists(self.path))

    def test_no_retroarch_folder_warns_and_skips(self):
        failed, output = self.run_install("spruce", False)
        self.assertEqual(failed, 0)
        self.assertFalse(os.path.exists(self.path))
        self.assertIn("RetroArch", output)
        self.assertEqual(dosbox_conf.entries(self.base), [])


if __name__ == "__main__":
    unittest.main()
