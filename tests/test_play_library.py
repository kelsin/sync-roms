import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import play_library  # noqa: E402


class LibraryTest(helpers.StorageDir):
    def test_mark_played_roundtrip(self):
        self.assertIsNone(play_library.played("dos", "A"))
        play_library.mark("dos", "A", "t1")
        play_library.mark("dos", "A", "t1")
        info = play_library.played("dos", "A")
        self.assertEqual(info["count"], 2)
        self.assertEqual(info["tag"], "t1")
        self.assertRegex(info["played"], r"^\d{4}-\d\d-\d\d$")

    def test_mark_keeps_other_fields(self):
        play_library.update("scummvm", "Robin", scummvm_id="lilliput:robin")
        play_library.mark("scummvm", "Robin", "t1", title="Robin Hood")
        info = play_library.played("scummvm", "Robin")
        self.assertEqual(info["scummvm_id"], "lilliput:robin")
        self.assertEqual(info["title"], "Robin Hood")
        self.assertEqual(info["count"], 1)

    def test_mark_without_title_keeps_title(self):
        play_library.mark("dos", "A", "t", title="Alpha")
        play_library.mark("dos", "A", "t")
        self.assertEqual(play_library.played("dos", "A")["title"], "Alpha")

    def test_size(self):
        play_library.mark("dos", "A", "t")
        os.makedirs(play_library.game_dir("dos", "A"))
        with open(os.path.join(play_library.game_dir("dos", "A"), "f"), "wb") as f:
            f.write(b"12345")
        self.assertGreaterEqual(play_library.size("dos", "A"), 5)

    def test_local_and_reset(self):
        play_library.mark("dos", "A", "t")
        g = play_library.game_dir("dos", "A")
        os.makedirs(g)
        with open(os.path.join(g, "f"), "wb") as f:
            f.write(b"12345")
        sizes = {(s, t): n for s, t, n in play_library.local()}
        self.assertGreaterEqual(sizes[("dos", "A")], 5)
        play_library.reset("dos", "A")
        self.assertEqual(play_library.local(), [])
        self.assertIsNone(play_library.played("dos", "A"))

    def test_local_skips_folders_without_marker(self):
        os.makedirs(play_library.folder("dos", "Empty"))
        os.makedirs(play_library.game_dir("dos", "Half"))
        play_library.mark("dos", "Real", "t")
        self.assertEqual([(s, t) for s, t, _ in play_library.local()], [("dos", "Real")])


if __name__ == "__main__":
    unittest.main()
