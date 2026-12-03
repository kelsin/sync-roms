import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import play_games, play_launch, play_library, play_tools  # noqa: E402

CONF = "[sdl]\nfullscreen=false\n\n[autoexec]\n@echo off\ncd 1Ton\nexit\n"


class DosboxConfTest(unittest.TestCase):
    def test_after_autoexec(self):
        out = play_launch.dosbox_conf(CONF, "/g/game")
        self.assertIn('[autoexec]\nmount c "/g/game"\n@echo off\ncd 1Ton\nexit\n', out)

    def test_crlf(self):
        out = play_launch.dosbox_conf(CONF.replace("\n", "\r\n"), "/g")
        self.assertNotIn("\r", out)
        self.assertIn('[autoexec]\nmount c "/g"\n@echo off', out)

    def test_no_autoexec(self):
        out = play_launch.dosbox_conf("[sdl]\nfullscreen=false\n", "/g")
        self.assertTrue(out.endswith('[autoexec]\nmount c "/g"\n'))
        self.assertTrue(out.startswith("[sdl]\nfullscreen=false\n"))

    def test_quoting_is_one_token(self):
        out = play_launch.dosbox_conf("[autoexec]\n", "/it's a $game!/game")
        self.assertIn('mount c "/it\'s a $game!/game"\n', out)

    def test_top_rewrite(self):
        conf = '[autoexec]\nimgmount d "C:\\Top\\cd\\a.iso" -t cdrom\nc:\\top\\x\ncd \\Top\n'
        out = play_launch.dosbox_conf(conf, "/g/Top", top="Top")
        self.assertIn('imgmount d "C:\\cd\\a.iso"', out)
        self.assertIn("C:\\x\n", out)
        self.assertIn("cd \\Top\n", out)
        self.assertIn('mount c "/g/Top"', out)
        same = play_launch.dosbox_conf(conf, "/g/Top")
        self.assertIn('"C:\\Top\\cd\\a.iso"', same)


class PrepareTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        self.find = self.enterContext(mock.patch.object(play_tools, "find", side_effect=lambda t: f"/fake/{t}"))

    def game(self, system, stem, conf=None):
        return play_games.Game(system, f"{system}/{stem}.zip", stem, stem, conf, None)

    def tree(self, system, stem, *files):
        d = play_library.game_dir(system, stem)
        for f in files:
            p = os.path.join(d, *f.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as fh:
                fh.write("")
        return d

    def test_missing(self):
        self.find.side_effect = lambda t: None
        with self.assertRaises(play_launch.Missing) as cm:
            play_launch.prepare(self.game("dos", "A"))
        self.assertEqual(cm.exception.args[0], "dosbox")

    def test_dos(self):
        stem = "It's a $Game! (1990)"
        self.put("os/dosbox/conf/" + stem + ".conf", CONF.replace("\n", "\r\n").encode())
        d = self.tree("dos", stem, "1Ton/x.exe")
        argv = play_launch.prepare(self.game("dos", stem, "os/dosbox/conf/" + stem + ".conf"))
        play = os.path.join(play_library.folder("dos", stem), "play.conf")
        self.assertEqual(argv, ["/fake/dosbox", "-conf", play])
        with open(play, encoding="utf-8", newline="") as f:
            text = f.read().replace("\r\n", "\n")  # store.write_text writes CRLF on Windows
        self.assertIn(f'[autoexec]\nmount c "{d}"\n@echo off', text)

    def test_dos_without_conf(self):
        self.tree("dos", "A", "A/x.exe")
        with self.assertRaisesRegex(FileNotFoundError, "no DOSBox config"):
            play_launch.prepare(self.game("dos", "A"))

    def test_windows3x_mount_and_rewrite(self):
        conf = '[autoexec]\nimgmount d "C:\\Top\\cd\\a.iso" -t cdrom\nwin\n'
        self.put("os/dosbox/conf/windows3x/Top.conf", conf.encode())
        for nested, rewritten in ((False, True), (True, False)):
            play_library.reset("windows3x", "Top")  # play.conf is kept until a reset
            files = ["Top/WINDOWS/win.com"] + (["Top/Top/g.exe"] if nested else [])
            d = self.tree("windows3x", "Top", *files)
            argv = play_launch.prepare(self.game("windows3x", "Top", "os/dosbox/conf/windows3x/Top.conf"))
            with open(argv[-1], encoding="utf-8") as f:
                text = f.read()
            self.assertIn(f'mount c "{os.path.join(d, "Top")}"', text)
            self.assertEqual('"C:\\cd\\a.iso"' in text, rewritten)
            self.assertEqual('"C:\\Top\\cd\\a.iso"' in text, not rewritten)

    def test_scummvm(self):
        self.put("os/scummvm/games.json", json.dumps({"Robin (DOS).zip": {"version": "v", "id": "lilliput:robin",
                                                                        "size": 1}}).encode())
        d = self.tree("scummvm", "Robin (DOS)", "a.dat")
        argv = play_launch.prepare(self.game("scummvm", "Robin (DOS)"))
        saves = os.path.join(play_library.folder("scummvm", "Robin (DOS)"), "saves")
        self.assertEqual(argv, ["/fake/scummvm", "--no-fullscreen", f"--path={d}", f"--savepath={saves}",
                                "lilliput:robin"])
        self.assertTrue(os.path.isdir(saves))

    def test_apple2gs(self):
        self.put("BIOS/apple2gs.zip", b"biosbytes")
        d = self.tree("apple2gs", "G", "B.2mg", "A.po", "x/readme.txt")
        lib = play_library.folder("apple2gs", "G")
        argv = play_launch.prepare(self.game("apple2gs", "G"))
        roms = os.path.join(self.data, "play", "mame-roms")
        self.assertEqual(argv, ["/fake/mame", "apple2gs", "-rompath", roms, "-flop3", os.path.join(d, "A.po"),
                                "-flop4", os.path.join(d, "B.2mg"),
                                "-cfg_directory", os.path.join(lib, "home", "cfg"),
                                "-nvram_directory", os.path.join(lib, "home", "nvram"),
                                "-state_directory", os.path.join(lib, "home", "state"), "-skip_gameinfo"])
        with open(os.path.join(roms, "apple2gs.zip"), "rb") as f:
            self.assertEqual(f.read(), b"biosbytes")
        for sub in ("cfg", "nvram", "state"):
            self.assertTrue(os.path.isdir(os.path.join(lib, "home", sub)))
        with mock.patch("shutil.copyfile", side_effect=AssertionError("recopied")):
            play_launch.prepare(self.game("apple2gs", "G"))

    def test_dos_reuses_play_conf_offline(self):
        stem = "A"
        self.put("os/dosbox/conf/A.conf", CONF.encode())
        self.tree("dos", stem, "A/x.exe")
        first = play_launch.prepare(self.game("dos", stem, "os/dosbox/conf/A.conf"))
        with mock.patch("sync_roms.shared.read", side_effect=FileNotFoundError("offline")):
            self.assertEqual(play_launch.prepare(self.game("dos", stem, None)), first)

    def test_dos_never_launched_offline_says_why(self):
        self.tree("dos", "A", "A/x.exe")
        with mock.patch("sync_roms.shared.read", side_effect=FileNotFoundError("offline")):
            with self.assertRaisesRegex(FileNotFoundError, "storage reachable"):
                play_launch.prepare(self.game("dos", "A", "os/dosbox/conf/A.conf"))

    def test_scummvm_id_kept_for_offline(self):
        self.put("os/scummvm/games.json", json.dumps({"Robin (DOS).zip": {"version": "v", "id": "lilliput:robin",
                                                                        "size": 1}}).encode())
        self.tree("scummvm", "Robin (DOS)", "a.dat")
        play_launch.prepare(self.game("scummvm", "Robin (DOS)"))
        self.assertEqual(play_library.played("scummvm", "Robin (DOS)")["scummvm_id"], "lilliput:robin")
        with mock.patch("sync_roms.play_games._games_json", side_effect=AssertionError("read storage")):
            self.assertEqual(play_launch.prepare(self.game("scummvm", "Robin (DOS)"))[-1], "lilliput:robin")

    def test_scummvm_never_launched_offline_says_why(self):
        self.tree("scummvm", "Robin (DOS)", "a.dat")
        with mock.patch("sync_roms.shared.read", side_effect=OSError("offline")):
            with self.assertRaisesRegex(FileNotFoundError, "storage reachable"):
                play_launch.prepare(self.game("scummvm", "Robin (DOS)"))

    def test_apple2gs_bios_local_copy_offline(self):
        self.put("BIOS/apple2gs.zip", b"biosbytes")
        self.tree("apple2gs", "G", "A.po")
        first = play_launch.prepare(self.game("apple2gs", "G"))
        with mock.patch("sync_roms.scummvm_unpack.source", side_effect=FileNotFoundError("offline")):
            self.assertEqual(play_launch.prepare(self.game("apple2gs", "G")), first)

    def test_apple2gs_bios_local_write_failure_raises(self):
        self.put("BIOS/apple2gs.zip", b"biosbytes")
        self.tree("apple2gs", "G", "A.po")
        play_launch.prepare(self.game("apple2gs", "G"))
        self.put("BIOS/apple2gs.zip", b"newer biosbytes")
        with mock.patch("shutil.copyfile", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                play_launch.prepare(self.game("apple2gs", "G"))

    def test_apple2gs_single(self):
        self.put("BIOS/apple2gs.zip", b"b")
        d = self.tree("apple2gs", "H", "Game.2mg")
        argv = play_launch.prepare(self.game("apple2gs", "H"))
        self.assertEqual(argv[4:6], ["-flop3", os.path.join(d, "Game.2mg")])
        self.assertNotIn("-flop4", argv)

    def test_if(self):
        d = self.tree("if", "Story", "Story/Lectrote/launch.file", "Story/Lectrote/905.z5",
                      "Story/WinFrotz/launch.file", "Story/WinFrotz/905.z5")
        for sub in ("Lectrote", "WinFrotz"):
            with open(os.path.join(d, "Story", sub, "launch.file"), "w") as f:
                f.write("905.z5\r\n")
        argv = play_launch.prepare(self.game("if", "Story"))
        self.assertEqual(argv, ["/fake/gargoyle", os.path.join(d, "Story", "Lectrote", "905.z5")])

    def test_dreamm_variants(self):
        d = self.tree("dreamm", "Loom", "Loom/Floppy EGA/a", "Loom/DOS CD/b", "Loom/Other Languages/fr/c")
        self.assertEqual(play_launch.variants(d), ["DOS CD", "Floppy EGA"])
        argv = play_launch.prepare(self.game("dreamm", "Loom"))
        home = os.path.join(os.path.abspath(play_library.folder("dreamm", "Loom")), "home")
        self.assertEqual(argv, ["/fake/dreamm", "-userpath", home, "-option", "window/fullscreen=false", "-run",
                                os.path.join(d, "Loom", "DOS CD") + os.sep])
        argv = play_launch.prepare(self.game("dreamm", "Loom"), "Floppy EGA")
        self.assertEqual(argv[-1], os.path.join(d, "Loom", "Floppy EGA") + os.sep)


class RunTest(unittest.TestCase):
    def test_run(self):
        with mock.patch("subprocess.run") as r:
            r.return_value.returncode = 3
            self.assertEqual(play_launch.run(["a", "b"], "/c"), 3)
            r.assert_called_once_with(["a", "b"], cwd="/c")


if __name__ == "__main__":
    unittest.main()
