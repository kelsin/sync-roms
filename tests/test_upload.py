import contextlib
import io
import os
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402
import argparse  # noqa: E402
import helpers  # noqa: E402
from helpers import StorageFolder  # noqa: E402
from sync_roms import downloads, ignore, inventory, runtime, s3, scrape_plan, store, ui, upload, usersettings  # noqa: E402

SYSTEMS = [
    {"name": "Game Boy Advance", "bucket": "gba", "folders": {"esde": "gba", "onion": "GBA"}},
    {"name": "Mega Drive", "bucket": "genesis", "folders": {"esde": "megadrive", "knulli": "megadrive"}},
    {"name": "WonderSwan", "bucket": "wonderswan", "folders": {"esde": "wonderswan", "onion": "WS"}},
    {"name": "Neo Geo Pocket", "bucket": "ngp", "folders": {"esde": "ngp", "onion": "WS", "knulli": None}},
]


def touch(root, rel, size=1):
    helpers.touch(os.path.join(root, *rel.split("/")), b"x" * size)


class FolderTagTest(unittest.TestCase):
    def test_folder_tag(self):
        for folder, want in (("Game Boy (GB)", "GB"), ("Arcade (FBN)", "FBN"), ("ARCADE", None), (None, None),
                             ("Neo Geo (neogeo)", None)):
            self.assertEqual(store.folder_tag(folder), want, folder)


class GuessSystemTest(unittest.TestCase):
    def guess(self, folder):
        i = store.guess_system(SYSTEMS, folder)
        return None if i is None else SYSTEMS[i]["bucket"]

    def test_bucket_id(self):
        self.assertEqual(self.guess("/cards/sd/genesis"), "genesis")

    def test_frontend_folder_any_layout_and_case(self):
        self.assertEqual(self.guess("/cards/sd/megadrive"), "genesis")
        self.assertEqual(self.guess("/cards/sd/Roms/GBA/"), "gba")

    def test_shared_folder_takes_first_system(self):
        self.assertEqual(self.guess("/cards/sd/WS"), "wonderswan")

    def test_unknown_folder(self):
        self.assertIsNone(self.guess("/cards/sd/misc"))


class PlanRomUploadTest(unittest.TestCase):
    def test_new_changed_same_and_ignored_files(self):
        with tempfile.TemporaryDirectory() as root:
            touch(root, "a.gba", 10)
            touch(root, "b.gba", 20)
            touch(root, "c.gba", 30)
            touch(root, "Disc/d.chd", 40)
            touch(root, "gamelist.xml")
            touch(root, "images/a.png")
            touch(root, ".DS_Store")
            touch(root, "._a.gba")
            touch(root, ".Trashes/x.gba")
            touch(root, ".hack.gba", 50)
            existing = {"gba/b.gba": 20, "gba/c.gba": 99, "gba/other.gba": 5}
            new, changed, same = upload.plan_rom_upload(root, "gba", existing)
        self.assertEqual(sorted((k, s) for k, _, s in new), [("gba/.hack.gba", 50), ("gba/Disc/d.chd", 40), ("gba/a.gba", 10)])
        self.assertEqual([(k, s) for k, _, s in changed], [("gba/c.gba", 30)])
        self.assertEqual([(k, s) for k, _, s in same], [("gba/b.gba", 20)])

    def test_a_name_storage_finds_by_another_case_or_unicode_form_is_the_same_file(self):
        import unicodedata
        nfd = lambda s: unicodedata.normalize("NFD", s)  # noqa: E731
        for local, stored in (("Game.gba", "game.gba"), ("Pok\u00e9mon.gba", nfd("Pok\u00e9mon.gba"))):
            for stored_size, want in ((10, "same"), (99, "changed")):
                with self.subTest(local=local, stored_size=stored_size), tempfile.TemporaryDirectory() as root:
                    touch(root, local, 10)
                    new, changed, same = upload.plan_rom_upload(root, "gba", {f"gba/{stored}": stored_size})
                    self.assertEqual(new, [])
                    got = {"same": same, "changed": changed}[want]
                    self.assertEqual([(k, s) for k, _, s in got], [(f"gba/{stored}", 10)])  # the stored spelling
                    self.assertEqual(os.path.basename(got[0][1]), local)  # the local file is what goes up

    def test_names_that_fold_together_locally_are_matched_exactly(self):
        with mock.patch.object(upload, "local_roms", lambda *a: {"a.gba": 10, "A.gba": 10}):
            new, changed, same = upload.plan_rom_upload("/x", "gba", {"gba/a.gba": 10})
        self.assertEqual([k for k, _, _ in new], ["gba/A.gba"])
        self.assertEqual([k for k, _, _ in same], ["gba/a.gba"])

    def test_files_come_in_name_order_within_each_folder_as_walked(self):
        with tempfile.TemporaryDirectory() as root:
            walked = [(root, ["b.gba", "a.gba"]), (os.path.join(root, "Z"), ["d.gba", "c.gba"]), (os.path.join(root, "A"), ["e.gba"])]
            for folder, files in walked:
                for name in files:
                    helpers.touch(os.path.join(folder, name), b"x")
            with mock.patch.object(downloads, "walk_roms", lambda *a, **k: iter(walked)):
                new, _, _ = upload.plan_rom_upload(root, "gba", {})
            self.assertEqual([(k, os.path.relpath(p, root)) for k, p, _ in new],
                             [(f"gba/{rel}", os.path.join(*rel.split("/"))) for rel in ("a.gba", "b.gba", "Z/c.gba", "Z/d.gba", "A/e.gba")])


class OwnFilesTest(unittest.TestCase):
    def test_runtime_and_scripts_are_never_uploaded_or_compared(self):
        from sync_roms import diff
        with tempfile.TemporaryDirectory() as root:
            for name in ("pico8_64", "pico8_dyn", "pico8.dat", "game.p8.png"):
                touch(root, name)
            self.assertEqual([k for k, _, _ in upload.plan_rom_upload(root, "pico8", {})[0]], ["pico8/game.p8.png"])
            self.assertEqual(len(upload.plan_rom_upload(root, "gba", {})[0]), 4)
            self.assertTrue(downloads.never_uploaded("ports", "Install Collections.sh"))
            self.assertFalse(downloads.never_uploaded("ports", "sub/Install Collections.sh"))
            self.assertFalse(downloads.never_uploaded("gba", "pico8_64"))


class ScummvmTest(unittest.TestCase):
    def test_unpacked_files_without_a_list_are_never_uploaded(self):
        with tempfile.TemporaryDirectory() as root:
            for name in ("G.zip", "G/a.dat", "G/sub/b.dat", "G.scummvm", "E.scummvm/a.dat", "E.scummvm/E.scummvm"):
                touch(root, name)
            self.assertEqual([k for k, _, _ in upload.plan_rom_upload(root, "scummvm", {})[0]], ["scummvm/G.zip"])


class SavesTest(unittest.TestCase):
    def test_retroarch_saves_beside_the_roms_are_never_uploaded_or_compared(self):
        """A ROCKNIX ROM folder holds the RetroArch saves and states too: only its ROMs go to storage."""
        with tempfile.TemporaryDirectory() as root:
            for name in ("Game.gba", "Game.srm", "Game.rtc", "Game.state1", "Game.state1.png", "Game.state.auto"):
                touch(root, name)
            self.assertEqual([k for k, _, _ in upload.plan_rom_upload(root, "gba", {})[0]], ["gba/Game.gba"])


