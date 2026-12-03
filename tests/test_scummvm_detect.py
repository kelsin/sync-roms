"""`scummvm --detect` output, as the Mac's ScummVM 2026.4 prints it (fixtures `detect-*.txt`).

Stdout may start with a notice line ("Default configuration file missing, ..."), then a `GameID  Description
Full Path` header, a dashed rule, and one line per detected game: `<engine>:<gameid>  <description>  <path>`,
columns separated by runs of spaces. One game folder can list several lines (kq6: DOS and Windows files).
"""
import os
import sys
import stat
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401  (imports isolate first)
from sync_roms import scummvm_detect

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "exoscummvm")


def fixture(name):
    with open(os.path.join(FIX, f"detect-{name}.txt"), encoding="utf-8") as f:
        return f.read()


def fake_exe(directory, body):
    path = os.path.join(directory, "fake-scummvm")
    with open(path, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n" + body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


class Parse(unittest.TestCase):
    def test_atlantis(self):
        self.assertEqual(scummvm_detect.parse(fixture("atlantis")), ["scumm:atlantis"])

    def test_world_builder(self):
        self.assertEqual(scummvm_detect.parse(fixture("afm")), ["wage:afm"])

    def test_several_lines_in_order(self):
        self.assertEqual(scummvm_detect.parse(fixture("kq6")), ["sci:kq6", "sci:kq6"])

    def test_nothing_detected(self):
        self.assertEqual(scummvm_detect.parse("GameID  Description  Full Path\n------  ----  ----\n"), [])
        self.assertEqual(scummvm_detect.parse(""), [])


class Choose(unittest.TestCase):
    def test_one_detected(self):
        self.assertEqual(scummvm_detect.choose(["scumm:atlantis"], "atlantis"), ("scumm:atlantis", "detected"))

    def test_several_match_exo(self):
        self.assertEqual(scummvm_detect.choose(["a:x", "b:y"], "b:y"), ("b:y", "detected"))
        self.assertEqual(scummvm_detect.choose(["a:x", "b:y"], "y"), ("b:y", "detected"))

    def test_duplicate_ids_from_one_game_are_one(self):
        self.assertEqual(scummvm_detect.choose(scummvm_detect.parse(fixture("kq6")), "kq6-cd-win"),
                         ("sci:kq6", "detected"))

    def test_several_no_match_is_ambiguous(self):
        self.assertEqual(scummvm_detect.choose(["a:x", "a:z"], "kq6-cd-win"), ("a:x", "ambiguous"))

    def test_none_with_exo_id(self):
        self.assertEqual(scummvm_detect.choose([], "sky:sky"), ("sky:sky", "exo"))

    def test_none_without_engine(self):
        self.assertEqual(scummvm_detect.choose([], "wage"), (None, "none"))
        self.assertEqual(scummvm_detect.choose([], None), (None, "none"))


class Detect(unittest.TestCase):
    def test_runs_exe_and_parses(self):
        with tempfile.TemporaryDirectory() as d:
            exe = fake_exe(d, f'echo "$@" > "{d}/args"\ncat "{os.path.join(FIX, "detect-afm.txt")}"\n')
            self.assertEqual(scummvm_detect.detect("/some/game", exe), ["wage:afm"])
            with open(os.path.join(d, "args"), encoding="utf-8") as f:
                self.assertEqual(f.read().strip(), "--detect --path=/some/game")

    def test_non_zero_exit_is_empty(self):
        with tempfile.TemporaryDirectory() as d:
            exe = fake_exe(d, f'cat "{os.path.join(FIX, "detect-afm.txt")}"\nexit 1\n')
            self.assertEqual(scummvm_detect.detect("/g", exe), [])

    def test_timeout_is_empty(self):
        with tempfile.TemporaryDirectory() as d:
            exe = fake_exe(d, "sleep 5\n")
            old = scummvm_detect.TIMEOUT
            scummvm_detect.TIMEOUT = 0.2
            try:
                self.assertEqual(scummvm_detect.detect("/g", exe), [])
            finally:
                scummvm_detect.TIMEOUT = old


class Binary(unittest.TestCase):
    def test_which_wins_then_app(self):
        with mock.patch("shutil.which", return_value="/x/scummvm"):
            self.assertEqual(scummvm_detect.binary(), "/x/scummvm")
        with mock.patch("shutil.which", return_value=None), mock.patch("os.path.exists", return_value=False):
            self.assertIsNone(scummvm_detect.binary())
        with mock.patch("shutil.which", return_value=None), mock.patch("os.path.exists", return_value=True):
            self.assertEqual(scummvm_detect.binary(), scummvm_detect.APP)


def load_tests(loader, tests, pattern):
    """Detecting ScummVM games (for exo import) is tooling that Windows users don't need."""
    return unittest.TestSuite() if sys.platform == "win32" else tests


if __name__ == "__main__":
    unittest.main()
