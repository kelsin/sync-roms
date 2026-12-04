import contextlib
import io
import json
import os
import subprocess
import unittest
from unittest import mock

import helpers
from sync_roms import android_syncthing, local_ca, onepassword, spruce_syncthing, store, usersettings

LINK = "https://start.1password.com/open/i?a=ACCT&v=VAULT&i=ITEM&h=my.1password.com"
WHERE = ["ITEM", "--vault", "VAULT", "--account", "ACCT"]


class Op:
    """A fake `op`: answers `item get` with item, records `item edit`'s stdin."""

    def __init__(self, item, get_code=0, edit_code=0, stderr=""):
        self.item, self.get_code, self.edit_code, self.stderr = item, get_code, edit_code, stderr
        self.calls, self.edited = [], None

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        if argv[1:3] == ["item", "get"]:
            return subprocess.CompletedProcess(argv, self.get_code, json.dumps(self.item), self.stderr if self.get_code else "")
        self.edited = json.loads(kw["input"])
        return subprocess.CompletedProcess(argv, self.edit_code, "", self.stderr if self.edit_code else "")


class Base(helpers.DataDir):
    def setUp(self):
        super().setUp()
        usersettings.save_setting(onepassword.SETTING, LINK)
        self.enterContext(mock.patch.object(onepassword, "_NO_OP", set()))
        self.enterContext(mock.patch.object(onepassword.shutil, "which", lambda name: "/opt/homebrew/bin/op"))

    def add(self, op, hosts=("nova",)):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(onepassword.subprocess, "run", op), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            result = onepassword.add_websites(list(hosts))
        return result, out.getvalue(), err.getvalue()


class AddWebsites(Base):
    def item(self, *hrefs, **extra):
        return {"id": "ITEM", "title": "Syncthing", "urls": [{"label": "website", "href": h} for h in hrefs],
                "fields": [{"id": "password", "type": "CONCEALED", "value": "hunter2"}], **extra}

    def test_no_setting_does_nothing(self):
        usersettings.save_setting(onepassword.SETTING, None)
        op = mock.Mock()
        self.assertEqual(self.add(op), (True, "", ""))
        op.assert_not_called()

    def test_unparseable_setting_warns(self):
        usersettings.save_setting(onepassword.SETTING, "https://start.1password.com/open/i?a=ACCT")
        op = mock.Mock()
        result, _, err = self.add(op)
        self.assertFalse(result)
        self.assertIn("private link", err)
        op.assert_not_called()

    def test_missing_op_warns_once(self):
        op = mock.Mock()
        with mock.patch.object(onepassword.shutil, "which", lambda name: None):
            first, second = self.add(op), self.add(op)
        self.assertFalse(first[0])
        self.assertIn("brew install 1password-cli", first[2])
        self.assertIn("not added", first[2])
        self.assertEqual(second[2], "")
        op.assert_not_called()

    def test_present_url_is_not_edited(self):
        for href in ("https://nova.local:8384", "HTTPS://Nova.local:8384/"):
            with self.subTest(href=href):
                op = Op(self.item(href))
                result, out, err = self.add(op)
                self.assertEqual((result, err), (True, ""))
                self.assertIn("https://nova.local:8384 is already a website of Syncthing", out)
                self.assertEqual(len(op.calls), 1)

    def test_adds_the_url_with_json_on_stdin(self):
        op = Op(self.item("https://other.local:8384"))
        result, out, err = self.add(op)
        self.assertEqual((result, err), (True, ""))
        self.assertEqual(op.calls, [["op", "item", "get", *WHERE, "--format", "json"], ["op", "item", "edit", *WHERE]])
        self.assertEqual([u["href"] for u in op.edited["urls"]], ["https://other.local:8384", "https://nova.local:8384"])
        self.assertEqual(op.edited["urls"][-1]["label"], "website")
        self.assertIn("Added https://nova.local:8384 to Syncthing in 1Password", out)
        self.assertNotIn("hunter2", out + err)

    def test_item_without_urls_gets_the_list(self):
        item = self.item()
        del item["urls"]
        op = Op(item)
        self.assertTrue(self.add(op)[0])
        self.assertEqual(op.edited["urls"], [{"label": "website", "href": "https://nova.local:8384"}])

    def test_several_hosts_one_get_and_one_edit(self):
        op = Op(self.item("https://b.local:8384"))
        result, out, _ = self.add(op, ["a", "b", "c"])
        self.assertTrue(result)
        self.assertEqual([c[2] for c in op.calls], ["get", "edit"])
        self.assertEqual([u["href"] for u in op.edited["urls"]], ["https://b.local:8384", "https://a.local:8384", "https://c.local:8384"])
        self.assertIn("1 website(s) already in Syncthing", out)
        self.assertIn("Added https://a.local:8384", out)
        self.assertIn("Added https://c.local:8384", out)

    def test_passkey_item_is_not_edited(self):
        for extra in ({"fields": [{"id": "pk", "type": "PASSKEY"}]}, {"passkey": {"rp": "x"}}):
            with self.subTest(extra=extra):
                op = Op(self.item(**extra))
                result, _, err = self.add(op)
                self.assertFalse(result)
                self.assertIn("passkey", err)
                self.assertEqual(len(op.calls), 1)

    def test_op_failures_warn_without_raising(self):
        for op, message in ((Op({}, get_code=1, stderr="[ERROR] not signed in\n"), "couldn't read the item, websites not added: [ERROR] not signed in"),
                            (Op(self.item(), edit_code=1, stderr="[ERROR] denied\n"), "couldn't update the item, websites not added: [ERROR] denied"),
                            (mock.Mock(side_effect=OSError("boom")), "op couldn't run"),
                            (mock.Mock(return_value=subprocess.CompletedProcess([], 0, "{not json", "")), "couldn't be read"),
                            (mock.Mock(return_value=subprocess.CompletedProcess([], 0, "[]", "")), "couldn't be read")):
            with self.subTest(message=message):
                result, out, err = self.add(op)
                self.assertFalse(result)
                self.assertIn(message, err)
                self.assertNotIn("Added", out)