class CardFoldersTest(unittest.TestCase):
    """A card's ROM folder holds the layout's own dot folders: the discs of multi-disc games (Onion, Allium) and
    NextUI's art. Only its ROMs go to storage."""

    def card(self, root):
        touch(root, "Solo.chd", 10)
        touch(root, ".multi-disc/Game (Disc 1).chd", 20)
        touch(root, ".media/Game.png")
        touch(root, "sub/.media/x.png")
        touch(root, "sub/Other.chd", 30)
        helpers.touch(os.path.join(root, "Game.m3u"), ".multi-disc/Game (Disc 1).chd\n")  # as a sync rewrote it
        helpers.touch(os.path.join(root, "Mine.m3u"), "Solo.chd\n")

    def test_disc_and_media_folders_and_rewritten_playlists_are_never_uploaded(self):
        with tempfile.TemporaryDirectory() as root:
            self.card(root)
            existing = {"psx/Game (Disc 1).chd": 20, "psx/Game.m3u": len("Game (Disc 1).chd\n")}
            new, changed, same = upload.plan_rom_upload(root, "psx", existing)
        self.assertEqual(sorted(k for k, _, _ in new), ["psx/Mine.m3u", "psx/Solo.chd", "psx/sub/Other.chd"])
        self.assertEqual((changed, same), ([], []))

    def test_unreadable_playlist_is_planned_like_any_file(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "Game.m3u")
            helpers.touch(path, "Game (Disc 1).chd\n")
            os.chmod(path, 0)
            if os.access(path, os.R_OK):
                self.skipTest("chmod 000 does not stop reads here (root)")
            new, _, _ = upload.plan_rom_upload(root, "psx", {})
            self.assertEqual([k for k, _, _ in new], ["psx/Game.m3u"])
            self.assertFalse(downloads.card_only(root, "Game.m3u"))

    def test_replace_leaves_them_out_too(self):
        with tempfile.TemporaryDirectory() as root:
            self.card(root)
            out = io.StringIO()
            with mock.patch.object(inventory, "etags", lambda prefix: {}), contextlib.redirect_stdout(out):
                upload.replace_command(argparse.Namespace(dry_run=True), root, SYSTEMS[0])
        for rel in ("Mine.m3u", "Solo.chd", "sub/Other.chd"):
            self.assertIn(f"  gba/{rel} ", out.getvalue())
        for name in (".multi-disc", ".media", "Game.m3u"):
            self.assertNotIn(name, out.getvalue())


class IgnoredUploadTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(ignore, "_keys", frozenset({"gba/b.gba"})))

    def test_plan_rom_upload_skips_ignored(self):
        with tempfile.TemporaryDirectory() as root:
            touch(root, "a.gba", 10)
            touch(root, "b.gba", 20)
            new, changed, same = upload.plan_rom_upload(root, "gba", {})
        self.assertEqual([k for k, _, _ in new + changed + same], ["gba/a.gba"])

    def test_replace_never_uploads_ignored(self):
        with tempfile.TemporaryDirectory() as root:
            touch(root, "a.gba", 10)
            touch(root, "b.gba", 20)
            out = io.StringIO()
            with mock.patch.object(inventory, "etags", lambda prefix: {}), contextlib.redirect_stdout(out):
                upload.replace_command(argparse.Namespace(dry_run=True), root, SYSTEMS[0])
        self.assertIn("gba/a.gba", out.getvalue())
        self.assertNotIn("b.gba", out.getvalue())

    def test_replace_never_deletes_ignored(self):
        with tempfile.TemporaryDirectory() as root:
            touch(root, "a.gba", 10)
            out = io.StringIO()
            listing = {"a.gba": (10, "-"), "b.gba": (20, "-")}
            with mock.patch.object(inventory, "etags", lambda prefix: inventory._unignored(listing, prefix)), \
                    contextlib.redirect_stdout(out):
                upload.replace_command(argparse.Namespace(dry_run=True), root, SYSTEMS[0])
        self.assertNotIn("would ask about deleting", out.getvalue())


class OwnTempTest(unittest.TestCase):
    def test_own_temp_folders_are_never_uploaded(self):
        from sync_roms import diff
        with tempfile.TemporaryDirectory() as root:
            touch(root, "a.gba")
            touch(root, ".hack.gba")
            for rel in (".chd-1/a.bin", ".xiso-2/b.iso", "Disc/.chd-3/d.gba"):
                touch(root, rel)
            new, _, _ = upload.plan_rom_upload(root, "gba", {})
            self.assertEqual(sorted(k for k, _, _ in new), ["gba/.hack.gba", "gba/a.gba"])
            self.assertEqual(sorted(diff.local_sizes(root)), [".hack.gba", "a.gba"])


class ReplaceContentTest(unittest.TestCase):
    """upload --replace on a storage folder: raw files that only share a size are not a rename."""

    def setUp(self):
        self.storage = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(runtime, "ROOT", self.storage))

    def replace(self, local, remote):
        with tempfile.TemporaryDirectory() as root:
            for rel, data in local.items():
                with open(os.path.join(root, rel), "wb") as f:
                    f.write(data)
            for rel, data in remote.items():
                os.makedirs(os.path.join(self.storage, "gba"), exist_ok=True)
                with open(os.path.join(self.storage, "gba", rel), "wb") as f:
                    f.write(data)
            listing = {rel: (len(data), "-") for rel, data in remote.items()}
            out = io.StringIO()
            with mock.patch.object(inventory, "etags", lambda prefix: listing), contextlib.redirect_stdout(out):
                upload.replace_command(argparse.Namespace(dry_run=True), root, SYSTEMS[0])
        return out.getvalue()

    def test_big_files_differing_between_the_samples_are_not_a_rename(self):
        size = 9 << 20
        a = bytearray(b"A" * size)
        a[(1 << 20) + 100] = ord("B")  # past the first 1 MiB sample, before the second
        out = self.replace({"new.iso": b"A" * size}, {"old.iso": bytes(a)})
        self.assertNotIn("→", out)
        self.assertIn("would ask about deleting gba/old.iso", out)

    def test_big_file_under_a_new_name_is_a_rename_not_marked_sampled(self):
        out = self.replace({"new.iso": b"A" * (9 << 20)}, {"old.iso": b"A" * (9 << 20)})
        self.assertIn("old.iso → new.iso", out)
        self.assertNotIn("samples", out)

    def test_same_size_different_content_is_new_not_a_rename(self):
        out = self.replace({"Game B (USA).gba": b"B" * 4096}, {"Game A (Europe).gba": b"A" * 4096})
        self.assertNotIn("→", out)
        self.assertIn("  gba/Game B (USA).gba", out)
        self.assertIn("would ask about deleting gba/Game A (Europe).gba", out)

    def test_same_content_under_a_new_name_is_a_rename(self):
        out = self.replace({"Game B (USA).gba": b"A" * 4096}, {"Game A (Europe).gba": b"A" * 4096})
        self.assertIn("Game A (Europe).gba → Game B (USA).gba", out)
        self.assertNotIn("would ask about deleting", out)

    def test_dry_run_prints_every_rename(self):
        n = 12
        out = self.replace({f"new{i:02}.gba": bytes([i]) * 10 for i in range(n)}, {f"old{i:02}.gba": bytes([i]) * 10 for i in range(n)})
        for i in range(n):
            self.assertIn(f"old{i:02}.gba → new{i:02}.gba", out)
        self.assertNotIn("more", out)


class OverwriteListTest(unittest.TestCase):
    """upload and upload --replace list the files they would overwrite in yellow, 5 spaces in: the first ten, then the
    rest counted."""

    def setUp(self):
        self.storage = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(mock.patch.object(runtime, "ROOT", self.storage))

    def overwrites(self, replace):
        names = [f"{i:02}.gba" for i in range(12)]
        with tempfile.TemporaryDirectory() as root:
            for name in names:
                touch(root, name, 10)
                touch(self.storage, f"gba/{name}", 20)
            args = argparse.Namespace(dir=root, replace=replace, dry_run=True, system=None)
            with mock.patch.object(store, "load_manifest", lambda: {"systems": SYSTEMS}), \
                    mock.patch.object(upload.picker, "filter_list", lambda *a, **k: 0), \
                    mock.patch.object(inventory, "files", lambda prefix: {f"gba/{n}": 20 for n in names}), \
                    mock.patch.object(inventory, "etags", lambda prefix: {n: (20, "-") for n in names}), \
                    mock.patch.object(ui, "_COLOR", True), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(upload.upload_command(args), 0)
        return [line for line in out.getvalue().split("\n") if line.startswith("\x1b[33m     ")]

    def test_upload_and_replace_show_the_first_ten(self):
        want = [f"\x1b[33m     overwrite gba/{i:02}.gba \x1b[2m{ui.human_size(10)}\x1b[0m\x1b[0m" for i in range(10)]
        for replace in (False, True):
            with self.subTest(replace=replace):
                self.assertEqual(self.overwrites(replace), want + ["\x1b[33m     … and 2 more\x1b[0m"])

    def test_upload_asks_with_yes_and_replace_with_no_as_the_default(self):
        for replace, default in ((False, True), (True, False)):
            with self.subTest(replace=replace), tempfile.TemporaryDirectory() as root:
                touch(root, "new.gba", 10)
                ask = mock.Mock(return_value=False)
                args = argparse.Namespace(dir=root, replace=replace, dry_run=False, system=None)
                with mock.patch.object(store, "load_manifest", lambda: {"systems": SYSTEMS}), \
                        mock.patch.object(upload.picker, "filter_list", lambda *a, **k: 0), \
                        mock.patch.object(inventory, "files", lambda prefix: {}), \
                        mock.patch.object(inventory, "etags", lambda prefix: {}), \
                        mock.patch.object(ui, "confirm", ask), mock.patch.object(ui, "has_terminal", return_value=True), \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(upload.upload_command(args), 0)
                self.assertEqual(ask.call_args.kwargs.get("default", True), default)


