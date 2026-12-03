import io
import json
import os
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import play_library, play_unpack, play_games, scummvm_unpack  # noqa: E402
from test_play_games import zip_bytes  # noqa: E402


class UnpackTest(helpers.StorageDir):
    def game(self, system, stem, members, key=None):
        key = key or f"{system}/{stem}.zip"
        self.put(key, zip_bytes(members))
        return play_games.Game(system, key, stem, stem, None, None)

    def quiet(self, *a, **k):
        with mock.patch("builtins.print"):
            return play_unpack.ensure(*a, **k)

    def test_unpack_once(self):
        g = self.game("dos", "A", {"A/x.txt": b"hi", "A/sub/y.txt": b"yo"})
        self.assertTrue(self.quiet(g))
        d = play_library.game_dir("dos", "A")
        self.assertTrue(os.path.isfile(os.path.join(d, "A", "sub", "y.txt")))
        self.assertEqual(play_library.played("dos", "A")["count"], 0)
        self.assertFalse(os.path.exists(d + ".partial"))
        with mock.patch("zipfile.ZipFile", side_effect=AssertionError("re-read")):
            self.assertTrue(self.quiet(g))

    def test_unsafe_names(self):
        for bad in ("../evil.txt", "C:\\evil"):
            with self.subTest(bad):
                g = self.game("dos", "B", {"B/ok.txt": b"1", bad: b"x"})
                self.assertFalse(self.quiet(g))
                self.assertFalse(os.path.exists(play_library.folder("dos", "B") + "/play.json"))
                self.assertFalse(os.path.exists(play_library.game_dir("dos", "B")))
                self.assertFalse(os.path.exists(os.path.join(self.data, "play", "dos", "evil.txt")))
                self.assertFalse(os.path.exists(os.path.join(self.data, "play", "evil.txt")))

    def test_failure_midway(self):
        g = self.game("dos", "C", {"C/a": b"1", "C/b": b"2"})
        with mock.patch.object(scummvm_unpack, "_write", side_effect=OSError("boom")):
            self.assertFalse(self.quiet(g))
        self.assertFalse(os.path.exists(play_library.game_dir("dos", "C")))
        self.assertFalse(os.path.exists(play_library.game_dir("dos", "C") + ".partial"))
        self.assertIsNone(play_library.played("dos", "C"))

    def test_stale_partial_removed(self):
        g = self.game("dos", "D", {"D/a": b"1"})
        stale = play_library.game_dir("dos", "D") + ".partial"
        os.makedirs(stale)
        open(os.path.join(stale, "junk"), "w").close()
        self.assertTrue(self.quiet(g))
        self.assertFalse(os.path.exists(os.path.join(play_library.game_dir("dos", "D"), "junk")))

    def test_no_space(self):
        g = self.game("dos", "E", {"E/a": b"1" * 100})
        usage = mock.Mock(free=1000)
        out = io.StringIO()
        with mock.patch("shutil.disk_usage", return_value=usage), mock.patch("sys.stdout", out):
            self.assertFalse(play_unpack.ensure(g))
        self.assertIn("MiB", out.getvalue())
        self.assertIsNone(play_library.played("dos", "E"))

    def test_scummvm_version_folder(self):
        self.put("os/scummvm/games.json", json.dumps({"S.zip": {"version": "v2", "id": "x:y", "size": 1}}).encode())
        g = self.game("scummvm", "S", {"S/v1/old.dat": b"1", "S/v2/new.dat": b"2", "S/v2/d/e.dat": b"3"})
        self.assertTrue(self.quiet(g))
        d = play_library.game_dir("scummvm", "S")
        self.assertEqual(sorted(os.listdir(d)), ["d", "new.dat"])

    def test_content_check_blocks(self):
        g = self.game("windows3x", "W", {"W/GAME/a.exe": b"x"})
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertFalse(play_unpack.ensure(g))
        self.assertIn("no WINDOWS folder", out.getvalue())
        self.assertFalse(os.path.exists(play_library.folder("windows3x", "W")))

    def test_failed_unpack_leaves_no_root(self):
        g = self.game("dos", "F", {"F/a": b"1"})
        with mock.patch.object(scummvm_unpack, "_write", side_effect=OSError("boom")):
            self.assertFalse(self.quiet(g))
        self.assertFalse(os.path.exists(play_library.folder("dos", "F")))

    def test_marker_without_game_is_unpacked_again(self):
        g = self.game("dos", "M", {"M/a.txt": b"1"})
        play_library.mark("dos", "M", "t")
        self.assertTrue(self.quiet(g))
        self.assertTrue(os.path.isfile(os.path.join(play_library.game_dir("dos", "M"), "M", "a.txt")))

    def test_install_writes_conf_without_launching(self):
        g = self.game("dos", "A", {"A/x.exe": b""})._replace(conf="os/dosbox/conf/A.conf")
        self.put("os/dosbox/conf/A.conf", b"[autoexec]\n")
        with mock.patch("sync_roms.play_launch.run", side_effect=AssertionError("launched")), \
                mock.patch("builtins.print"):
            self.assertTrue(play_unpack.install(g))
        self.assertTrue(os.path.isfile(os.path.join(play_library.folder("dos", "A"), "play.conf")))
        self.assertEqual(play_library.played("dos", "A")["title"], "A")

    def test_install_backfills_title(self):
        g = self.game("dos", "A", {"A/x.exe": b""})._replace(conf="os/dosbox/conf/A.conf", title="Alpha")
        self.put("os/dosbox/conf/A.conf", b"[autoexec]\n")
        with mock.patch("builtins.print"):
            self.assertTrue(play_unpack.install(g))
            play_library.update("dos", "A", title="")  # as unpacked before titles were kept
            self.assertTrue(play_unpack.install(g))
        self.assertEqual(play_library.played("dos", "A")["title"], "Alpha")
        with mock.patch("builtins.print"):
            self.assertTrue(play_unpack.install(g._replace(title="Other")))
        self.assertEqual(play_library.played("dos", "A")["title"], "Alpha")  # a kept title isn't replaced

    def test_install_keeps_edited_conf(self):
        g = self.game("dos", "A", {"A/x.exe": b""})._replace(conf="os/dosbox/conf/A.conf")
        self.put("os/dosbox/conf/A.conf", b"[autoexec]\n")
        path = os.path.join(play_library.folder("dos", "A"), "play.conf")
        with mock.patch("builtins.print"):
            self.assertTrue(play_unpack.install(g))
            with open(path, "w") as f:
                f.write("edited")
            self.assertTrue(play_unpack.install(g))
        with open(path) as f:
            self.assertEqual(f.read(), "edited")

    def test_install_blocked(self):
        g = self.game("windows3x", "W", {"W/WINDOWS/win.com": b""})
        out = io.StringIO()
        with mock.patch.object(play_games, "probe", side_effect=lambda x: x._replace(blocked="no way")), \
                mock.patch("sys.stdout", out):
            self.assertFalse(play_unpack.install(g))
        self.assertIn("W: no way", out.getvalue())
        self.assertFalse(os.path.exists(play_library.folder("windows3x", "W")))

    def test_install_reports_missing_launch_files(self):
        g = self.game("dos", "N", {"N/x.exe": b""})
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertFalse(play_unpack.install(g))
        self.assertIn("can't install N: no DOSBox config", out.getvalue())

    def test_signature_and_imports(self):
        import inspect
        self.assertEqual(list(inspect.signature(play_unpack.ensure).parameters), ["game"])
        self.assertFalse(hasattr(play_unpack, "json"))


if __name__ == "__main__":
    unittest.main()
