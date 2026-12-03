import itertools
import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import flash, winvol  # noqa: E402

SD = {"Number": 3, "Size": 32000000000, "Name": "Generic SD", "Volumes": [{"Letter": "E", "Label": "SPRUCE"}]}


def ps(value):
    return mock.patch.object(winvol, "_powershell", return_value=value)


class Volumes(unittest.TestCase):
    def test_volumes_parses_disks(self):
        with ps([SD]):
            self.assertEqual(winvol.volumes(), [flash.Disk("Disk3", 32000000000, "Generic SD", ("SPRUCE",), ("E:\\",))])

    def test_volumes_single_object_and_empty(self):
        with ps(SD):
            self.assertEqual(len(winvol.volumes()), 1)
        with ps(None):
            self.assertEqual(winvol.volumes(), [])
        with ps([]):
            self.assertEqual(winvol.volumes(), [])

    def test_volumes_skips_unlettered_and_excluded(self):
        with ps([{**SD, "Volumes": []}]):
            self.assertEqual(winvol.volumes(), [])
        with ps([SD]):
            self.assertEqual(winvol.volumes(exclude_drives={"e:"}), [])


class Unlettered(unittest.TestCase):
    def test_unlettered_partition_is_dropped(self):
        disk = {**SD, "Volumes": [{"Letter": "\u0000", "Label": ""}, {"Letter": "", "Label": ""}, SD["Volumes"][0]]}
        with ps([disk]):
            self.assertEqual(winvol.volumes()[0].mounts, ("E:\\",))
        with ps([{**SD, "Volumes": [{"Letter": "\u0000", "Label": ""}]}]):
            self.assertEqual(winvol.volumes(), [])

    def test_script_filters_letters_and_silences_errors(self):
        self.assertIn("'^[A-Za-z]$'", winvol.DISKS)
        self.assertTrue(winvol.DISKS.startswith("$ErrorActionPreference='SilentlyContinue'"))


class Label(unittest.TestCase):
    def test_label(self):
        with ps("SPRUCE") as p:
            self.assertEqual(winvol.label("E"), "SPRUCE")
            self.assertIn("'E'", p.call_args.args[0])
        for value in ("", None, ["x"]):
            with ps(value):
                self.assertIsNone(winvol.label("E"))

    def test_drive_of(self):
        self.assertEqual(winvol.drive_of("e:\\x"), "E")
        self.assertIsNone(winvol.drive_of("\\\\nas\\roms"))


class Labels(unittest.TestCase):
    def test_folder_for_label_case_insensitive_unicode(self):
        disks = [{**SD, "Volumes": [{"Letter": "E", "Label": "Spruce"}, {"Letter": "F", "Label": "Café"},
                                    {"Letter": "G", "Label": "it's"}]}]
        with ps(disks):
            self.assertEqual(winvol.folder_for_label("SPRUCE"), ["E:\\"])
            self.assertEqual(winvol.folder_for_label("café"), ["F:\\"])
            self.assertEqual(winvol.folder_for_label("IT'S"), ["G:\\"])
            self.assertEqual(winvol.folder_for_label("nope"), [])
        with ps(None):
            self.assertEqual(winvol.folder_for_label("SPRUCE"), [])

    def test_quote(self):
        self.assertEqual(winvol._quote("it's"), "it''s")


class Powershell(unittest.TestCase):
    def test_returns_none_on_failure(self):
        done = subprocess.CompletedProcess
        for kwargs in ({"side_effect": FileNotFoundError()},
                       {"return_value": done([], 1, "[]", "")},
                       {"return_value": done([], 0, "nope", "")}):
            with mock.patch.object(subprocess, "run", **kwargs):
                self.assertIsNone(winvol._powershell("x"))

    def test_returns_json(self):
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, '{"a": 1}', "")) as run:
            self.assertEqual(winvol._powershell("x"), {"a": 1})
        self.assertTrue(run.call_args.args[0][-1].endswith("x"))


class Removable(unittest.TestCase):
    def test_is_removable(self):
        with ps([SD]) as p:
            self.assertTrue(winvol.is_removable("E:\\Roms"))
            self.assertFalse(winvol.is_removable("C:\\x"))
            calls = p.call_count
            self.assertFalse(winvol.is_removable("\\\\nas\\roms"))
            self.assertEqual(p.call_count, calls)


class Eject(unittest.TestCase):
    def run_eject(self, exists, **patches):
        scripts = []

        def fake(script):
            scripts.append(script)
            return [SD] if script == winvol.DISKS else None

        with mock.patch.object(winvol, "_powershell", side_effect=fake), \
                mock.patch.object(os.path, "exists", return_value=exists), \
                mock.patch.object(winvol, "_quote", wraps=winvol._quote) as quote, \
                mock.patch.object(winvol.time, "sleep"):
            result = winvol.eject("E:\\")
        return result, scripts, quote

    def test_eject_success(self):
        result, scripts, quote = self.run_eject(False)
        self.assertTrue(result)
        joined = "\n".join(scripts)
        self.assertIn("Write-VolumeCache", joined)
        self.assertIn("Eject", joined)
        quote.assert_any_call("E")

    def test_eject_failure(self):
        with mock.patch.object(winvol.time, "monotonic", side_effect=itertools.count(0, 3)):
            result, _, _ = self.run_eject(True)
        self.assertFalse(result)


if __name__ == "__main__":
    unittest.main()