class UploadConfirmTest(unittest.TestCase):
    """Plain upload asks before it uploads or overwrites: Enter and --yes go ahead, n and no terminal change nothing."""

    def run_upload(self, assume_yes, terminal, answer=""):
        with tempfile.TemporaryDirectory() as root:
            touch(root, "new.gba", 10)
            args = argparse.Namespace(dir=root, replace=False, dry_run=False, system=None)
            ran = mock.Mock(return_value=0)
            with mock.patch.object(store, "load_manifest", lambda: {"systems": SYSTEMS}), \
                    mock.patch.object(upload.picker, "filter_list", lambda *a, **k: 0), \
                    mock.patch.object(inventory, "files", lambda prefix: {}), \
                    mock.patch.object(upload, "run_uploads", ran), mock.patch.object(upload, "scrape_uploaded"), \
                    mock.patch.object(ui, "ASSUME_YES", assume_yes), mock.patch.object(ui, "has_terminal", return_value=terminal), \
                    mock.patch.object(ui, "_input", lambda prompt: answer), contextlib.redirect_stdout(io.StringIO()):
                code = upload.upload_command(args)
        return code, ran

    def test_enter_uploads(self):
        code, ran = self.run_upload(False, True)
        self.assertEqual(code, 0)
        ran.assert_called_once()

    def test_n_uploads_nothing(self):
        code, ran = self.run_upload(False, True, "n")
        self.assertEqual(code, 0)
        ran.assert_not_called()

    def test_y_uploads(self):
        code, ran = self.run_upload(False, True, "y")
        self.assertEqual(code, 0)
        ran.assert_called_once()

    def test_yes_uploads(self):
        code, ran = self.run_upload(True, False)
        self.assertEqual(code, 0)
        ran.assert_called_once()

    def test_no_terminal_without_yes_exits_2(self):
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()) as err:
            self.run_upload(False, False)
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("Pass --yes to upload without a terminal to confirm on", err.getvalue())


