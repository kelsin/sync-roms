import unittest
from unittest import mock

import helpers
from sync_roms import adb, android_handheld, applied

SYSTEM = ["screen_off_timeout"]
RETROID = ["performance_mode", "fan_mode", "temp_abxy_layout_mode", "no_create_gamepad_button_layout", "trigger_input_mode"]
NEW_RETROID = ["percent_80_charge_limit", "is_charging_separation", "joystick_light_enabled", "prevent_press_home_accidentally"]
REFRESH = ["peak_refresh_rate", "min_refresh_rate"]


class Handheld(helpers.DataDir):
    def test_wanted_per_vendor(self):
        self.assertEqual(list(android_handheld.wanted("retroid-pocket-6")), SYSTEM + RETROID + NEW_RETROID + REFRESH)
        self.assertEqual(list(android_handheld.wanted("ayn-odin2")), SYSTEM + RETROID + ["flip_button_layout"])
        self.assertEqual(android_handheld.wanted("retroid-x")["performance_mode"], "2")
        self.assertEqual(android_handheld.wanted("retroid-x")["fan_mode"], "4")

    def test_wanted_new_retroid_and_device_settings(self):
        nova = android_handheld.wanted("retroid-pocket-nova")
        self.assertEqual(list(nova), SYSTEM + RETROID + NEW_RETROID + REFRESH)
        self.assertEqual(nova["joystick_light_enabled"], "0,0")
        self.assertEqual(nova["peak_refresh_rate"], "120.00001")
        five = android_handheld.wanted("retroid-pocket-5")
        self.assertTrue(set(NEW_RETROID) <= set(five))
        self.assertFalse(set(REFRESH) & set(five))
        ayn = android_handheld.wanted("ayn-odin-2")
        self.assertFalse(set(NEW_RETROID) & set(ayn))
        self.assertFalse(set(REFRESH) & set(ayn))
        self.assertEqual(android_handheld.wanted("ayn-odin-3")["peak_refresh_rate"], "120.00001")
        self.assertEqual(android_handheld.wanted("retroid-pocket-6")["min_refresh_rate"], "120.00001")

    def test_dark_mode_entry(self):
        for night, old in (("1", "off"), ("2", "on"), ("0", "auto"), ("3", "custom"), ("null", None)):
            def shell(serial, *w):
                return night if w[-1] == "ui_night_mode" else "true\n" if w[0] == "locksettings" else "0"
            with mock.patch.object(adb, "shell", shell):
                got = android_handheld.entries("s", None)
            self.assertEqual(got[-2], applied.Entry("Handheld settings", "dark mode", old, "off", False))

    def test_apply_dark_mode(self):
        for old, runs in (("on", True), ("off", False)):
            calls = []
            entry = applied.Entry("Handheld settings", "dark mode", old, "off", False)
            with mock.patch.object(adb, "shell", lambda serial, *w: calls.append(w)):
                android_handheld.apply("s", [entry])
            self.assertEqual(calls, [("cmd", "uimode", "night", "no")] if runs else [])

    def test_wanted_other_or_none(self):
        for device in ("anbernic-rg-sp", "full", "", None):
            self.assertEqual(android_handheld.wanted(device), {"screen_off_timeout": "1800000"})

    def test_entries_read_null_as_missing(self):
        values = {"performance_mode": "null", "fan_mode": "4\n", "temp_abxy_layout_mode": "", "trigger_input_mode": "1"}
        def shell(serial, *w):
            return "0\n" if w[:2] == ("locksettings", "get-disabled") else values.get(w[-1], "0")
        with mock.patch.object(adb, "shell", shell):
            got = android_handheld.entries("s", "retroid-x")
        self.assertEqual([e.key for e in got], SYSTEM + RETROID + NEW_RETROID + ["do not disturb", "lock screen", "dark mode",
                                                                              "adb authorization timeout"])
        self.assertEqual([e.old for e in got[1:6]], [None, "4", None, "0", "1"])
        self.assertEqual({e.where for e in got}, {"Handheld settings"})

    def test_dnd_and_lock_entries(self):
        for zen, old in (("0", "off"), ("1", "priority"), ("2", "total silence"), ("3", "alarms only"), ("7", None), ("null", None)):
            for disabled, lock in (("true\n", "off"), ("false\n", "on")):
                def shell(serial, *w):
                    return disabled if w[0] == "locksettings" else zen if w[-1] == "zen_mode" else "1800000"
                with mock.patch.object(adb, "shell", shell):
                    got = android_handheld.entries("s", None)
                self.assertEqual(got[-4], applied.Entry("Handheld settings", "do not disturb", old, "priority", False))
                self.assertEqual(got[-3], applied.Entry("Handheld settings", "lock screen", lock, "off", False))

    def test_apply_dnd_priority_and_lock(self):
        calls = []
        entries = [applied.Entry("Handheld settings", "do not disturb", "off", "priority", False),
                   applied.Entry("Handheld settings", "lock screen", "on", "off", False)]
        def shell(serial, *w, check=True):
            calls.append(w)
            return "true\n"
        with mock.patch.object(adb, "shell", shell):
            android_handheld.apply("s", entries)
        self.assertEqual(calls[0], ("cmd", "notification", "set_dnd", "priority"))
        self.assertEqual(calls[1], ("locksettings", "set-disabled", "true"))

    def test_apply_writes_only_changed_in_order(self):
        calls = []
        entries = [applied.Entry("Handheld settings", k, o, n, False)
                   for k, o, n in (("a", None, "2"), ("b", "4", "4"), ("c", "0", "1"))]
        with mock.patch.object(adb, "shell", lambda serial, *w: calls.append(w)):
            android_handheld.apply("s", entries)
        self.assertEqual(calls, [("settings", "put", "system", "a", "2"), ("settings", "put", "system", "c", "1")])

    def _entries(self, timeout="0"):
        def shell(serial, *w):
            if w[-1] == "adb_allowed_connection_time":
                return timeout + "\n"
            return "true\n" if w[0] == "locksettings" else "0"
        with mock.patch.object(adb, "shell", shell):
            return android_handheld.entries("s", None)

    def test_adb_timeout_entry(self):
        for value, old in (("0", "off"), ("604800000", "on"), ("null", "on"), ("", "on")):
            got = self._entries(timeout=value)
            self.assertEqual(got[-1], applied.Entry("Handheld settings", "adb authorization timeout", old, "off", False))

    def test_apply_adb_timeout(self):
        for old, runs in (("on", True), ("off", False)):
            calls = []
            entry = applied.Entry("Handheld settings", "adb authorization timeout", old, "off", False)
            with mock.patch.object(adb, "shell", lambda serial, *w: calls.append(w)):
                android_handheld.apply("s", [entry])
            self.assertEqual(calls, [("settings", "put", "global", "adb_allowed_connection_time", "0")] if runs else [])

    def test_tile_enabled(self):
        cls = android_handheld.TILE_CLASS
        short = "com.android.settings/.development.qstile.DevelopmentTiles$WirelessDebugging"
        resolver = f"Service Resolver Table:\n  Non-Data Actions:\n      android.service.quicksettings.action.QS_TILE:\n        1a2b {short} filter 3c4d\n"
        def user(n, disabled=(), enabled=()):
            text = f"    User {n}: installed=true hidden=false\n      gids=[3003]\n"
            if disabled:
                text += "      disabledComponents:\n" + "".join(f"        {c}\n" for c in disabled)
            if enabled:
                text += "      enabledComponents:\n" + "".join(f"        {c}\n" for c in enabled)
            return text + "      runtime permissions:\n        android.permission.X: granted=true\n"
        other = "com.android.settings.development.qstile.DevelopmentTiles$ShowLayout"
        for dump, want in ((resolver + user(0, enabled=[other, cls]), True),
                           (resolver + user(0, enabled=[other]) + user(10, enabled=[cls]), True),
                           (resolver + user(0, enabled=[other]), False),
                           (resolver + user(0, disabled=[cls], enabled=[other]), False),
                           (f"  {cls}\n" + user(0, enabled=[other]) + f"    {cls}\n", False),
                           ("", False)):
            with mock.patch.object(adb, "shell", lambda serial, *w: dump):
                self.assertEqual(android_handheld.tile_enabled("s"), want, dump)

    def test_check_tile_warns_only_when_off(self):
        calls = []
        for enabled, warns in ((True, False), (False, True)):
            with mock.patch.object(android_handheld, "tile_enabled", lambda serial: enabled), \
                    mock.patch("sync_roms.ui.warn") as warn, \
                    mock.patch.object(adb, "shell", lambda serial, *w, check=True: calls.append(w)):
                android_handheld.check_tile("s")
            self.assertEqual(warn.called, warns)
            if warns:
                self.assertIn("Quick settings developer tiles", warn.call_args[0][0])
        self.assertEqual(calls, [])

    def test_apply_unchanged_timeout_writes_nothing(self):
        calls = []
        entry = applied.Entry("Handheld settings", "adb authorization timeout", "off", "off", False)
        with mock.patch.object(adb, "shell", lambda serial, *w, check=True: calls.append(w)):
            android_handheld.apply("s", [entry])
        self.assertEqual(calls, [])

if __name__ == "__main__":
    unittest.main()
