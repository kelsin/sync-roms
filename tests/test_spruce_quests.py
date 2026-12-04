import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from helpers import http_error  # noqa: E402
from sync_roms import drivers, github, runtime, s3, spruce_quests, store, ui  # noqa: E402

PREFIX = "os/spruceos/apps/"
CONFIG = json.dumps({"label": "Quests", "icon": "quests.png", "pyuiEntry": "quests.app:run",
                     "description": "Quests from your play history", "hideInSimpleMode": False}).encode()
CORE = ("__init__", "activity", "assign", "board", "model", "progress", "store", "suggest")
RELEASE = {"App/Quests/config.json": CONFIG, "App/Quests/quests.png": b"png", "App/Quests/quests/__init__.py": b"",
           "App/Quests/quests/app.py": b"x",
           **{f"App/Quests/quests/core/{n}.py": b"x" for n in CORE},
           **{f"App/Quests/quests/ui/{n}.py": b"x" for n in ("__init__", "library", "screens")}}


def make_zip(members, symlink=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in members.items():
            if data is None:
                z.mkdir(name.rstrip("/"))
            else:
                z.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = 0o120777 << 16
            z.writestr(info, "target")
    return buf.getvalue()


def check(body):
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        spruce_quests.check(z)


class Names(unittest.TestCase):
    def test_stored_name(self):
        self.assertEqual(spruce_quests.stored_name("v0.1.0"), "Quests-v0.1.0.zip")
        with self.assertRaises(ValueError):
            spruce_quests.stored_name("nightly")


class Check(unittest.TestCase):
    def test_accepts_release(self):
        check(make_zip(RELEASE))
        check(make_zip({"App/Quests/": None, "App/Quests/quests/": None, **RELEASE}))

    def test_refuses(self):
        bad = {"parent": make_zip({**RELEASE, "../x": b"x"}), "absolute": make_zip({**RELEASE, "/abs": b"x"}),
               "outside": make_zip({**RELEASE, "Other/x": b"x"}), "outside dir": make_zip({**RELEASE, "Other/": None}),
               "symlink": make_zip(RELEASE, symlink="App/Quests/link"),
               "no config": make_zip({k: v for k, v in RELEASE.items() if not k.endswith("config.json")}),
               "list config": make_zip({**RELEASE, "App/Quests/config.json": b"[]"}),
               "no pyuiEntry": make_zip({**RELEASE, "App/Quests/config.json": b"{}"}),
               "colon": make_zip({**RELEASE, "App/Quests/C:/x": b"x"}),
               "file named Quests": make_zip({"App/Quests": b"x"})}
        if sys.platform != "win32":  # zipfile reads a\b as the safe a/b on Windows
            bad["backslash"] = make_zip({**RELEASE, "App/Quests/a\\b": b"x"})
        for label, body in bad.items():
            with self.subTest(label), self.assertRaises(ValueError):
                check(body)


class Refresh(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.storage = os.path.join(tmp, "storage")
        os.makedirs(self.storage)
        self.warned, self.downloads = [], []
        self.release = release("v0.2.0")
        self.body = make_zip(RELEASE)
        for p in (mock.patch.object(runtime, "ROOT", self.storage), mock.patch.object(ui, "warn", self.warned.append),
                  mock.patch.object(github, "json", self.fake_json), mock.patch.object(github, "get", self.fake_get)):
            self.enterContext(p)
        self.out = io.StringIO()

    def fake_json(self, url):
        self.assertEqual(url, "https://api.github.com/repos/kelsin/spruce-quests/releases/latest")
        if isinstance(self.release, Exception):
            raise self.release
        return self.release

    def fake_get(self, url, accept=None):
        self.downloads.append(url)
        return io.BytesIO(self.body)

    def put(self, name):
        path = os.path.join(self.storage, PREFIX, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"old")

    def names(self):
        d = os.path.join(self.storage, PREFIX)
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def run_refresh(self, dry_run=False):
        with contextlib.redirect_stdout(self.out):
            spruce_quests.refresh(dry_run)

    def test_stores_new_release(self):
        self.put("Quests-v0.1.0.zip")
        self.run_refresh()
        self.assertEqual(self.names(), ["Quests-v0.2.0.zip"])
        self.assertEqual(self.warned, [])
        self.assertIn("Quests-v0.1.0.zip", self.out.getvalue())
        self.assertIn("Quests-v0.2.0.zip", self.out.getvalue())

    def test_old_delete_failure_still_reports(self):
        self.put("Quests-v0.1.0.zip")
        with mock.patch.object(s3, "delete_keys", side_effect=OSError("nope")):
            self.run_refresh()
        self.assertEqual(len(self.warned), 1)
        self.assertIn("Quests-v0.1.0.zip", self.warned[0])
        self.assertIn("delete", self.warned[0])
        self.assertIn("Quests-v0.1.0.zip → Quests-v0.2.0.zip", self.out.getvalue())
        self.assertIn("Quests-v0.2.0.zip", self.names())

    def test_already_stored(self):
        self.put("Quests-v0.2.0.zip")
        self.run_refresh()
        self.assertEqual(self.downloads, [])
        with open(os.path.join(self.storage, PREFIX, "Quests-v0.2.0.zip"), "rb") as f:
            self.assertEqual(f.read(), b"old")

    def test_404_is_quiet(self):
        self.release = http_error(self, "u", 404, "not found")
        self.run_refresh()
        self.assertEqual((self.warned, self.names(), self.out.getvalue()), ([], [], ""))

    def test_other_error_warns(self):
        for err in (http_error(self, "u", 500, "boom"), OSError("down")):
            self.warned.clear()
            self.release = err
            self.run_refresh()
            self.assertEqual(len(self.warned), 1)
            self.assertIn("Quests", self.warned[0])
            self.assertEqual(self.names(), [])

    def test_bad_zip_not_stored(self):
        self.put("Quests-v0.1.0.zip")
        self.body = make_zip({**RELEASE, "Other/x": b"x"})
        self.run_refresh()
        self.assertEqual(len(self.warned), 1)
        self.assertEqual(self.names(), ["Quests-v0.1.0.zip"])

    def test_no_asset(self):
        self.release = release("v0.2.0", asset="other.zip")
        self.run_refresh()
        self.assertEqual(len(self.warned), 1)
        self.assertEqual(self.names(), [])

    def test_dry_run(self):
        self.run_refresh(dry_run=True)
        self.assertEqual((self.downloads, self.names()), ([], []))
        self.assertIn("would store", self.out.getvalue())
        self.assertIn("v0.2.0", self.out.getvalue())


def zip_with(marker, **extra):
    return make_zip({**RELEASE, "App/Quests/config.json": json.dumps({"pyuiEntry": "quests.app:run", "m": marker}).encode(), **extra})


class Install(helpers.CardDir):
    FIELD = "quests_app"

    def setUp(self):
        super().setUp()
        self.warned = []
        self.refresh = self.enterContext(mock.patch.object(spruce_quests, "refresh"))
        self.enterContext(mock.patch.object(drivers, "can_write", return_value=True))
        self.enterContext(mock.patch.object(ui, "warn", self.warned.append))
        store.update_card("c", layout="spruce")

    real_refresh = staticmethod(spruce_quests.refresh)

    def run_install(self, layout="spruce", dry_run=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.failures = spruce_quests.install("c", layout, self.card, dry_run)
        return out.getvalue()

    def config(self):
        with open(self.cp("App", "Quests", "config.json")) as f:
            return json.load(f)

    def test_installs_newest(self):
        for v in ("0.1.0", "0.10.0", "0.9.0"):
            self.put(f"{PREFIX}Quests-v{v}.zip", zip_with(v))
        self.run_install()
        self.assertEqual((self.failures, self.config()["m"], self.recorded()), (0, "0.10.0", "Quests-v0.10.0.zip"))
        self.assertTrue(os.path.isfile(self.cp("App", "Quests", "quests", "core", "board.py")))

    def test_replaces_old_folder(self):
        self.put(f"{PREFIX}Quests-v0.2.0.zip", zip_with("2"))
        os.makedirs(self.cp("App", "Quests"))
        with open(self.cp("App", "Quests", "stale.py"), "w") as f:
            f.write("x")
        os.makedirs(self.cp("Saves"))
        with open(self.cp("Saves", "spruce-quests.json"), "w") as f:
            f.write("mine")
        store.update_card("c", quests_app="Quests-v0.1.0.zip")
        self.run_install()
        self.assertFalse(os.path.exists(self.cp("App", "Quests", "stale.py")))
        self.assertEqual(self.config()["m"], "2")
        with open(self.cp("Saves", "spruce-quests.json")) as f:
            self.assertEqual(f.read(), "mine")

    def test_same_zip_skipped(self):
        self.put(f"{PREFIX}Quests-v0.2.0.zip", zip_with("2"))
        self.run_install()
        with mock.patch.object(s3, "download") as dl:
            self.run_install()
        dl.assert_not_called()

    def test_reinstalls_when_missing(self):
        self.put(f"{PREFIX}Quests-v0.2.0.zip", zip_with("2"))
        store.update_card("c", quests_app="Quests-v0.2.0.zip")
        self.run_install()
        self.assertEqual(self.config()["m"], "2")

    def test_other_layouts_untouched(self):
        self.put(f"{PREFIX}Quests-v0.2.0.zip", zip_with("2"))
        self.run_install(layout="onion")
        self.assertEqual((self.failures, os.path.exists(self.cp("App"))), (0, False))
        self.refresh.assert_not_called()

    def test_nothing_in_storage(self):
        self.run_install()
        self.assertEqual((self.failures, os.path.exists(self.cp("App")), self.recorded()), (0, False, None))

    def test_bad_zip_keeps_old(self):
        self.put(f"{PREFIX}Quests-v0.2.0.zip", make_zip({**RELEASE, "Other/x": b"x"}))
        os.makedirs(self.cp("App", "Quests"))
        with open(self.cp("App", "Quests", "old.py"), "w") as f:
            f.write("x")
        store.update_card("c", quests_app="Quests-v0.1.0.zip")
        self.run_install()
        self.assertEqual((self.failures, len(self.warned)), (1, 1))
        self.assertTrue(os.path.isfile(self.cp("App", "Quests", "old.py")))
        self.assertFalse(os.path.exists(self.cp("App", ".Quests.new")))
        self.assertEqual(self.recorded(), "Quests-v0.1.0.zip")

    def test_failed_replace_restores_old(self):
        self.put(f"{PREFIX}Quests-v0.2.0.zip", zip_with("2"))
        os.makedirs(self.cp("App", "Quests"))
        with open(self.cp("App", "Quests", "old.py"), "w") as f:
            f.write("x")
        store.update_card("c", quests_app="Quests-v0.1.0.zip")
        real = os.replace

        def replace(src, dst):
            if src.endswith(".Quests.new"):
                raise OSError("boom")
            return real(src, dst)
        with mock.patch.object(os, "replace", replace):
            self.run_install()
        self.assertEqual((self.failures, len(self.warned)), (1, 1))
        self.assertTrue(os.path.isfile(self.cp("App", "Quests", "old.py")))
        self.assertFalse(os.path.exists(self.cp("App", ".Quests.new")))
        self.assertFalse(os.path.exists(self.cp("App", ".Quests.old")))
        self.assertEqual(self.recorded(), "Quests-v0.1.0.zip")

    def test_dry_run(self):
        self.put(f"{PREFIX}Quests-v0.2.0.zip", zip_with("2"))
        out = self.run_install(dry_run=True)
        self.assertIn("would install", out)
        self.assertEqual((os.path.exists(self.cp("App")), self.recorded()), (False, None))
        self.refresh.assert_called_once_with(True)

    def test_refresh_only_with_write_access(self):
        with mock.patch.object(drivers, "can_write", return_value=False):
            self.run_install()
        self.refresh.assert_not_called()
        self.run_install()
        self.refresh.assert_called_once_with(False)

    def test_refresh_then_install_same_run(self):
        for p in (mock.patch.object(github, "json", return_value=release("v0.3.0")),
                  mock.patch.object(github, "get", return_value=io.BytesIO(zip_with("3")))):
            self.enterContext(p)
        self.enterContext(mock.patch.object(spruce_quests, "refresh", self.real_refresh))
        self.run_install()
        self.assertEqual((self.failures, self.config()["m"]), (0, "3"))


def release(tag, asset="quests.zip"):
    return {"tag_name": tag, "assets": [{"name": asset, "browser_download_url": f"https://x/{asset}"}]}


if __name__ == "__main__":
    unittest.main()
