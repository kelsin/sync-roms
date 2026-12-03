import argparse
import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from unittest import mock  # noqa: E402
from sync_roms import __version__, exo_update, inventory, ui  # noqa: E402
from test_exo_torrent import torrent  # noqa: E402

DOS = torrent("eXoDOS", [("eXo/eXoDOS/A.zip", 3)])
DOS_NEW = torrent("eXoDOS", [("eXo/eXoDOS/A.zip", 3), ("eXo/eXoDOS/B.zip", 4)])
WIN3X = torrent("eXoWin3x", [("eXo/eXoWin3x/A.zip", 3)])


class UpdateTest(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.put("os/exo/eXoDOS.torrent", DOS)
        self.put("os/exo/eXoWin3x.torrent", WIN3X)

    def run_update(self, served, dry_run=False, yes=True, terminal=True):
        def fetch(url):
            data = served.get(exo_update.stem(url))
            if data is None:
                raise OSError("down")
            return data
        out = io.StringIO()
        with mock.patch.object(exo_update, "fetch", fetch), \
                mock.patch.object(exo_update, "URLS", tuple(u for u in exo_update.URLS if exo_update.stem(u) in served)), \
                mock.patch.object(ui, "ASSUME_YES", yes), mock.patch.object(ui, "has_terminal", return_value=terminal), \
                mock.patch.object(exo_update.exo_torrent_import, "run", return_value=0) as run, \
                contextlib.redirect_stdout(out):
            code = exo_update.update_command(argparse.Namespace(dry_run=dry_run))
        return code, out.getvalue(), run

    def test_urls_exact(self):
        self.assertEqual(exo_update.URLS, (
            "https://www.retro-exo.com/eXoDOS.torrent", "https://www.retro-exo.com/eXoWin3x.torrent",
            "https://www.retro-exo.com/eXoWin9x%2095-97.torrent", "https://www.retro-exo.com/eXoIF.torrent",
            "https://www.retro-exo.com/eXoScummVM.torrent", "https://www.retro-exo.com/eXoDREAMM.torrent",
            "https://www.retro-exo.com/eXoAppleIIGS.torrent"))
        self.assertEqual(exo_update.stem(exo_update.URLS[2]), "eXoWin9x 95-97")

    def test_writes_changed_and_offers_import(self):
        code, out, run = self.run_update({"eXoDOS": DOS_NEW, "eXoWin3x": WIN3X})
        self.assertEqual(code, 0)
        self.assertIn("eXoDOS: updated", out)
        self.assertIn("eXoWin3x: unchanged", out)
        with open(os.path.join(self.root, "os/exo/eXoDOS.torrent"), "rb") as f:
            self.assertEqual(f.read(), DOS_NEW)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0].stem, "eXoDOS")

    def test_new_torrent_written(self):
        code, out, _ = self.run_update({"eXoScummVM": torrent("eXoScummVM", [("eXo/eXoScummVM/A.zip", 3)])})
        self.assertIn("eXoScummVM: new", out)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "os/exo/eXoScummVM.torrent")))

    def test_no_terminal_lists_commands(self):
        code, out, run = self.run_update({"eXoDOS": DOS_NEW}, yes=False, terminal=False)
        run.assert_not_called()
        self.assertIn("sync-roms exo import 'eXoDOS'", out)

    def test_bad_download_reported_exit_1(self):
        code, out, run = self.run_update({"eXoDOS": b"not a torrent", "eXoWin3x": WIN3X})
        self.assertEqual(code, 1)
        run.assert_not_called()
        with open(os.path.join(self.root, "os/exo/eXoDOS.torrent"), "rb") as f:
            self.assertEqual(f.read(), DOS)

    def test_failed_fetch_goes_on(self):
        with mock.patch.object(exo_update, "fetch", side_effect=[OSError("down"), DOS_NEW]), \
                mock.patch.object(exo_update, "URLS", exo_update.URLS[:2]), \
                mock.patch.object(ui, "ASSUME_YES", True), mock.patch.object(exo_update.exo_torrent_import, "run", return_value=0), \
                contextlib.redirect_stdout(io.StringIO()):
            code = exo_update.update_command(argparse.Namespace(dry_run=False))
        self.assertEqual(code, 1)

    def test_failed_import_still_offers_the_others(self):
        served = {"eXoDOS": DOS_NEW, "eXoWin3x": torrent("eXoWin3x", [("eXo/eXoWin3x/B.zip", 4)])}
        for outcome in (1, SystemExit(2)):
            self.put("os/exo/eXoDOS.torrent", DOS)
            self.put("os/exo/eXoWin3x.torrent", WIN3X)
            with mock.patch.object(exo_update.exo_torrent_import, "run", side_effect=[outcome, 0]) as run, \
                    mock.patch.object(exo_update, "fetch", lambda url: served[exo_update.stem(url)]), \
                    mock.patch.object(exo_update, "URLS", exo_update.URLS[:2]), mock.patch.object(ui, "ASSUME_YES", True), \
                    contextlib.redirect_stdout(io.StringIO()):
                code = exo_update.update_command(argparse.Namespace(dry_run=False))
            self.assertEqual(code, 1, outcome)
            self.assertEqual([c.args[0].stem for c in run.call_args_list], ["eXoDOS", "eXoWin3x"])

    def test_storage_error_lists_the_written_torrents_and_exits_3(self):
        served = {"eXoDOS": DOS_NEW, "eXoWin3x": torrent("eXoWin3x", [("eXo/eXoWin3x/B.zip", 4)])}
        real = exo_update._write
        writes = []

        def write(key, data):
            writes.append(key)
            if len(writes) == 2:
                raise OSError("share gone")
            real(key, data)
        out = io.StringIO()
        with mock.patch.object(exo_update, "_write", write), mock.patch.object(exo_update, "fetch", lambda url: served[exo_update.stem(url)]), \
                mock.patch.object(exo_update, "URLS", exo_update.URLS[:2]), mock.patch.object(ui, "ASSUME_YES", True), \
                mock.patch.object(exo_update.exo_torrent_import, "run") as run, contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                exo_update.update_command(argparse.Namespace(dry_run=False))
        self.assertEqual(cm.exception.code, 3)
        self.assertIn("sync-roms exo import 'eXoDOS'", out.getvalue())
        self.assertNotIn("'eXoWin3x'", out.getvalue())
        run.assert_not_called()

    def test_dry_run_writes_nothing(self):
        code, out, run = self.run_update({"eXoDOS": DOS_NEW}, dry_run=True)
        self.assertEqual(code, 0)
        self.assertIn("eXoDOS: updated", out)
        run.assert_not_called()
        with open(os.path.join(self.root, "os/exo/eXoDOS.torrent"), "rb") as f:
            self.assertEqual(f.read(), DOS)


class FetchTest(unittest.TestCase):
    def test_user_agent_and_timeout(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = b"data"
        with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
            self.assertEqual(exo_update.fetch("https://www.retro-exo.com/eXoDOS.torrent"), b"data")
        req = urlopen.call_args.args[0]
        self.assertEqual(req.get_header("User-agent"), f"sync-roms/{__version__}")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 60)


if __name__ == "__main__":
    unittest.main()