class Callers(helpers.DataDir):
    def setUp(self):
        super().setUp()
        self.add = self.enterContext(mock.patch.object(onepassword, "add_websites", return_value=True))

    def test_spruce_adds_only_when_the_cert_is_made(self):
        base = os.path.join(self.tmp.name, "card")
        for made in (True, False):
            with self.subTest(made=made), contextlib.redirect_stdout(io.StringIO()):
                self.add.reset_mock()
                spruce_syncthing.cert_writes("Nova", base, False)
                self.assertEqual(self.add.call_args_list, [mock.call(["nova"])] if made else [])

    def test_spruce_dry_run_adds_nothing(self):
        spruce_syncthing.cert_writes("Nova", os.path.join(self.tmp.name, "card"), True)
        self.add.assert_not_called()

    def test_android_adds_only_when_the_cert_is_made(self):
        for made in (True, False):
            with self.subTest(made=made), contextlib.redirect_stdout(io.StringIO()):
                self.add.reset_mock()
                self.assertIsNotNone(android_syncthing._cert_wanted("Retro Handheld", False, []))
                self.assertEqual(self.add.call_args_list, [mock.call(["retro-handheld"])] if made else [])


class Commands(helpers.Cmd):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(onepassword, "_NO_OP", set()))
        self.enterContext(mock.patch.object(onepassword.shutil, "which", lambda name: "/opt/homebrew/bin/op"))
        store.write_cards({"Nova": {"layout": "spruce"}})

    def test_config_cert_always_adds_its_host(self):
        with mock.patch.object(onepassword, "add_websites", return_value=True) as add:
            self.run_cmd("config", "cert", "Nova")
            self.run_cmd("config", "cert", "Nova")
        self.assertEqual(add.call_args_list, [mock.call(["nova"])] * 2)

    def test_config_1password_batches_every_cert(self):
        for host in ("zeta", "alpha", "nova"):
            local_ca.ensure_device_cert(host)
        usersettings.save_setting(onepassword.SETTING, LINK)
        op = Op({"title": "Syncthing", "urls": [{"href": "https://nova.local:8384"}]})
        with mock.patch.object(onepassword.subprocess, "run", op):
            code, out, err = self.run_cmd("config", "1password")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([c[2] for c in op.calls], ["get", "edit"])
        self.assertEqual([u["href"] for u in op.edited["urls"]],
                         ["https://nova.local:8384", "https://alpha.local:8384", "https://zeta.local:8384"])
        self.assertIn("1 website(s) already in Syncthing", out)

    def test_config_1password_without_certs(self):
        usersettings.save_setting(onepassword.SETTING, LINK)
        with mock.patch.object(onepassword.subprocess, "run") as run:
            code, out, _ = self.run_cmd("config", "1password")
        self.assertEqual(code, 0)
        self.assertIn("No device certificates yet", out)
        run.assert_not_called()

    def test_config_1password_without_setting_fails(self):
        code, _, err = self.run_cmd("config", "1password")
        self.assertEqual(code, 1)
        self.assertIn("config set syncthing_gui_1password", err)

    def test_config_1password_op_failure_exits_1(self):
        local_ca.ensure_device_cert("nova")
        usersettings.save_setting(onepassword.SETTING, LINK)
        with mock.patch.object(onepassword.subprocess, "run", Op({}, get_code=1, stderr="nope")):
            self.assertEqual(self.run_cmd("config", "1password")[0], 1)
        with mock.patch.object(onepassword.shutil, "which", lambda name: None):
            code, _, err = self.run_cmd("config", "1password")
        self.assertEqual(code, 1)
        self.assertIn("brew install 1password-cli", err)

    def test_config_1password_takes_no_arguments(self):
        self.assertEqual(self.run_cmd("config", "1password", "x")[0], 2)

    def test_config_set_checks_the_link(self):
        for bad in ("https://start.1password.com/open/i?a=A&v=V", "not a link"):
            with self.subTest(bad=bad):
                code, _, err = self.run_cmd("config", "set", onepassword.SETTING, bad)
                self.assertEqual(code, 2)
                self.assertIn("Copy private link", err)
        code, _, err = self.run_cmd("config", "set", onepassword.SETTING, LINK)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(usersettings.load_settings()[onepassword.SETTING], LINK)


if __name__ == "__main__":
    unittest.main()
