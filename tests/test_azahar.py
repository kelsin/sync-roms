import helpers  # noqa: F401  (isolate first)
import os
import struct
import tempfile
import unittest
from unittest import mock

from sync_roms import azahar, inventory, s3, store

GAME = 0x0004000000197100


def ncsd(tid, magic=b"NCSD"):
    h = bytearray(0x200)
    h[0x100:0x104] = magic
    struct.pack_into("<Q", h, 0x108, tid)
    return bytes(h)


def ncch(tid, magic=b"NCCH"):
    h = bytearray(0x200)
    h[0x100:0x104] = magic
    struct.pack_into("<Q", h, 0x118, tid)
    return bytes(h)


def cia(tid, sig=0x10004):
    sigsize = {0x10003: 0x23C, 0x10004: 0x13C, 0x10005: 0x7C}[sig]
    tmd = bytearray(4 + sigsize + 0xC4 + 0x900)
    struct.pack_into(">I", tmd, 0, sig)
    struct.pack_into(">Q", tmd, 4 + sigsize + 0x4C, tid)
    head = bytearray(0x20)
    struct.pack_into("<I", head, 0, 0x2020)
    struct.pack_into("<III", head, 8, 0xA00, 0x350, len(tmd))
    out = bytes(head).ljust(0x2040) + bytes(0xA00) + bytes(0x350).ljust(0x380)
    return out + bytes(tmd) + b"content"


def reader(data):
    return lambda a, b: data[a:b]


def cia_with(tid, content, ctype=0, sig=0x10004):
    """A CIA whose TMD lists one content chunk (type ctype) holding content, each section 64-byte aligned."""
    sigsize = {0x10003: 0x23C, 0x10004: 0x13C, 0x10005: 0x7C}[sig]
    tmd = bytearray(4 + sigsize + 0xC4 + 0x900 + 0x30)
    struct.pack_into(">I", tmd, 0, sig)
    struct.pack_into(">Q", tmd, 4 + sigsize + 0x4C, tid)
    struct.pack_into(">IHHQ", tmd, 4 + sigsize + 0xC4 + 0x900, 0, 0, ctype, len(content))
    head = bytearray(0x20)
    struct.pack_into("<IIII", head, 0, 0x2020, 0, 0xA00, 0x350)
    struct.pack_into("<I", head, 0x10, len(tmd))
    pad = lambda b: bytes(b).ljust((len(b) + 63) & ~63, b"\0")  # noqa: E731
    return pad(head.ljust(0x2020, b"\0")) + pad(bytes(0xA00)) + pad(bytes(0x350)) + pad(tmd) + content + b"meta"


class Parsers(unittest.TestCase):
    def test_ncsd(self):
        self.assertEqual(azahar.title_id(ncsd(GAME), ".3ds"), "0004000000197100")
        self.assertEqual(azahar.title_id(ncsd(GAME), ".cci"), "0004000000197100")
        self.assertIsNone(azahar.title_id(ncsd(GAME, b"XXXX"), ".3ds"))

    def test_ncch(self):
        self.assertEqual(azahar.title_id(ncch(GAME), ".cxi"), "0004000000197100")
        self.assertIsNone(azahar.title_id(ncch(GAME, b"NCSD"), ".cxi"))
        self.assertIsNone(azahar.title_id(b"", ".cxi"))

    def test_cia(self):
        for sig in (0x10003, 0x10004, 0x10005):
            self.assertEqual(azahar.cia_title_id(reader(cia(0x0004000E00197100, sig))), "0004000E00197100")

    def test_cia_bad(self):
        self.assertIsNone(azahar.cia_title_id(reader(b"")))
        self.assertIsNone(azahar.cia_title_id(reader(bytes(0x4000))))

    def test_cia_content0(self):
        for sig in (0x10003, 0x10004, 0x10005):
            data = cia_with(GAME, b"NCCH-content", sig=sig)
            offset, size, encrypted = azahar.cia_content0(reader(data))
            self.assertEqual(data[offset:offset + size], b"NCCH-content")
            self.assertFalse(encrypted)
            self.assertEqual(azahar.cia_title_id(reader(data)), "0004000000197100")
        self.assertTrue(azahar.cia_content0(reader(cia_with(GAME, b"x", ctype=0x0001)))[2])

    def test_cia_content0_bad(self):
        self.assertIsNone(azahar.cia_content0(reader(b"")))
        self.assertIsNone(azahar.cia_content0(reader(bytes(0x4000))))
        self.assertIsNone(azahar.cia_content0(reader(cia(GAME))))  # the TMD has no chunk record


