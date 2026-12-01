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
from helpers import http_error  # noqa: E402
from sync_roms import android_releases, github, runtime, ui  # noqa: E402

PREFIX = "os/android/APKs/"
EDEN = {"id": "eden", "name": "Eden", "feed": "https://feed.example/release.json",
        "asset": r"^Eden-Android-v[\d.]+-standard\.apk$", "file": "{asset}", "owns": r"^Eden-Android-.*\.apk$"}
OBT = {"id": "obtainium", "name": "Obtainium", "repo": "o/obtainium",
       "asset": r"^app-arm64-v8a-release\.apk$", "file": "obtainium-{tag}.apk", "owns": r"^obtainium(-[^/]+)?\.apk$"}
PACK = {"id": "obtainium-emulation-pack", "name": "Obtainium Emulation Pack", "repo": "o/pack",
        "asset": r"^obtainium-emulation-pack-v[\d.]+\.json$", "file": "{asset}",
        "owns": r"^obtainium-emulation-pack-v[\d.]+\.json$"}
GBA = {"id": "gba-ds", "name": "gba-ds", "repo": "o/gba",
       "asset": r"^gba-ds-v[\d.]+-android\.apk$", "file": "{asset}", "owns": r"^gba-ds-v.*-android\.apk$"}


def release(tag, *assets):
    return {"tag_name": tag, "assets": [{"name": a, "browser_download_url": f"https://x/{a}", "size": 1} for a in assets]}


def apk_body(manifest=True):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("AndroidManifest.xml" if manifest else "other.txt", "x")
    return buf.getvalue()


class Names(unittest.TestCase):
    def test_stored_name(self):
        self.assertEqual(android_releases.stored_name(OBT, "v1.7.5", "app-arm64-v8a-release.apk"), "obtainium-v1.7.5.apk")
        self.assertEqual(android_releases.stored_name(EDEN, "v0.2.1", "Eden-Android-v0.2.1-standard.apk"),
                         "Eden-Android-v0.2.1-standard.apk")
        self.assertEqual(android_releases.stored_name(OBT, "v1/2 b", "app-arm64-v8a-release.apk"), "obtainium-v1_2_b.apk")

    def test_load(self):
        self.assertEqual({s["id"] for s in android_releases.load()}, {"obtainium"})


