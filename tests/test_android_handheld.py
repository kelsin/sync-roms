import unittest
from unittest import mock

import helpers
from sync_roms import adb, android_handheld, applied

RETROID = ["performance_mode", "fan_mode", "temp_abxy_layout_mode", "no_create_gamepad_button_layout", "trigger_input_mode"]


class Handheld(helpers.DataDir):
    def test_wanted_per_vendor(self):
        self.assertEqual(list(android_handheld.wanted("retroid-pocket-6")), RETROID)
        self.assertEqual(list(android_handheld.wanted("ayn-odin2")), RETROID + ["flip_button_layout"])
        self.assertEqual(android_handheld.wanted("retroid-x")["performance_mode"], "2")
        self.assertEqual(android_handheld.wanted("retroid-x")["fan_mode"], "4")

    def test_wanted_other_or_none(self):
        for device in ("anbernic-rg-sp", "full", "", None):
            self.assertEqual(android_handheld.wanted(device), {})

    def test_entries_read_null_as_missing(self):
        values = {"performance_mode": "null", "fan_mode": "4\n", "temp_abxy_layout_mode": "", "trigger_input_mode": "1"}
        with mock.patch.object(adb, "shell", lambda serial, *w: values.get(w[-1], "0")):
            got = android_handheld.entries("s", "retroid-x")
        self.assertEqual([e.key for e in got], RETROID)
        self.assertEqual([e.old for e in got], [None, "4", None, "0", "1"])
        self.assertEqual({e.where for e in got}, {"Handheld settings"})

    def test_apply_writes_only_changed_in_order(self):
        calls = []
        entries = [applied.Entry("Handheld settings", k, o, n, False)
                   for k, o, n in (("a", None, "2"), ("b", "4", "4"), ("c", "0", "1"))]
        with mock.patch.object(adb, "shell", lambda serial, *w: calls.append(w)):
            android_handheld.apply("s", entries)
        self.assertEqual(calls, [("settings", "put", "system", "a", "2"), ("settings", "put", "system", "c", "1")])


if __name__ == "__main__":
    unittest.main()