class Jobs(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.data = {
            "3ds/Game.3ds": ncsd(GAME),
            "os/3ds/install/update.cia": cia(0x0004000E00197100),
            "os/3ds/install/other.cia": cia(0x0004000E00123400),
            "os/3ds/install/notes.txt": b"x",
            "os/3ds/install/sub/nested.cia": cia(0x0004000E00197100),
        }
        self.listing = {k: len(v) for k, v in self.data.items()}
        self.listing.update({"os/3ds/sd/": 0, "os/3ds/sd/0004000000197100/data/save.bin": 5,
                             "os/3ds/sd/0004000000197100/.DS_Store": 1,
                             "os/3ds/sd/0004000000197100/__MACOSX/data/._save.bin": 1, "os/3ds/sd/0004000000123400/x": 2})
        self.reads = []

        def read_range(key, a, b):
            self.reads.append(key)
            return self.data[key][a:b]
        for p in (mock.patch.object(inventory, "files", lambda prefix, sizes=True: {k: v for k, v in self.listing.items() if k.startswith(prefix)}),
                  mock.patch.object(inventory, "stat", lambda keys: {k: self.listing[k] for k in keys if k in self.listing}),
                  mock.patch.object(s3, "read_range", read_range),
                  mock.patch.object(store, "cache_dir", lambda: os.path.join(tmp, "cache"))):
            self.enterContext(p)

    def test_matches_on_last_eight_digits(self):
        install, sd, complete = azahar.jobs(["3ds/Game.3ds"], "/card")
        self.assertTrue(complete)
        self.assertEqual(install, [("os/3ds/install/update.cia", os.path.join("/card", "3DS", "Install", "update.cia"), len(self.data["os/3ds/install/update.cia"]))])
        self.assertEqual(sd, [("os/3ds/sd/0004000000197100/data/save.bin", os.path.join("/card", "3DS", "sdmc", "data", "save.bin"), 5)])

    def test_no_games_reads_nothing(self):
        self.assertEqual(azahar.jobs(["gba/x.gba"], "/card"), ([], [], True))
        self.assertEqual(self.reads, [])

    def test_cache_second_call_reads_nothing_and_size_change_rereads(self):
        azahar.jobs(["3ds/Game.3ds"], "/card")
        self.assertIn("3ds/Game.3ds", self.reads)
        self.reads.clear()
        azahar.jobs(["3ds/Game.3ds"], "/card")
        self.assertEqual(self.reads, [])
        self.listing["os/3ds/install/other.cia"] += 1
        azahar.jobs(["3ds/Game.3ds"], "/card")
        self.assertEqual(self.reads, ["os/3ds/install/other.cia"] * 3)

    def test_nested_install_cias_are_left_out(self):
        install, _, complete = azahar.jobs(["3ds/Game.3ds"], "/card")
        self.assertTrue(complete)
        self.assertNotIn("os/3ds/install/sub/nested.cia", [k for k, _, _ in install])
        self.assertNotIn("os/3ds/install/sub/nested.cia", self.reads)

    def test_read_error_warns_and_skips(self):
        with mock.patch.object(s3, "read_range", side_effect=OSError("boom")), mock.patch("sync_roms.ui.warn") as warn:
            self.assertEqual(azahar.jobs(["3ds/Game.3ds"], "/card"), ([], [], False))
        warn.assert_called()

    def test_an_install_cia_that_cant_be_read_makes_it_incomplete(self):
        real = s3.read_range

        def read_range(key, a, b):
            if key == "os/3ds/install/other.cia":
                raise OSError("boom")
            return real(key, a, b)
        with mock.patch.object(s3, "read_range", read_range), mock.patch("sync_roms.ui.warn"):
            install, _, complete = azahar.jobs(["3ds/Game.3ds"], "/card")
        self.assertEqual([k for k, _, _ in install], ["os/3ds/install/update.cia"])
        self.assertFalse(complete)

    def test_listing_error_makes_it_incomplete(self):
        def files(prefix, sizes=True):
            raise OSError("share gone")
        with mock.patch.object(inventory, "files", files), mock.patch("sync_roms.ui.warn") as warn:
            self.assertEqual(azahar.jobs(["3ds/Game.3ds"], "/card"), ([], [], False))
        warn.assert_called()

    FE = "3ds/Fire Emblem If - Anya Oukoku (Japan) [T-En by Team If v4.3].3ds"
    FE_DLC = "os/3ds/install/Fire Emblem If (Japan) (DLC) [T-En by Team If v4.3].cia"

    def add(self, key, data):
        self.data[key] = data
        self.listing[key] = len(data)

    def test_name_matches_a_shared_dlc(self):
        self.add(self.FE, ncsd(0x000400000012DC00))
        self.add(self.FE_DLC, cia(0x0004008C0017B700))
        install, _, complete = azahar.jobs([self.FE], "/card")
        self.assertIn(self.FE_DLC, [k for k, _, _ in install])
        self.assertTrue(complete)

    def test_name_match_needs_the_subtitle_separator(self):
        self.add("3ds/Puyo Puyo Tetris (Japan).3ds", ncsd(0x000400000012DC00))
        self.add("os/3ds/install/Puyo Puyo (Japan) (Update).cia", cia(0x0004000E00555500))
        install, _, _ = azahar.jobs(["3ds/Puyo Puyo Tetris (Japan).3ds"], "/card")
        self.assertNotIn("os/3ds/install/Puyo Puyo (Japan) (Update).cia", [k for k, _, _ in install])

    def test_name_match_needs_the_same_region(self):
        self.add(self.FE, ncsd(0x000400000012DC00))
        self.add("os/3ds/install/Fire Emblem If (Europe) (DLC).cia", cia(0x0004008C0017B700))
        install, _, _ = azahar.jobs([self.FE], "/card")
        self.assertNotIn("os/3ds/install/Fire Emblem If (Europe) (DLC).cia", [k for k, _, _ in install])

    def test_name_match_works_when_the_game_title_id_cant_be_read(self):
        self.add(self.FE, b"junk")
        self.add(self.FE_DLC, cia(0x0004008C0017B700))
        install, _, _ = azahar.jobs([self.FE], "/card")
        self.assertIn(self.FE_DLC, [k for k, _, _ in install])

    def test_a_cia_matching_by_id_and_name_is_listed_once(self):
        self.add("3ds/Game (Japan).3ds", ncsd(GAME))
        self.add("os/3ds/install/Game (Japan) (Update).cia", cia(0x0004000E00197100))
        install, _, _ = azahar.jobs(["3ds/Game (Japan).3ds"], "/card")
        self.assertEqual([k for k, _, _ in install].count("os/3ds/install/Game (Japan) (Update).cia"), 1)


class Prune(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.cards = {"SD": {"device": "rp5", "layout": "esde"}}
        for p in (mock.patch.object(store, "load_cards", lambda: {k: dict(v) for k, v in self.cards.items()}),
                  mock.patch.object(store, "write_cards", self.write_cards)):
            self.enterContext(p)

    def write_cards(self, cards):
        self.cards = cards
        return True

    def touch(self, *names):
        for n in names:
            open(os.path.join(self.dir, n), "w").close()

    def test_removes_only_recorded(self):
        self.cards["SD"]["azahar_installs"] = ["a.cia"]
        self.touch("a.cia", "mine.cia", "b.cia")
        self.assertEqual(azahar.prune("SD", self.dir, ["b.cia"], False), ["a.cia"])
        self.assertEqual(sorted(os.listdir(self.dir)), ["b.cia", "mine.cia"])
        self.assertEqual(self.cards["SD"]["azahar_installs"], ["b.cia"])

    def test_keep_removes_nothing(self):
        self.cards["SD"]["azahar_installs"] = ["a.cia"]
        self.touch("a.cia")
        self.assertEqual(azahar.prune("SD", self.dir, [], False, keep=True), ["a.cia"])
        self.assertEqual(os.listdir(self.dir), ["a.cia"])
        self.assertEqual(self.cards["SD"]["azahar_installs"], ["a.cia"])

    def test_dry_run(self):
        self.cards["SD"]["azahar_installs"] = ["a.cia"]
        self.touch("a.cia")
        self.assertEqual(azahar.prune("SD", self.dir, ["b.cia"], True), ["a.cia"])
        self.assertEqual(os.listdir(self.dir), ["a.cia"])
        self.assertEqual(self.cards["SD"]["azahar_installs"], ["a.cia"])


if __name__ == "__main__":
    unittest.main()
