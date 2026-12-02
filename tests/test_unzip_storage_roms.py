import helpers  # noqa: F401  (isolate first)
import contextlib
import io
import os
import struct
import zipfile
from unittest import mock

from sync_roms import inventory, upload, usersettings

unzip = helpers.load_script(os.path.join(os.path.dirname(__file__), "..", "tools", "unzip_storage_roms.py"))

GAME_A = 0x0004000000197100
GAME_B = 0x000400000ABCD000


def ncsd(tid):
    h = bytearray(0x400)
    h[0x100:0x104] = b"NCSD"
    struct.pack_into("<Q", h, 0x108, tid)
    return bytes(h)


def ncch(tid):
    h = bytearray(0x300)
    h[0x100:0x104] = b"NCCH"
    struct.pack_into("<Q", h, 0x118, tid)
    return bytes(h) + b"code"


def cia(tid, content, ctype=0):
    """A CIA whose TMD (signature type 0x10004) lists one content chunk holding content, sections 64-byte aligned."""
    tmd = bytearray(4 + 0x13C + 0xC4 + 0x900 + 0x30)
    struct.pack_into(">I", tmd, 0, 0x10004)
    struct.pack_into(">Q", tmd, 4 + 0x13C + 0x4C, tid)
    struct.pack_into(">IHHQ", tmd, 4 + 0x13C + 0xC4 + 0x900, 0, 0, ctype, len(content))
    head = bytearray(0x20)
    struct.pack_into("<IIII", head, 0, 0x2020, 0, 0xA00, 0x350)
    struct.pack_into("<I", head, 0x10, len(tmd))
    pad = lambda b: bytes(b).ljust((len(b) + 63) & ~63, b"\0")  # noqa: E731
    return pad(head.ljust(0x2020, b"\0")) + pad(bytes(0xA00)) + pad(bytes(0x350)) + pad(tmd) + content + b"manual"


UPDATE = cia(0x0004000E00197100, b"update content")
GAME_B_CIA = cia(GAME_B, ncch(GAME_B))