class Refresh(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.storage = os.path.join(tmp, "storage")
        self.mirror = os.path.join(tmp, "mirror")
        os.makedirs(self.storage)
        self.warned, self.calls, self.downloads = [], [], []
        self.releases = {}  # repo or feed URL -> release list/dict or an exception
        self.bodies = {}  # asset name -> bytes
        for p in (mock.patch.object(runtime, "ROOT", self.storage), mock.patch.object(runtime, "_mirror_root", None),
                  mock.patch.object(ui, "warn", self.warned.append), mock.patch.object(github, "json", self.fake_json),
                  mock.patch.object(github, "get", self.fake_get)):
            self.enterContext(p)
        self.out = io.StringIO()

    def fake_json(self, url):
        self.calls.append(url)
        key = url.split("/repos/")[1].split("/releases")[0] if "/repos/" in url else url
        got = self.releases[key]
        if isinstance(got, Exception):
            raise got
        return got

    def fake_get(self, url, accept=None):
        self.downloads.append(url)
        return io.BytesIO(self.bodies.get(url.rsplit("/", 1)[1], apk_body()))

    def put(self, name, body=b"old", root=None):
        path = os.path.join(root or self.storage, PREFIX, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(body)

    def names(self, root=None):
        d = os.path.join(root or self.storage, PREFIX)
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def read(self, name, root=None):
        with open(os.path.join(root or self.storage, PREFIX, name), "rb") as f:
            return f.read()

    def run_refresh(self, sources, dry_run=False):
        with mock.patch.object(android_releases, "load", lambda: sources), contextlib.redirect_stdout(self.out):
            android_releases.refresh(dry_run)

    def test_new_release_stored_and_old_deleted(self):
        for n in ("obtainium.apk", "obtainium-emulation-pack-v8.0.1.json", "gba-ds-v1.apk"):
            self.put(n)
        self.releases["o/obtainium"] = [release("v1.7.5", "app-arm64-v8a-release.apk")]
        self.run_refresh([OBT])
        self.assertEqual(self.names(), ["gba-ds-v1.apk", "obtainium-emulation-pack-v8.0.1.json", "obtainium-v1.7.5.apk"])
        self.assertEqual(self.read("obtainium-v1.7.5.apk"), apk_body())

    def test_old_name_without_v_prefix_deleted(self):
        self.put("obtainium-1.8.0-beta.apk")
        self.releases["o/obtainium"] = [release("v1.8.1", "app-arm64-v8a-release.apk")]
        self.run_refresh([OBT])
        self.assertEqual(self.names(), ["obtainium-v1.8.1.apk"])

    def test_current_downloads_nothing(self):
        self.put("obtainium-v1.7.5.apk")
        self.releases["o/obtainium"] = [release("v1.7.5", "app-arm64-v8a-release.apk")]
        self.run_refresh([OBT])
        self.assertEqual(self.downloads, [])
        self.assertEqual(self.names(), ["obtainium-v1.7.5.apk"])
        self.assertEqual(self.read("obtainium-v1.7.5.apk"), b"old")

    def test_feed_source(self):
        self.put("Eden-Android-v0.2.1-standard.apk")
        self.releases[EDEN["feed"]] = release("v0.2.2", "Eden-Android-v0.2.2-chromeos.apk", "Eden-Android-v0.2.2-standard.apk")
        self.run_refresh([EDEN])
        self.assertEqual(self.names(), ["Eden-Android-v0.2.2-standard.apk"])

    def test_bad_apk_keeps_storage(self):
        for body in (b"<html>", apk_body(manifest=False)):
            self.warned.clear()
            self.put("obtainium.apk")
            self.releases["o/obtainium"] = [release("v1.7.5", "app-arm64-v8a-release.apk")]
            self.bodies["app-arm64-v8a-release.apk"] = body
            self.run_refresh([OBT])
            self.assertEqual(len(self.warned), 1)
            self.assertIn("Obtainium", self.warned[0])
            self.assertEqual(self.names(), ["obtainium.apk"])

    def test_pack_without_apps_keeps_storage(self):
        self.put("obtainium-emulation-pack-v8.0.1.json")
        self.releases["o/pack"] = [release("v8.0.2", "obtainium-emulation-pack-v8.0.2.json")]
        self.bodies["obtainium-emulation-pack-v8.0.2.json"] = json.dumps({"x": 1}).encode()
        self.run_refresh([PACK])
        self.assertEqual(len(self.warned), 1)
        self.assertIn("Obtainium Emulation Pack", self.warned[0])
        self.assertEqual(self.names(), ["obtainium-emulation-pack-v8.0.1.json"])

    def test_pack_with_apps_stored(self):
        self.put("obtainium-emulation-pack-v8.0.1.json")
        self.releases["o/pack"] = [release("v8.0.2", "obtainium-emulation-pack-v8.0.2.json")]
        self.bodies["obtainium-emulation-pack-v8.0.2.json"] = json.dumps({"apps": []}).encode()
        self.run_refresh([PACK])
        self.assertEqual(self.warned, [])
        self.assertEqual(self.names(), ["obtainium-emulation-pack-v8.0.2.json"])

    def test_one_failure_others_refresh(self):
        self.releases["o/obtainium"] = http_error(self, "u", 403, "rate limited")
        self.releases[EDEN["feed"]] = release("v0.2.2", "Eden-Android-v0.2.2-standard.apk")
        self.run_refresh([OBT, EDEN])
        self.assertEqual(len(self.warned), 1)
        self.assertIn("Obtainium", self.warned[0])
        self.assertEqual(self.names(), ["Eden-Android-v0.2.2-standard.apk"])

    def test_dry_run_writes_nothing(self):
        self.put("obtainium.apk")
        self.releases["o/obtainium"] = [release("v1.7.5", "app-arm64-v8a-release.apk")]
        self.run_refresh([OBT], dry_run=True)
        self.assertEqual(self.downloads, [])
        self.assertEqual(self.names(), ["obtainium.apk"])
        self.assertIn("would store Obtainium v1.7.5", self.out.getvalue())

    def test_mirror_follows(self):
        self.put("obtainium.apk")
        self.put("obtainium.apk", root=self.mirror)
        self.releases["o/obtainium"] = [release("v1.7.5", "app-arm64-v8a-release.apk")]
        with mock.patch.object(runtime, "_mirror_root", self.mirror):
            self.run_refresh([OBT])
        self.assertEqual(self.names(self.mirror), ["obtainium-v1.7.5.apk"])
        self.assertEqual(self.read("obtainium-v1.7.5.apk", self.mirror), apk_body())


class Update(unittest.TestCase):
    def test_update_without_write_access_calls_nothing(self):
        out = io.StringIO()
        with (mock.patch.object(android_releases.drivers, "can_write", lambda: False),
              mock.patch.object(github, "json", side_effect=AssertionError("GitHub called")),
              mock.patch.object(android_releases, "refresh", side_effect=AssertionError("refreshed")),
              contextlib.redirect_stdout(out)):
            android_releases.update(False)
        self.assertIn("no write access to storage: using the APKs it has", out.getvalue())

    def test_update_with_write_access_refreshes(self):
        with (mock.patch.object(android_releases.drivers, "can_write", lambda: True),
              mock.patch.object(android_releases, "refresh") as refresh):
            android_releases.update(True)
        refresh.assert_called_once_with(True)

    def test_refresh_listing_error_warns_and_returns(self):
        warned = []
        with (mock.patch.object(android_releases.inventory, "files", side_effect=OSError("unmounted")),
              mock.patch.object(ui, "warn", warned.append),
              mock.patch.object(github, "json", side_effect=AssertionError("GitHub called"))):
            android_releases.refresh(False)
        self.assertEqual(len(warned), 1)
        self.assertIn("Couldn't list the APKs in storage: unmounted", warned[0])


if __name__ == "__main__":
    unittest.main()
