import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import exo_torrent  # noqa: E402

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

    def test_duplicate_game_names_fail(self):
        data = torrent("95-97", [("eXo/eXoWin9x/1995/Same.zip", 1), ("eXo/eXoWin9x/1996/Same.zip", 2)])
        with self.assertRaisesRegex(ValueError, "Same.zip"):
            exo_torrent.parse(data, "x")

    def test_unknown_pack_fails(self):
        with self.assertRaises(ValueError):
            exo_torrent.parse(torrent("p", [("eXo/other/a.zip", 1)]), "p")
        with self.assertRaises(ValueError):
            exo_torrent.parse(TORRENT, "p")
        with self.assertRaises(ValueError):
            exo_torrent.parse(b"d4:infod6:lengthi3e4:name1:xee", "p")


if __name__ == "__main__":
    unittest.main()