class Split(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.enterContext(mock.patch.object(usersettings, "apply_settings"))
        self.moves = self.enterContext(mock.patch.object(upload, "move_references"))
        self.zip("3ds/Game A.zip", {"Game A.3ds": ncsd(GAME_A), "Game A Update.cia": UPDATE})
        self.zip("3ds/Game B.zip", {"Game B.cia": GAME_B_CIA, "fti/x/tables.bin": b"tables"})
        self.zip("3ds/Two.zip", {"One.3ds": ncsd(GAME_A), "Two.3ds": ncsd(GAME_B)})
        self.zip("3ds/Solo.zip", {"Solo.3ds": ncsd(GAME_A)})

    def zip(self, key, files):
        path = self.put(key, b"")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(name, data)

    def read(self, key):
        with open(os.path.join(self.root, key), "rb") as f:
            return f.read()

    def exists(self, key):
        return os.path.exists(os.path.join(self.root, key))

    def main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = unzip.main(["3ds", *args])
        inventory.reset()
        return code, out.getvalue()

    def test_plan_classifies_members(self):
        todo, skipped, splits = unzip.plan("3ds")
        self.assertEqual([t[2] for t in todo], ["Solo.3ds"])
        self.assertEqual([name for name, _ in skipped], ["Two.zip"])
        self.assertIn("2 games", skipped[0][1])
        parts = {name: (game, [(m, k, cut is not None) for m, k, _, cut, _ in p]) for name, game, p in splits}
        self.assertEqual(parts["Game A.zip"], ("Game A.3ds", [
            ("Game A.3ds", "3ds/Game A.3ds", False),
            ("Game A Update.cia", "os/3ds/install/Game A Update.cia", False)]))
        self.assertEqual(parts["Game B.zip"], ("Game B.cxi", [
            ("Game B.cia", "3ds/Game B.cxi", True),
            ("fti/x/tables.bin", "os/3ds/sd/000400000ABCD000/fti/x/tables.bin", False)]))

    def test_write_splits_and_moves_references(self):
        code, out = self.main("--write")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("3ds/Game A.3ds"), ncsd(GAME_A))
        self.assertEqual(self.read("os/3ds/install/Game A Update.cia"), UPDATE)
        cxi = self.read("3ds/Game B.cxi")
        self.assertEqual(cxi, ncch(GAME_B))  # exactly content 0, no CIA header or trailing data
        self.assertEqual(cxi[0x100:0x104], b"NCCH")
        self.assertEqual(self.read("os/3ds/sd/000400000ABCD000/fti/x/tables.bin"), b"tables")
        self.assertEqual(self.read("3ds/Solo.3ds"), ncsd(GAME_A))
        for name in ("Game A.zip", "Game B.zip", "Solo.zip"):
            self.assertFalse(self.exists(f"3ds/{name}"), name)
        self.assertTrue(self.exists("3ds/Two.zip"))
        calls = [c.args for c in self.moves.call_args_list]
        self.assertIn(("3ds", [("Game A.zip", "Game A.3ds")]), calls)
        self.assertIn(("3ds", [("Game B.zip", "Game B.cxi")]), calls)
        self.assertIn(("3ds", [("Solo.zip", "Solo.3ds")]), calls)

    def test_dry_run_lists_splits_and_writes_nothing(self):
        code, out = self.main()
        self.assertEqual(code, 0)
        self.assertIn("Game B.cia → 3ds/Game B.cxi", out)
        self.assertIn("fti/x/tables.bin → os/3ds/sd/000400000ABCD000/fti/x/tables.bin", out)
        self.assertIn("Game A Update.cia → os/3ds/install/Game A Update.cia", out)
        self.assertIn("leave Two.zip", out)
        self.assertFalse(self.exists("3ds/Game B.cxi"))
        self.assertFalse(self.exists("os"))
        self.moves.assert_not_called()

    def test_rerun_keeps_targets_at_the_right_size(self):
        self.put("3ds/Game B.cxi", b"y" * len(ncch(GAME_B)))  # out from an earlier run
        code, out = self.main("--write")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read("3ds/Game B.cxi"), b"y" * len(ncch(GAME_B)))
        self.assertIn("already out: 3ds/Game B.cxi", out)
        self.assertTrue(self.exists("os/3ds/sd/000400000ABCD000/fti/x/tables.bin"))
        self.assertFalse(self.exists("3ds/Game B.zip"))

    def test_target_at_another_size_leaves_the_zip(self):
        self.put("os/3ds/install/Game A Update.cia", b"short")
        _, skipped, splits = unzip.plan("3ds")
        self.assertIn(("Game A.zip", "os/3ds/install/Game A Update.cia is already there at another size"), skipped)
        self.assertNotIn("Game A.zip", [s[0] for s in splits])

    def test_failed_extra_moves_references_but_keeps_the_zip(self):
        real = unzip.write_part

        def write_part(bucket, name, member, key, at=None):
            if key.startswith("os/3ds/sd/"):
                raise OSError("disk full")
            return real(bucket, name, member, key, at)
        with mock.patch.object(unzip, "write_part", write_part):
            code, out = self.main("--write")
        self.assertEqual(code, 1)
        self.assertTrue(self.exists("3ds/Game B.cxi"))
        self.assertTrue(self.exists("3ds/Game B.zip"))
        self.assertIn(("3ds", [("Game B.zip", "Game B.cxi")]), [c.args for c in self.moves.call_args_list])

    def test_refuses_encrypted_or_non_ncch_content(self):
        self.zip("3ds/Enc.zip", {"Enc.cia": cia(GAME_B, ncch(GAME_B), ctype=0x0001), "a.bin": b"a"})
        self.zip("3ds/Raw.zip", {"Raw.cia": cia(GAME_B, bytes(0x300)), "a.bin": b"a"})
        _, skipped, _ = unzip.plan("3ds")
        self.assertIn(("Enc.zip", "Enc.cia's content 0 is encrypted"), skipped)
        self.assertIn(("Raw.zip", "Raw.cia's content 0 isn't an NCCH"), skipped)

    def test_no_game_is_left(self):
        self.zip("3ds/Extras.zip", {"Game A Update.cia": UPDATE, "notes.txt": b"n"})
        _, skipped, _ = unzip.plan("3ds")
        self.assertIn("Extras.zip", [name for name, _ in skipped])

    def test_duplicate_target_inside_a_zip_is_left(self):
        self.zip("3ds/Dup.zip", {"Dup.3ds": ncsd(GAME_B), "a/Update.cia": UPDATE, "b/Update.cia": UPDATE})
        _, skipped, splits = unzip.plan("3ds")
        self.assertIn(("Dup.zip", "os/3ds/install/Update.cia is also the target of another file"), skipped)
        self.assertNotIn("Dup.zip", [s[0] for s in splits])

    def test_duplicate_target_across_zips_leaves_the_later_one(self):
        self.zip("3ds/X1.zip", {"X1.3ds": ncsd(GAME_B), "Update.cia": UPDATE})
        self.zip("3ds/X2.zip", {"X2.3ds": ncsd(GAME_B), "update.CIA": UPDATE})  # differs only in case
        _, skipped, splits = unzip.plan("3ds")
        self.assertIn("X1.zip", [s[0] for s in splits])
        self.assertIn(("X2.zip", "os/3ds/install/update.CIA is also the target of another file"), skipped)

    def test_single_rom_target_claimed_by_a_split_is_left(self):
        self.zip("3ds/Aa.zip", {"SOLO.3ds": ncsd(GAME_B), "x.bin": b"x"})  # sorts before Solo.zip, claims 3ds/SOLO.3ds
        todo, skipped, splits = unzip.plan("3ds")
        self.assertIn("Aa.zip", [s[0] for s in splits])
        self.assertIn(("Solo.zip", "3ds/Solo.3ds is also the target of another file"), skipped)
        self.assertNotIn("Solo.3ds", [t[2] for t in todo])
