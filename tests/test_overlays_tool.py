import helpers  # noqa: F401  (isolate first)
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from sync_roms import inventory, s3, ui, usersettings

ov = helpers.load_script(os.path.join(os.path.dirname(__file__), "..", "tools", "overlays.py"))
BASE = "os/overlays/640x480/germantacos/"


class Collect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = tmp.name
        os.makedirs(os.path.join(self.src, "640-480"))

    def write(self, name, data="x", folder="640-480"):
        with open(os.path.join(self.src, folder, name), "w") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def overlay(self, stem, sys_id="gbasp", cfg=None, pics=None, meta=None):
        self.write(stem + ".json", {"sys": sys_id, **(meta or {})})
        pics = [stem + ".png"] if pics is None else pics
        self.write(stem + ".cfg", cfg if cfg is not None else
                   "\n".join([f"overlays = {len(pics)}"] + [f"overlay{i}_overlay = {p}" for i, p in enumerate(pics)]))
        for p in pics:
            if not p.startswith("."):
                self.write(p, "png")

    def test_collect_maps_systems_and_folders(self):
        self.overlay("640-480-gbasp-1")
        wanted, problems = ov.collect(self.src)
        self.assertEqual(sorted(wanted), [BASE + "gba/640-480-gbasp-1.cfg", BASE + "gba/640-480-gbasp-1.png"])
        self.assertEqual(problems, [])
        with open(wanted[BASE + "gba/640-480-gbasp-1.png"]) as f:
            self.assertEqual(f.read(), "png")

    def test_collect_pairs_by_stem_not_json_cfg_field(self):
        self.overlay("a", meta={"cfg": "b.cfg"})
        wanted, problems = ov.collect(self.src)
        self.assertIn(BASE + "gba/a.cfg", wanted)
        self.assertEqual(problems, [])

    def test_collect_keeps_pictures_a_cfg_names(self):
        self.overlay("a", pics=["a.png", "shadow.png"], cfg='overlays = 2\noverlay0_overlay = "a.png"\n'
                                                           'overlay1_overlay = shadow.png\n')
        wanted, _ = ov.collect(self.src)
        self.assertEqual(sorted(wanted), [BASE + "gba/a.cfg", BASE + "gba/a.png", BASE + "gba/shadow.png"])

    def test_collect_keeps_descriptor_pictures(self):
        self.overlay("a", pics=["a.png", "btn.png"], cfg='overlays = 1\noverlay0_overlay = "a.png"\n'
                                                        'overlay0_desc0 = "a,0.5,0.5,rect,0.1,0.1"\noverlay0_desc0_overlay = btn.png\n')
        wanted, problems = ov.collect(self.src)
        self.assertEqual(sorted(wanted), [BASE + "gba/a.cfg", BASE + "gba/a.png", BASE + "gba/btn.png"])
        self.assertEqual(problems, [])

    def test_collect_drops_unused_pictures(self):
        self.write("x.png", "png")
        self.assertEqual(ov.collect(self.src), ({}, []))

    def test_collect_reports_missing_picture(self):
        self.overlay("a")
        os.remove(os.path.join(self.src, "640-480", "a.png"))
        wanted, problems = ov.collect(self.src)
        self.assertEqual(wanted, {})
        self.assertEqual(len(problems), 1)
        self.assertIn("a.cfg", problems[0])

    def test_collect_reports_unknown_sys_and_skips_gcn(self):
        self.overlay("z", sys_id="zzz")
        self.overlay("g", sys_id="gcn")
        wanted, problems = ov.collect(self.src)
        self.assertEqual(wanted, {})
        self.assertEqual(len(problems), 1)
        self.assertIn("zzz", problems[0])

    def test_collect_picture_path_outside_folder_is_missing(self):
        self.overlay("a", pics=[], cfg="overlay0_overlay = ../x.png\n")
        self.write("x.png", "png", folder=".")
        wanted, problems = ov.collect(self.src)
        self.assertEqual(wanted, {})
        self.assertEqual(len(problems), 1)


    def test_collect_reports_cfg_without_json(self):
        self.write("a.cfg", "overlay0_overlay = a.png\n")
        wanted, problems = ov.collect(self.src)
        self.assertEqual(wanted, {})
        self.assertEqual(len(problems), 1)
        self.assertIn("a.cfg", problems[0])


class Plan(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.enterContext(mock.patch.object(usersettings, "apply_settings"))
        self.tmp2 = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp2.cleanup)

    def local(self, name, data):
        path = os.path.join(self.tmp2.name, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def wanted(self):
        return {BASE + "gba/same.cfg": self.local("same", b"aaaa"), BASE + "gba/diff.cfg": self.local("diff", b"bbbb"),
                BASE + "gba/new.cfg": self.local("new", b"cc")}

    def stored(self):
        self.put(BASE + "gba/same.cfg", b"aaaa")
        self.put(BASE + "gba/diff.cfg", b"xxxx")
        self.put(BASE + "gba/stale.cfg", b"s")
        self.put("os/overlays/640x480/custom/gba/mine.cfg", b"m")

    def test_plan_new_changed_removed(self):
        self.stored()
        self.assertEqual(ov.plan(self.wanted()), {"upload": [BASE + "gba/diff.cfg", BASE + "gba/new.cfg"],
                                                  "delete": [BASE + "gba/stale.cfg"], "same": 1})

    def test_apply_uploads_and_deletes_after_one_question(self):
        self.stored()
        wanted = self.wanted()
        out = io.StringIO()
        with mock.patch.object(ov, "download", return_value="top"), mock.patch.object(ov, "_collect", return_value=(wanted, [], set())), \
                mock.patch.object(s3, "put_file") as put, mock.patch.object(s3, "delete_keys", return_value=[]) as rm, \
                mock.patch.object(ui, "confirm", return_value=True) as ask, contextlib.redirect_stdout(out), \
            mock.patch.object(ui, "has_terminal", return_value=True):
            self.assertEqual(ov.main(["apply"]), 0)
        self.assertEqual([c.args[0] for c in put.call_args_list], [BASE + "gba/diff.cfg", BASE + "gba/new.cfg"])
        rm.assert_called_once_with([BASE + "gba/stale.cfg"])
        ask.assert_called_once()

    def test_problem_stems_files_are_not_deleted(self):
        self.stored()
        src = tempfile.mkdtemp(dir=self.tmp2.name)
        os.makedirs(os.path.join(src, "640-480"))
        for n, d in (("stale.json", '{"sys": "zzz"}'), ("stale.cfg", "overlay0_overlay = stale.png\n")):
            with open(os.path.join(src, "640-480", n), "w") as f:
                f.write(d)
        wanted, problems, protected = ov._collect(src)
        self.assertTrue(problems)
        self.assertEqual(ov.plan(self.wanted(), protected)["delete"], [])

    def test_empty_wanted_deletes_nothing(self):
        self.stored()
        self.assertEqual(ov.plan({})["delete"], [])
        with mock.patch.object(ov, "download", return_value="top"), \
                mock.patch.object(ov, "_collect", return_value=({}, [], set())), \
                mock.patch.object(s3, "delete_keys") as rm, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ov.main(["apply", "--yes"]), 1)
        rm.assert_not_called()

    def test_apply_without_terminal_needs_yes(self):
        with mock.patch.object(ui, "has_terminal", return_value=False), self.assertRaises(SystemExit), \
                contextlib.redirect_stderr(io.StringIO()):
            ov.main(["apply"])


if __name__ == "__main__":
    unittest.main()
