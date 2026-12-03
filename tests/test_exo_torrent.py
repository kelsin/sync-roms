import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from unittest import mock  # noqa: E402
from sync_roms import exo_torrent, inventory, picker, ui  # noqa: E402

TORRENT = (b"d8:announce3:url4:infod5:filesld6:lengthi5e4:pathl1:a5:b.txteed6:lengthi7e4:pathl5:c.zipeee4:name4:packee")


def bencode(obj):
    if isinstance(obj, int):
        return b"i%de" % obj
    if isinstance(obj, str):
        obj = obj.encode()
    if isinstance(obj, bytes):
        return b"%d:%s" % (len(obj), obj)
    if isinstance(obj, list):
        return b"l" + b"".join(bencode(x) for x in obj) + b"e"
    return b"d" + b"".join(bencode(k) + bencode(v) for k, v in sorted(obj.items())) + b"e"


def torrent(name, entries):
    """entries: (path, size) or (path, size, 'p') for a padding file."""
    files = []
    for e in entries:
        f = {"length": e[1], "path": e[0].split("/")}
        if len(e) > 2:
            f["attr"] = "p"
        files.append(f)
    return bencode({"info": {"name": name, "files": files}})


WIN9X = torrent("95-97", [
    ("eXo/eXoWin9x/1995/A (1995).zip", 10),
    ("eXo/eXoWin9x/.pad/0", 6, "p"),
    ("eXo/util/utilWin9x.zip", 20),
    ("Content/!Win9Xmetadata.zip", 30),
    ("Content/LaunchBox.zip", 40),
    ("Setup eXoWin9x.bat", 1),
])


