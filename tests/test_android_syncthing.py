import contextlib
import ssl
import io
import itertools
import os
import sys
import unittest
import urllib.error
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import adb, android, android_syncthing, applied, local_ca, report, spruce_syncthing, ui  # noqa: E402

SID = "-".join(["AAAAAAA"] * 8)
USER_HASH = "$2y$10$" + "a1B2c3D4e5F6g7H8i9J0k." + "L" * 31
OTHER_HASH = "$2y$10$" + "z9Y8x7W6v5U4t3S2r1Q0p." + "M" * 31
SRV = {"id": SID, "address": "tcp://server:22000",
       "folders": [("saves", "ra-saves", "ra-saves", "/mnt/SDCARD/Saves/saves"),
                   ("states", "ra-states", "ra-states", "/mnt/SDCARD/Saves/states")]}
DD = {"compression": "metadata", "introducer": False}
DF = {"fsWatcherEnabled": True, "rescanIntervalS": 3600}
P3DS = "/storage/V/3DS/sdmc/Nintendo 3DS"
SRV_3DS = {"id": SID, "address": "tcp://server:22000", "folders": [("3ds-saves", "3ds-id", "3ds-saves", None)]}
PATHS_3DS = {"3ds-saves": P3DS}
CONFIG_3DS = {"devices": [{"deviceID": SID}],
              "folders": [{"id": "3ds-id", "path": P3DS, "label": "3ds-saves", "type": "sendreceive", "ignorePerms": True,
                           "maxConflicts": 0, "devices": [{"deviceID": SID}],
                           "versioning": {"type": "simple", "params": {"keep": "5"}, "cleanupIntervalS": 3600,
                                          "fsPath": "", "fsType": "basic"}}]}


def export(config_xml="<configuration><gui><address>127.0.0.1:8385</address><apikey>abc</apikey></gui></configuration>",
           name="config.xml", flag=0):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        if config_xml is not None:
            z.writestr(name, config_xml)
            z.infolist()[0].flag_bits |= flag  # the central directory, written on close, says it is encrypted
        else:
            z.writestr("other.txt", "x")
    return buf.getvalue()


def fork_export(https=None, config_flag=0, leave_out=()):
    """An export as Syncthing-Fork makes it: config, device keys, preferences, the index and (with `https`) the web UI's pair."""
    entries = [("config.xml", "<configuration><gui><address>127.0.0.1:8385</address><apikey>abc</apikey></gui></configuration>"),
               ("cert.pem", "device cert"), ("key.pem", "device key"), ("sharedpreferences.dat", bytes(range(256))),
               ("index-v2/", ""), ("index-v2/main.db", b"\x00\x01db" * 100)]
    if https:
        entries += [("https-cert.pem", https), ("https-key.pem", "old key")]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            if name not in leave_out:
                z.writestr(name, data)
        z.getinfo("config.xml").flag_bits |= config_flag
    return buf.getvalue()


