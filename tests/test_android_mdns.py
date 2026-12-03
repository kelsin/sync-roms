import contextlib
import io
import unittest
from unittest import mock

import helpers
from sync_roms import adb, android, android_mdns


class Fake:
    def __init__(self, installed=True, name=None, granted=False):
        self.installed, self.name, self.granted, self.calls = installed, name, granted, []

    def shell(self, serial, *args, **kw):
        self.calls.append(args)
        if args[:4] == ("settings", "get", "global", "device_name"):
            return (self.name or "null") + "\n"
        if args[:3] == ("dumpsys", "package", android_mdns.PACKAGE) and self.granted:
            return f"    {android_mdns.SECURE}: {self.granted if isinstance(self.granted, str) else 'granted=true'}\n"
        return ""

    def version(self, serial, pkg):
        return 1 if self.installed else None


class Mdns(helpers.DataDir):
    def run_apply(self, fake, dry_run=False, wait=None):
        failed = []
        waited = []
        wait = wait or (lambda what, check: waited.append(what) or check())
        out = io.StringIO()
        with mock.patch.object(adb, "shell", fake.shell), \
                mock.patch.object(adb, "installed_version", fake.version), \
                mock.patch.object(android, "wait_for", wait), \
                contextlib.redirect_stdout(out):
            android_mdns.apply("S", "Odin SD", dry_run, failed)
        return out.getvalue(), failed, waited

    def test_host_sanitizes(self):
        self.assertEqual(android_mdns.host("Odin SD"), "odin-sd")
        self.assertEqual(android_mdns.host("a_b.c"), "a-b-c")

    def test_entries_old_and_new(self):
        with mock.patch.object(adb, "shell", Fake(name="old").shell):
            (e,) = android_mdns.entries("S", "Odin SD")
        self.assertEqual((e.key, e.old, e.new), ("device_name", "old", "odin sd"))

    def test_entries_null_is_none(self):
        with mock.patch.object(adb, "shell", Fake().shell):
            self.assertIsNone(android_mdns.entries("S", "X")[0].old)

    def test_real_run_waits_writes_and_starts(self):
        fake = Fake()
        out, failed, waited = self.run_apply(fake)
        self.assertEqual(waited, ["install android-mdns (from Obtainium)"])
        self.assertIn(("settings", "put", "global", "device_name", "odin sd"), fake.calls)
        self.assertIn(("am", "start", "-n", android_mdns.ACTIVITY), fake.calls)
        self.assertIn("odin-sd.local", out)
        self.assertEqual(failed, [])

    def test_grants_secure_settings_before_writing(self):
        fake = Fake()
        self.run_apply(fake)
        grant = ("pm", "grant", android_mdns.PACKAGE, android_mdns.SECURE)
        self.assertIn(grant, fake.calls)
        self.assertLess(fake.calls.index(grant), fake.calls.index(("settings", "put", "global", "device_name", "odin sd")))
        self.assertLess(fake.calls.index(grant), fake.calls.index(("am", "start", "-n", android_mdns.ACTIVITY)))

    def test_granted_secure_settings_not_granted_again(self):
        fake = Fake(granted=True)
        self.run_apply(fake)
        self.assertFalse([c for c in fake.calls if c[0] == "pm"])

    def test_granted_with_flags_counts(self):
        for line, granted in (("granted=true, flags=[ USER_SENSITIVE_WHEN_GRANTED ]", True), ("granted=false, flags=[ ]", False)):
            with self.subTest(line=line), mock.patch.object(adb, "shell", Fake(granted=line).shell):
                self.assertEqual(android_mdns.secure_granted("S"), granted)

    def test_dry_run_does_not_grant(self):
        fake = Fake()
        out, _, _ = self.run_apply(fake, dry_run=True)
        self.assertFalse([c for c in fake.calls if c[0] == "pm"])
        self.assertIn("WRITE_SECURE_SETTINGS", out)

    def test_unchanged_name_not_written_but_still_started(self):
        fake = Fake(name="odin sd")
        self.run_apply(fake)
        self.assertFalse([c for c in fake.calls if c[:2] == ("settings", "put")])
        self.assertIn(("am", "start", "-n", android_mdns.ACTIVITY), fake.calls)

    def test_not_installed_prints_hint_only(self):
        fake = Fake(installed=False)
        out, failed, _ = self.run_apply(fake, wait=lambda what, check: False)
        self.assertIn("isn't installed", out)
        self.assertIn("odin-sd.local", out)
        self.assertFalse([c for c in fake.calls if c[0] == "am" or c[:2] == ("settings", "put")])

    def test_dry_run_does_not_wait_write_or_start(self):
        fake = Fake()
        out, failed, waited = self.run_apply(fake, dry_run=True)
        self.assertEqual(waited, [])
        self.assertFalse([c for c in fake.calls if c[0] == "am" or c[:2] == ("settings", "put")])
        self.assertIn("would start android-mdns (odin-sd.local)", out)

    def test_adb_error_warns_and_fails(self):
        def boom(serial, *a, **k):
            raise adb.AdbError("nope")
        with mock.patch.object(adb, "installed_version", boom), \
                mock.patch.object(android, "wait_for", lambda w, c: c()), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            failed = []
            android_mdns.apply("S", "X", False, failed)
        self.assertEqual(failed, ["android-mdns"])


if __name__ == "__main__":
    unittest.main()
