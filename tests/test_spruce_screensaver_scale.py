"""spruce_fixes.screensaver_scale against copies of PyUI's default_theme_patcher.py (fixtures): spruceOS 4.6.0 and
Development, and of the theme_patcher.py of 4.5.4 and 4.3.0 (which mixes CRLF and LF), each with spruceOS PR 2109
applied (`<version>-patched`). Delete with the fix."""
import os
import shutil
import sys
import tempfile
import unittest
from io import StringIO
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import cardfs, spruce_fixes  # noqa: E402
from sync_roms.spruce_fixes import screensaver_scale as fix  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "spruce-screensaver-scale")
REL = "main-ui/themes/default_theme_patcher.py"
OLD_REL = "main-ui/themes/theme_patcher.py"
URL = "https://github.com/spruceUI/spruceOS/pull/2109"


class ScreensaverScaleTests(unittest.TestCase):
    def setUp(self):
        self.base = self.enterContext(tempfile.TemporaryDirectory())

    def card(self, version):
        shutil.copytree(os.path.join(FIXTURES, version), self.base, dirs_exist_ok=True)

    def path(self, root=None, rel=REL):
        return os.path.join(root or os.path.join(self.base, fix.ROOT), *rel.split("/"))

    def read(self, version=None, rel=REL):
        with open(self.path(version and os.path.join(FIXTURES, version, fix.ROOT), rel), "rb") as f:
            return f.read()

    def write(self, data):
        with open(self.path(), "wb") as f:
            f.write(data)

    def run_fixes(self, dry_run=False):
        with mock.patch("sys.stdout", new=StringIO()) as out, mock.patch("sys.stderr", new=StringIO()) as err:
            count = spruce_fixes.run("spruce", self.base, dry_run)
        cardfs.flush()
        lines = [x for x in (out.getvalue() + err.getvalue()).splitlines() if "Screensaver size" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn(URL, lines[0])
        return count, lines[0]

    def assert_patches(self, version, rel=REL):
        self.card(version)
        count, line = self.run_fixes()
        self.assertEqual(count, 1)
        self.assertIn("applied to 1 file(s)", line)
        self.assertEqual(self.read(rel=rel), self.read(f"{version}-patched", rel))

    def test_patches_4_6_0(self):
        self.assert_patches("4.6.0")

    def test_patches_development(self):
        self.assert_patches("development")

    def test_patches_the_older_theme_patcher_of_4_5_4(self):
        self.assert_patches("4.5.4", OLD_REL)

    def test_patches_4_3_0_keeping_its_mixed_line_ends(self):
        self.assert_patches("4.3.0", OLD_REL)

    def test_older_theme_patcher_already_fixed_is_skipped(self):
        self.card("4.5.4-patched")
        count, line = self.run_fixes()
        self.assertEqual(count, 0)
        self.assertIn("the card's PyUI already has it", line)

    def test_default_theme_patcher_wins_over_theme_patcher(self):
        self.card("4.6.0")
        self.card("4.5.4")  # 4.6.0 has a theme_patcher.py of its own; only the newer file is patched
        count, _ = self.run_fixes()
        self.assertEqual(count, 1)
        self.assertEqual(self.read(), self.read("4.6.0-patched"))
        self.assertEqual(self.read(rel=OLD_REL), self.read("4.5.4", OLD_REL))

    def test_unknown_older_theme_patcher_is_a_mismatch(self):
        self.card("4.5.4")
        path = self.path(rel=OLD_REL)
        with open(path, "wb") as f:
            f.write(self.read("4.5.4", OLD_REL).replace(b"scaled_config = cls._scale_json_values(", b"scaled = x("))
        count, line = self.run_fixes()
        self.assertEqual(count, 0)
        self.assertIn("theme_patcher.py isn't as expected", line)

    def test_already_fixed_is_skipped(self):
        self.card("development-patched")
        count, line = self.run_fixes()
        self.assertEqual(count, 0)
        self.assertIn("the card's PyUI already has it", line)
        self.assertEqual(self.read(), self.read("development-patched"))

    def test_crlf_kept(self):
        self.card("4.6.0")
        self.write(self.read().replace(b"\n", b"\r\n"))
        count, _ = self.run_fixes()
        self.assertEqual(count, 1)
        self.assertEqual(self.read(), self.read("4.6.0-patched").replace(b"\n", b"\r\n"))

    def test_unknown_version_is_a_mismatch(self):
        self.card("4.6.0")
        self.write(self.read().replace(b"scaled_config = cls._scale_json_values(", b"scaled = cls._scale("))
        before = self.read()
        count, line = self.run_fixes()
        self.assertEqual(count, 0)
        self.assertIn("isn't as expected", line)
        self.assertEqual(self.read(), before)

    def test_no_pyui_is_absent(self):
        count, line = self.run_fixes()
        self.assertEqual(count, 0)
        self.assertIn("skipped, PyUI isn't on the card", line)

    def test_pyui_with_neither_patcher_is_skipped(self):
        os.makedirs(os.path.join(self.base, fix.ROOT, "main-ui", "themes"))
        count, line = self.run_fixes()
        self.assertEqual(count, 0)
        self.assertIn("skipped, the card's PyUI doesn't scale theme configs", line)
        self.assertNotIn("isn't as expected", line)

    def test_dry_run_writes_nothing(self):
        self.card("4.6.0")
        count, line = self.run_fixes(dry_run=True)
        self.assertEqual(count, 1)
        self.assertIn("would apply to 1 file(s)", line)
        self.assertEqual(self.read(), self.read("4.6.0"))


if __name__ == "__main__":
    unittest.main()