class RenameChainTest(unittest.TestCase):
    """upload --replace on a storage folder: renames through a name another rename moves away never overwrite it."""

    def setUp(self):
        self.storage = self.enterContext(tempfile.TemporaryDirectory())
        for p in (mock.patch.object(runtime, "ROOT", self.storage),
                  mock.patch.object(runtime, "WORKERS", 1)):  # one worker runs the moves in the order they are given
            self.enterContext(p)
        self.folder = os.path.join(self.storage, "gba")
        os.makedirs(self.folder)

    def stored(self):
        out = {}
        for name in os.listdir(self.folder):
            with open(os.path.join(self.folder, name), "rb") as f:
                out[name] = f.read()
        return out

    def replace(self, local, remote):
        for rel, data in remote.items():
            with open(os.path.join(self.folder, rel), "wb") as f:
                f.write(data)
        with tempfile.TemporaryDirectory() as root:
            for rel, data in local.items():
                with open(os.path.join(root, rel), "wb") as f:
                    f.write(data)
            with mock.patch.object(ui, "confirm", lambda *a, **k: True), contextlib.redirect_stdout(io.StringIO()):
                code = upload.replace_command(argparse.Namespace(dry_run=False), root, SYSTEMS[0])
        self.assertEqual(code, 0)
        self.assertEqual(self.stored(), local)

    def test_chain(self):
        self.replace({"b.gba": b"X" * 5, "c.gba": b"Y" * 7}, {"a.gba": b"X" * 5, "b.gba": b"Y" * 7})

    def test_swap(self):
        self.replace({"a.gba": b"Y" * 7, "b.gba": b"X" * 5}, {"a.gba": b"X" * 5, "b.gba": b"Y" * 7})

    def test_cycle_of_three(self):
        self.replace({"b.gba": b"X" * 5, "c.gba": b"Y" * 7, "a.gba": b"Z" * 9},
                     {"a.gba": b"X" * 5, "b.gba": b"Y" * 7, "c.gba": b"Z" * 9})

    def test_storage_only_files_start_unticked(self):
        with open(os.path.join(self.folder, "old.gba"), "wb") as f:
            f.write(b"O" * 3)
        pick = mock.Mock(return_value=[False])
        with tempfile.TemporaryDirectory() as root, mock.patch.object(upload.picker, "filter_list", pick), \
                mock.patch.object(ui, "confirm", lambda *a, **k: False), contextlib.redirect_stdout(io.StringIO()):
            with open(os.path.join(root, "new.gba"), "wb") as f:
                f.write(b"N" * 5)
            upload.replace_command(argparse.Namespace(dry_run=False), root, SYSTEMS[0])
        self.assertEqual(pick.call_args.kwargs["initial"], [False])
        self.assertIn("tick to delete", pick.call_args.args[0])
        self.assertEqual(self.stored(), {"old.gba": b"O" * 3})

    def test_a_failed_move_stops_the_ones_that_would_overwrite_its_file(self):
        for name, data in (("a.gba", b"X"), ("b.gba", b"Y")):
            with open(os.path.join(self.folder, name), "wb") as f:
                f.write(data)
        real_replace = os.replace

        def replace(src, dst):
            if src.endswith("b.gba"):
                raise OSError("busy")
            real_replace(src, dst)

        with mock.patch.object(s3.os, "replace", replace), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(s3.move_keys([("gba/a.gba", "gba/b.gba"), ("gba/b.gba", "gba/c.gba")]), 2)
        self.assertEqual(self.stored(), {"a.gba": b"X", "b.gba": b"Y"})

    def move_failing(self, files, moves, fails):
        """s3.move_keys(moves) where moving a file whose name is in fails raises: (failures, output, storage after)."""
        for name, data in files.items():
            with open(os.path.join(self.folder, name), "wb") as f:
                f.write(data)
        real_replace, out = os.replace, io.StringIO()

        def replace(src, dst):
            if os.path.basename(src) in fails:
                raise OSError(f"busy {os.path.basename(src)}")
            real_replace(src, dst)

        with mock.patch.object(s3.os, "replace", replace), contextlib.redirect_stdout(out):
            failed = s3.move_keys(moves)
        return failed, out.getvalue(), self.stored()

    def test_done_gets_only_the_moves_that_went_through(self):
        for name in ("a.gba", "b.gba", "x.gba", "p.gba", "q.gba"):
            with open(os.path.join(self.folder, name), "wb") as f:
                f.write(name.encode())
        real_replace, done = os.replace, []

        def replace(src, dst):
            if os.path.basename(src) == "x.gba":
                raise OSError("busy")
            real_replace(src, dst)

        moves = [*self.SWAP, ("gba/x.gba", "gba/y.gba"), ("gba/p.gba", "gba/q.gba"), ("gba/q.gba", "gba/r.gba")]
        with mock.patch.object(s3.os, "replace", replace), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(s3.move_keys(moves, done), 1)
        self.assertEqual(sorted(done), sorted([*self.SWAP, ("gba/p.gba", "gba/q.gba"), ("gba/q.gba", "gba/r.gba")]))

    SWAP = [("gba/a.gba", "gba/b.gba"), ("gba/b.gba", "gba/a.gba")]
    CYCLE = [("gba/a.gba", "gba/b.gba"), ("gba/b.gba", "gba/c.gba"), ("gba/c.gba", "gba/a.gba")]

    def test_a_failure_in_a_cycle_moves_the_parked_file_back(self):
        failed, _, stored = self.move_failing({"a.gba": b"X", "b.gba": b"Y"}, self.SWAP, {"b.gba"})
        self.assertEqual(failed, 2)
        self.assertEqual(stored, {"a.gba": b"X", "b.gba": b"Y"})

    def test_a_parked_file_that_cant_go_back_is_named_with_its_old_name(self):
        failed, out, stored = self.move_failing({"a.gba": b"X", "b.gba": b"Y"}, self.SWAP, {"b.gba", "a.gba.part"})
        self.assertEqual(stored, {"a.gba.part": b"X", "b.gba": b"Y"})
        last = out.splitlines()[-1]
        self.assertIn("gba/a.gba.part", last)
        self.assertIn("should be named gba/a.gba", last)
        self.assertIn("busy a.gba.part", last)  # why it couldn't go back

    def test_a_parked_file_whose_new_name_is_still_taken_says_so(self):
        failed, out, stored = self.move_failing({"a.gba": b"X", "b.gba": b"Y", "c.gba": b"Z"}, self.CYCLE, {"b.gba"})
        self.assertEqual(failed, 2)
        self.assertEqual(stored, {"a.gba.part": b"X", "a.gba": b"Z", "b.gba": b"Y"})
        last = out.splitlines()[-1]
        self.assertIn("gba/a.gba.part", last)
        self.assertIn("gba/b.gba still holds a file that wasn't moved", last)
        self.assertNotIn("should be named", last)

    def test_a_failed_last_step_keeps_its_error_and_names_the_new_name(self):
        failed, out, stored = self.move_failing({"a.gba": b"X", "b.gba": b"Y", "c.gba": b"Z"}, self.CYCLE, {"a.gba.part"})
        self.assertEqual(stored, {"a.gba.part": b"X", "a.gba": b"Z", "c.gba": b"Y"})
        last = out.splitlines()[-1]
        self.assertIn("busy a.gba.part", last)
        self.assertIn("should be named gba/b.gba", last)

    def interrupted(self, second, fail):
        """A single move and a swap run side by side; ^C arrives while the swap's second step is in flight (again
        while waiting for it when second). fail makes that step and the move back fail. Returns the printed lines."""
        for name in ("x.gba", "a.gba", "b.gba"):
            with open(os.path.join(self.folder, name), "wb") as f:
                f.write(name.encode())
        real_replace, parked, release, printed = os.replace, threading.Event(), threading.Event(), []

        def replace(src, dst):
            name = os.path.basename(src)
            if name == "x.gba":
                parked.wait(5)
            if name == "b.gba":
                parked.set()
                release.wait(5)
            if fail and name in ("b.gba", "a.gba.part"):
                raise OSError("busy")
            real_replace(src, dst)

        def fake_print(*a, **k):
            printed.append(" ".join(map(str, a)))
            if len(printed) == 2:  # the single move's line
                raise KeyboardInterrupt
            if len(printed) == 3 and not second:  # the in-flight line
                release.set()

        def sleep(s):
            raise KeyboardInterrupt

        def hard_exit():
            release.set()
            raise SystemExit(130)

        from sync_roms import downloads
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.object(runtime, "WORKERS", 2))
            st.enter_context(mock.patch.object(s3.os, "replace", replace))
            st.enter_context(mock.patch.object(s3, "print", fake_print, create=True))
            st.enter_context(mock.patch.object(ui, "POLL", 0.001))
            st.enter_context(mock.patch.object(downloads, "hard_exit", hard_exit))
            if second:
                st.enter_context(mock.patch.object(s3.time, "sleep", sleep))
            with self.assertRaises((KeyboardInterrupt, SystemExit)):
                s3.move_keys([("gba/x.gba", "gba/y.gba"), *self.SWAP])
        return printed

    def test_a_second_ctrl_c_names_the_file_a_running_cycle_may_leave_parked(self):
        printed = self.interrupted(second=True, fail=False)
        aborted = next(i for i, p in enumerate(printed) if "Aborted" in p)
        self.assertTrue(any("gba/a.gba.part" in p for p in printed[aborted:]))

    def test_a_cycle_that_fails_after_ctrl_c_names_its_parked_file(self):
        printed = self.interrupted(second=False, fail=True)
        self.assertTrue(any("gba/a.gba.part" in p and "should be named gba/a.gba" in p for p in printed))

    def test_names_that_differ_only_in_case_or_unicode_form_chain(self):
        import unicodedata
        self.assertEqual(s3.move_groups([("gba/a.gba", "gba/B.gba"), ("gba/b.gba", "gba/c.gba")]),
                         [[("gba/b.gba", "gba/c.gba"), ("gba/a.gba", "gba/B.gba")]])
        nfd = lambda s: unicodedata.normalize("NFD", s)  # noqa: E731
        moves = [(nfd("gba/Pokémon 1.gba"), "gba/Pokémon 2.gba"), (nfd("gba/Pokémon 2.gba"), "gba/Pokémon 3.gba")]
        self.assertEqual(s3.move_groups(moves), [moves[::-1]])
        self.assertEqual(s3.move_groups([("gba/a.gba", "gba/A.gba")]), [[("gba/a.gba", "gba/A.gba")]])

    def test_a_chain_of_four_runs_from_its_end(self):
        moves = [("gba/a.gba", "gba/b.gba"), ("gba/b.gba", "gba/c.gba"), ("gba/c.gba", "gba/d.gba"), ("gba/d.gba", "gba/e.gba")]
        self.assertEqual(s3.move_groups(moves), [moves[::-1]])

    def test_two_separate_chains_are_two_groups(self):
        moves = [("gba/a.gba", "gba/b.gba"), ("gba/x.gba", "gba/y.gba"), ("gba/b.gba", "gba/c.gba"), ("gba/y.gba", "gba/z.gba")]
        self.assertEqual(s3.move_groups(moves), [[("gba/b.gba", "gba/c.gba"), ("gba/a.gba", "gba/b.gba")],
                                                 [("gba/y.gba", "gba/z.gba"), ("gba/x.gba", "gba/y.gba")]])

    def test_a_chain_and_a_cycle(self):
        moves = [("gba/a.gba", "gba/b.gba"), ("gba/b.gba", "gba/a.gba"), ("gba/x.gba", "gba/y.gba"), ("gba/y.gba", "gba/z.gba")]
        self.assertEqual(s3.move_groups(moves), [[("gba/y.gba", "gba/z.gba"), ("gba/x.gba", "gba/y.gba")],
                                                 [("gba/a.gba", "gba/a.gba.part"), ("gba/b.gba", "gba/a.gba"), ("gba/a.gba.part", "gba/b.gba")]])

    def test_names_that_only_casefold_alike_keep_chains(self):
        moves = [("gba/Straße.gba", "gba/x.gba"), ("gba/Strasse.gba", "gba/Y.gba"), ("gba/y.gba", "gba/z.gba")]  # ß is not ss in a folder
        self.assertEqual(s3.move_groups(moves), [[("gba/Straße.gba", "gba/x.gba")],
                                                 [("gba/y.gba", "gba/z.gba"), ("gba/Strasse.gba", "gba/Y.gba")]])

    def loose_folder(self, a, b):
        """True when the storage folder finds name a under name b."""
        with open(os.path.join(self.folder, a), "wb"):
            pass
        found = os.path.exists(os.path.join(self.folder, b))
        os.remove(os.path.join(self.folder, a))
        return found

    def test_chain_through_another_case(self):
        if not self.loose_folder("q.gba", "Q.gba"):
            self.skipTest("the temp folder is case-sensitive")
        self.replace({"B.gba": b"X" * 5, "c.gba": b"Y" * 7}, {"a.gba": b"X" * 5, "b.gba": b"Y" * 7})

    def test_chain_through_another_unicode_form(self):
        import unicodedata
        nfd = lambda s: unicodedata.normalize("NFD", s)  # noqa: E731
        if not self.loose_folder(nfd("é.gba"), "é.gba"):
            self.skipTest("the temp folder tells unicode forms apart")
        local = {"Pokémon 2.gba": b"X" * 5, "Pokémon 3.gba": b"Y" * 7}
        for rel, data in {nfd("Pokémon 1.gba"): b"X" * 5, nfd("Pokémon 2.gba"): b"Y" * 7}.items():
            with open(os.path.join(self.folder, rel), "wb") as f:
                f.write(data)
        with tempfile.TemporaryDirectory() as root:
            for rel, data in local.items():
                with open(os.path.join(root, rel), "wb") as f:
                    f.write(data)
            with mock.patch.object(ui, "confirm", lambda *a, **k: True), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(upload.replace_command(argparse.Namespace(dry_run=False), root, SYSTEMS[0]), 0)
        self.assertEqual({unicodedata.normalize("NFC", n): d for n, d in self.stored().items()}, local)


class BucketReplaceSamplesTest(unittest.TestCase):
    """upload --replace on a bucket: a big object with no MD5 is compared on samples, and the rename says so."""

    def test_big_multipart_object_is_sampled_and_marked(self):
        size = 9 << 20
        stored = bytearray(b"A" * size)
        stored[(1 << 20) + 100] = ord("B")  # between the samples: not seen
        reads = []

        def read_range(key, start, end):
            reads.append(end - start)
            return bytes(stored[start:end])

        with tempfile.TemporaryDirectory() as root, contextlib.ExitStack() as st:
            with open(os.path.join(root, "new.iso"), "wb") as f:
                f.write(b"A" * size)
            st.enter_context(mock.patch.object(runtime, "ROOT", None))
            st.enter_context(mock.patch.object(s3, "read_range", read_range))
            st.enter_context(mock.patch.object(inventory, "etags", lambda prefix: {"old.iso": (size, '"abc-2"')}))
            out = st.enter_context(contextlib.redirect_stdout(io.StringIO()))
            upload.replace_command(argparse.Namespace(dry_run=True), root, SYSTEMS[0])
        self.assertIn("old.iso → new.iso", out.getvalue())
        self.assertIn("matched on samples", out.getvalue())
        self.assertLess(sum(reads), size)