def damaged(name, compression=zipfile.ZIP_DEFLATED):
    """fork_export() with `name`'s data overwritten: a zip whose directory reads, with one entry that doesn't."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        for entry, data in entries_of(fork_export(https="old cert")):
            z.writestr(entry, data)
        info = z.getinfo(name)
    out = bytearray(buf.getvalue())
    start = info.header_offset + 30 + len(info.filename)
    out[start:start + info.compress_size] = b"\xff" * info.compress_size
    return bytes(out)


def entries_of(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return [(i.filename, z.read(i)) for i in z.infolist()]


SETTLED = {"ignorePerms": True, "maxConflicts": 0,
           "versioning": {"type": "simple", "params": {"keep": "5"}, "cleanupIntervalS": 3600, "fsPath": "", "fsType": "basic"}}


def plan(config):
    return android_syncthing.plan(config, SRV, DD, DF)


def folder(fid, path, devices=()):
    return {"id": fid, "path": path, "label": fid, "type": "sendreceive", "extra": 1,
            "devices": [{"deviceID": d} for d in devices]}


class ReadExport(unittest.TestCase):
    def test_read_export_key_and_port(self):
        self.assertEqual(android_syncthing.read_export(export()), ("abc", 8385))

    def test_read_export_default_port(self):
        xml = "<configuration><gui><apikey>abc</apikey></gui></configuration>"
        self.assertEqual(android_syncthing.read_export(export(xml)), ("abc", 8384))

    def test_read_export_ipv6_port(self):
        xml = "<configuration><gui><address>[::]:8384</address><apikey>k</apikey></gui></configuration>"
        self.assertEqual(android_syncthing.read_export(export(xml)), ("k", 8384))

    def test_read_export_not_zip(self):
        self.assertEqual(android_syncthing.read_export(b"nope"), "isn't a zip")

    def test_read_export_no_config(self):
        self.assertEqual(android_syncthing.read_export(export(None)), "has no config.xml")

    def test_read_export_bad_xml(self):
        self.assertEqual(android_syncthing.read_export(export("<a>")), "has a config.xml that can't be parsed")

    def test_read_export_no_key(self):
        xml = "<configuration><gui><address>x:1</address></gui></configuration>"
        self.assertEqual(android_syncthing.read_export(export(xml)), "has no API key")

    def test_read_export_encrypted(self):
        self.assertEqual(android_syncthing.read_export(export(flag=1)),
                         "is encrypted (export it without a backup password)")


class PatchExport(unittest.TestCase):
    HTTPS = ("https-cert.pem", "https-key.pem")

    def patched(self, data):
        out = android_syncthing.patch_export(data, b"new cert", b"new key")
        self.assertIsInstance(out, bytes)
        names = [n for n, _ in entries_of(out)]
        self.assertEqual([names.count(n) for n in self.HTTPS], [1, 1])
        got = dict(entries_of(out))
        self.assertEqual((got["https-cert.pem"], got["https-key.pem"]), (b"new cert", b"new key"))
        return out

    def test_replaces_the_pair_and_keeps_every_other_entry(self):
        data = fork_export(https="old cert")
        out = self.patched(data)
        rest = [e for e in entries_of(data) if e[0] not in self.HTTPS]
        self.assertEqual([e for e in entries_of(out) if e[0] not in self.HTTPS], rest)
        self.assertIn(("index-v2/", b""), rest)
        self.assertIn(("sharedpreferences.dat", bytes(range(256))), rest)

    def test_adds_a_missing_pair(self):
        self.patched(fork_export())

    def test_damage_in_any_entry_is_said_not_raised(self):
        for name in ("config.xml", "index-v2/main.db", "https-cert.pem"):
            for compression in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):  # zlib.error, a bad CRC
                with self.subTest(name=name, compression=compression):
                    self.assertEqual(android_syncthing.patch_export(damaged(name, compression), b"c", b"k"), "is damaged")

    def test_says_why_it_cant_be_used(self):
        for data, why in ((fork_export()[:-30], "isn't a zip"), (fork_export(config_flag=1), android_syncthing.ENCRYPTED),
                          (fork_export(leave_out=("key.pem",)), "has no key.pem"),
                          (fork_export(leave_out=("cert.pem",)), "has no cert.pem"),
                          (fork_export(leave_out=("sharedpreferences.dat",)), "has no sharedpreferences.dat"),
                          (export(None), "has no config.xml")):
            with self.subTest(why=why):
                self.assertEqual(android_syncthing.patch_export(data, b"c", b"k"), why)


class Plan(unittest.TestCase):
    def test_new_folder_with_ignores_posts_them_after_its_put(self):
        _, calls, _ = android_syncthing.plan({"devices": [], "folders": []}, SRV_3DS, DD, DF, paths=PATHS_3DS)
        paths = [p for _, p, _ in calls]
        self.assertEqual(paths, [f"/rest/config/devices/{SID}", "/rest/config/folders/3ds-id",
                                 "/rest/db/ignores?folder=3ds-id", "/rest/config/folders/3ds-id"])
        self.assertTrue(calls[1][2]["paused"])
        self.assertEqual((calls[3][0], calls[3][2]), ("PATCH", {"paused": False}))
        self.assertEqual(calls[paths.index("/rest/db/ignores?folder=3ds-id")][2],
                         {"ignore": ["/*/*/title/0004000e", "/*/*/title/0004008c"]})

    def test_existing_ignores_are_kept_and_only_missing_added(self):
        _, calls, _ = android_syncthing.plan(CONFIG_3DS, SRV_3DS, DD, DF, paths=PATHS_3DS,
                                             ignores={"3ds-id": ["mine", "/*/*/title/0004000e"]})
        body = next(b for m, p, b in calls if p == "/rest/db/ignores?folder=3ds-id")
        self.assertEqual(body, {"ignore": ["mine", "/*/*/title/0004000e", "/*/*/title/0004008c"]})

    def test_out_of_order_wanted_ignores_are_rewritten_after_device_lines(self):
        _, calls, _ = android_syncthing.plan(CONFIG_3DS, SRV_3DS, DD, DF, paths=PATHS_3DS,
                                             ignores={"3ds-id": ["/*/*/title/0004008c", "mine", "/*/*/title/0004000e"]})
        body = next(b for m, p, b in calls if p == "/rest/db/ignores?folder=3ds-id")
        self.assertEqual(body, {"ignore": ["mine", "/*/*/title/0004000e", "/*/*/title/0004008c"]})

    def test_nds_device_star_before_negations_is_moved_after_them(self):
        srv = {**SRV_3DS, "folders": [("nds", "nds-id", "nds", None)]}
        config = {"devices": [{"deviceID": SID}], "folders": [{**CONFIG_3DS["folders"][0], "id": "nds-id", "path": "/s/NDS", "label": "nds"}]}
        _, calls, _ = android_syncthing.plan(config, srv, DD, DF, paths={"nds": "/s/NDS"},
                                             ignores={"nds-id": ["*", "!/*.sav", "keep"]})
        body = next(b for m, p, b in calls if p == "/rest/db/ignores?folder=nds-id")
        self.assertEqual(body, {"ignore": ["keep", "!/*.sav", "!/*.ml[0-9]*", "*"]})

    def _paused(self, ignores, paused, role="3ds-saves"):
        folder = {**CONFIG_3DS["folders"][0], "paused": paused}
        srv = {**SRV_3DS, "folders": [(role, "3ds-id", "3ds-saves", None)]}
        return android_syncthing.plan({"devices": [{"deviceID": SID}], "folders": [folder]}, srv, DD, DF,
                                      paths={role: P3DS}, ignores=ignores)

    def test_paused_existing_folder_with_ignores_is_unpaused_after_the_post(self):
        entries, calls, _ = self._paused({"3ds-id": ["mine"]}, True)
        paths = [(m, p) for m, p, _ in calls if "3ds-id" in p]
        self.assertEqual(paths, [("POST", "/rest/db/ignores?folder=3ds-id"), ("PATCH", "/rest/config/folders/3ds-id")])
        self.assertEqual(calls[-1][2], {"paused": False})
        self.assertTrue(any(e.key == "folder 3ds-id paused" and (e.old, e.new) == ("true", "false") for e in entries))

    def test_paused_folder_with_ignores_in_place_is_still_unpaused(self):
        _, calls, _ = self._paused({"3ds-id": ["/*/*/title/0004000e", "/*/*/title/0004008c"]}, True)
        self.assertEqual([m for m, _, _ in calls], ["PATCH"])

    def test_unpaused_existing_folder_gets_no_patch(self):
        _, calls, _ = self._paused({"3ds-id": ["mine"]}, False)
        self.assertFalse(any(m == "PATCH" for m, _, _ in calls))

    def test_paused_folder_whose_ignores_were_not_read_is_left(self):
        _, calls, _ = self._paused({}, True)
        self.assertFalse(any(m == "PATCH" for m, _, _ in calls))

    def test_paused_folder_of_role_without_ignores_is_left(self):
        _, calls, _ = self._paused({"3ds-id": []}, True, role="3ds-states")
        self.assertFalse(any(m == "PATCH" for m, _, _ in calls))

    def test_ignores_already_there_send_nothing(self):
        entries, calls, _ = android_syncthing.plan(CONFIG_3DS, SRV_3DS, DD, DF, paths=PATHS_3DS,
                                                   ignores={"3ds-id": ["mine", "/*/*/title/0004000e", "/*/*/title/0004008c"]})
        self.assertFalse(any("ignores" in p for _, p, _ in calls))
        entry = next(e for e in entries if e.key == "folder 3ds-id ignores")
        self.assertEqual(entry.old, entry.new)

    def test_folder_at_another_path_gets_no_ignores(self):
        config = {"devices": [], "folders": [{"id": "3ds-id", "path": "/elsewhere", "devices": []}]}
        _, calls, warns = android_syncthing.plan(config, SRV_3DS, DD, DF, paths=PATHS_3DS, ignores={"3ds-id": []})
        self.assertFalse(any("ignores" in p for _, p, _ in calls))
        self.assertTrue(warns)

    def test_new_folder_without_ignores_is_not_paused(self):
        srv = {**SRV_3DS, "folders": [("psp-states", "psp-id", "psp-states", None)]}
        _, calls, _ = android_syncthing.plan({"devices": [], "folders": []}, srv, DD, DF, paths={"psp-states": "/storage/V/PSP/PPSSPP_STATE"})
        self.assertFalse(any("paused" in b or m == "PATCH" for m, _, b in calls if b))

    def test_wanted_ignores(self):
        self.assertEqual(android_syncthing.wanted_ignores("3ds-saves"), ["/*/*/title/0004000e", "/*/*/title/0004008c"])
        self.assertEqual(android_syncthing.wanted_ignores("nds"), ["!/*.sav", "!/*.ml[0-9]*", "*"])
        self.assertEqual(android_syncthing.wanted_ignores("psp-saves"), [])
        self.assertEqual(android_syncthing.wanted_ignores("saves"), [])

    def test_plan_empty_config_adds_device_and_folders(self):
        entries, calls, warns = plan({"devices": [], "folders": []})
        self.assertEqual(warns, [])
        self.assertEqual(len(entries), 11)
        self.assertEqual([e.new for e in entries if e.key == "folder ra-saves versioning"], ["simple, keep 5"])
        label = next(e for e in entries if e.key == "folder ra-saves label")
        self.assertEqual((label.old, label.new), (None, "ra-saves"))
        self.assertEqual(len(calls), 3)
        method, path, body = calls[0]
        self.assertEqual((method, path), ("PUT", f"/rest/config/devices/{SID}"))
        self.assertEqual(body["name"], "server")
        self.assertEqual(body["addresses"], ["tcp://server:22000"])
        self.assertEqual(body["compression"], "metadata")
        method, path, body = calls[1]
        self.assertEqual(path, "/rest/config/folders/ra-saves")
        self.assertEqual(body["type"], "sendreceive")
        self.assertEqual(body["path"], android.DEFAULT_SAVES)
        self.assertEqual(body["rescanIntervalS"], 3600)
        self.assertEqual(body["devices"], [{"deviceID": SID}])
        self.assertEqual(calls[2][2]["path"], android.DEFAULT_STATES)
        for key, value in SETTLED.items():
            self.assertEqual(body[key], value)

    def test_plan_existing_device_other_case_left(self):
        config = {"devices": [{"deviceID": SID.lower()}], "folders": []}
        entries, calls, _ = plan(config)
        self.assertFalse(applied.changed(entries[0]))
        self.assertEqual(len(calls), 2)

    def test_plan_folder_without_server_gets_it(self):
        config = {"devices": [{"deviceID": SID}],
                  "folders": [folder("ra-saves", android.DEFAULT_SAVES + "/", ["OTHER"])]}
        before = repr(config)
        entries, calls, _ = plan(config)
        self.assertEqual(repr(config), before)
        e = next(e for e in entries if e.key == "folder ra-saves")
        self.assertTrue(e.old.endswith("not shared with the server"))
        body = calls[0][2]
        self.assertEqual(calls[0][1], "/rest/config/folders/ra-saves")
        self.assertEqual(body["extra"], 1)
        self.assertEqual(body["devices"], [{"deviceID": "OTHER"}, {"deviceID": SID}])

    def test_plan_folder_at_other_path_warns(self):
        config = {"devices": [{"deviceID": SID}], "folders": [folder("ra-saves", "/elsewhere")]}
        entries, calls, warns = plan(config)
        self.assertEqual(warns, [f"Syncthing-Fork folder ra-saves is at /elsewhere, not {android.DEFAULT_SAVES}; left as it is"])
        self.assertNotIn("folder ra-saves", [e.key for e in entries])
        self.assertEqual([c[1] for c in calls], ["/rest/config/folders/ra-states"])

    def test_plan_other_folder_at_path_warns(self):
        config = {"devices": [{"deviceID": SID}], "folders": [folder("mine", android.DEFAULT_SAVES)]}
        entries, calls, warns = plan(config)
        self.assertEqual(warns, [f"Syncthing-Fork folder mine is already at {android.DEFAULT_SAVES}, so ra-saves isn't added there; left as it is"])
        self.assertNotIn("folder ra-saves", [e.key for e in entries])

    def test_plan_all_set_is_unchanged(self):
        config = {"devices": [{"deviceID": SID}],
                  "folders": [{**folder("ra-saves", android.DEFAULT_SAVES, [SID]), **SETTLED},
                              {**folder("ra-states", android.DEFAULT_STATES, [SID]), **SETTLED}]}
        entries, calls, warns = plan(config)
        self.assertEqual((calls, warns), ([], []))
        self.assertEqual(len(entries), 11)
        self.assertTrue(all(not applied.changed(e) for e in entries))

    def test_plan_folder_with_other_label_is_relabeled(self):
        config = {"devices": [{"deviceID": SID}],
                  "folders": [{**folder("ra-saves", android.DEFAULT_SAVES, [SID]), **SETTLED, "label": "RetroArch saves"},
                              {**folder("ra-states", android.DEFAULT_STATES, [SID]), **SETTLED}]}
        entries, calls, warns = plan(config)
        self.assertEqual(warns, [])
        self.assertEqual([c[1] for c in calls], ["/rest/config/folders/ra-saves"])
        body = calls[0][2]
        self.assertEqual((body["label"], body["path"], body["extra"]), ("ra-saves", android.DEFAULT_SAVES, 1))
        self.assertEqual(body["devices"], [{"deviceID": SID}])
        label = next(e for e in entries if e.key == "folder ra-saves label")
        self.assertEqual((label.old, label.new), ("RetroArch saves", "ra-saves"))
        self.assertTrue(applied.changed(label))
        self.assertEqual([e.key for e in entries if applied.changed(e)], ["folder ra-saves label"])

    def test_plan_shared_folder_gets_settings(self):
        config = {"devices": [{"deviceID": SID}], "folders": [folder("ra-saves", android.DEFAULT_SAVES, [SID])]}
        entries, calls, _ = plan(config)
        body = next(c[2] for c in calls if c[1] == "/rest/config/folders/ra-saves")
        for key, value in SETTLED.items():
            self.assertEqual(body[key], value)
        self.assertEqual(body["devices"], [{"deviceID": SID}])

    def test_plan_uses_given_paths(self):
        paths = {"saves": "/home/deck/s", "states": "/home/deck/t"}
        _, calls, _ = android_syncthing.plan({"devices": [], "folders": []}, SRV, DD, DF, paths=paths)
        body = next(c[2] for c in calls if c[1] == "/rest/config/folders/ra-saves")
        self.assertEqual(body["path"], "/home/deck/s")

    def test_plan_warning_names_where(self):
        config = {"devices": [], "folders": [folder("ra-saves", "/elsewhere")]}
        _, _, warns = android_syncthing.plan(config, SRV, DD, DF, where="Syncthing")
        self.assertTrue(warns[0].startswith("Syncthing folder ra-saves"))

    def test_plan_mod_time_window(self):
        _, calls, _ = android_syncthing.plan({"devices": [], "folders": []}, SRV, DD, DF, mod_time_window=2)
        body = next(c[2] for c in calls if c[1] == "/rest/config/folders/ra-saves")
        self.assertEqual(body["modTimeWindowS"], 2)
        config = {"devices": [{"deviceID": SID}],
                  "folders": [{**folder("ra-saves", android.DEFAULT_SAVES, [SID]), "modTimeWindowS": 0}]}
        entries, calls, _ = android_syncthing.plan(config, SRV, DD, DF, mod_time_window=2)
        body = next(c[2] for c in calls if c[1] == "/rest/config/folders/ra-saves")
        self.assertEqual(body["modTimeWindowS"], 2)
        self.assertTrue(any(e.key == "folder ra-saves modTimeWindowS" for e in entries))

    def test_api_http_scheme(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"{}"
        with mock.patch("urllib.request.urlopen", return_value=response) as opened:
            android_syncthing._api(1234, "k", "GET", "/rest/config", scheme="http")
        self.assertTrue(opened.call_args.args[0].full_url.startswith("http://127.0.0.1:"))
        self.assertNotIn("context", opened.call_args.kwargs)

    def test_configure_403_returns_none(self):
        error = urllib.error.HTTPError("u", 403, "Forbidden", {}, None)

        def api(port, key, method, path, body=None, scheme="https"):
            if path == "/rest/noauth/health":
                return None
            raise error
        err, out = io.StringIO(), io.StringIO()
        report.start(False)
        with mock.patch.object(android_syncthing, "_api", api), contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            with report.step("Syncthing-Fork"):
                report.unchanged(2)  # an earlier part counted, so the warning alone wouldn't be the reason
                self.assertIsNone(android_syncthing.configure(1, "secretkey", SRV, None, False))
        self.assertIn("refused", err.getvalue())
        self.assertNotIn("secretkey", err.getvalue())
        self.assertIn("(skipped: Syncthing-Fork refused the export's API key: export its settings again)", out.getvalue())

    def test_gui_plan_differs_patches(self):
        entries, calls = android_syncthing.gui_plan({"user": "spruce", "password": spruce_syncthing.GUI_PASSWORD}, ("k", USER_HASH))
        self.assertEqual(calls, [("PATCH", "/rest/config/gui", {"user": "k", "password": USER_HASH})])
        self.assertEqual([(e.key, e.new, e.secret) for e in entries], [("gui user", "k", False), ("gui password", "(new)", True)])

    def test_gui_plan_same_is_empty(self):
        stored = USER_HASH
        entries, calls = android_syncthing.gui_plan({"user": "k", "password": stored}, ("k", USER_HASH))
        self.assertEqual(calls, [])
        self.assertFalse(any(applied.changed(e) for e in entries))

    def test_gui_plan_other_hash_patches(self):
        entries, calls = android_syncthing.gui_plan({"user": "k", "password": OTHER_HASH}, ("k", USER_HASH))
        self.assertEqual(calls, [("PATCH", "/rest/config/gui", {"user": "k", "password": USER_HASH})])

    def test_gui_plan_other_user_same_password(self):
        stored = USER_HASH
        entries, calls = android_syncthing.gui_plan({"user": "old", "password": stored}, ("k", USER_HASH))
        self.assertEqual(len(calls), 1)
        self.assertEqual([e.key for e in entries if applied.changed(e)], ["gui user"])

    def test_not_set_names_what_is_skipped(self):
        self.assertEqual(android_syncthing.not_set(SRV, None), "the server and folders aren't set")
        self.assertEqual(android_syncthing.not_set(None, ("k", USER_HASH)), "the GUI login isn't set")
        self.assertEqual(android_syncthing.not_set(SRV, ("k", USER_HASH)), "the server, folders and GUI login aren't set")

    def test_configure_sends_gui_patch(self):
        calls = []

        def api(port, key, method, path, body=None, scheme="https"):
            calls.append((method, path, body))
            return {"user": "spruce", "password": spruce_syncthing.GUI_PASSWORD} if path == "/rest/config/gui" else None
        with mock.patch.object(android_syncthing, "_api", api):
            entries = android_syncthing.configure(1, "k", None, None, False, wait=False, login=("k", USER_HASH))
        self.assertEqual(calls, [("GET", "/rest/config/gui", None),
                                 ("PATCH", "/rest/config/gui", {"user": "k", "password": USER_HASH})])
        self.assertEqual([e.key for e in entries], ["gui user", "gui password"])


class Apply(unittest.TestCase):
    """android_syncthing.apply with adb and the REST API mocked."""

    def setUp(self):
        self.out, self.err = io.StringIO(), io.StringIO()
        quiet = contextlib.ExitStack()
        quiet.enter_context(contextlib.redirect_stdout(self.out))
        quiet.enter_context(contextlib.redirect_stderr(self.err))
        self.addCleanup(quiet.close)
        self.shells, self.api_calls, self.removed = [], [], []
        self.sdk, self.packages = "30", f"package:{android_syncthing.PACKAGE}\npackage:other"
        self.whitelist, self.appops, self.dumpsys = "", "MANAGE_EXTERNAL_STORAGE: default", ""
        self.has_export, self.exported = True, export()
        self.ignores = ["mine"]
        self.stat_errors, self.during_pull, self.pulls = [], [], 0
        self.srv, self.config, self.health, self.config_error = SRV, {"devices": [], "folders": []}, True, None
        self.login, self.gui = None, {"user": "spruce", "password": spruce_syncthing.GUI_PASSWORD}
        for target, name, value in ((spruce_syncthing, "enabled", lambda card=None: True),
                                    (spruce_syncthing, "server", lambda: self.srv),
                                    (spruce_syncthing, "gui_login", lambda: self.login),
                                    (adb, "shell", self.shell), (adb, "is_file", lambda s, p: self.has_export),
                                    (adb, "exec_out", lambda s, *w: self.exported),
                                    (adb, "forward", lambda s, port: 5555),
                                    (adb, "forward_remove", lambda s, port: self.removed.append(port)),
                                    (android_syncthing, "_api", self.api),
                                    (android_syncthing.time, "sleep", lambda t: None),
                                    (android_syncthing.time, "monotonic", itertools.count().__next__)):
            self.enterContext(mock.patch.object(target, name, value))

    def shell(self, serial, *words, check=True):
        self.shells.append(words)
        if words[:3] == ("pm", "list", "packages"):
            return self.packages
        if words[:3] == ("dumpsys", "deviceidle", "whitelist"):
            return self.whitelist
        if words[:2] == ("getprop", "ro.build.version.sdk"):
            return self.sdk + "\n"
        if words[:2] == ("appops", "get"):
            return self.appops
        if words[:2] == ("dumpsys", "package"):
            return self.dumpsys
        if words[:2] == ("stat", "-c"):
            if self.stat_errors:
                raise self.stat_errors.pop(0)
            if self.zip is None:
                raise adb.AdbError("No such file or directory")
            return f"{self.mtime} {0 if isinstance(self.zip, Exception) else len(self.zip)}\n"
        return ""

    def api(self, port, key, method, path, body=None, scheme="https"):
        self.api_calls.append((method, path, body))
        if path == "/rest/noauth/health":
            if not self.health:
                raise urllib.error.URLError("down")
            return {"status": "OK"}
        if self.config_error:
            raise self.config_error
        if path.startswith("/rest/db/ignores") and method == "GET":
            return {"ignore": self.ignores, "expanded": []}
        return {"/rest/config": self.config, "/rest/config/defaults/device": DD,
                "/rest/config/defaults/folder": DF, "/rest/config/gui": self.gui}.get(path)

    def run_apply(self, dry_run=False):
        failed = []
        android_syncthing.apply("S", dry_run, failed)
        return failed

    def test_ps2_folder_added_with_the_given_path(self):
        self.srv = {**SRV, "ps2": "ps2-memcards"}
        android_syncthing.apply("S", False, [], {"ps2": "/storage/V/PS2/memcards"})
        body = next(b for m, p, b in self.written() if p == "/rest/config/folders/ps2-memcards")
        self.assertEqual((body["path"], body["label"]), ("/storage/V/PS2/memcards", "ps2-memcards"))

    def test_no_ps2_folder_without_path_or_id(self):
        self.srv = {**SRV, "ps2": "ps2-memcards"}
        self.run_apply()
        self.srv = {**SRV, "ps2": None}
        android_syncthing.apply("S", False, [], {"ps2": "/storage/V/PS2/memcards"})
        self.assertFalse(any("ps2" in p for _, p, _ in self.written()))

    def test_n64_folder_added_with_the_given_path(self):
        self.srv = {**SRV, "n64": "n64-gamedata"}
        android_syncthing.apply("S", False, [], {"n64": "/storage/V/N64/GameData"})
        body = next(b for m, p, b in self.written() if p == "/rest/config/folders/n64-gamedata")
        self.assertEqual((body["path"], body["label"]), ("/storage/V/N64/GameData", "n64-gamedata"))

    def test_no_n64_folder_without_path_or_id(self):
        self.srv = {**SRV, "n64": "n64-gamedata"}
        self.run_apply()
        self.srv = {**SRV, "n64": None}
        android_syncthing.apply("S", False, [], {"n64": "/storage/V/N64/GameData"})
        self.assertFalse(any("n64" in p for _, p, _ in self.written()))

    def test_ps2_and_n64_folders_together(self):
        self.srv = {**SRV, "ps2": "ps2-memcards", "n64": "n64-gamedata"}
        android_syncthing.apply("S", False, [], {"ps2": "/storage/V/PS2/memcards", "n64": "/storage/V/N64/GameData"})
        paths = [p for _, p, _ in self.written()]
        self.assertIn("/rest/config/folders/ps2-memcards", paths)
        self.assertIn("/rest/config/folders/n64-gamedata", paths)

    def test_new_folders_added_from_the_dict(self):
        self.srv = {**SRV, "nds": "nds-id", "psp-saves": None}
        android_syncthing.apply("S", False, [], {"nds": "/storage/V/NDS", "psp-saves": "/storage/V/PSP/SAVEDATA"})
        body = next(b for m, p, b in self.written() if p == "/rest/config/folders/nds-id")
        self.assertEqual((body["path"], body["label"]), ("/storage/V/NDS", "nds"))
        self.assertFalse(any("psp" in p for _, p, _ in self.written()))

    def test_existing_folder_ignores_are_read(self):
        self.srv = {**SRV, "3ds-saves": "3ds-id"}
        self.config = CONFIG_3DS
        android_syncthing.apply("S", False, [], {"3ds-saves": P3DS})
        body = next(b for m, p, b in self.written() if p == "/rest/db/ignores?folder=3ds-id")
        self.assertEqual(body["ignore"][0], "mine")

    def ignore_gets(self):
        return [p for m, p, _ in self.api_calls if m == "GET" and p.startswith("/rest/db/ignores")]

    def test_no_ignores_read_for_new_folder_or_role_without_ignores(self):
        self.srv = {**SRV, "3ds-saves": "3ds-id", "psp-states": "psp-id"}
        android_syncthing.apply("S", False, [], {"3ds-saves": P3DS, "psp-states": "/storage/V/PSP/PPSSPP_STATE"})
        self.assertEqual(self.ignore_gets(), [])
        self.assertTrue(any(p == "/rest/db/ignores?folder=3ds-id" for _, p, _ in self.written()))

    def test_no_ignores_read_for_folder_at_another_path(self):
        self.srv = {**SRV, "3ds-saves": "3ds-id"}
        self.config = {"devices": [], "folders": [{**CONFIG_3DS["folders"][0], "path": "/elsewhere"}]}
        android_syncthing.apply("S", False, [], {"3ds-saves": P3DS})
        self.assertEqual(self.ignore_gets(), [])

    def test_unreadable_ignores_warn_and_post_nothing_for_that_folder(self):
        self.srv = {**SRV, "3ds-saves": "3ds-id", "psp-states": "psp-id"}
        self.config = CONFIG_3DS
        real = self.api

        def api(port, key, method, path, body=None, scheme="https"):
            if method == "GET" and path.startswith("/rest/db/ignores"):
                self.api_calls.append((method, path, body))
                raise urllib.error.HTTPError(path, 500, "boom", {}, None)
            return real(port, key, method, path, body, scheme)
        failed = []
        with mock.patch.object(android_syncthing, "_api", api):
            android_syncthing.apply("S", False, failed, {"3ds-saves": P3DS, "psp-states": "/storage/V/PSP/PPSSPP_STATE"})
        self.assertEqual(failed, [])
        self.assertIn("ignore patterns can't be read", self.err.getvalue())
        self.assertFalse(any("ignores" in p for _, p, _ in self.written()))
        self.assertTrue(any(p == "/rest/config/folders/psp-id" for _, p, _ in self.written()))

    def test_dry_run_sends_no_ignores(self):
        self.srv = {**SRV, "3ds-saves": "3ds-id"}
        android_syncthing.apply("S", True, [], {"3ds-saves": P3DS})
        self.assertEqual(self.written(), [])

    def cert_apply(self, served=None, dry_run=False, on_export=None, on_import=None, srv=None, card="Retro Handheld",
                   terminal=True, yes=False):
        """apply with the card's certificate step on. Fork serves `served` (PEM, None for an SSL error) until it imports.
        `on_export`/`on_import` are what the user does before each Enter at that wait (then they skip); by default they
        export, and import."""
        self.srv = srv
        self.pushed, self.waits, self.presses, self.reads = [], [], [], []
        self.zip, self.mtime, self.serving = self.exported, 100, served
        self.enterContext(mock.patch.object(adb, "exec_out", lambda s, *w: self.reads.append(w) or self.exported))
        def get(addr, timeout=None):
            pem = self.serving() if callable(self.serving) else self.serving
            if pem is None:
                raise ssl.SSLError("bad")
            return pem
        def wait_for(what, check):
            if "settings again" in what:
                actions = [self.new_export] if on_export is None else on_export
            elif "import them back" in what:
                actions = [self.do_import] if on_import is None else on_import
            else:
                return check()
            self.waits.append(what)
            if check():
                return True
            if yes or not terminal:
                return False
            for action in actions:
                action()
                self.presses.append(what)
                if check():
                    return True
            return False
        def pull(s, remote, local):
            if isinstance(self.zip, Exception):
                raise self.zip
            self.pulls += 1
            with open(local, "wb") as f:
                f.write(self.zip)
            if self.during_pull:
                self.during_pull.pop(0)()
        def push(s, local, remote):
            with open(local, "rb") as f:
                self.zip = f.read()
            self.pushed.append((remote, self.zip))
            self.mtime += 1
        for target, name, value in ((android_syncthing.ssl, "get_server_certificate", get),
                                    (adb, "pull", pull),
                                    (adb, "push", push),
                                    (android_syncthing.android, "wait_for", wait_for),
                                    (ui, "has_terminal", lambda: terminal),
                                    (ui, "ASSUME_YES", yes)):
            self.enterContext(mock.patch.object(target, name, value))
        failed = []
        report.start(dry_run)
        with report.step("Syncthing-Fork", failed):
            android_syncthing.apply("S", dry_run, failed, None, card)
        return failed

    def new_export(self, data=None):
        """The user exports: a new file in the export's place."""
        self.zip = fork_export() if data is None else data
        self.mtime += 1

    def do_import(self):
        """The user imports: Fork serves the CERTIFICATE block of the zip's https-cert.pem (Go skips the pinned CA)."""
        pem = dict(entries_of(self.zip))["https-cert.pem"].decode()
        self.serving = pem[pem.index("-----BEGIN CERTIFICATE-----"):]

    def ours(self):
        return local_ca.ensure_device_cert("retro-handheld")[0].decode()

    def other(self):
        return local_ca.ensure_device_cert("other-host")[0].decode()

    def key_bytes(self):
        with open(local_ca.cert_paths("retro-handheld")[1], "rb") as f:
            return f.read()

    def assert_not_set(self, failed):
        self.assertEqual(failed, [])
        self.assertIn("certificate for retro-handheld.local isn't set", self.err.getvalue())
        self.assertNotIn("gui certificate", self.out.getvalue())
        self.assertIn("skipped: ", self.out.getvalue())

    def test_cert_right_already_does_nothing(self):
        mine = self.ours()
        self.exported = fork_export(https=local_ca.fork_bundle(mine.encode()))
        self.assertEqual(self.cert_apply(mine), [])
        self.assertEqual((self.pushed, self.waits), ([], []))
        self.assertNotIn("gui certificate", self.out.getvalue())
        self.assertEqual(self.removed, [5555])

    def test_cert_exports_patches_and_imports(self):
        other = self.other()
        mine = self.ours()
        self.assertEqual(self.cert_apply(other), [])
        self.assertEqual(len(self.waits), 2)
        self.assertIn("export Syncthing-Fork's settings again (Settings > Import and Export > Export Configuration, no backup "
                      "password): importing an older export would undo newer settings", self.waits[0])
        self.assertIn("import them back right away (Settings > Import and Export > Import Configuration)", self.waits[1])
        self.assertEqual([r for r, _ in self.pushed], [android_syncthing.EXPORT])
        got = dict(entries_of(self.pushed[0][1]))
        self.assertEqual(got["https-cert.pem"], local_ca.fork_bundle(mine.encode()))
        self.assertEqual(got["https-key.pem"], self.key_bytes())
        self.assertEqual(self.ours(), mine)
        self.assertIn("gui certificate = retro-handheld.local", self.out.getvalue())
        self.assertFalse([w for w in self.shells if w[0] in ("am", "monkey", "rm")])
        self.assertEqual(self.err.getvalue(), "")

    def test_cert_export_from_before_the_rest_calls_is_never_patched(self):
        written = []
        self.assert_not_set(self.cert_apply(self.other(), srv=SRV, on_export=[lambda: written.append(self.written())]))
        self.assertTrue(written[0])  # asked for only after the REST calls
        self.assertEqual(self.pushed, [])

    def test_cert_half_written_export_is_asked_again(self):
        other = self.other()
        self.assertEqual(self.cert_apply(other, on_export=[lambda: self.new_export(fork_export()[:-30]), self.new_export]), [])
        self.assertIn("new export isn't a zip", self.err.getvalue())
        self.assertEqual((len(self.pushed), len(self.presses)), (1, 3))

    def test_cert_export_missing_or_unreadable_for_a_moment_is_asked_again(self):
        other = self.other()
        def gone():
            self.zip = None
        def unreadable():
            self.new_export(adb.AdbError("No such file"))
        self.assertEqual(self.cert_apply(other, on_export=[gone, unreadable, self.new_export]), [])
        self.assertEqual((len(self.pushed), len(self.presses)), (1, 4))

    def test_cert_failed_first_stat_patches_nothing(self):
        other = self.other()
        for yes in (False, True):
            with self.subTest(yes=yes):
                self.stat_errors = [adb.AdbError("lost")]
                self.assertEqual(self.cert_apply(other, yes=yes), ["Syncthing-Fork"])
                self.assertEqual(self.pushed, [])

    def test_cert_export_still_being_written_is_asked_again(self):
        other = self.other()
        def half():
            self.new_export(fork_export(leave_out=("sharedpreferences.dat", "index-v2/", "index-v2/main.db")))
        self.assertEqual(self.cert_apply(other, on_export=[half, self.new_export]), [])
        self.assertIn("new export has no sharedpreferences.dat", self.err.getvalue())
        self.assertEqual((len(self.pushed), len(self.presses)), (1, 3))

    def test_cert_export_that_grows_during_the_pull_is_asked_again(self):
        other = self.other()
        self.during_pull = [lambda: self.new_export()]
        self.assertEqual(self.cert_apply(other, on_export=[self.new_export, lambda: None]), [])
        self.assertEqual((self.pulls, len(self.pushed), len(self.presses)), (2, 1, 3))

    def test_cert_export_isnt_pulled_until_fork_answers(self):
        other = self.other()
        def stopped():
            self.new_export()
            self.health = False
        def back():
            self.health = True
        self.assertEqual(self.cert_apply(other, on_export=[stopped, back]), [])
        self.assertEqual((self.pulls, len(self.pushed), len(self.presses)), (1, 1, 3))

    def test_cert_damaged_entry_is_said_and_asked_again(self):
        other = self.other()
        self.exported = damaged("https-cert.pem")
        self.assertEqual(self.cert_apply(other, on_export=[lambda: self.new_export(damaged("index-v2/main.db")), self.new_export]), [])
        self.assertIn("new export is damaged", self.err.getvalue())
        self.assertEqual(len(self.pushed), 1)

    def test_cert_old_layout_gets_a_new_leaf_when_the_first_look_fails(self):
        mine = self.old_layout()
        calls = []
        def served():
            calls.append(1)
            if len(calls) == 1:
                raise ConnectionResetError("restarting")
            return mine
        def imported():
            self.do_import()
        self.assertEqual(self.cert_apply(served, on_export=[lambda: self.new_export(self.exported)], on_import=[imported]), [])
        self.assertNotEqual(self.ours(), mine)
        self.assertEqual(dict(entries_of(self.pushed[0][1]))["https-cert.pem"], local_ca.fork_bundle(self.ours().encode()))
        self.assertEqual(len(self.presses), 2)

    def test_cert_dry_run_without_a_ca_makes_nothing(self):
        self.ours()
        for path in local_ca._paths():
            os.remove(path)
        self.assertEqual(self.cert_apply(dry_run=True), [])
        self.assertIn("would make a certificate for retro-handheld.local", self.out.getvalue())
        self.assertFalse(os.path.exists(local_ca.ca_cert_path()))

    def test_cert_encrypted_export_is_said_and_asked_again(self):
        other = self.other()
        self.cert_apply(other, on_export=[lambda: self.new_export(fork_export(config_flag=1)), self.new_export])
        self.assertIn("new export is encrypted (export it without a backup password)", self.err.getvalue())
        self.assertEqual(len(self.pushed), 1)

    def old_layout(self):
        """Fork serves the right leaf, imported leaf-first as before Fork 2.2.0.2."""
        mine = self.ours()
        with open(local_ca.ca_cert_path()) as f:
            self.exported = fork_export(https=mine + f.read())
        return mine

    def test_cert_old_layout_gets_a_new_leaf(self):
        mine = self.old_layout()
        self.assertEqual(self.cert_apply(mine, on_export=[lambda: self.new_export(self.exported)]), [])
        new = self.ours()
        self.assertNotEqual(new, mine)
        self.assertEqual(len(self.waits), 2)
        self.assertEqual(dict(entries_of(self.pushed[0][1]))["https-cert.pem"], local_ca.fork_bundle(new.encode()))
        self.assertEqual(len(self.presses), 2)  # the import is seen only once Fork serves the new leaf
        self.assertIn("gui certificate = retro-handheld.local", self.out.getvalue())

    def test_cert_old_layout_skipped_keeps_the_leaf_and_isnt_already_set(self):
        mine = self.old_layout()
        self.assert_not_set(self.cert_apply(mine, on_export=[]))
        self.assertEqual(self.ours(), mine)

    def test_cert_old_layout_dry_run_says_so_and_makes_nothing(self):
        mine = self.old_layout()
        self.assertEqual(self.cert_apply(mine, dry_run=True), [])
        self.assertIn("would set   gui certificate = retro-handheld.local (was retro-handheld.local, old layout)", self.out.getvalue())
        self.assertEqual(self.ours(), mine)
        self.assertEqual((self.pushed, self.waits), ([], []))

    def test_cert_skipped_import_leaves_the_patched_zip(self):
        self.assert_not_set(self.cert_apply(self.other(), on_import=[]))
        self.assertEqual([r for r, _ in self.pushed], [android_syncthing.EXPORT])
        self.assertEqual(self.zip, self.pushed[0][1])

    def test_cert_without_terminal_or_with_yes_pushes_nothing(self):
        other = self.other()
        for terminal, yes in ((False, False), (True, True)):
            with self.subTest(terminal=terminal, yes=yes):
                self.assert_not_set(self.cert_apply(other, terminal=terminal, yes=yes))
                self.assertEqual((self.pushed, self.presses), ([], []))

    def test_cert_dry_run_without_cert_makes_nothing(self):
        if os.path.exists(local_ca.cert_paths("retro-handheld")[0]):
            os.remove(local_ca.cert_paths("retro-handheld")[0])
        self.assertEqual(self.cert_apply(dry_run=True), [])
        self.assertIn("🧪 Dry run: would make a certificate for retro-handheld.local", self.out.getvalue())
        self.assertIsNone(local_ca.saved_device_cert("retro-handheld"))
        self.assertEqual((self.pushed, self.waits), ([], []))

    def test_cert_dry_run_with_cert_shows_entry_only(self):
        self.ours()
        self.assertEqual(self.cert_apply(self.other(), dry_run=True), [])
        self.assertIn("another certificate", self.out.getvalue())
        self.assertEqual((self.pushed, self.waits), ([], []))

    def test_cert_made_ca_prints_hint(self):
        for path in (*local_ca._paths(), *local_ca.cert_paths("retro-handheld")):
            if os.path.exists(path):
                os.remove(path)
        self.cert_apply(on_export=[])
        self.assertIn("Made the local CA", self.out.getvalue())

    def test_cert_fork_down_warns_and_skips(self):
        self.health = False
        self.assertEqual(self.cert_apply(), [])
        self.assertIn("isn't running", self.err.getvalue())
        self.assertEqual(self.pushed, [])

    def test_cert_and_folders_read_the_export_once(self):
        self.assertEqual(self.cert_apply(self.other(), srv=SRV), [])
        self.assertEqual(len(self.reads), 1)
        self.assertEqual(self.removed, [5555])
        self.assertTrue(self.written())
        self.assertIn("gui certificate = retro-handheld.local", self.out.getvalue())

    def test_cert_missing_export_asked_once(self):
        self.has_export = False
        self.cert_apply(srv=SRV)
        self.assertEqual(self.reads, [])
        self.assertEqual(self.err.getvalue().count("has no export"), 1)
        self.assertIn("so config apply can set the server, folders and GUI certificate", self.err.getvalue())

    def test_damaged_ca_warns_counts_and_keeps_the_folders(self):
        local_ca.ensure_ca()
        with open(local_ca._paths()[0], "w") as f:
            f.write("garbage")
        try:
            failed = self.cert_apply(srv=SRV)
        finally:
            for path in local_ca._paths():
                os.remove(path)
        self.assertEqual(failed, ["Syncthing-Fork"])
        self.assertIn("GUI certificate isn't set", self.err.getvalue())
        self.assertTrue(self.written())
        self.assertIn("device server", self.out.getvalue())
        self.assertEqual(self.pushed, [])

    def test_cert_tls_error_on_first_look_counts_as_not_ours(self):
        mine = self.ours()
        self.exported = fork_export(https=local_ca.fork_bundle(mine.encode()))
        calls = []
        def served():
            calls.append(1)
            if len(calls) == 1:
                raise ConnectionResetError("restarting")
            return mine
        self.assertEqual(self.cert_apply(served, on_import=[lambda: None]), [])
        self.assertEqual(len(self.waits), 2)

    def test_cert_skipped_for_a_card_name_with_no_host(self):
        with mock.patch.object(local_ca, "_NO_HOST", set()), mock.patch.object(local_ca, "card_host", lambda name: ""):
            self.assertEqual(self.cert_apply(card="日本"), [])
        self.assertEqual(self.err.getvalue().count("no letter or digit"), 1)
        self.assertEqual((self.reads, self.pushed), ([], []))

    def written(self):
        return [c for c in self.api_calls if c[0] != "GET"]

    def test_skips_when_syncthing_off(self):
        with mock.patch.object(spruce_syncthing, "enabled", lambda card=None: False):
            self.assertEqual(self.run_apply(), [])
        self.assertEqual(self.shells, [])

    def test_skips_when_the_card_has_syncthing_off(self):
        with mock.patch.object(spruce_syncthing, "enabled", lambda card=None: card != "card"):
            android_syncthing.apply("S", False, [], card_name="card")
        self.assertEqual(self.shells, [])

    def test_not_installed_prints_hint(self):
        self.packages = "package:other"
        self.assertEqual(self.run_apply(), [])
        self.assertIn("Syncthing-Fork isn't installed: install it from Obtainium", self.out.getvalue())
        self.assertEqual(self.shells, [("pm", "list", "packages")])

    def test_waits_for_the_install_then_sets_it_up(self):
        self.srv = None
        self.packages = "package:other"
        def installed(what, check):
            self.assertIn("install Syncthing-Fork", what)
            self.packages = f"package:{android_syncthing.PACKAGE}"
            return check()
        with mock.patch.object(android_syncthing.android, "wait_for", installed):
            self.assertEqual(self.run_apply(), [])
        self.assertIn("all files access = allow", self.out.getvalue())

    def test_dry_run_never_waits(self):
        self.packages, self.has_export = "package:other", False
        with mock.patch.object(android_syncthing.android, "wait_for", side_effect=AssertionError("waited")):
            self.run_apply(True)
            self.packages = f"package:{android_syncthing.PACKAGE}"
            self.run_apply(True)

    def test_access_entries_android_11(self):
        self.srv = None
        self.run_apply()
        pkg = android_syncthing.PACKAGE
        self.assertIn(("dumpsys", "deviceidle", "whitelist", f"+{pkg}"), self.shells)
        self.assertIn(("appops", "set", pkg, "MANAGE_EXTERNAL_STORAGE", "allow"), self.shells)
        self.assertIn("all files access = allow", self.out.getvalue())

    def test_access_entries_only_for_changed(self):
        self.srv = None
        pkg = android_syncthing.PACKAGE
        self.whitelist, self.appops = f"user,{pkg},10123", "MANAGE_EXTERNAL_STORAGE: allow"
        self.run_apply()
        self.assertFalse([w for w in self.shells if w[:2] == ("appops", "set") or w[:4] == ("dumpsys", "deviceidle", "whitelist", f"+{pkg}")])

    def test_access_entries_android_10(self):
        self.srv = None
        self.sdk = "29"
        self.run_apply()
        pkg = android_syncthing.PACKAGE
        self.assertIn(("pm", "grant", pkg, "android.permission.READ_EXTERNAL_STORAGE"), self.shells)
        self.assertIn(("pm", "grant", pkg, "android.permission.WRITE_EXTERNAL_STORAGE"), self.shells)
        self.assertFalse([w for w in self.shells if w[:2] == ("appops", "set")])
        self.assertIn("storage permission = granted", self.out.getvalue())

    def test_access_entries_android_10_already_granted(self):
        self.srv = None
        self.sdk = "29"
        self.dumpsys = "android.permission.WRITE_EXTERNAL_STORAGE: granted=true"
        self.run_apply()
        self.assertFalse([w for w in self.shells if w[:2] == ("pm", "grant")])

    def test_no_export_warns_without_failing(self):
        self.has_export = False
        self.assertEqual(self.run_apply(), [])
        self.assertIn("Syncthing-Fork has no export at /storage/emulated/0/backups/syncthing/config.zip", self.err.getvalue())
        self.assertEqual(self.api_calls, [])
        self.assertIn("all files access = allow", self.out.getvalue())

    def test_waits_for_the_export_then_sets_the_folders(self):
        self.has_export = False
        def exported(what, check):
            if "Import and Export > Export" in what:
                self.has_export = True
            return check()
        with mock.patch.object(android_syncthing.android, "wait_for", exported):
            self.assertEqual(self.run_apply(), [])
        self.assertNotIn("has no export", self.err.getvalue())
        self.assertTrue(self.written())

    def test_bad_export_warns_without_failing(self):
        self.exported = b"nope"
        self.assertEqual(self.run_apply(), [])
        self.assertIn("Syncthing-Fork's export isn't a zip; the server and folders aren't set", self.err.getvalue())

    def test_bad_export_login_only_names_the_login(self):
        self.exported, self.srv, self.login = b"nope", None, ("k", USER_HASH)
        self.assertEqual(self.run_apply(), [])
        self.assertIn("Syncthing-Fork's export isn't a zip; the GUI login isn't set", self.err.getvalue())
        self.assertNotIn("server", self.err.getvalue())

    def test_dry_run_never_launches_or_writes(self):
        self.health = False
        self.assertEqual(self.run_apply(True), [])
        self.assertFalse([w for w in self.shells if w[0] == "monkey"])
        self.assertEqual(self.written(), [])
        self.assertEqual([w for w in self.shells if w[:2] == ("appops", "set")], [])
        self.assertIn("Syncthing-Fork isn't running", self.out.getvalue())
        self.assertEqual(self.removed, [5555])

    def test_down_launches_app_then_warns(self):
        self.health = False
        self.assertEqual(self.run_apply(), [])
        self.assertTrue([w for w in self.shells if w[0] == "monkey"])
        self.assertIn("Syncthing-Fork isn't running", self.err.getvalue())

    def test_forward_removed_on_error(self):
        self.config_error = urllib.error.URLError("boom")
        self.assertEqual(self.run_apply(), ["Syncthing-Fork"])
        self.assertEqual(self.removed, [5555])

    def test_adb_error_fails(self):
        with mock.patch.object(adb, "exec_out", side_effect=adb.AdbError("lost")):
            self.assertEqual(self.run_apply(), ["Syncthing-Fork"])

    def test_rest_failure_still_shows_access_changes(self):
        self.config_error = urllib.error.URLError("boom")
        self.assertEqual(self.run_apply(), ["Syncthing-Fork"])
        self.assertIn("all files access = allow", self.out.getvalue())
        self.assertEqual(self.out.getvalue().count("all files access"), 1)

    def test_500_warns_and_fails(self):
        self.config_error = urllib.error.HTTPError("u", 500, "Server Error", {}, None)
        self.assertEqual(self.run_apply(), ["Syncthing-Fork"])
        self.assertIn("Syncthing-Fork:", self.err.getvalue())

    def test_403_warns_without_failing(self):
        self.config_error = urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
        self.assertEqual(self.run_apply(), [])
        self.assertIn("refused the export's API key", self.err.getvalue())
        self.assertEqual(self.removed, [5555])

    def test_real_run_sends_planned_calls(self):
        self.assertEqual(self.run_apply(), [])
        self.assertEqual([(m, p) for m, p, _ in self.written()],
                         [("PUT", f"/rest/config/devices/{SID}"), ("PUT", "/rest/config/folders/ra-saves"),
                          ("PUT", "/rest/config/folders/ra-states")])
        self.assertIn("device server", self.out.getvalue())
        self.assertEqual(self.removed, [5555])

    def test_dry_run_shows_plan_without_writing(self):
        self.assertEqual(self.run_apply(True), [])
        self.assertEqual(self.written(), [])
        self.assertIn("would set   device server", self.out.getvalue())

    def test_plan_warnings_are_printed(self):
        self.config = {"devices": [], "folders": [folder("ra-saves", "/elsewhere")]}
        self.run_apply()
        self.assertIn("ra-saves is at /elsewhere", self.err.getvalue())

    def test_android_login_without_server(self):
        self.srv, self.login = None, ("k", USER_HASH)
        self.assertEqual(self.run_apply(), [])
        self.assertEqual(self.written(), [("PATCH", "/rest/config/gui", {"user": "k", "password": USER_HASH})])
        self.assertFalse(any(p.startswith("/rest/config/devices") for _, p, _ in self.api_calls))
        self.assertIn("gui password", self.out.getvalue())

    def test_web_gui_hint_only_when_login_sent(self):
        self.srv, self.login = None, ("k", USER_HASH)
        self.run_apply(True)
        self.assertNotIn("Web GUI screen", self.out.getvalue())
        self.run_apply()
        self.assertEqual(self.out.getvalue().count("Web GUI screen now asks for your syncthing_gui login"), 1)
        self.gui = {"user": "k", "password": USER_HASH}
        self.run_apply()
        self.assertEqual(self.out.getvalue().count("Web GUI screen"), 1)

    def test_gui_password_never_printed(self):
        self.login = ("k", "$2y$10$" + "s3cretHASH" + "x" * 43)
        for dry_run in (True, False):
            self.run_apply(dry_run)
        self.assertIn("gui password", self.out.getvalue())
        self.assertNotIn("s3cretHASH", self.out.getvalue() + self.err.getvalue())
        self.assertNotIn(spruce_syncthing.GUI_PASSWORD, self.out.getvalue() + self.err.getvalue())


if __name__ == "__main__":
    unittest.main()
