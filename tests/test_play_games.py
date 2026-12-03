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
from sync_roms import inventory, play_games, play_library, runtime  # noqa: E402

IF = "os/exo/eXoIF/eXo/eXoIF/"
DREAMM = "os/exo/eXoDREAMM/eXo/eXoDREAMM/"


def zip_bytes(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


class PlayGamesTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)

    def by_key(self):
        return {g.key: play_games.probe(g) for g in play_games.listing()}

    def test_listing_sizes_include_conf(self):
        self.put("dos/A.zip", b"x" * 10)
        self.put("os/dosbox/conf/A.conf", b"x" * 3)
        self.put("scummvm/B.zip", b"x" * 5)
        self.put("os/scummvm/games.json", json.dumps({"B.zip": {"id": "x:y"}}).encode())
        games = {g.stem: g for g in play_games.listing()}
        self.assertEqual(games["A"].size, 13)
        self.assertEqual(games["B"].size, 5)

    def test_local_games_online_only_missing_from_storage(self):
        play_library.mark("dos", "Gone", "t", title="Gone Game")
        play_library.mark("dos", "A", "t")
        rows = play_games.local_games([play_games.Game("dos", "dos/A.zip", "A", "A", None, None)])
        self.assertEqual([(g.stem, g.title, g.key) for g in rows], [("Gone", "Gone Game", "dos/Gone.zip")])
        self.assertEqual(rows[0].conf, "os/dosbox/conf/Gone.conf")

    def test_local_games_offline_all(self):
        play_library.mark("dos", "A", "t", title="Alpha")
        play_library.mark("scummvm", "S", "t")
        rows = play_games.local_games(None)
        self.assertEqual([(g.title, g.conf) for g in rows], [("Alpha", "os/dosbox/conf/A.conf"), ("S", None)])

    def test_unreachable_when_share_unmounted_despite_cache(self):
        with mock.patch("sync_roms.s3.root_problem", return_value="The storage folder /x is missing"):
            self.assertFalse(play_games.reachable())
        self.assertTrue(play_games.reachable())

    def test_dos_conf(self):
        self.put("dos/A (1990).zip")
        self.put("dos/B (1991).zip")
        self.put("os/dosbox/conf/A (1990).conf")
        g = self.by_key()
        self.assertIsNone(g["dos/A (1990).zip"].blocked)
        self.assertEqual(g["dos/A (1990).zip"].conf, "os/dosbox/conf/A (1990).conf")
        self.assertEqual(g["dos/B (1991).zip"].blocked, "no DOSBox config")

    def test_windows3x(self):
        self.put("windows3x/W.zip", zip_bytes({"W/WINDOWS/win.com": b"x"}))
        self.put("windows3x/N.zip", zip_bytes({"N/GAME/a.exe": b"x"}))
        self.put("os/dosbox/conf/windows3x/W.conf")
        self.put("os/dosbox/conf/windows3x/N.conf")
        g = self.by_key()
        self.assertIsNone(g["windows3x/W.zip"].blocked)
        self.assertEqual(g["windows3x/W.zip"].conf, "os/dosbox/conf/windows3x/W.conf")
        self.assertEqual(g["windows3x/N.zip"].blocked, "no WINDOWS folder")

    def test_dreamm_part_and_special_titles(self):
        self.put(DREAMM + "Game.zip")
        self.put(DREAMM + "Game2.zip.part")
        self.put("dos/Tom's Game! (1990).zip")
        self.put("os/dosbox/conf/Tom's Game! (1990).conf")
        g = self.by_key()
        self.assertEqual([k for k in g if "DREAMM" in k], [DREAMM + "Game.zip"])
        self.assertIsNone(g[DREAMM + "Game.zip"].blocked)
        self.assertEqual(g["dos/Tom's Game! (1990).zip"].title, "Tom's Game! (1990)")

    def test_find(self):
        for n in ("Day of the Tentacle (1993)", "Other (1990)"):
            self.put(f"dos/{n}.zip")
            self.put(f"os/dosbox/conf/{n}.conf")
        self.assertEqual(len(play_games.find("tentacle")), 1)
        self.assertEqual(len(play_games.find("TENTACLE")), 1)
        self.assertEqual(play_games.find("tentacle", "scummvm"), [])
        self.assertEqual(len(play_games.find("tentacle", "dos")), 1)

    def test_if(self):
        self.put(IF + "Bad.zip", zip_bytes({"Bad/TI99/launch.file": b"x.dsk", "Bad/TI99/x.dsk": b"x"}))
        self.put(IF + "Good.zip", zip_bytes({"Good/Lectrote/launch.file": b"x.z8\r\n", "Good/Lectrote/x.z8": b"x"}))
        self.put(IF + "Menu.zip", zip_bytes({"Menu/Magnetic/menu.txt": b"m", "Menu/Magnetic/a/launch.file": b"c.mag",
                                             "Menu/Magnetic/a/c.mag": b"x"}))
        g = self.by_key()
        self.assertEqual(g[IF + "Bad.zip"].blocked, "needs a retro-computer emulator")
        self.assertIsNone(g[IF + "Good.zip"].blocked)
        self.assertIsNone(g[IF + "Menu.zip"].blocked)
        with zipfile.ZipFile(os.path.join(self.root, IF + "Good.zip")) as zf:
            self.assertEqual(play_games.story_file(zf), "Good/Lectrote/x.z8")
        with zipfile.ZipFile(os.path.join(self.root, IF + "Bad.zip")) as zf:
            self.assertIsNone(play_games.story_file(zf))

    def test_if_prefers_gargoyle_folder(self):
        self.put(IF + "Two.zip", zip_bytes({
            "Two/Lectrote/launch.file": b"a.z5", "Two/Lectrote/a.z5": b"x",
            "Two/Gargoyle/launch.file": b"b.ulx", "Two/Gargoyle/b.ulx": b"x"}))
        with zipfile.ZipFile(os.path.join(self.root, IF + "Two.zip")) as zf:
            self.assertEqual(play_games.story_file(zf), "Two/Gargoyle/b.ulx")

    def test_apple2gs(self):
        self.put("apple2gs/One.zip", zip_bytes({"a.2mg": b"x" * 100}))
        self.put("apple2gs/Two.zip", zip_bytes({"a.po": b"x", "b.2mg": b"x"}))
        self.put("apple2gs/Three.zip", zip_bytes({"a.po": b"x", "b.po": b"x", "c.po": b"x"}))
        self.put("apple2gs/Hard.zip", zip_bytes({"a.po": b"x" * 1_000_001}))
        self.put("apple2gs/None.zip", zip_bytes({"readme.txt": b"x"}))
        g = self.by_key()
        self.assertIsNone(g["apple2gs/One.zip"].blocked)
        self.assertIsNone(g["apple2gs/Two.zip"].blocked)
        self.assertEqual(g["apple2gs/Three.zip"].blocked, "needs disk swapping")
        self.assertEqual(g["apple2gs/Hard.zip"].blocked, "needs a hard-disk ROM (a2cffa2.zip in BIOS/)")
        self.assertEqual(g["apple2gs/None.zip"].blocked, "no disk image")

    def test_scummvm(self):
        self.put("os/scummvm/games.json", json.dumps({
            "Ok.zip": {"version": "v", "id": "access:amazon", "size": 1},
            "Bad.zip": {"version": "v", "id": "wintermute:awakening", "size": 1}}).encode())
        self.put("scummvm/Ok.zip")
        self.put("scummvm/Bad.zip")
        self.put("scummvm/Missing.zip")
        g = self.by_key()
        self.assertIsNone(g["scummvm/Ok.zip"].blocked)
        self.assertTrue(g["scummvm/Bad.zip"].blocked.startswith("broken in ScummVM "))
        self.assertEqual(g["scummvm/Missing.zip"].blocked, "no games.json entry")

    def test_scummvm_without_games_json(self):
        self.put("scummvm/Missing.zip")
        self.assertEqual(self.by_key()["scummvm/Missing.zip"].blocked, "no games.json entry")

    def test_listing_opens_no_zip(self):
        self.put("apple2gs/One.zip", zip_bytes({"a.2mg": b"x"}))
        self.put(IF + "G.zip", zip_bytes({"G/Lectrote/launch.file": b"x.z8"}))
        self.put("windows3x/W.zip", zip_bytes({"W/WINDOWS/win.com": b"x"}))
        self.put("os/dosbox/conf/windows3x/W.conf")
        with mock.patch("zipfile.ZipFile", side_effect=AssertionError("opened")):
            games = play_games.listing()
            play_games.find("one")
        self.assertEqual(len(games), 3)
        self.assertTrue(all(g.blocked is None for g in games))

    def test_probe_cache(self):
        self.put("apple2gs/Three.zip", zip_bytes({"a.po": b"x", "b.po": b"x", "c.po": b"x"}))
        game = play_games.listing()[0]
        self.assertEqual(play_games.probe(game).blocked, "needs disk swapping")
        with mock.patch("zipfile.ZipFile", side_effect=AssertionError("opened")):
            self.assertEqual(play_games.probe(game).blocked, "needs disk swapping")

    def test_probe_bucket_unchanged(self):
        self.put("apple2gs/Three.zip", zip_bytes({"a.po": b"x", "b.po": b"x", "c.po": b"x"}))
        game = play_games.listing()[0]
        with mock.patch.object(runtime, "ROOT", None):
            self.assertIs(play_games.probe(game), game)

    def test_probe_bad_zip(self):
        self.put("apple2gs/Bad.zip", b"not a zip")
        self.assertEqual(play_games.probe(play_games.listing()[0]).blocked, "can't read the zip")

    def test_story_file_edge_cases(self):
        with zipfile.ZipFile(io.BytesIO(zip_bytes({"G/Lectrote/launch.file": b"gone.z8\r\n"}))) as zf:
            self.assertIsNone(play_games.story_file(zf))
        with zipfile.ZipFile(io.BytesIO(zip_bytes({"G/Lectrote/launch.file": b"x.z8\r\n", "G/Lectrote/x.z8": b"x"}))) as zf:
            self.assertEqual(play_games.story_file(zf), "G/Lectrote/x.z8")

    def test_windows3x_several_tops(self):
        self.put("windows3x/M.zip", zip_bytes({"A/WINDOWS/w.com": b"x", "B/x": b"x"}))
        self.put("os/dosbox/conf/windows3x/M.conf")
        self.assertEqual(self.by_key()["windows3x/M.zip"].blocked, "no WINDOWS folder")

    def test_probe_unreadable_zip_not_cached(self):
        self.put("apple2gs/Gone.zip", zip_bytes({"a.2mg": b"x"}))
        game = play_games.listing()[0]
        with mock.patch.object(play_games.scummvm_unpack, "source", side_effect=FileNotFoundError("gone")):
            self.assertIs(play_games.probe(game), game)
        self.assertFalse(os.path.exists(os.path.join(self.data, "cache", "play-probe.json")))

    def test_malformed_games_json(self):
        self.put("os/scummvm/games.json", b"{not json")
        self.put("scummvm/Missing.zip")
        with mock.patch("sync_roms.ui.warn") as warn:
            self.assertEqual(self.by_key()["scummvm/Missing.zip"].blocked, "no games.json entry")
        warn.assert_called()

    def test_if_and_dreamm_titles_are_stems(self):
        self.put(IF + "Zork I.zip", zip_bytes({"Z/Lectrote/launch.file": b"x.z8", "Z/Lectrote/x.z8": b"x"}))
        self.put(DREAMM + "Loom.zip")
        titles = {g.system: g.title for g in play_games.listing()}
        self.assertEqual(titles, {"if": "Zork I", "dreamm": "Loom"})
        self.assertEqual(play_games.find("exo"), [])
        self.assertEqual(len(play_games.find("zork", "if")), 1)


if __name__ == "__main__":
    unittest.main()