class TorrentTest(unittest.TestCase):
    def test_bdecode_and_torrent_files(self):
        self.assertEqual(exo_torrent.bdecode(b"d1:ai1e1:bl1:xi-2eee"), {"a": 1, "b": [b"x", -2]})
        self.assertEqual(exo_torrent.torrent_files(TORRENT), {"a/b.txt": 5, "c.zip": 7})
        self.assertEqual(exo_torrent.torrent_files(b"d4:infod6:lengthi3e4:name1:xee"), {"x": 3})
        for bad in (b"i1", b"d1:ae", b"5:ab", b"i1ejunk", b""):
            with self.assertRaises(ValueError):
                exo_torrent.bdecode(bad)

    def test_bad_torrents_raise_value_error(self):
        for bad in (b"de", b"d4:infoi1ee", b"d4:infod5:filesi1eee", b"d4:infod5:filesli1eeee",
                    b"d4:infod5:filesld6:lengthi1eeeee", b"d4:infod5:filesld6:lengthi1e4:pathli1eeeeee",
                    b"d4:infod5:filesld6:lengthi1e4:pathleeeee", b"l" * 5000 + b"e" * 5000, b"[]"):
            with self.assertRaises(ValueError, msg=bad[:30]):
                exo_torrent.torrent_files(bad)

    def test_padding_skipped(self):
        data = (b"d4:infod5:filesld6:lengthi5e4:pathl1:aeed4:attr1:p6:lengthi3e4:pathl4:.pad1:0eee4:name1:xee")
        self.assertEqual(exo_torrent.torrent_files(data), {"a": 5})

    def test_parse_layout(self):
        t = exo_torrent.parse(WIN9X, "eXoWin9x 95-97")
        self.assertEqual((t.pack, t.name, t.stem), ("eXoWin9x", "95-97", "eXoWin9x 95-97"))
        self.assertEqual([f[0] for f in t.files], [1, 3, 4, 5, 6])
        self.assertEqual(t.files[0], (1, "eXo/eXoWin9x/1995/A (1995).zip", 10))

    def test_storage_key(self):
        t = exo_torrent.parse(WIN9X, "eXoWin9x 95-97")
        key = lambda rel: exo_torrent.storage_key(t, rel)  # noqa: E731
        self.assertEqual(key("eXo/eXoWin9x/1995/A (1995).zip"), "windows9x/A (1995).zip")
        self.assertEqual(key("eXo/util/utilWin9x.zip"), "os/exo/eXoWin9x 95-97/eXo/util/utilWin9x.zip")
        self.assertIsNone(key("Setup eXoWin9x.bat"))
        self.assertIsNone(key("Content/LaunchBox.zip"))
        self.assertEqual(exo_torrent.archive_prefix(t), "os/exo/eXoWin9x 95-97/")
        d = exo_torrent.parse(torrent("eXoDREAMM", [("eXo/eXoDREAMM/x.zip", 5)]), "eXoDREAMM")
        self.assertEqual(exo_torrent.storage_key(d, "eXo/eXoDREAMM/x.zip"), "os/exo/eXoDREAMM/eXo/eXoDREAMM/x.zip")

    def test_duplicate_game_names_parse(self):
        data = torrent("95-97", [("eXo/eXoWin9x/1995/Same.zip", 1), ("eXo/eXoWin9x/1996/Same.zip", 2)])
        self.assertEqual(len(exo_torrent.parse(data, "x").files), 2)  # exo_plan.collisions reports them

    def test_skipped_rules(self):
        s = exo_torrent.skipped
        for rel in (".DS_Store", "x/._a", "a.part", "Content/LaunchBox.zip", "Content/Dependencies/a/b.dll", "x/run.bat",
                    "eXo/eXoDOS/X.zip"):
            self.assertTrue(s("eXoDOS", rel), rel)
        for rel in ("Content/IFBooks.zip", "eXo/eXoIF/Pawn.zip", "Content/Manual.pdf"):
            self.assertFalse(s("eXoIF", rel), rel)
        self.assertFalse(s("eXoDREAMM", "eXo/eXoDREAMM/X.zip"))
        self.assertFalse(s("eXoDOS", "eXo/eXoDOS/sub/X.zip"))
        self.assertTrue(s("eXoDOS", "eXo/eXoDOS/._X.zip"))

    def test_unsafe_path_parts_fail(self):
        for name, path in (("..", "eXo/eXoDOS/a.zip"), ("p", "eXo/eXoDOS/../a.zip"), ("p", "eXo/./eXoDOS/a.zip"),
                           ("p", "eXo//eXoDOS/a.zip"), ("", "eXo/eXoDOS/a.zip")):
            with self.assertRaises(ValueError, msg=(name, path)):
                exo_torrent.parse(torrent(name, [(path, 1), ("eXo/eXoDOS/b.zip", 1)]), "p")
        data = bencode({"info": {"name": "p", "files": [{"length": 1, "path": ["/etc", "eXoDOS", "a.zip"]},
                                                        {"length": 1, "path": ["eXo", "eXoDOS", "b.zip"]}]}})
        with self.assertRaises(ValueError):
            exo_torrent.parse(data, "p")

    def test_unknown_pack_fails(self):
        with self.assertRaises(ValueError):
            exo_torrent.parse(torrent("p", [("eXo/other/a.zip", 1)]), "p")
        with self.assertRaises(ValueError):
            exo_torrent.parse(TORRENT, "p")
        with self.assertRaises(ValueError):
            exo_torrent.parse(b"d4:infod6:lengthi3e4:name1:xee", "p")


if __name__ == "__main__":
    unittest.main()


def pack_torrent(pack, name=None):
    return torrent(name or pack, [(f"eXo/{pack}/Games/A.zip", 10), ("Content/LaunchBox.zip", 5)])


class ResolveTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.put("os/exo/eXoDOS.torrent", pack_torrent("eXoDOS"))

    def local(self, name, data):
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_resolve_by_name(self):
        for arg in ("eXoDOS", "eXoDOS.torrent"):
            self.assertEqual(exo_torrent.resolve(arg).stem, "eXoDOS")

    def test_resolve_local_file_uses_stored_stem(self):
        same = self.local("eXoDOS (1).torrent", pack_torrent("eXoDOS"))
        self.assertEqual(exo_torrent.resolve(same).stem, "eXoDOS")
        other = self.local("eXoDOS (1).torrent", pack_torrent("eXoDOS", "other"))
        self.assertEqual(exo_torrent.resolve(other).stem, "eXoDOS (1)")

    def test_resolve_skips_bad_stored_torrent(self):
        self.put("os/exo/bad.torrent", b"junk")
        inventory.reset()
        same = self.local("x.torrent", pack_torrent("eXoDOS"))
        self.assertEqual(exo_torrent.resolve(same).stem, "eXoDOS")

    def test_resolve_unknown_exits_2(self):
        with self.assertRaises(SystemExit) as cm, mock.patch.object(ui, "fail", side_effect=SystemExit(2)) as fail:
            exo_torrent.resolve("nope")
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("eXoDOS", fail.call_args[0][0])

    def test_resolve_no_arg_without_terminal_exits_2(self):
        with self.assertRaises(SystemExit) as cm, mock.patch.object(ui, "has_terminal", return_value=False):
            exo_torrent.resolve(None)
        self.assertEqual(cm.exception.code, 2)

    def test_resolve_picker(self):
        self.put("os/exo/eXoIF.torrent", pack_torrent("eXoIF"))
        inventory.reset()
        with mock.patch.object(ui, "has_terminal", return_value=True), \
                mock.patch.object(picker, "filter_list", return_value=0) as fl:
            self.assertEqual(exo_torrent.resolve(None, packs=("eXoDOS",)).stem, "eXoDOS")
        self.assertEqual(fl.call_args[0][1], ["eXoDOS"])
        with mock.patch.object(ui, "has_terminal", return_value=True), \
                mock.patch.object(picker, "filter_list", return_value=None):
            with self.assertRaises(SystemExit) as cm:
                exo_torrent.resolve(None)
        self.assertEqual(cm.exception.code, 0)

    def test_resolve_a_torrent_the_stale_cache_lacks(self):
        with contextlib.redirect_stdout(io.StringIO()):
            inventory.update(True)
        self.put("os/exo/eXoIF.torrent", pack_torrent("eXoIF"))  # put there by hand since the cache was built
        self.assertEqual(exo_torrent.resolve("eXoIF").pack, "eXoIF")
        with self.assertRaises(SystemExit) as cm, mock.patch.object(ui, "fail", side_effect=SystemExit(2)) as fail:
            exo_torrent.resolve("nope")
        self.assertIn("cache update", fail.call_args[0][0])

    def test_picker_offers_only_torrents_that_parse_and_hints_cache_update(self):
        self.put("os/exo/bad.torrent", b"junk")
        inventory.reset()
        with mock.patch.object(ui, "has_terminal", return_value=True), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(picker, "filter_list", return_value=0) as fl:
            self.assertEqual(exo_torrent.resolve(None).stem, "eXoDOS")
        self.assertEqual(fl.call_args[0][1], ["eXoDOS"])
        with self.assertRaises(SystemExit), mock.patch.object(ui, "fail", side_effect=SystemExit(2)) as fail, \
                contextlib.redirect_stderr(io.StringIO()):
            exo_torrent.resolve(None, packs=("eXoScummVM",))
        self.assertIn("cache update", fail.call_args[0][0])

    def test_resolve_unreadable_local_file_exits_2(self):
        path = self.local("x.torrent", pack_torrent("eXoDOS"))
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()) as err, \
                mock.patch("sync_roms.exo_torrent.open", create=True, side_effect=PermissionError("denied")):
            exo_torrent.resolve(path)
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("denied", err.getvalue())

    def test_resolve_bad_torrent_exits_2(self):
        bad = self.local("bad.torrent", b"junk")
        with self.assertRaises(SystemExit) as cm:
            exo_torrent.resolve(bad)
        self.assertEqual(cm.exception.code, 2)

    def test_resolve_many_defaults(self):
        self.put("os/exo/eXoScummVM.torrent", pack_torrent("eXoScummVM"))
        self.put("os/exo/eXoIF.torrent", pack_torrent("eXoIF"))
        inventory.reset()
        got = exo_torrent.resolve_many([], ("eXoDOS", "eXoScummVM"))
        self.assertEqual([t.stem for t in got], ["eXoDOS", "eXoScummVM"])
        self.assertEqual([t.stem for t in exo_torrent.resolve_many(["eXoIF"], ("eXoDOS",))], ["eXoIF"])
