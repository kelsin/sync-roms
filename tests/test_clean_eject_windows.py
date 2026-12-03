import contextlib
import io
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import clean, flash, format_card, mount, picker, runtime, unmount, winvol  # noqa: E402

DISK = flash.Disk("Disk3", 1, "SD", ("A",), ("E:\\",))


class Eject(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, clean, "_eject_root", clean._eject_root)
        self.enterContext(mock.patch.object(sys, "platform", "win32"))
        self.calls = []
        self.removable = True
        self.ejected = True
        self.enterContext(mock.patch.object(winvol, "is_removable", side_effect=lambda p: self.removable))
        self.enterContext(mock.patch.object(winvol, "eject", side_effect=lambda p: self.calls.append("eject") or self.ejected))
        self.enterContext(mock.patch.object(os, "chdir", side_effect=lambda p: self.calls.append(("chdir", p))))
        self.enterContext(mock.patch.dict(os.environ, {"SystemDrive": "C:"}))
        clean._eject_root = "E:\\"

    def go(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()) as err:
            ok = clean.eject()
        return ok, out.getvalue(), err.getvalue()

    def test_not_removable_is_noop(self):
        self.removable = False
        self.assertTrue(self.go()[0])
        self.assertEqual(self.calls, [])

    def test_unset_root(self):
        clean._eject_root = None
        self.assertTrue(self.go()[0])
        self.assertEqual(self.calls, [])

    def test_success_changes_directory_first(self):
        ok, out, _ = self.go()
        self.assertTrue(ok)
        self.assertEqual(self.calls, [("chdir", "C:\\"), "eject"])
        self.assertIn("Safe to remove", out)

    def test_failure_prints_advice(self):
        self.ejected = False
        ok, _, err = self.go()
        self.assertFalse(ok)
        self.assertIn("lose anything using the card", err)


class Commands(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, runtime, "ROOT", runtime.ROOT)
        self.addCleanup(setattr, clean, "_clean_root", clean._clean_root)
        self.addCleanup(setattr, clean, "_eject_root", clean._eject_root)
        runtime.ROOT = None
        self.enterContext(mock.patch.object(sys, "platform", "win32"))
        self.disks = [DISK]
        self.cleaned, self.roots = [], []
        self.vols = self.enterContext(mock.patch.object(winvol, "volumes", side_effect=lambda ex=(): self.disks))
        self.enterContext(mock.patch.object(picker, "filter_list", return_value=0))
        self.enterContext(mock.patch.object(clean, "clean_dirs", side_effect=lambda: self.cleaned.append(clean._clean_root)))
        self.enterContext(mock.patch.object(clean, "eject", side_effect=lambda: self.roots.append(clean._eject_root) or True))

    def run_cmd(self, mod, **kw):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = mod.run(types.SimpleNamespace(dry_run=kw.get("dry_run", False)))
        return code, out.getvalue()

    def test_unmount(self):
        runtime.ROOT = "D:\\roms"
        code, _ = self.run_cmd(unmount)
        self.assertEqual(code, 0)
        self.assertEqual(self.cleaned, ["E:\\"])
        self.assertEqual(self.roots, ["E:\\"])
        self.assertEqual(self.vols.call_args.args[0], {"D:"})
        self.assertIsNone(clean._eject_root)

    def test_unmount_no_disks(self):
        self.disks = []
        self.assertEqual(self.run_cmd(unmount)[0], 1)

    def test_unmount_dry_run(self):
        code, out = self.run_cmd(unmount, dry_run=True)
        self.assertEqual(code, 0)
        self.assertIn("Would tidy", out)
        self.assertEqual(self.roots, [])

    def test_mount(self):
        with mock.patch("subprocess.run") as sp:
            code, out = self.run_cmd(mount)
        self.assertEqual(code, 0)
        self.assertIn("re-insert", out)
        sp.assert_not_called()

    def test_format_flash_message(self):
        for mod in (format_card, flash):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(mod.run(types.SimpleNamespace(dry_run=False)), 1)
            self.assertIn("balenaEtcher", err.getvalue())


if __name__ == "__main__":
    unittest.main()