class CopyInterruptTest(unittest.TestCase):
    """Ctrl-C during a copy into a storage folder stops the queued copies, as downloads do."""

    def run_interrupted(self, draws_that_interrupt):
        release, started, draws, exits = threading.Event(), [], [], []

        def write_file(key, write, atomic=True):
            started.append(key)
            release.wait(5)

        def draw(self_, done):
            draws.append(done)
            if len(draws) in draws_that_interrupt:
                raise KeyboardInterrupt
            if len(draws) >= 4:
                release.set()

        def hard_exit():
            release.set()
            exits.append(1)
            raise SystemExit(130)

        todo = [(f"gba/{i}.gba", f"/x/{i}.gba", 100 - i) for i in range(20)]
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.object(s3, "write_file", write_file))
            st.enter_context(mock.patch.object(ui.ProgressBar, "draw", draw))
            st.enter_context(mock.patch.object(downloads, "hard_exit", hard_exit))
            st.enter_context(mock.patch.object(runtime, "ROOT", "/storage"))
            st.enter_context(mock.patch.object(runtime, "WORKERS", 2))
            st.enter_context(mock.patch.object(ui, "POLL", 0.001))
            out = st.enter_context(contextlib.redirect_stdout(io.StringIO()))
            with self.assertRaises((KeyboardInterrupt, SystemExit)) as cm:
                upload.run_copies(todo)
        return cm.exception, started, exits, out.getvalue()

    def test_queued_copies_do_not_run(self):
        error, started, exits, out = self.run_interrupted({1})
        self.assertIsInstance(error, KeyboardInterrupt)
        self.assertEqual(sorted(started), ["gba/0.gba", "gba/1.gba"])
        self.assertIn("finishing 2", out)
        self.assertEqual(exits, [])

    def test_second_ctrl_c_aborts_now(self):
        error, _, exits, _ = self.run_interrupted({1, 2})
        self.assertIsInstance(error, SystemExit)
        self.assertEqual(exits, [1])

    def test_a_copy_that_finishes_after_ctrl_c_leaves_the_in_flight_list(self):
        started, release_a, release_b = threading.Semaphore(0), threading.Event(), threading.Event()
        after, interrupted = [], []

        def write_file(key, write, atomic=True):
            started.release()
            (release_a if "a.gba" in key else release_b).wait(5)

        def draw(self_, done):
            if not interrupted:
                started.acquire(timeout=5)
                started.acquire(timeout=5)
                interrupted.append(1)
                raise KeyboardInterrupt
            release_a.set()  # only once the in-flight list is taken, so a.gba is still in it
            if done == 1:
                after.append([n for n, _, _ in self_.active()])
                if len(after) >= 2:
                    release_b.set()

        todo = [("gba/a.gba", "/x/a.gba", 2), ("gba/b.gba", "/x/b.gba", 1)]
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.object(s3, "write_file", write_file))
            st.enter_context(mock.patch.object(ui.ProgressBar, "draw", draw))
            st.enter_context(mock.patch.object(upload.time, "sleep", lambda s: None))
            st.enter_context(mock.patch.object(runtime, "ROOT", "/storage"))
            st.enter_context(mock.patch.object(runtime, "WORKERS", 2))
            st.enter_context(mock.patch.object(ui, "POLL", 0.001))
            st.enter_context(contextlib.redirect_stdout(io.StringIO()))
            with self.assertRaises(KeyboardInterrupt):
                upload.run_copies(todo)
        self.assertEqual(after[-1], ["gba/b.gba"])  # a draw can land between a.gba ending and its finish; the next one can't


class CopyOrderTest(unittest.TestCase):
    def test_a_copy_that_finishes_first_prints_first_while_a_slow_one_is_listed(self):
        # sizes put big.zip first in the biggest-first order
        todo = [("gba/big.zip", "/src/big.zip", 100), ("gba/small.zip", "/src/small.zip", 1)]
        small_printed, seen = threading.Event(), []
        real_say = ui.ProgressBar.say

        def say(self_, line):
            if "small.zip" in line:
                seen.append([n for n, _, _ in self_.active()])
                small_printed.set()
            real_say(self_, line)

        def write_file(key, write, atomic=True):
            if "big" in key:
                assert small_printed.wait(5)

        with mock.patch.object(upload.s3, "write_file", write_file), mock.patch.object(ui.ProgressBar, "say", say), \
                mock.patch.object(runtime, "ROOT", "/storage"), mock.patch.object(runtime, "WORKERS", 2), \
                mock.patch.object(ui, "POLL", 0.001):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                failed = upload.run_copies(todo)
        self.assertEqual(failed, 0)
        lines = [l for l in out.getvalue().splitlines() if "\u2705" in l]
        self.assertIn("[1/2]", lines[0]); self.assertIn("gba/small.zip", lines[0])
        self.assertIn("gba/big.zip", lines[1])
        self.assertEqual(seen, [["gba/big.zip"]])


class MoveInterruptTest(unittest.TestCase):
    """Ctrl-C during s3.move_keys stops the queued moves; the moves that finished are recorded in the cache."""

    def test_queued_moves_do_not_run_and_finished_ones_are_recorded(self):
        release, started, recorded = threading.Event(), [], []

        def replace(src, dst):
            started.append(os.path.basename(src))
            if not src.endswith("/0.gba"):  # only the first move finishes before the interrupt
                release.wait(5)

        printed = []

        def fake_print(*a, **k):
            printed.append(" ".join(map(str, a)))
            if len(printed) == 2:  # the first move's line
                raise KeyboardInterrupt
            if len(printed) == 3:  # the in-flight line
                release.set()

        moves = [(f"gba/{i}.gba", f"gba/n{i}.gba") for i in range(20)]
        with tempfile.TemporaryDirectory() as root, contextlib.ExitStack() as st:
            st.enter_context(mock.patch.object(runtime, "ROOT", root))
            st.enter_context(mock.patch.object(runtime, "WORKERS", 2))
            st.enter_context(mock.patch.object(s3.os, "replace", replace))
            st.enter_context(mock.patch.object(s3, "print", fake_print, create=True))
            st.enter_context(mock.patch.object(inventory, "moved", lambda old, new, before=(): recorded.append(old)))
            st.enter_context(mock.patch.object(ui, "POLL", 0.001))
            with self.assertRaises(KeyboardInterrupt):
                s3.move_keys(moves)
        self.assertLessEqual(len(started), 3)
        self.assertEqual(sorted(recorded), sorted(f"gba/{n}" for n in started))
        self.assertTrue(any("finishing" in p for p in printed))


