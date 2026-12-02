import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import android_dolphin as dol, store  # noqa: E402

NOVA = "retroid-pocket-nova"


def fresh():
    return {r: None for r in dol.remotes(NOVA)}


class Data(unittest.TestCase):
    def test_shape(self):
        for v in store.repo_json("dolphin-controls")["vendors"]:
            self.assertIn(v["wiimote"], v["profiles"])
            for values in [v["gcpad"], *v["profiles"].values()]:
                self.assertTrue(all(isinstance(x, str) for x in values.values()))
            for values in v["profiles"].values():
                self.assertIn("Device", values)
            self.assertTrue(v["prefix"])


class Vendor(unittest.TestCase):
    def test_prefix(self):
        self.assertEqual(dol.vendor("retroid-pocket-6")["prefix"], "retroid-")
        self.assertIsNone(dol.vendor("ayn-thor"))
        self.assertIsNone(dol.vendor(None))

    def test_remotes(self):
        self.assertEqual(dol.remotes("ayn-thor"), [])
        r = dol.remotes(NOVA)
        self.assertIn(dol.WIIMOTE, r)
        self.assertIn(dol.PROFILES + "/Classic Controller.ini", r)
        self.assertIn(dol.PROFILES + "/Wii Remote Sideways.ini", r)


class Text(unittest.TestCase):
    def test_profile_text(self):
        self.assertEqual(dol.profile_text({"A": "1", "B": "2"}), "[Profile]\nA = 1\nB = 2\n")

    def test_middle_section_keeps_blank_line(self):
        t = "[A]\nx = 1\n\n[B]\nold = 1\nold2 = 2\n\n[C]\nz = 3\n"
        self.assertEqual(dol.replace_section(t, "B", {"k": "v"}), "[A]\nx = 1\n\n[B]\nk = v\n\n[C]\nz = 3\n")

    def test_last_section(self):
        self.assertEqual(dol.replace_section("[A]\nx = 1\n[B]\nold = 1", "B", {"k": "v"}), "[A]\nx = 1\n[B]\nk = v\n")

    def test_header_as_last_line_without_line_end(self):
        self.assertEqual(dol.replace_section("[Wiimote1]", "Wiimote1", {"k": "v"}), "[Wiimote1]\nk = v\n")
        self.assertEqual(dol.replace_section("[A]\r\n[B]", "B", {"k": "v"}), "[A]\r\n[B]\r\nk = v\r\n")

    def test_crlf(self):
        self.assertEqual(dol.replace_section("[A]\r\nx = 1\r\n\r\n[B]\r\ny = 2\r\n", "A", {"k": "v"}), "[A]\r\nk = v\r\n\r\n[B]\r\ny = 2\r\n")

    def test_missing_section_and_empty_text(self):
        self.assertEqual(dol.replace_section("[A]\nx = 1\n", "B", {"k": "v"}), "[A]\nx = 1\n\n[B]\nk = v\n")
        self.assertEqual(dol.replace_section("", "B", {"k": "v"}), "[B]\nk = v\n")


class Plan(unittest.TestCase):
    def test_fresh_device_writes_five(self):
        entries, writes = dol.plan(NOVA, fresh())
        self.assertEqual(len(writes), 5)
        self.assertEqual([e.key for e in entries],
                         ["profile Wii Remote + Nunchuk", "profile Classic Controller", "profile Wii Remote Sideways", "Wii Remote 1", "GameCube controller 1"])
        self.assertEqual([(e.old, e.new) for e in entries[3:]], [("unbound", "Wii Remote + Nunchuk"), ("unbound", "sync-roms binds")])
        self.assertIn("[Wiimote1]\nDevice = Android/1/Retroid Pocket Controller\n", writes[dol.WIIMOTE])
        side = writes[dol.profile_path("Wii Remote Sideways")]
        self.assertIn("Options/Sideways Wiimote = True", side)
        self.assertIn("Extension = None", side)

    def test_nova_like_state(self):
        texts = fresh()
        texts[dol.GCPAD] = "[GCPad1]\nDevice = x\nButtons/A = `Button B`\n"
        texts[dol.WIIMOTE] = "[Wiimote1]\nIMUAccelerometer/Up = `Accel Up`\n[Wiimote2]\nSource = 0\n"
        entries, writes = dol.plan(NOVA, texts)
        self.assertNotIn(dol.GCPAD, writes)
        self.assertEqual(len(writes), 4)
        self.assertNotIn("GameCube controller 1", [e.key for e in entries])
        self.assertTrue(writes[dol.WIIMOTE].endswith("[Wiimote2]\nSource = 0\n"))
        self.assertNotIn("IMUAccelerometer", writes[dol.WIIMOTE])

    def test_everything_right_writes_nothing(self):
        v = dol.vendor(NOVA)
        texts = {dol.profile_path(n): dol.profile_text(x) for n, x in v["profiles"].items()}
        texts[dol.WIIMOTE] = dol.replace_section("", "Wiimote1", v["profiles"][v["wiimote"]])
        texts[dol.GCPAD] = dol.replace_section("", "GCPad1", v["gcpad"])
        entries, writes = dol.plan(NOVA, texts)
        self.assertEqual(writes, {})
        self.assertTrue(all(e.old == e.new for e in entries))

    def test_changed_profile_is_other_binds(self):
        texts = fresh()
        texts[dol.profile_path("Classic Controller")] = "[Profile]\nA = 1\n"
        entries, writes = dol.plan(NOVA, texts)
        self.assertEqual(entries[1].old, "other binds")
        self.assertIn(dol.profile_path("Classic Controller"), writes)

    def test_non_retroid(self):
        self.assertEqual(dol.plan("ayn-thor", {}), ([], {}))


if __name__ == "__main__":
    unittest.main()
