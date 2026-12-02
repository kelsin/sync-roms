import contextlib
import datetime
import io
import json
import os
import sys
import unittest
from argparse import Namespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
from sync_roms import inventory, runtime, s3, save_store  # noqa: E402

GCI = "GC/USA/Card A/8P-GFZE-f_zero.dat.gci"
T1 = datetime.datetime(2026, 12, 1, 15, 18)
T2 = datetime.datetime(2026, 12, 2, 9, 0, 5)


def quiet(fn, *args, **kw):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kw)


class SaveStoreTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)

    def entry(self, rel=GCI, data=b"save", name="a.bin", **extra):
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb") as f:
            f.write(data)
        return {"path": path, "emulator": "dolphin", "rel": rel, "kind": "save", **extra}

    def write(self, card="POCKETNOVA", now=T1, entries=None, game="F-Zero GX (USA)"):
        return quiet(save_store.write, "kelsin", "gc", game, card, "esde", entries or [self.entry()], now)

    def keys(self, prefix=""):
        return sorted(os.path.relpath(os.path.join(d, n), self.root).replace(os.sep, "/")
                      for d, _, ns in os.walk(os.path.join(self.root, prefix)) for n in ns)

    def test_write_layout(self):
        key = self.write()
        base = "saves/kelsin/gc/F-Zero GX (USA)/POCKETNOVA/"
        self.assertEqual(key, base)
        self.assertEqual(self.keys(), [base + "20261201-151800/dolphin/" + GCI, base + "stash.json"])
        data = self.read_json(base + "stash.json")
        self.assertEqual(data["stamp"], "20261201-151800")
        self.assertEqual(data["files"], [{"emulator": "dolphin", "rel": GCI, "kind": "save"}])

    def test_extra_keys_are_kept(self):
        self.write(entries=[self.entry(core="x", pickles_rel="GBA", ids=["a", "b"])])
        f = save_store.stashes("kelsin")[0]["files"][0]
        self.assertEqual((f["core"], f["pickles_rel"], f["ids"]), ("x", "GBA", ["a", "b"]))

    def test_restash_replaces_only_own_card(self):
        self.write("RGCUBE")
        self.write()
        self.write(now=T2)
        folders = {k.split("/")[5] for k in self.keys() if "/POCKETNOVA/" in k}
        self.assertEqual(folders, {"20261202-090005", "stash.json"})
        self.assertIn("saves/kelsin/gc/F-Zero GX (USA)/RGCUBE/20261201-151800/dolphin/" + GCI, self.keys())

    def test_failed_upload_keeps_old_stash(self):
        self.write(entries=[self.entry(data=b"old")])
        real = s3.put_file
        calls = []

        def flaky(key, path):
            calls.append(key)
            if len(calls) == 2:
                raise OSError("boom")
            return real(key, path)
        entries = [self.entry(data=b"n1", name="n1"), self.entry(rel="b", data=b"n2", name="n2")]
        with mock.patch.object(s3, "put_file", flaky), self.assertRaises(OSError):
            self.write(now=T2, entries=entries)
        (stash,) = save_store.stashes("kelsin")
        self.assertEqual(stash["stamp"], "20261201-151800")
        with open(os.path.join(save_store.fetch(stash), "dolphin", *GCI.split("/")), "rb") as f:
            self.assertEqual(f.read(), b"old")
        self.assertFalse([k for k in self.keys() if "20261202" in k])

    def test_failed_stash_json_write_keeps_a_valid_stash(self):
        self.write(entries=[self.entry(data=b"old")])
        rt = s3.put_text

        def landed_then_failed(key, text):
            rt(key, text)
            raise OSError("timeout")
        with mock.patch.object(s3, "put_text", landed_then_failed), self.assertRaises(OSError):
            self.write(now=T2)
        (stash,) = save_store.stashes("kelsin")
        self.assertEqual(stash["stamp"], "20261202-090005")
        self.assertTrue(os.path.isdir(save_store.fetch(stash)))

    def test_stash_json_written_last(self):
        order = []
        rf, rt = s3.put_file, s3.put_text
        with mock.patch.object(s3, "put_file", lambda k, p: (order.append(k), rf(k, p))[1]), \
                mock.patch.object(s3, "put_text", lambda k, t: (order.append(k), rt(k, t))[1]):
            self.write(entries=[self.entry(), self.entry(rel="x/y", name="b")])
        self.assertEqual(len(order), 3)
        self.assertTrue(order[-1].endswith("/stash.json"))

    def test_safe_name(self):
        self.assertEqual(save_store.safe_name("Who? What: A/B"), "Who_ What_ A_B")
        self.assertEqual(save_store.safe_name("x. ."), "x")
        self.assertEqual(save_store.safe_name("..."), "_")
        self.write(game="Who? What: A/B")
        (stash,) = save_store.stashes("kelsin")
        self.assertEqual(stash["game"], "Who? What: A/B")
        self.assertEqual(stash["key"], "saves/kelsin/gc/Who_ What_ A_B/POCKETNOVA/")

    def test_stashes_lists_other_machines(self):
        self.write()
        quiet(inventory.update, True)
        self.put("saves/kelsin/gc/Other/RGCUBE/stash.json", json.dumps(
            {"system": "gc", "game": "Other", "card": "RGCUBE", "stamp": "20261202-090005", "files": [
                {"emulator": "dolphin", "rel": "r", "kind": "save"}]}).encode())
        self.put("saves/kelsin/gc/Other/RGCUBE/20261202-090005/dolphin/r")
        self.assertEqual([s["card"] for s in save_store.stashes("kelsin")], ["POCKETNOVA", "RGCUBE"])

    def test_unmounted_storage_fails(self):
        with mock.patch.object(runtime, "ROOT", os.path.join(self.tmp.name, "gone")), \
                self.assertRaises(FileNotFoundError):
            save_store.stashes("kelsin")

    def test_invalid_stash_json_skipped(self):
        self.put("saves/kelsin/gc/A/B/stash.json", b"{nope")
        self.put("saves/kelsin/gc/C/D/stash.json", b'{"system": "gc"}')
        self.put("saves/kelsin/gc/E/F/stash.json", json.dumps(
            {"system": "gc", "game": "E", "card": "F", "stamp": "s", "files": [
                {"emulator": "dolphin", "rel": "missing", "kind": "save"}]}).encode())
        self.assertEqual(save_store.stashes("kelsin"), [])

    def test_unsafe_stash_json_is_invalid(self):
        good = {"system": "gba", "game": "Game", "card": "MU", "stamp": "20261201-151800",
                "files": [{"emulator": "pickles", "rel": "mGBA/GBA/Game.srm", "kind": "save", "core": "mGBA",
                           "pickles_rel": "GBA/Hacks"},
                          {"emulator": "dolphin", "rel": GCI, "kind": "save", "ids": ["GFZE"]}]}
        self.assertTrue(save_store._valid(good))
        file_changes = ({"rel": "../x"}, {"rel": "/x"}, {"rel": "a\\b"}, {"rel": "a//b"}, {"rel": 5},
                        {"core": "../c"}, {"core": "a/b"}, {"core": 5}, {"pickles_rel": "../x"}, {"pickles_rel": "/x"},
                        {"emulator": "../../x"}, {"emulator": "nope"}, {"kind": None})
        for change in file_changes:
            with self.subTest(change=change):
                bad = dict(good, files=[dict(good["files"][0], **change), good["files"][1]])
                self.assertFalse(save_store._valid(bad))
        for change in ({"stamp": "../../.."}, {"stamp": "s"}, {"stamp": "20261201-151800/.."}, {"game": ".."}):
            with self.subTest(change=change):
                self.assertFalse(save_store._valid(dict(good, **change)))
        self.assertFalse(save_store._valid(dict(good, files=[dict(good["files"][0], core=None)])))  # Pickles: a core
        self.assertTrue(save_store._valid(dict(good, game="..", files=[good["files"][1]])))  # only Pickles uses game

    def test_stashes_drops_an_unsafe_stash_json(self):
        quiet(save_store.write, "kelsin", "gba", "G", "C", "esde",
              [self.entry(rel="G.srm") | {"emulator": "retroarch", "core": "gpSP"}], T1)
        key = "saves/kelsin/gba/G/C/stash.json"
        meta = self.read_json(key)
        self.put(key, json.dumps(dict(meta, files=[dict(meta["files"][0], core="../../x")])).encode())
        self.assertEqual(save_store.stashes("kelsin"), [])

    def test_fetch_never_writes_outside_its_folder(self):
        self.write()
        (stash,) = save_store.stashes("kelsin")
        bad = dict(stash, files=[dict(stash["files"][0], rel="../../../../escaped.gci")])
        with self.assertRaises(ValueError):
            save_store.fetch(bad)
        found = [n for _, _, ns in os.walk(self.tmp.name) for n in ns if n == "escaped.gci"]
        self.assertEqual(found, [])

    def test_move_refuses_emulator_stash(self):
        self.write()
        (stash,) = save_store.stashes("kelsin")
        with self.assertRaises(ValueError):
            save_store.move(stash, "ngc")

    def test_move_retroarch_stash(self):
        quiet(save_store.write, "kelsin", "gba", "G", "C", "esde",
              [self.entry(rel="G.srm") | {"emulator": "retroarch"}], T1)
        (stash,) = save_store.stashes("kelsin")
        new = quiet(save_store.move, stash, "gb")
        self.assertEqual(new, "saves/kelsin/gb/G/C/")
        self.assertEqual(self.keys(), [new + "20261201-151800/retroarch/G.srm", new + "stash.json"])
        self.assertEqual(save_store.stashes("kelsin")[0]["system"], "gb")

    def test_move_refuses_a_taken_destination(self):
        for system in ("gba", "gb"):
            quiet(save_store.write, "kelsin", system, "G", "C", "esde",
                  [self.entry(rel="G.srm") | {"emulator": "retroarch"}], T1)
        stash = next(s for s in save_store.stashes("kelsin") if s["system"] == "gba")
        with self.assertRaises(ValueError):
            quiet(save_store.move, stash, "gb")

    def test_broken_lists_folders_without_a_valid_stash_json(self):
        self.write()
        self.put("saves/kelsin/gc/A/B/stash.json", b"{nope")
        self.put("saves/kelsin/gc/C/D/x/y.gci")  # no stash.json: a move cut short
        self.put("saves/kelsin/gc/E/F/stash.json", json.dumps(
            {"system": "gc", "game": "E", "card": "F", "stamp": "20261201-151800", "files": [
                {"emulator": "dolphin", "rel": "missing", "kind": "save"}]}).encode())
        self.assertEqual(save_store.broken("kelsin"), [
            {"key": "saves/kelsin/gc/A/B/", "files": ["saves/kelsin/gc/A/B/stash.json"]},
            {"key": "saves/kelsin/gc/C/D/", "files": ["saves/kelsin/gc/C/D/x/y.gci"]},
            {"key": "saves/kelsin/gc/E/F/", "files": ["saves/kelsin/gc/E/F/stash.json"]}])
        self.assertEqual([s["key"] for s in save_store.stashes("kelsin")], ["saves/kelsin/gc/F-Zero GX (USA)/POCKETNOVA/"])

    def test_stash_json_key_must_stay_in_its_folder(self):
        key = "saves/kelsin/../../../stash.json"  # a bucket can hold it; a folder can't
        meta = {"system": "gc", "game": "G", "card": "C", "stamp": "20261201-151800",
                "files": [{"emulator": "dolphin", "rel": "r", "kind": "save"}]}
        listing = {key: 1, "saves/kelsin/../../../20261201-151800/dolphin/r": 1}
        with mock.patch.object(inventory, "files", return_value=listing), \
                mock.patch.object(inventory, "relist"), \
                mock.patch.object(s3, "get_bytes", return_value=json.dumps(meta).encode()) as get:
            self.assertEqual(save_store.stashes("kelsin"), [])
            self.assertEqual([b["key"] for b in save_store.broken("kelsin")], ["saves/kelsin/../../../"])
        get.assert_not_called()

    def test_scan_gives_stashes_and_broken_in_one_read(self):
        self.write()
        self.put("saves/kelsin/gc/A/B/stash.json", b"{nope")
        real = s3.get_bytes
        with mock.patch.object(s3, "get_bytes", side_effect=real) as get:
            good, bad = save_store.scan("kelsin")
        self.assertEqual(get.call_count, 2)
        self.assertEqual([s["key"] for s in good], ["saves/kelsin/gc/F-Zero GX (USA)/POCKETNOVA/"])
        self.assertEqual([b["key"] for b in bad], ["saves/kelsin/gc/A/B/"])

    def test_unreadable_stash_json_is_broken_and_warned(self):
        self.write("RGCUBE")
        self.write()
        real = s3.get_bytes

        def flaky(key):
            if "/RGCUBE/" in key:
                raise OSError("read error")
            return real(key)
        with mock.patch.object(s3, "get_bytes", flaky), mock.patch.object(save_store.ui, "warn") as warn:
            good, bad = save_store.scan("kelsin")
        self.assertEqual([s["card"] for s in good], ["POCKETNOVA"])
        self.assertEqual([b["key"] for b in bad], ["saves/kelsin/gc/F-Zero GX (USA)/RGCUBE/"])
        warn.assert_called_once()
        self.assertIn("saves/kelsin/gc/F-Zero GX (USA)/RGCUBE/", warn.call_args[0][0])

    def test_read_error_with_storage_gone_fails_the_listing(self):
        self.write()
        dropped = []

        def check():
            if dropped:
                raise FileNotFoundError("storage is missing")

        def read(key):
            dropped.append(key)
            raise OSError("share dropped")
        with mock.patch.object(s3, "check_root", check), mock.patch.object(s3, "get_bytes", read), \
                mock.patch.object(save_store.ui, "warn") as warn, self.assertRaises(FileNotFoundError):
            save_store.scan("kelsin")
        warn.assert_not_called()

    def test_rom_kept_only_under_its_system(self):
        self.write()
        key = "saves/kelsin/gc/F-Zero GX (USA)/POCKETNOVA/stash.json"
        meta = self.read_json(key)
        for rom, kept in (("gc/F-Zero GX (USA).rvz", True), ("gc/Sub/A.iso", True), ("mame/sf2.zip", False),
                          ("gc/../mame/sf2.zip", False), ("gc/", False), ("gc", False), (5, False)):
            with self.subTest(rom=rom):
                self.put(key, json.dumps(dict(meta, rom=rom)).encode())
                (stash,) = save_store.stashes("kelsin")
                self.assertEqual(stash.get("rom"), rom if kept else None)

    def test_stray_files_above_card_folders_are_broken(self):
        self.write()
        self.put("saves/kelsin/notes.txt")
        self.put("saves/kelsin/gc/stray.bin")
        self.put("saves/kelsin/gc/F-Zero GX (USA)/loose.gci")
        self.assertEqual(save_store.broken("kelsin"), [
            {"key": "saves/kelsin/", "files": ["saves/kelsin/notes.txt"], "stray": True},
            {"key": "saves/kelsin/gc/", "files": ["saves/kelsin/gc/stray.bin"], "stray": True},
            {"key": "saves/kelsin/gc/F-Zero GX (USA)/", "files": ["saves/kelsin/gc/F-Zero GX (USA)/loose.gci"],
             "stray": True}])
        self.assertEqual(len(save_store.stashes("kelsin")), 1)

    def test_deleting_stray_files_keeps_the_stashes_beside_them(self):
        self.write()
        self.put("saves/kelsin/gc/stray.bin")
        (stray,) = save_store.broken("kelsin")
        quiet(save_store.delete, stray)
        self.assertNotIn("saves/kelsin/gc/stray.bin", self.keys())
        self.assertEqual(len(save_store.stashes("kelsin")), 1)

    def test_stash_json_system_must_match_its_folder(self):
        self.write()
        key = "saves/kelsin/gc/F-Zero GX (USA)/POCKETNOVA/stash.json"
        meta = self.read_json(key)
        for system in ("gba", "../gc", ""):
            with self.subTest(system=system):
                self.put(key, json.dumps(dict(meta, system=system)).encode())
                self.assertEqual(save_store.stashes("kelsin"), [])
                self.assertEqual([b["key"] for b in save_store.broken("kelsin")],
                                 ["saves/kelsin/gc/F-Zero GX (USA)/POCKETNOVA/"])
        self.assertFalse(save_store._valid(dict(meta, system="a/b")))

    def test_fetch_never_writes_outside_the_cache(self):
        stash = {"key": "saves/kelsin/../../../", "stamp": "20261201-151800",
                 "files": [{"emulator": "dolphin", "rel": "r", "kind": "save"}]}
        with mock.patch.object(s3, "download") as download, self.assertRaises(ValueError):
            save_store.fetch(stash)
        download.assert_not_called()

    def test_restash_in_the_same_second_gets_a_new_stamp(self):
        self.write(entries=[self.entry(data=b"one")])
        uploads = []
        real = s3.put_file
        with mock.patch.object(s3, "put_file", lambda k, p: (uploads.append(k), real(k, p))[1]):
            self.write(entries=[self.entry(data=b"two")])
        (stash,) = save_store.stashes("kelsin")
        self.assertEqual(stash["stamp"], "20261201-151801")
        self.assertTrue(save_store._valid(stash))
        self.assertTrue(uploads and all("/20261201-151801/" in k for k in uploads))
        self.assertEqual([k.split("/")[5] for k in self.keys()], ["20261201-151801", "stash.json"])
        with open(os.path.join(save_store.fetch(stash), "dolphin", *GCI.split("/")), "rb") as f:
            self.assertEqual(f.read(), b"two")

    def retroarch(self, system="gba", files=("G.srm",)):
        quiet(save_store.write, "kelsin", system, "G", "C", "esde",
              [self.entry(rel=rel, name=rel) | {"emulator": "retroarch"} for rel in files], T1)
        return next(s for s in save_store.stashes("kelsin") if s["system"] == system)

    def test_failed_move_removes_its_partial_copy(self):
        stash = self.retroarch(files=("G.srm", "G.state"))
        before = self.keys()
        real = s3.put_file
        calls = []

        def flaky(key, path):
            calls.append(key)
            if len(calls) == 2:
                raise OSError("boom")
            return real(key, path)
        with mock.patch.object(s3, "put_file", flaky), self.assertRaises(OSError):
            quiet(save_store.move, stash, "gb")
        self.assertEqual(self.keys(), before)
        self.assertEqual(save_store.broken("kelsin"), [])
        self.assertEqual(quiet(save_store.move, stash, "gb"), "saves/kelsin/gb/G/C/")  # nothing left in the way

    def test_failed_move_cleanup_warns(self):
        stash = self.retroarch()
        with mock.patch.object(s3, "put_file", side_effect=OSError("boom")), \
                mock.patch.object(s3, "delete_keys", return_value=[{"Key": "k", "Message": "denied"}]), \
                mock.patch.object(save_store.ui, "warn") as warn, self.assertRaises(OSError):
            quiet(save_store.move, stash, "gb")
        warn.assert_called_once_with("couldn't delete k: denied")

    def test_move_warns_when_old_files_stay(self):
        stash = self.retroarch()
        real = s3.delete_keys
        with mock.patch.object(s3, "delete_keys", lambda keys: real(keys[1:]) + [{"Key": keys[0], "Message": "denied"}]), \
                mock.patch.object(save_store.ui, "warn") as warn:
            quiet(save_store.move, stash, "gb")
        warn.assert_called_once_with("couldn't delete saves/kelsin/gba/G/C/20261201-151800/retroarch/G.srm: denied")

    def test_delete_removes_card_folder(self):
        self.write("RGCUBE")
        self.write()
        stash = next(s for s in save_store.stashes("kelsin") if s["card"] == "POCKETNOVA")
        quiet(save_store.delete, stash)
        self.assertTrue(self.keys() and all("/RGCUBE/" in k for k in self.keys()))

    def test_fetch_redownloads_changed_files(self):
        self.write()
        (stash,) = save_store.stashes("kelsin")
        path = os.path.join(save_store.fetch(stash), "dolphin", *GCI.split("/"))
        self.put(f"{stash['key']}{stash['stamp']}/dolphin/{GCI}", b"changed!")
        save_store.fetch(stash)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"changed!")

    def test_user_invalid_exits_2(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as c:
            save_store.user(Namespace(user="Bad Name"))
        self.assertEqual(c.exception.code, 2)
        self.assertEqual(save_store.user(Namespace(user="kel")), "kel")


if __name__ == "__main__":
    unittest.main()