class AbortKeepsCacheTest(StorageFolder):
    """A second Ctrl-C leaves at once, but the cache file still holds what finished before it."""

    def abort(self, run, release):
        def hard_exit():
            release.set()
            inventory.flush()  # as downloads.hard_exit does
            raise SystemExit(130)

        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.object(downloads, "hard_exit", hard_exit))
            st.enter_context(mock.patch.object(runtime, "WORKERS", 2))
            st.enter_context(mock.patch.object(ui, "POLL", 0.001))
            st.enter_context(contextlib.redirect_stdout(io.StringIO()))
            with self.assertRaises(SystemExit):
                run()
        inventory.reset()  # forget what is in memory: read the cache file again

    def test_copies_that_finished_are_saved(self):
        self.build()
        real_write, first_done, release, draws = s3.write_file, threading.Event(), threading.Event(), []

        def write_file(key, write, atomic=True):
            if key == "gba/big.gba":
                real_write(key, write, atomic=atomic)
                first_done.set()
            else:
                release.wait(5)

        def draw(self_, done):
            draws.append(done)
            if len(draws) <= 2:
                first_done.wait(5)
                raise KeyboardInterrupt

        with tempfile.TemporaryDirectory() as local:
            todo = []
            for name, size in (("big.gba", 9), ("b.gba", 2), ("c.gba", 1)):
                touch(local, name, size)
                todo.append((f"gba/{name}", os.path.join(local, name), size))
            with mock.patch.object(s3, "write_file", write_file), mock.patch.object(ui.ProgressBar, "draw", draw):
                self.abort(lambda: upload.run_copies(todo), release)
        self.assertEqual(inventory.files("gba/").get("gba/big.gba"), 9)

    def test_part_files_in_flight_are_removed(self):
        self.build()
        writing, draws, left = threading.Event(), [], []

        class Release(threading.Event):  # set by the abort's hard_exit: see what is left in storage at that moment
            def set(self_):
                left.extend(n for n in os.listdir(os.path.join(self.root.name, "gba")) if n.endswith(".part"))
                super().set()

        release = Release()

        def copy_file(src, dst, callback=None, wrote=None):
            with open(dst, "wb") as f:
                f.write(b"half")
            writing.set()
            release.wait(5)

        def draw(self_, done):
            draws.append(done)
            if len(draws) <= 2:
                writing.wait(5)
                raise KeyboardInterrupt

        with tempfile.TemporaryDirectory() as local:
            touch(local, "c.gba", 4)
            with mock.patch.object(s3, "copy_file", copy_file), mock.patch.object(ui.ProgressBar, "draw", draw), \
                    mock.patch.object(upload, "DIRECT_WRITE_MAX", 0):  # through a .part file
                self.abort(lambda: upload.run_copies([("gba/c.gba", os.path.join(local, "c.gba"), 4)]), release)
        self.assertTrue(writing.is_set())
        self.assertEqual(left, [])

    def test_second_ctrl_c_during_moves_aborts_and_saves_finished_moves(self):
        self.build()
        real_replace, release, b_moving, printed = os.replace, threading.Event(), threading.Event(), []

        def replace(src, dst):  # the cache file is saved with os.replace too
            if src.endswith("b.zip"):
                b_moving.set()
                release.wait(5)
            else:
                real_replace(src, dst)

        def fake_print(*a, **k):
            printed.append(" ".join(map(str, a)))
            if len(printed) == 2:  # the first move's line
                b_moving.wait(5)  # else b's move may not have started, gets cancelled, and there is nothing to wait for
                raise KeyboardInterrupt

        def sleep(s):
            raise KeyboardInterrupt  # ^C again while waiting for the move in flight

        with mock.patch.object(s3.os, "replace", replace), mock.patch.object(s3, "print", fake_print, create=True), \
                mock.patch.object(s3.time, "sleep", sleep):
            self.abort(lambda: s3.move_keys([("gba/a.zip", "gba/a2.zip"), ("gba/b.zip", "gba/b2.zip")]), release)
        self.assertTrue(any("Aborted" in p for p in printed))
        files = inventory.files("gba/")
        self.assertIn("gba/a2.zip", files)
        self.assertNotIn("gba/a.zip", files)


class UploadWorkersTest(unittest.TestCase):
    def test_scales_with_cores_and_is_capped(self):
        for cores, expected in ((2, 8), (10, 16), (64, 16), (None, 16)):
            with mock.patch.object(os, "cpu_count", return_value=cores):
                self.assertEqual(upload.upload_workers(), expected)


class FakeManager:
    """Stands in for the s3transfer manager: runs each upload at once and reports it through its subscribers."""
    def __init__(self, fail=()):
        self.fail, self.uploads = fail, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def upload(self, path, bucket, key, extra_args, subscribers):
        self.uploads.append((path, bucket, key, extra_args))
        future = mock.Mock()
        future.result.side_effect = RuntimeError("denied") if key in self.fail else None
        for sub in subscribers:
            sub.on_done(future)


def write_pid(src, dst, box):
    with open(dst, "w") as f:
        f.write(str(os.getpid()))


class RunRomUploadsTest(unittest.TestCase):
    def run_uploads(self, todo, manager, pool=ThreadPoolExecutor, **kw):  # a thread pool, so mocks reach the conversion
        with mock.patch.object(runtime, "BUCKET", "test-bucket"), mock.patch.object(upload, "ProcessPoolExecutor", pool), \
                mock.patch("boto3.s3.transfer.create_transfer_manager", return_value=manager) as create, \
                mock.patch.object(s3, "s3_client") as client, \
                contextlib.redirect_stdout(io.StringIO()) as out:
            failed = upload.run_uploads(todo, **kw)
        return failed, out.getvalue(), create, client

    def test_quiet_shows_only_failures(self):
        todo = [("gba/a.zip", "/x/a.zip", 1), ("gba/b.zip", "/x/b.zip", 2)]
        failed, out, _, _ = self.run_uploads(todo, FakeManager(fail={"gba/a.zip"}), quiet=True)
        self.assertEqual(failed, 1)
        self.assertIn("gba/a.zip: denied", out)
        self.assertNotIn("gba/b.zip", out)
        self.assertNotIn("Uploading", out)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.object(ui, "QUIET", True):
            self.run_uploads(todo, FakeManager(fail={"gba/a.zip"}), quiet=True)
        self.assertIn("gba/a.zip: denied", err.getvalue())  # --quiet discards stdout

    def test_biggest_first_with_content_type_on_the_write_profile(self):
        manager = FakeManager()
        todo = [("gba/a.zip", "/x/a.zip", 1), ("gba/b.bin", "/x/b.bin", 99)]
        failed, out, create, client = self.run_uploads(todo, manager)
        self.assertEqual(failed, 0)
        self.assertEqual(manager.uploads, [
            ("/x/b.bin", "test-bucket", "gba/b.bin", {"ContentType": "application/octet-stream"}),
            ("/x/a.zip", "test-bucket", "gba/a.zip", {"ContentType": "application/zip"}),
        ])
        client.assert_called_once_with(runtime.WRITE_PROFILE, connections=upload.upload_workers())
        client.return_value.head_bucket.assert_called_once_with(Bucket="test-bucket")
        config = create.call_args[0][1]
        self.assertEqual(config.max_request_concurrency, upload.upload_workers())
        self.assertEqual(config.multipart_threshold, upload.UPLOAD_MULTIPART_AT)
        self.assertEqual(config.multipart_chunksize, upload.UPLOAD_PART)
        self.assertIn("[2/2]", out)

    def test_failures_are_counted_and_shown(self):
        todo = [("gba/a.zip", "/x/a.zip", 1), ("gba/b.zip", "/x/b.zip", 2)]
        failed, out, _, _ = self.run_uploads(todo, FakeManager(fail={"gba/a.zip"}))
        self.assertEqual(failed, 1)
        self.assertIn("denied", out)

    def test_derived_jobs_upload_the_shrunk_copy(self):
        def shrink(src, dst, box):
            with open(dst, "wb") as f:
                f.write(b"small")

        manager = FakeManager()
        todo = [("scrapes/onion/a.png", "/x/a.png", 500, (250, 360)), ("scrapes/b.png", "/x/b.png", 1)]
        with mock.patch.object(scrape_plan, "make_art", side_effect=shrink) as shrunk:
            failed, _, _, _ = self.run_uploads(todo, manager)
        self.assertEqual(failed, 0)
        shrunk.assert_called_once()
        self.assertEqual(shrunk.call_args[0][0], "/x/a.png")
        self.assertEqual(shrunk.call_args[0][2], (250, 360))
        self.assertEqual(sorted(u[2] for u in manager.uploads), ["scrapes/b.png", "scrapes/onion/a.png"])
        art = next(u for u in manager.uploads if u[2] == "scrapes/onion/a.png")
        self.assertNotEqual(art[0], "/x/a.png")
        self.assertEqual(art[3], {"ContentType": "image/png"})

    def test_qoi_jobs_are_uploaded_as_qoi(self):
        seen = []
        manager = FakeManager()
        with mock.patch.object(scrape_plan, "make_art", side_effect=lambda src, dst, box: (seen.append(dst), open(dst, "wb").close())):
            failed, _, _, _ = self.run_uploads([("scrapes/gba/spruce/a.qoi", "/x/a.png", 500, (640, 480))], manager)
        self.assertEqual(failed, 0)
        self.assertEqual(len(seen), 1)
        self.assertTrue(seen[0].endswith(".qoi"))
        self.assertTrue(manager.uploads[0][0].endswith(".qoi"))

    def test_qoi_conversion_uses_worker_processes(self):
        pids = []

        class Recording(FakeManager):
            def upload(self, path, bucket, key, extra_args, subscribers):
                with open(path) as f:
                    pids.append(int(f.read()))
                super().upload(path, bucket, key, extra_args, subscribers)

        todo = [(f"scrapes/gba/spruce/{c}.qoi", f"/x/{c}.png", 500, (640, 480)) for c in "ab"]
        with mock.patch.object(scrape_plan, "make_art", write_pid):
            failed, _, _, _ = self.run_uploads(todo, Recording(), pool=ProcessPoolExecutor)
        self.assertEqual(failed, 0)
        self.assertEqual(len(pids), 2)
        self.assertNotIn(os.getpid(), pids)

    def test_failed_shrink_is_reported_not_uploaded(self):
        manager = FakeManager()
        with mock.patch.object(scrape_plan, "make_art", side_effect=RuntimeError("bad png")):
            failed, out, _, _ = self.run_uploads([("scrapes/onion/a.png", "/x/a.png", 5, (250, 360))], manager)
        self.assertEqual(failed, 1)
        self.assertIn("bad png", out)
        self.assertEqual(manager.uploads, [])


