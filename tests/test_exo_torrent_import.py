import argparse
import contextlib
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
from sync_roms import (dosbox_conf, exo_download, exo_tags, exo_torrent_import, ignore, inventory, names,  # noqa: E402
                       scrape_state, scummvm_detect, scummvm_games, tags, ui, upload, usersettings)
from test_exo_torrent import torrent  # noqa: E402

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "fake-aria2c")
CONF = "[autoexec]\r\nmount c .\\eXoWin3x\\{0}\\\r\nc:\r\ncall run\r\n"


def zip_bytes(members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return buf.getvalue()


def win3x_metadata(*games):
    """!Win3Xmetadata.zip with a config for each (short folder, title) game."""
    members = {}
    for short, title in games:
        members[f"eXo/eXoWin3x/!win3x/{short}/{title}.bat"] = ""
        members[f"eXo/eXoWin3x/!win3x/{short}/dosbox.conf"] = CONF.format(short)
    return zip_bytes(members)


def snapshot(root):
    return sorted((os.path.relpath(os.path.join(d, f), root), os.stat(os.path.join(d, f)).st_mtime_ns)
                  for d, _, fs in os.walk(root) for f in fs)


class TorrentImportTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        # back to isolate's empty ignore list, tags and scraped names, after (cleanups run last first) the resets below
        self.addCleanup(setattr, names, "_scraped", names._scraped)
        self.addCleanup(tags._set, tags._empty())
        self.addCleanup(setattr, ignore, "_keys", frozenset())
        for module in (inventory, ignore, tags, scrape_state):
            module.reset()
            self.addCleanup(module.reset)
        self.src = os.path.join(self.tmp.name, "src")
        self.enterContext(mock.patch("sync_roms.external.find_tool", side_effect=lambda t: FAKE if t == "aria2c" else None))
        self.enterContext(mock.patch.dict(os.environ, {"FAKE_ARIA2C_SOURCE": self.src}))
        self.enterContext(mock.patch.object(ui, "has_terminal", return_value=False))
        self.enterContext(mock.patch.object(usersettings, "apply_settings"))
        self.scrape = self.enterContext(mock.patch.object(upload, "scrape_uploaded"))
        self.tags_run = self.enterContext(mock.patch.object(exo_tags, "run"))
        self.stem = "eXoWin3x"

    def pack(self, name, files, stem="eXoWin3x"):
        """Lay the files ({rel: bytes}, in torrent order) out as the torrent's source and store its torrent."""
        self.stem = stem
        for rel, data in files.items():
            helpers.touch(os.path.join(self.src, *rel.split("/")), data)
        self.put(f"os/exo/{stem}.torrent", torrent(name, [(rel, len(data)) for rel, data in files.items()]))
        self.files = files

    def win3x(self, **extra):
        self.pack("eXoWin3x", {"eXo/eXoWin3x/A (1993).zip": zip_bytes({"a/GAME.EXE": b"A" * 50}),
                               "Content/!Win3Xmetadata.zip": win3x_metadata(("a", "A (1993)")),
                               "Content/Manual.pdf": b"manual", "Setup eXoWin3x.bat": b"x", **extra})

    def run_import(self, yes=True, dry_run=False):
        inventory.reset()
        ignore.reset()
        out, err = io.StringIO(), io.StringIO()
        args = argparse.Namespace(torrent=self.stem, dry_run=dry_run, yes=yes)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.object(ui, "ASSUME_YES", yes):
            try:
                code = exo_torrent_import.import_command(args)
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def stored(self, key):
        with open(os.path.join(self.root, key), "rb") as f:
            return f.read()

    def manifest(self):
        return self.read_json(f"os/exo/{self.stem}/manifest.json")

    def staging_empty(self):
        staging = exo_download.staging(self.stem)
        return not os.path.exists(staging) or not os.listdir(staging)

    def test_imports_gaps_into_storage(self):
        self.win3x()
        code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.stored("windows3x/A (1993).zip"), self.files["eXo/eXoWin3x/A (1993).zip"])
        self.assertTrue(os.path.exists(os.path.join(self.root, dosbox_conf.conf_key("windows3x/A (1993).zip"))))
        self.assertEqual(self.stored("os/exo/eXoWin3x/Content/Manual.pdf"), b"manual")
        self.assertTrue(os.path.exists(os.path.join(self.root, "os/exo/eXoWin3x/Content/!Win3Xmetadata.zip")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "os/exo/eXoWin3x/Setup eXoWin3x.bat")))
        sizes = {rel: len(data) for rel, data in self.files.items()}
        self.assertEqual(self.manifest(), {
            "files": {"Content/!Win3Xmetadata.zip": sizes["Content/!Win3Xmetadata.zip"], "Content/Manual.pdf": 6},
            "games": {"eXo/eXoWin3x/A (1993).zip": sizes["eXo/eXoWin3x/A (1993).zip"]}})
        self.assertTrue(self.staging_empty())
        self.scrape.assert_called_once_with("windows3x")
        self.tags_run.assert_not_called()  # eXo tags reads eXoDOS and eXoScummVM only

    def test_rerun_is_noop(self):
        self.win3x()
        self.assertEqual(self.run_import()[0], 0)
        before = snapshot(self.root)
        with mock.patch.object(exo_download, "fetch", side_effect=AssertionError("downloaded")), \
                mock.patch.object(ui, "confirm", side_effect=AssertionError("asked")):
            code, out, _ = self.run_import()
        self.assertEqual(code, 0)
        self.assertIn("Nothing to do ✨", out)
        self.assertEqual(snapshot(self.root), before)

    def test_rerun_is_noop_for_scummvm_zips_without_an_entry(self):
        self.pack("eXoScummVM", {"eXo/util/utilSVM.zip": zip_bytes({"scummvm.txt": "C (IF);c;scummvm.exe\n"}),
                                 "eXo/eXoScummVM/C (IF).zip": zip_bytes({"C (IF)/C (IF)/c.z5": b"c"})}, stem="eXoScummVM")
        self.enterContext(mock.patch.object(scummvm_detect, "binary", return_value="scummvm"))
        self.enterContext(mock.patch.object(scummvm_detect, "detect", return_value=[]))
        self.enterContext(mock.patch.object(scummvm_detect, "choose", return_value=(None, "none")))
        self.assertEqual(self.run_import()[0], 0)
        self.assertTrue(os.path.exists(os.path.join(self.root, "scummvm/C (IF).zip")))
        self.assertEqual(scummvm_games.load(), {})
        self.tags_run.assert_called_once()
        before = snapshot(self.root)
        with mock.patch.object(exo_download, "fetch", side_effect=AssertionError("downloaded")):
            code, out, _ = self.run_import()
        self.assertEqual(code, 0)
        self.assertIn("Nothing to do ✨", out)
        self.assertEqual(snapshot(self.root), before)

    def test_manifest_written_per_batch(self):
        self.win3x()
        real, calls = exo_download.fetch, []

        def fetch(*args):
            calls.append(args[1])
            if len(calls) == 2:
                raise RuntimeError("aria2c failed")
            return real(*args)
        room = max(len(data) for data in self.files.values())
        with mock.patch.object(exo_download, "free_space", return_value=exo_download.MARGIN + room), \
                mock.patch.object(exo_download, "fetch", side_effect=fetch):
            code, _, err = self.run_import()
        self.assertEqual(code, 1)
        self.assertIn("aria2c failed", err)
        self.assertEqual([f[1] for f in calls[0]], ["Content/!Win3Xmetadata.zip"])  # the metadata zip leads
        self.assertEqual(self.manifest(), {"files": {"Content/!Win3Xmetadata.zip": len(self.files["Content/!Win3Xmetadata.zip"])},
                                           "games": {}})
        self.assertFalse(os.path.exists(os.path.join(self.root, "windows3x")))
        self.assertTrue(self.staging_empty())

    def stale(self):
        """Storage after an earlier torrent: Foo (1990) (with its config and a tag) and Gone (1990), in the manifest."""
        for name in ("Foo (1990).zip", "Gone (1990).zip"):
            self.put(f"windows3x/{name}", b"old")
        self.put(dosbox_conf.conf_key("windows3x/Foo (1990).zip"), b"[cpu]\r\n")
        self.put("os/exo/eXoWin3x/manifest.json", json.dumps({"files": {}, "games": {
            "eXo/eXoWin3x/Foo (1990).zip": 3, "eXo/eXoWin3x/Gone (1990).zip": 3}}).encode())
        helpers.storage_tags(self, {"tags": {"a": {"name": "A", "emoji": "🅰️"}},
                                    "games": {"windows3x/Foo (1990).zip": {"tags": ["a"]},
                                              "windows3x/Gone (1990).zip": {"tags": ["a"]}},
                                    "declined": {}}, self.root)
        self.pack("eXoWin3x", {"eXo/eXoWin3x/Foo (1991).zip": zip_bytes({"foo/FOO.EXE": b"F" * 40}),
                               "Content/!Win3Xmetadata.zip": win3x_metadata(("foo", "Foo (1991)"))})

    def test_deletes_dropped_and_carries_rename(self):
        self.stale()
        code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        for key in ("windows3x/Foo (1990).zip", dosbox_conf.conf_key("windows3x/Foo (1990).zip"), "windows3x/Gone (1990).zip"):
            self.assertFalse(os.path.exists(os.path.join(self.root, key)), key)
        self.assertTrue(os.path.exists(os.path.join(self.root, "windows3x/Foo (1991).zip")))
        self.assertTrue(os.path.exists(os.path.join(self.root, dosbox_conf.conf_key("windows3x/Foo (1991).zip"))))
        tags.reset()
        self.assertEqual(tags.load()["games"], {"windows3x/Foo (1991).zip": {"tags": ["a"]}})
        self.assertEqual(self.manifest()["games"], {"eXo/eXoWin3x/Foo (1991).zip": len(self.files["eXo/eXoWin3x/Foo (1991).zip"])})
        self.assertIn("Foo (1990).zip", out)

    def test_no_deletions_after_failure(self):
        self.stale()
        with mock.patch.object(upload, "run_uploads", side_effect=lambda jobs, quiet=False: len(jobs)):
            code, out, _ = self.run_import()
        self.assertEqual(code, 1)
        self.assertIn("Nothing deleted", out)
        for key in ("windows3x/Foo (1990).zip", dosbox_conf.conf_key("windows3x/Foo (1990).zip"), "windows3x/Gone (1990).zip"):
            self.assertTrue(os.path.exists(os.path.join(self.root, key)), key)
        tags.reset()
        self.assertIn("windows3x/Gone (1990).zip", tags.load()["games"])

    def test_case_only_rename_keeps_the_game(self):
        self.put("windows3x/foo (1990).zip", b"old")
        self.put("os/exo/eXoWin3x/manifest.json", json.dumps({"files": {}, "games": {"eXo/eXoWin3x/foo (1990).zip": 3}}).encode())
        self.pack("eXoWin3x", {"eXo/eXoWin3x/Foo (1990).zip": zip_bytes({"foo/FOO.EXE": b"F" * 40}),
                               "Content/!Win3Xmetadata.zip": win3x_metadata(("foo", "Foo (1990)"))})
        code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("Deleting", out)
        held = os.listdir(os.path.join(self.root, "windows3x"))
        self.assertEqual(len(held), 1)
        self.assertEqual(held[0].casefold(), "foo (1990).zip")
        self.assertEqual(self.stored("windows3x/" + held[0]), self.files["eXo/eXoWin3x/Foo (1990).zip"])
        self.assertEqual(self.manifest()["games"], {"eXo/eXoWin3x/Foo (1990).zip": len(self.files["eXo/eXoWin3x/Foo (1990).zip"])})
        with mock.patch.object(exo_download, "fetch", side_effect=AssertionError("downloaded")):
            code, out, _ = self.run_import()
        self.assertEqual(code, 0)
        self.assertIn("Nothing to do ✨", out)

    def test_ignored_game_renamed_stays_ignored_and_the_old_file_goes(self):
        self.put("windows3x/Old (1990).zip", b"old")
        self.put("ignored.json", json.dumps({"windows3x": ["Old (1990).zip"]}).encode())
        self.put("os/exo/eXoWin3x/manifest.json", json.dumps({"files": {}, "games": {"eXo/eXoWin3x/Old (1990).zip": 3}}).encode())
        self.pack("eXoWin3x", {"eXo/eXoWin3x/Old (1991).zip": zip_bytes({"old/OLD.EXE": b"O" * 40}),
                               "Content/!Win3Xmetadata.zip": win3x_metadata(("old", "Old (1991)"))})
        fetched = []
        real = exo_download.fetch
        with mock.patch.object(exo_download, "fetch", side_effect=lambda *a: fetched.extend(f[1] for f in a[1]) or real(*a)):
            code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(fetched, ["Content/!Win3Xmetadata.zip"])  # the renamed zip is ignored: not downloaded
        self.assertEqual(os.listdir(os.path.join(self.root, "windows3x")), [])  # the old file is deleted
        self.assertFalse(os.path.exists(os.path.join(self.root, dosbox_conf.conf_key("windows3x/Old (1991).zip"))))
        self.assertEqual(self.read_json("ignored.json"), {"windows3x": ["Old (1991).zip"]})
        self.assertEqual(self.manifest()["games"], {})
        self.assertEqual(self.run_import()[0], 0)

    def test_ignored_game_in_the_torrent_stays_in_the_manifest(self):
        self.win3x(**{"eXo/eXoWin3x/Ign (1990).zip": b"ignored zip"})
        self.put("windows3x/Ign (1990).zip", b"ignored zip")
        self.put("ignored.json", json.dumps({"windows3x": ["Ign (1990).zip"]}).encode())
        code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        self.assertIn("eXo/eXoWin3x/Ign (1990).zip", self.manifest()["games"])
        self.assertFalse(os.path.exists(os.path.join(self.root, dosbox_conf.conf_key("windows3x/Ign (1990).zip"))))

    def test_scummvm_rename_to_a_bad_zip_keeps_the_old_game(self):
        for name in ("Foo (1990).zip", "Gone (1990).zip"):
            self.put(f"scummvm/{name}", b"old")
        self.put("os/exo/eXoScummVM/manifest.json", json.dumps({"files": {}, "games": {
            "eXo/eXoScummVM/Foo (1990).zip": 3, "eXo/eXoScummVM/Gone (1990).zip": 3}}).encode())
        helpers.storage_tags(self, {"tags": {"a": {"name": "A", "emoji": "🅰️"}},
                                    "games": {"scummvm/Foo (1990).zip": {"tags": ["a"]}}, "declined": {}}, self.root)
        self.pack("eXoScummVM", {"eXo/util/utilSVM.zip": zip_bytes({"scummvm.txt": ""}),
                                 "eXo/eXoScummVM/Foo (1991).zip": b"not a zip"}, stem="eXoScummVM")
        self.enterContext(mock.patch.object(scummvm_detect, "binary", return_value="scummvm"))
        code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        self.assertIn("Foo (1991).zip wasn't uploaded", err)
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "scummvm"))), ["Foo (1990).zip"])  # Gone still goes
        tags.reset()
        self.assertEqual(tags.load()["games"], {"scummvm/Foo (1990).zip": {"tags": ["a"]}})
        self.assertIn("eXo/eXoScummVM/Foo (1990).zip", self.manifest()["games"])  # still recorded: a later run deletes it

    def test_win9x_games_land_flat(self):
        first = zip_bytes({"A.VHD": b"first"})
        self.pack("95-97", {"eXo/eXoWin9x/1995/A (1995).zip": first,
                            "eXo/eXoWin9x/1996/A (1995).zip": zip_bytes({"A.VHD": b"second, longer"}),
                            "eXo/eXoWin9x/1996/B (1996).zip": zip_bytes({"B.VHD": b"b"}),
                            "Content/!Win9Xmetadata.zip": zip_bytes({"x": "y"})}, stem="eXoWin9x 95-97")
        code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.stored("windows9x/A (1995).zip"), first)  # the first in torrent order, never overwritten
        self.assertTrue(os.path.exists(os.path.join(self.root, "windows9x/B (1996).zip")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "windows9x/1995")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "os/dosbox")))
        self.assertIn("eXo/eXoWin9x/1995/A (1995).zip and eXo/eXoWin9x/1996/A (1995).zip", err)
        self.assertTrue(os.path.exists(os.path.join(self.root, "os/exo/eXoWin9x 95-97/Content/!Win9Xmetadata.zip")))
        self.assertEqual(set(self.manifest()["games"]), {"eXo/eXoWin9x/1995/A (1995).zip", "eXo/eXoWin9x/1996/B (1996).zip"})
        self.assertEqual(self.run_import()[0], 0)

    def test_dry_run_downloads_nothing(self):
        self.stale()
        before = snapshot(self.root)
        with mock.patch.object(exo_download, "fetch", side_effect=AssertionError("downloaded")):
            code, out, _ = self.run_import(dry_run=True)
        self.assertEqual(code, 0)
        self.assertIn("Dry run", out)
        self.assertEqual(snapshot(self.root), before)
        self.scrape.assert_not_called()

    def test_resumes_an_interrupted_download(self):
        self.win3x()
        with mock.patch.dict(os.environ, {"FAKE_ARIA2C_PARTIAL": "1"}):
            code, out, err = self.run_import()
        self.assertEqual(code, 1, out + err)
        staging = exo_download.staging(self.stem)
        zip_rel = "eXo/eXoWin3x/A (1993).zip"
        half = os.path.join(staging, "eXoWin3x", *zip_rel.split("/"))
        self.assertEqual(os.path.getsize(half), len(self.files[zip_rel]) // 2)  # the staged partial survives the failure
        self.assertTrue(os.path.exists(os.path.join(staging, "eXoWin3x.aria2")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "windows3x")))
        wanted = [len(data) for rel, data in self.files.items() if not rel.endswith(".bat")]
        held = sum(n // 2 for n in wanted)
        log = os.path.join(self.tmp.name, "aria2c.log")
        with mock.patch.dict(os.environ, {"FAKE_ARIA2C_LOG": log}), \
                mock.patch.object(exo_download, "free_space", return_value=exo_download.MARGIN + sum(wanted) - held), \
                mock.patch.object(exo_download, "batches", wraps=exo_download.batches) as batches:
            code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(batches.call_args.args[1], exo_download.MARGIN + sum(wanted))  # the staged bytes count as free
        with open(log) as f:
            runs = [json.loads(line) for line in f]
        self.assertEqual(len(runs), 1)
        self.assertIn("--continue=true", runs[0]["args"])
        self.assertIn("eXoWin3x/" + zip_rel, runs[0]["staged"])
        self.assertTrue(runs[0]["control"])
        self.assertEqual(self.stored("windows3x/A (1993).zip"), self.files[zip_rel])
        self.assertTrue(self.staging_empty())

    def test_staging_survives_a_storage_error(self):
        self.win3x()
        with mock.patch.object(exo_torrent_import, "upload_files", side_effect=OSError("share gone")):
            code, _, err = self.run_import()
        self.assertEqual(code, 3, err)
        self.assertFalse(self.staging_empty())

    def test_only_deletions_asks_to_delete(self):
        self.stale()
        self.put("windows3x/Foo (1991).zip", self.files["eXo/eXoWin3x/Foo (1991).zip"])
        self.put("os/exo/eXoWin3x/Content/!Win3Xmetadata.zip", self.files["Content/!Win3Xmetadata.zip"])
        code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        self.assertIn("Delete 2 file(s) the torrent dropped from", out)
        self.assertNotIn("Download", out)

    def test_dry_run_with_nothing_to_do(self):
        self.win3x()
        self.assertEqual(self.run_import()[0], 0)
        code, out, _ = self.run_import(dry_run=True)
        self.assertEqual(code, 0)
        self.assertIn("Nothing to do ✨", out)

    def test_report_and_tool_checks_come_before_the_rename_list(self):
        self.stale()
        self.enterContext(mock.patch.object(ui, "has_terminal", return_value=True))
        with mock.patch("sync_roms.external.find_tool", return_value=None), \
                mock.patch.object(exo_torrent_import.picker, "filter_list", side_effect=AssertionError("asked")):
            code, out, err = self.run_import(yes=False)
        self.assertEqual(code, 2, out + err)
        self.assertIn("Renamed by eXo", out)
        self.assertIn("sync-roms install", err)
        seen = []
        with mock.patch.object(exo_torrent_import.picker, "filter_list",
                               side_effect=lambda *a, **k: seen.append(sys.stdout.getvalue()) or [True]), \
                mock.patch.object(ui, "confirm", return_value=False):
            code, out, _ = self.run_import(yes=False)
        self.assertEqual(code, 0)
        self.assertIn("Renamed by eXo", seen[0])  # the report is printed before the list

    def test_unchecked_rename_drops_the_old_game(self):
        self.stale()
        self.enterContext(mock.patch.object(ui, "has_terminal", return_value=True))
        with mock.patch.object(exo_torrent_import.picker, "filter_list", return_value=[False]) as fl, \
                mock.patch.object(ui, "confirm", return_value=True):
            code, out, err = self.run_import(yes=False)
        self.assertEqual(code, 0, out + err)
        self.assertEqual(fl.call_args.args[1], ["Foo (1990).zip → Foo (1991).zip"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "windows3x/Foo (1990).zip")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "windows3x/Foo (1991).zip")))
        tags.reset()
        self.assertEqual(tags.load()["games"], {})  # neither carried nor left on the deleted zip

    def test_dropped_scummvm_game_leaves_games_json(self):
        self.put("scummvm/Gone (1990).zip", b"old")
        scummvm_games.update({"Gone (1990).zip": {"version": "Gone", "id": "scumm:gone", "size": 3}})
        self.put("os/exo/eXoScummVM/manifest.json", json.dumps({"files": {}, "games": {"eXo/eXoScummVM/Gone (1990).zip": 3}}).encode())
        self.pack("eXoScummVM", {"eXo/util/utilSVM.zip": zip_bytes({"scummvm.txt": ""}),
                                 "eXo/eXoScummVM/Kept (1990).zip": b"kept"}, stem="eXoScummVM")
        self.put("os/exo/eXoScummVM/eXo/util/utilSVM.zip", self.files["eXo/util/utilSVM.zip"])
        self.put("scummvm/Kept (1990).zip", b"kept")
        code, out, err = self.run_import()
        self.assertEqual(code, 0, out + err)
        self.assertFalse(os.path.exists(os.path.join(self.root, "scummvm/Gone (1990).zip")))
        self.assertEqual(scummvm_games.load(), {})

    def test_file_too_big_for_the_disk_exits_3(self):
        self.win3x()
        with mock.patch.object(exo_download, "free_space", return_value=exo_download.MARGIN + 10), \
                mock.patch.object(exo_download, "fetch", side_effect=AssertionError("downloaded")):
            code, _, err = self.run_import()
        self.assertEqual(code, 3)
        self.assertIn("Not enough free space", err)

    def test_no_aria2c_exits_2(self):
        self.win3x()
        with mock.patch("sync_roms.external.find_tool", return_value=None):
            code, _, err = self.run_import()
        self.assertEqual(code, 2)
        self.assertIn("sync-roms install", err)

    def test_needs_yes_without_terminal(self):
        self.win3x()
        before = snapshot(self.root)
        with mock.patch.object(exo_download, "fetch", side_effect=AssertionError("downloaded")):
            code, _, err = self.run_import(yes=False)
        self.assertEqual(code, 2)
        self.assertIn("--yes", err)
        self.assertEqual(snapshot(self.root), before)


def load_tests(loader, tests, pattern):
    """The fake aria2c is a Python script run by its #! line."""
    return unittest.TestSuite() if sys.platform == "win32" else tests


if __name__ == "__main__":
    unittest.main()
