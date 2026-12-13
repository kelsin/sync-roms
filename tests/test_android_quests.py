import contextlib
import io
import unittest
from unittest import mock

import helpers
from sync_roms import adb, android, android_quests, ui

SETTINGS = "/storage/ABCD-1234/ES-DE/settings/es_settings.xml"
HEAD = '<?xml version="1.0"?>\n'
OFF = HEAD + '<bool name="CustomEventScripts" value="false" />\n'
ON = HEAD + android_quests.SCRIPTS_ON + "\n"


class Fake:
    def __init__(self, installed=True, sdk="34", usage="allow", storage="allow", notify=True, text=OFF, running=False, fail=None):
        self.installed, self.sdk, self.usage, self.storage, self.notify = installed, sdk, usage, storage, notify
        self.text, self.running, self.fail = text, running, fail
        self.calls, self.pushed, self.pulls = [], [], 0

    def shell(self, serial, *args, **kw):
        self.calls.append(args)
        if self.fail:
            raise adb.AdbError(self.fail)
        if args[:2] == ("getprop", "ro.build.version.sdk"):
            return self.sdk + "\n"
        if args[:2] == ("appops", "get"):
            mode = self.storage if args[3] == "MANAGE_EXTERNAL_STORAGE" else self.usage
            return f"{args[3]}: {mode}\n"
        if args[:2] == ("dumpsys", "package"):
            return f"    {android_quests.NOTIFY}: granted={'true' if self.notify else 'false'}\n"
        return ""

    def is_file(self, serial, path):
        return self.text is not None

    def pull(self, serial, remote, local):
        self.pulls += 1
        if isinstance(self.text, bytes):
            with open(local, "wb") as f:
                f.write(self.text)
            return
        with open(local, "w") as f:
            f.write(self.text)

    def push(self, serial, local, remote):
        with open(local) as f:
            self.pushed.append((remote, f.read()))

    def version(self, serial, pkg):
        return 1 if self.installed else None


class Quests(helpers.DataDir):
    def run_apply(self, fake, dry_run=False, confirm=True):
        failed, asked = [], []
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(adb, "shell", fake.shell), \
                mock.patch.object(adb, "is_file", fake.is_file), \
                mock.patch.object(adb, "pull", fake.pull), \
                mock.patch.object(adb, "push", fake.push), \
                mock.patch.object(adb, "installed_version", fake.version), \
                mock.patch.object(adb, "shell_ok", lambda s, *a: fake.running), \
                mock.patch.object(ui, "confirm", lambda q, default=True: asked.append(q) or confirm), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            android_quests.apply("S", "ABCD-1234", dry_run, failed)
        return out.getvalue() + err.getvalue(), failed, asked

    def sets(self, fake):
        return [c for c in fake.calls if c[:2] in (("appops", "set"), ("pm", "grant"), ("am", "force-stop"), ("am", "start"))]

    def test_not_installed_hints_and_writes_nothing(self):
        fake = Fake(installed=False)
        out, failed, _ = self.run_apply(fake)
        self.assertIn("Quests isn't installed", out)
        self.assertEqual((fake.calls, fake.pushed, failed), ([], [], []))

    def test_missing_permissions_are_set_on_a_real_run(self):
        fake = Fake(usage="default", storage="default", notify=False, text=ON)
        out, failed, _ = self.run_apply(fake)
        self.assertEqual(self.sets(fake), [
            ("appops", "set", android_quests.PACKAGE, "MANAGE_EXTERNAL_STORAGE", "allow"),
            ("appops", "set", android_quests.PACKAGE, "GET_USAGE_STATS", "allow"),
            ("pm", "grant", android_quests.PACKAGE, android_quests.NOTIFY)])
        self.assertIn("usage access = allow", out)
        self.assertEqual(failed, [])

    def test_dry_run_changes_nothing(self):
        fake = Fake(usage="default", storage="default", notify=False)
        out, _, asked = self.run_apply(fake, dry_run=True)
        self.assertEqual((self.sets(fake), fake.pushed, asked), ([], [], []))
        self.assertIn("would set   ES-DE custom event scripts = on", out)

    def test_sdk_32_has_no_notifications_entry(self):
        with mock.patch.object(adb, "shell", Fake(sdk="32").shell):
            keys = [e.key for e, _ in android_quests.entries("S")]
        self.assertEqual(keys, ["all files access", "usage access"])

    def test_all_set_writes_nothing(self):
        fake = Fake(text=ON)
        out, failed, asked = self.run_apply(fake)
        self.assertEqual((self.sets(fake), fake.pushed, asked, failed), ([], [], [], []))

    def test_enable_scripts(self):
        self.assertEqual(android_quests.enable_scripts(OFF), ON)
        self.assertEqual(android_quests.enable_scripts(HEAD), ON)
        self.assertEqual(android_quests.enable_scripts(HEAD.rstrip("\n")), ON)
        self.assertTrue(android_quests.scripts_on(ON))
        self.assertFalse(android_quests.scripts_on(OFF))
        self.assertFalse(android_quests.scripts_on(HEAD))

    def test_writes_without_asking_when_esde_is_closed(self):
        fake = Fake()
        out, _, asked = self.run_apply(fake)
        self.assertEqual((fake.pushed, asked), ([(SETTINGS, ON)], []))
        self.assertEqual(self.sets(fake), [])
        self.assertIn("ES-DE custom event scripts = on", out)

    def test_unreadable_settings_file_fails_only_quests(self):
        out, failed, _ = self.run_apply(Fake(text=b"\xff\xfe not utf-8"))
        self.assertIn("Quests:", out)
        self.assertEqual(failed, ["Quests"])

    def test_running_esde_is_closed_after_confirm(self):
        fake = Fake(running=True)
        _, _, asked = self.run_apply(fake)
        self.assertEqual(len(asked), 1)
        self.assertEqual(fake.pushed, [(SETTINGS, ON)])
        self.assertEqual(fake.pulls, 2)
        self.assertEqual([c[:2] for c in self.sets(fake)], [("am", "force-stop"), ("am", "start")])

    def test_declining_leaves_esde_and_the_file(self):
        fake = Fake(running=True)
        out, _, _ = self.run_apply(fake, confirm=False)
        self.assertEqual((fake.pushed, self.sets(fake)), ([], []))
        self.assertIn("Left ES-DE's custom event scripts off", out)
        self.assertNotIn("ES-DE custom event scripts =", out)

    def test_no_settings_file_hints_and_still_applies_permissions(self):
        fake = Fake(text=None, usage="default")
        out, failed, _ = self.run_apply(fake)
        self.assertIn("open ES-DE once", out)
        self.assertIn(("appops", "set", android_quests.PACKAGE, "GET_USAGE_STATS", "allow"), fake.calls)
        self.assertEqual((fake.pushed, failed), ([], []))

    def test_adb_error_warns_and_fails(self):
        out, failed, _ = self.run_apply(Fake(fail="boom"))
        self.assertIn("Quests: boom", out)
        self.assertEqual(failed, ["Quests"])


if __name__ == "__main__":
    unittest.main()