class S3ClientPoolTest(unittest.TestCase):
    def test_pool_size_gets_its_own_client(self):
        with mock.patch.dict(s3._s3, {}, clear=True), mock.patch("boto3.Session") as session:
            session.return_value.client.side_effect = lambda *a, **k: mock.Mock(pool=k["config"].max_pool_connections)
            small, big = s3.s3_client("p"), s3.s3_client("p", connections=40)
            self.assertIs(small, s3.s3_client("p"))
            self.assertIs(big, s3.s3_client("p", connections=40))
        self.assertEqual((small.pool, big.pool), (runtime.WORKERS * s3.DOWNLOAD_PARTS, 40))  # a slot for each ranged GET

    def test_custom_endpoint_uses_path_style(self):
        with mock.patch.dict(s3._s3, {}, clear=True), mock.patch("boto3.Session") as session, \
                mock.patch.object(runtime, "ENDPOINT", "http://minio:9000"):
            s3.s3_client("p")
        kwargs = session.return_value.client.call_args.kwargs
        self.assertEqual(kwargs["endpoint_url"], "http://minio:9000")
        self.assertEqual(kwargs["config"].s3, {"addressing_style": "path"})

    def test_bucket_and_endpoint_env_override_settings(self):
        settings = {"bucket": "b", "endpoint": "http://saved"}
        env = {"ROMS_BUCKET": "eb", "ROMS_ENDPOINT": "http://env"}
        with mock.patch.object(usersettings, "load_settings", return_value=settings), \
                mock.patch.dict(os.environ, env), \
                mock.patch.object(runtime, "BUCKET"), mock.patch.object(runtime, "ENDPOINT"):
            usersettings.ensure_bucket()
            self.assertEqual((runtime.BUCKET, runtime.ENDPOINT), ("eb", "http://env"))

    def test_profiles_from_settings_with_env_override(self):
        settings = {"bucket": "b", "profile": "r", "write_profile": "w"}
        with mock.patch.object(usersettings, "load_settings", return_value=settings), \
                mock.patch.dict(os.environ, {"ROMS_PROFILE": "env"}), \
                mock.patch.object(runtime, "PROFILE"), mock.patch.object(runtime, "WRITE_PROFILE"):
            usersettings.ensure_bucket()
            self.assertEqual((runtime.PROFILE, runtime.WRITE_PROFILE), ("env", "w"))


def load_tests(loader, tests, pattern):
    """Uploading to storage is tooling that Windows users don't need, and the suite is slow there."""
    return unittest.TestSuite() if sys.platform == "win32" else tests


if __name__ == "__main__":
    unittest.main()


class ScrapeUploadedTest(unittest.TestCase):
    def test_scrapes_then_makes_art_for_the_system(self):
        from sync_roms import commands
        with mock.patch.object(commands, "run", return_value=0) as run, mock.patch.object(ui, "ASSUME_YES", True), \
                contextlib.redirect_stdout(io.StringIO()):
            upload.scrape_uploaded("gba")
            self.assertTrue(ui.ASSUME_YES)
        self.assertEqual([c.args[0] for c in run.call_args_list],
                         [["scrape", "gba", "--all", "--yes"], ["scrape", "art", "gba", "--for", "both"]])

    def test_a_failed_scrape_only_warns_and_skips_art(self):
        from sync_roms import commands
        with mock.patch.object(commands, "run", side_effect=SystemExit(3)) as run, contextlib.redirect_stdout(io.StringIO()) as out:
            upload.scrape_uploaded("gba")
        self.assertEqual(run.call_count, 1)
        self.assertIn("refresh", out.getvalue())


class UploadPreparesFirstTest(unittest.TestCase):
    def test_prepare_runs_on_the_folder_before_the_system_is_asked(self):
        from sync_roms import chd
        order = []
        with tempfile.TemporaryDirectory() as root:
            args = argparse.Namespace(dir=root, replace=False, dry_run=True, system=None)
            with mock.patch.object(chd, "chd_command", lambda a, from_upload=False: order.append(("prepare", a.dir, a.dry_run, from_upload))), \
                    mock.patch.object(store, "load_manifest", lambda: {"systems": SYSTEMS}), \
                    mock.patch.object(upload.picker, "filter_list", lambda *a, **k: order.append("pick") or None), \
                    contextlib.redirect_stdout(io.StringIO()):
                upload.upload_command(args)
        self.assertEqual(order, [("prepare", os.path.abspath(root), True, True), "pick"])


class UploadSystemFlagTest(unittest.TestCase):
    def run_upload(self, system):
        from sync_roms import chd
        picked = []
        with tempfile.TemporaryDirectory() as root:
            args = argparse.Namespace(dir=root, replace=False, dry_run=True, system=system)
            with mock.patch.object(chd, "chd_command", lambda a, from_upload=False: None), \
                    mock.patch.object(store, "load_manifest", lambda: {"systems": SYSTEMS}), \
                    mock.patch.object(upload.inventory, "files", lambda prefix: {}), \
                    mock.patch.object(upload.picker, "filter_list", lambda *a, **k: picked.append(a) or None), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                upload.upload_command(args)
        return picked, out.getvalue()

    def test_system_uploads_there_without_the_picker(self):
        picked, out = self.run_upload(SYSTEMS[-1]["bucket"])
        self.assertEqual(picked, [])
        self.assertIn(f"{SYSTEMS[-1]['bucket']}/", out)

    def test_an_unknown_system_exits_2(self):
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
            self.run_upload("not-a-system")
        self.assertEqual(e.exception.code, 2)

    def test_without_it_the_picker_asks(self):
        picked, _ = self.run_upload(None)
        self.assertEqual(len(picked), 1)


