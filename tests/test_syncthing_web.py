import contextlib
import io
import unittest
from unittest import mock

import helpers
from sync_roms import adb, android, cli, commands, picker, store, syncthing_web


class SyncthingWeb(helpers.DataDir):
    def setUp(self):
        super().setUp()
        self.opened = self.enterContext(mock.patch.object(syncthing_web.webbrowser, "open", return_value=True))
        self.enterContext(mock.patch.object(adb, "require", return_value="adb"))
        self.reconnect = self.enterContext(mock.patch.object(android, "reconnect"))
        self.names = {}
        self.enterContext(mock.patch.object(adb, "shell", side_effect=self.shell))
        self.pick = self.enterContext(mock.patch.object(picker, "filter_list", return_value=1))

    def shell(self, serial, *words, **kw):
        self.assertEqual(words, ("settings", "get", "global", "device_name"))
        name = self.names[serial]
        if isinstance(name, Exception):
            raise name
        return name + "\n"

    def devices(self, *devs):
        self.enterContext(mock.patch.object(adb, "devices", return_value=[adb.Device(*d) for d in devs]))

    def run_web(self, card=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = syncthing_web.run(card)
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def opened_urls(self):
        return [c.args[0] for c in self.opened.call_args_list]

    def test_card_opens_without_adb(self):
        store.write_cards({"My Spruce": {"layout": "spruce"}})
        with mock.patch.object(adb, "devices", side_effect=AssertionError("adb")), \
                mock.patch.object(adb, "require", side_effect=AssertionError("adb")):
            code, out, _ = self.run_web("My Spruce")
        self.assertEqual(code, 0)
        self.assertEqual(self.opened_urls(), ["https://my-spruce.local:8384"])
        self.assertIn("https://my-spruce.local:8384", out)
        self.reconnect.assert_not_called()

    def test_card_with_no_host_exits_1(self):
        store.write_cards({"!!!": {"layout": "spruce"}})
        code, _, err = self.run_web("!!!")
        self.assertEqual(code, 1)
        self.assertIn("no letter or digit", err)
        self.opened.assert_not_called()

    def test_one_device_opens_without_picker(self):
        self.devices(("s1", "device", "Pocket 5"))
        self.names = {"s1": "retro handheld"}
        code, out, _ = self.run_web()
        self.assertEqual(code, 0)
        self.reconnect.assert_called_once()
        self.pick.assert_not_called()
        self.assertEqual(self.opened_urls(), ["https://retro-handheld.local:8384"])

    def test_several_devices_use_the_picker(self):
        self.devices(("s1", "device", "Pocket 5"), ("s2", "device", "Thor"), ("s3", "offline", "Nova"))
        self.names = {"s1": "pocket", "s2": "thor"}
        code, out, _ = self.run_web()
        self.assertEqual(code, 0)
        self.assertEqual(self.pick.call_args.args[1], ["pocket.local  Pocket 5 (s1)", "thor.local  Thor (s2)"])
        self.assertEqual(self.opened_urls(), ["https://thor.local:8384"])
        self.assertIn("s3: offline", out)

    def test_esc_opens_nothing(self):
        self.devices(("s1", "device", "Pocket 5"), ("s2", "device", "Thor"))
        self.names = {"s1": "pocket", "s2": "thor"}
        self.pick.return_value = None
        code, _, _ = self.run_web()
        self.assertEqual(code, 0)
        self.opened.assert_not_called()

    def test_device_with_no_name_is_skipped(self):
        self.devices(("s1", "device", "Pocket 5"), ("s2", "device", "Thor"))
        self.names = {"s1": "null", "s2": "thor"}
        code, out, _ = self.run_web()
        self.assertEqual(code, 0)
        self.assertIn("Pocket 5 (s1): no device name", out)
        self.pick.assert_not_called()
        self.assertEqual(self.opened_urls(), ["https://thor.local:8384"])

    def test_no_named_device_exits_1(self):
        self.devices(("s1", "device", "Pocket 5"), ("s2", "unauthorized", "Thor"))
        self.names = {"s1": ""}
        code, _, err = self.run_web()
        self.assertEqual(code, 1)
        self.assertIn("No connected Android device with a .local name", err)
        self.opened.assert_not_called()

    def test_adb_error_on_one_device_is_skipped(self):
        self.devices(("s1", "device", "Pocket 5"), ("s2", "device", "Thor"))
        self.names = {"s1": adb.AdbError("device offline"), "s2": "thor"}
        code, _, err = self.run_web()
        self.assertEqual(code, 0)
        self.assertIn("Pocket 5 (s1): device offline", err)
        self.assertEqual(self.opened_urls(), ["https://thor.local:8384"])


class SyncthingCommand(helpers.DataDir):
    def test_st_alias_runs_the_command(self):
        for word in ("syncthing", "st"):
            with self.subTest(word=word), mock.patch.object(syncthing_web, "run", return_value=0) as ran, \
                    mock.patch.object(cli, "sync_card", side_effect=AssertionError("synced")), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.run([word, "Pocket"]), 0)
            ran.assert_called_once_with("Pocket")
        parser = commands.build_parser()
        self.assertIs(parser.parse_args(["st"]).fn, parser.parse_args(["syncthing"]).fn)
        self.assertIsNone(parser.parse_args(["st"]).card)

    def test_dry_run_refused(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            commands.run(["syncthing", "--dry-run"])
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