class ReplaceMovesReferencesTest(helpers.StorageDir):
    """upload --replace moves what names a renamed ROM (tags, picks, collections, surprises, metadata, media, its
    manual match) onto its new name."""

    def setUp(self):
        super().setUp()
        from sync_roms import names, scrape_state
        for reset in (inventory.reset, names.reset, scrape_state.reset):
            reset()
        for cleanup in (inventory.reset, isolate.reset_names, scrape_state.reset):
            self.addCleanup(cleanup)
        self.enterContext(mock.patch.object(runtime, "WORKERS", 1))

    def replace(self, local):
        with tempfile.TemporaryDirectory() as root:
            for rel, data in local.items():
                with open(os.path.join(root, rel), "wb") as f:
                    f.write(data)
            with mock.patch.object(ui, "confirm", lambda *a, **k: True), contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(upload.replace_command(argparse.Namespace(dry_run=False), root, SYSTEMS[0]), 0)

    def test_a_renamed_rom_keeps_every_reference(self):
        from sync_roms import scrape_state, tags
        old, new = "gba/Old (USA).gba", "gba/New (USA).gba"
        self.put(old, b"X" * 5)
        self.put("scrapes/gba/covers/Old (USA).png", b"cover")
        self.put("scrapes/gba/miximages/Old (USA).png", b"mix")
        self.put("scrapes/gba/metadata.json", b'{"Old (USA).gba": {"name": "Old", "qualifier": "Q"}}')
        self.put("scrapes/gba/matches.json", b'{"Old (USA).gba": 123}')
        helpers.storage_tags(self, {"tags": {"p": {"name": "P", "emoji": "🎲"}}, "declined": {old: ["p"]},
                                    "games": {old: {"tags": ["p"]}}}, self.root)
        game = {"title": "Old (USA)", "bucket": old}
        self.write_data("cards.json", data={"c": {"games": {"gba": [game]}, "excluded": {"gba": [old]},
                                                  "surprises": [{"system": "gba", "bucket": old, "title": "Old (USA)"}]}})
        self.write_data("collections", "mine.json", data={"name": "Mine", "games": [{"system": "gba", **game}]})
        self.replace({"New (USA).gba": b"X" * 5})
        self.assertFalse(os.path.exists(os.path.join(self.root, old)))
        card = self.read_data("cards.json")["c"]
        self.assertEqual(card["games"]["gba"], [{"title": "Old", "bucket": new}])  # the scraped name moved with it
        self.assertEqual(card["excluded"], {"gba": [new]})
        self.assertEqual(card["surprises"], [{"system": "gba", "bucket": new, "title": "Old"}])
        self.assertEqual(self.read_data("collections", "mine.json")["games"][0]["bucket"], new)
        with open(os.path.join(self.root, tags.KEY), encoding="utf-8") as f:
            data = tags.parse(f.read())
        self.assertEqual((data["games"], data["declined"]), ({new: {"tags": ["p"]}}, {new: ["p"]}))
        self.assertEqual(self.read_json("scrapes/gba/metadata.json"), {"New (USA).gba": {"name": "Old", "qualifier": "Q"}})
        for kind in ("covers", "miximages"):
            self.assertFalse(os.path.exists(os.path.join(self.root, f"scrapes/gba/{kind}/Old (USA).png")))
            self.assertTrue(os.path.exists(os.path.join(self.root, f"scrapes/gba/{kind}/New (USA).png")))
        self.assertEqual(self.read_json("scrapes/gba/matches.json"), {"New (USA).gba": 123})
        scrape_state.reset()
        self.assertEqual(scrape_state.manual_match("gba", "New (USA).gba"), 123)

    def test_a_scraped_name_loaded_before_the_rename_moves_with_it(self):
        from sync_roms import names
        old, new = "gba/Old (USA).gba", "gba/Newer (USA).gba"
        self.put(old, b"X" * 5)
        self.put("scrapes/gba/metadata.json", b'{"Old (USA).gba": {"name": "Scraped"}}')
        self.write_data("cards.json", data={"c": {"games": {"gba": [{"title": "Scraped", "bucket": old}]}}})
        self.assertEqual(names.title(old), "Scraped")  # gba's names loaded earlier in the run
        self.replace({"Newer (USA).gba": b"X" * 5})
        self.assertEqual(self.read_data("cards.json")["c"]["games"]["gba"], [{"title": "Scraped", "bucket": new}])

    def test_replace_moves_references_with_same_bytes(self):
        self.put("gba/Old (USA).gba", b"X" * 5)
        with mock.patch.object(upload, "move_references") as move:
            self.replace({"New (USA).gba": b"X" * 5})
        move.assert_called_once_with("gba", [("Old (USA).gba", "New (USA).gba")], same_bytes=True)

    def test_a_rewritten_collection_keeps_its_earlier_file_as_a_backup(self):
        self.put("gba/Old (USA).gba", b"X" * 5)
        original = {"name": "Mine", "games": [{"title": "Broken", "bucket": "gba/b.gba"},
                                              {"system": "gba", "title": "Old (USA)", "bucket": "gba/Old (USA).gba"}]}
        self.write_data("collections", "mine.json", data=original)
        self.replace({"New (USA).gba": b"X" * 5})
        self.assertEqual([g["bucket"] for g in self.read_data("collections", "mine.json")["games"]], ["gba/New (USA).gba"])
        self.assertEqual(self.read_data("collections", "mine.json.bak"), original)

    def test_renaming_only_a_playlists_discs_keeps_its_title(self):
        d1, d2 = "gba/Game (Disc 1).chd", "gba/Game (Disc 2).chd"
        self.put(d1, b"A" * 3)
        self.put(d2, b"B" * 4)
        self.put("gba/Game.m3u", b"Game (Disc 1).chd\nGame (Disc 2).chd\n")
        game = {"title": "Game", "bucket": "gba/Game.m3u", "files": [d1, d2]}
        self.write_data("cards.json", data={"c": {"games": {"gba": [game]}}})
        self.write_data("collections", "mine.json", data={"name": "Mine", "games": [{"system": "gba", **game}]})
        self.replace({"Game (Disc 1) (USA).chd": b"A" * 3, "Game (Disc 2) (USA).chd": b"B" * 4,
                      "Game.m3u": b"Game (Disc 1) (USA).chd\nGame (Disc 2) (USA).chd\n"})
        moved = {"title": "Game", "bucket": "gba/Game.m3u",
                 "files": ["gba/Game (Disc 1) (USA).chd", "gba/Game (Disc 2) (USA).chd"]}
        self.assertEqual(self.read_data("cards.json")["c"]["games"]["gba"], [moved])
        self.assertEqual(self.read_data("collections", "mine.json")["games"], [{"system": "gba", **moved}])

    def test_a_swap_swaps_references(self):
        from sync_roms import tags
        self.put("gba/a.gba", b"A" * 3)
        self.put("gba/b.gba", b"B" * 4)
        self.put("scrapes/gba/covers/a.png", b"a")
        self.put("scrapes/gba/covers/b.png", b"b")
        self.put("scrapes/gba/metadata.json", b'{"a.gba": {"name": "A"}, "b.gba": {"name": "B"}}')
        self.put("scrapes/gba/matches.json", b'{"a.gba": 1, "b.gba": 2}')
        helpers.storage_tags(self, {"tags": {"p": {"name": "P", "emoji": "🎲"}, "q": {"name": "Q", "emoji": "🎯"}},
                                    "declined": {}, "games": {"gba/a.gba": {"tags": ["p"]}, "gba/b.gba": {"tags": ["q"]}}},
                             self.root)
        self.replace({"b.gba": b"A" * 3, "a.gba": b"B" * 4})
        with open(os.path.join(self.root, tags.KEY), encoding="utf-8") as f:
            self.assertEqual(tags.parse(f.read())["games"], {"gba/b.gba": {"tags": ["p"]}, "gba/a.gba": {"tags": ["q"]}})
        self.assertEqual(self.read_json("scrapes/gba/metadata.json"), {"b.gba": {"name": "A"}, "a.gba": {"name": "B"}})
        self.assertEqual(self.read_json("scrapes/gba/matches.json"), {"b.gba": 1, "a.gba": 2})
        with open(os.path.join(self.root, "scrapes/gba/covers/b.png"), "rb") as f:
            self.assertEqual(f.read(), b"a")


class ReplaceWritersDocumentedTest(unittest.TestCase):
    def test_claude_md_lists_upload_replace_as_a_writer_of_tags_and_scrapes(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "CLAUDE.md")
        with open(path, encoding="utf-8") as f:
            rows = {line.split("|")[1].strip(): line.split("|")[3] for line in f if line.startswith("| `")}
        for row in ("`scrapes/`", "`tags.json`"):
            self.assertIn("`upload --replace`", rows[row], row)


class RefreshEtagsTest(unittest.TestCase):
    def test_scrape_uploaded_refreshes_the_etags_of_uploaded_files(self):
        tree = inventory.Tree("s3://b", 0, {"gba/new.gba": 5, "gba/old.gba": 7}, {"gba/old.gba": '"o"'})
        seen = []
        with mock.patch.object(inventory, "current", return_value=tree), \
                mock.patch.object(runtime, "ROOT", None), \
                mock.patch.object(s3, "list_with_etags",
                                  lambda prefix: {"new.gba": (5, '"real"'), "gone.gba": (1, '"g"')}), \
                mock.patch("sync_roms.commands.run", lambda step: seen.append(dict(tree.etags)) or 0), \
                contextlib.redirect_stdout(io.StringIO()):
            upload.scrape_uploaded("gba")
        self.assertEqual(seen[0], {"gba/new.gba": '"real"', "gba/old.gba": '"o"'})
        self.assertEqual(tree.version, 1)

    def test_a_file_replaced_elsewhere_gets_its_listed_size_with_its_etag(self):
        tree = inventory.Tree("s3://b", 0, {"gba/foo.zip": 9_000_000}, {"gba/foo.zip": '"old"'})
        with mock.patch.object(inventory, "current", return_value=tree), mock.patch.object(runtime, "ROOT", None), \
                mock.patch.object(s3, "list_with_etags", lambda prefix: {"foo.zip": (100, '"new"')}):
            inventory.refresh_etags("gba/")
            self.assertEqual(inventory.known("gba/foo.zip"), (100, '"new"'))

    def test_no_cache_or_folder_storage_lists_nothing(self):
        def boom(prefix):
            raise AssertionError("listed")
        with mock.patch.object(inventory, "current", return_value=None), mock.patch.object(s3, "list_with_etags", boom):
            inventory.refresh_etags("gba/")
        tree = inventory.Tree("/x", 0, {"gba/a": 1}, {})
        with mock.patch.object(inventory, "current", return_value=tree), mock.patch.object(runtime, "ROOT", "/x"), \
                mock.patch.object(s3, "list_with_etags", boom):
            inventory.refresh_etags("gba/")
