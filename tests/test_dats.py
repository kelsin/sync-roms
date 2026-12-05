import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.parse
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
from sync_roms import inventory  # noqa: E402

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools")
dats = helpers.load_script(os.path.join(TOOLS, "dats.py"))

XML = b'<?xml version="1.0"?><datafile><header><name>X</name><version>20260101</version></header><game/></datafile>'
CMP = b'clrmamepro (\n\tname "X"\n\tversion "2026-02-02"\n)\ngame (\n\tname "G"\n)\n'


def zipped(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


class Names(unittest.TestCase):
    def test_redump_name(self):
        self.assertEqual(dats.redump_name("Sony - PlayStation - Datfile (10914) (2026-06-15 11-55-46).dat"),
                         "Sony - PlayStation")
        self.assertEqual(dats.redump_name("Plain Name.dat"), "Plain Name")
        self.assertEqual(dats.redump_name("Sony - PlayStation - BIOS Datfile (24) (2016-10-21).dat"),
                         "Sony - PlayStation - BIOS")

    def test_no_intro_name(self):
        want = ("Nintendo - Game Boy", "20261201-063421")
        self.assertEqual(dats.no_intro_name("Nintendo - Game Boy (Parent-Clone) (20261201-063421).dat"), want)
        self.assertEqual(dats.no_intro_name("Nintendo - Game Boy (20261201-063421).dat"), want)
        self.assertEqual(dats.no_intro_name("Nintendo - Game Boy.dat"), ("Nintendo - Game Boy", ""))

    def test_dat_version(self):
        self.assertEqual(dats.dat_version(XML), "20260101")
        self.assertEqual(dats.dat_version(CMP), "2026-02-02")
        self.assertEqual(dats.dat_version(b"<datafile><header><name>X</name></header></datafile>"), "")
        self.assertEqual(dats.dat_version(b"nothing"), "")
        self.assertEqual(dats.dat_version(b'<mame build="0.139 (mame0139)"><game name="a"/><game name="b"/></mame>'),
                         "0.139 (mame0139)")
        self.assertEqual(dats.dat_version(b'<mame><game name="a"/></mame>'), "")


class Storage(helpers.StorageFolder):
    def stored(self, key):
        path = os.path.join(self.root.name, key)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            return f.read()

    def index(self):
        return json.loads(self.stored("os/dats/index.json"))


class Import(Storage):
    def pack(self):
        path = os.path.join(self.root.name, "..", f"pack-{os.getpid()}.zip")
        with open(path, "wb") as f:
            f.write(zipped({
                "Nintendo - Game Boy (Parent-Clone) (20261201-063421).dat": XML,
                "Nintendo - Game Boy Color (20261201-063421).dat": CMP,
                "Some - Unknown (20261201-063421).dat": XML,
                "Sega - SG-1000 - SC-3000 (Parent-Clone) (20231205-110448).dat": XML,
            }))
        self.addCleanup(os.remove, path)
        return path

    def run_import(self, path):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dats.import_pack(path), 0)
        return out.getvalue()

    def test_import(self):
        path = self.pack()
        out = self.run_import(path)
        self.assertEqual(self.stored("os/dats/no-intro/Nintendo - Game Boy.dat"), XML)
        self.assertEqual(self.stored("os/dats/no-intro/Nintendo - Game Boy Color.dat"), CMP)
        self.assertIsNone(self.stored("os/dats/no-intro/Some - Unknown.dat"))
        index = self.index()
        self.assertEqual(index["os/dats/no-intro/Nintendo - Game Boy.dat"]["systems"], ["gb", "sgb"])
        self.assertEqual(index["os/dats/no-intro/Nintendo - Game Boy Color.dat"]["systems"], ["gbc"])
        self.assertEqual(self.index()["os/dats/no-intro/Sega - SG-1000 - SC-3000.dat"]["systems"], ["sg1000"])
        self.assertIn("3 written, 0 unchanged", out)
        self.assertIn("No No-Intro DAT for:", out)
        self.assertNotIn(" gb ", out.split("No No-Intro DAT for:")[1])
        self.assertIn("0 written, 3 unchanged", self.run_import(path))

    def test_later_duplicate_wins(self):
        path = os.path.join(self.root.name, "..", f"dup-{os.getpid()}.zip")
        with open(path, "wb") as f:
            f.write(zipped({"Nintendo - Game Boy (20260101-000000).dat": b"old",
                            "Nintendo - Game Boy (Parent-Clone) (20261201-000000).dat": b"new"}))
        self.addCleanup(os.remove, path)
        with mock.patch.object(dats.ui, "warn") as warn:
            self.run_import(path)
        warn.assert_called_once()
        self.assertEqual(self.stored("os/dats/no-intro/Nintendo - Game Boy.dat"), b"new")

    def test_main_saves_its_changes_to_the_storage_cache(self):
        self.build()
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(dats.usersettings, "apply_settings"):
            self.assertEqual(dats.main(["import", self.pack()]), 0)
        inventory.reset()
        files = inventory.current().files
        self.assertIn("os/dats/no-intro/Nintendo - Game Boy.dat", files)
        self.assertIn("os/dats/index.json", files)


class ImportClash(Import):

    def test_two_names_for_one_system_store_none(self):
        path = os.path.join(self.root.name, "..", f"clash-{os.getpid()}.zip")
        with open(path, "wb") as f:
            f.write(zipped({"Atari - Atari 2600 (20261201-000000).dat": XML,
                            "ATARI - Atari 2600 (20261201-000000).dat": CMP,
                            "Nintendo - Game Boy (20261201-000000).dat": XML}))
        self.addCleanup(os.remove, path)
        with mock.patch.object(dats.ui, "warn") as warn:
            self.run_import(path)
        self.assertIn("atari2600", warn.call_args[0][0])
        self.assertEqual(self.index().keys(), {"os/dats/no-intro/Nintendo - Game Boy.dat"})


GB = "Nintendo - Game Boy [T-En] Collection (2026-09-08).dat"
T_EN_FILES = [{"name": "DATs/DATs [T-En] Collection - 2026-09-08.zip"},
              {"name": "DATs/DATs [T-En] Collection - 2026-09-20.zip"}, {"name": "other.zip"}]
GB_DAT = b'<?xml version="1.0"?><datafile><header><name>GB</name><version>2026-09-08</version></header>' \
         b'<machine name="a"/></datafile>'


def t_en_pack_url(name):
    return dats.T_EN_DOWNLOAD.format(name=urllib.parse.quote(name))


def t_en_route(url, files=T_EN_FILES):
    """What archive.org serves for the T-En metadata and the newest pack, None for any other URL."""
    if url == dats.T_EN_METADATA:
        return json.dumps({"files": files}).encode(), ""
    if url == t_en_pack_url("DATs/DATs [T-En] Collection - 2026-09-20.zip"):
        return zipped({GB: GB_DAT,
                       "Casio - Loopy [T-En] Collection (2026-07-29).dat": XML,
                       "Sony - PlayStation [T-En] Collection (2026-09-18).dat": XML}), ""
    return None


class Fetch(Storage):
    PSX = "Sony - PlayStation - Datfile (1) (2026-06-15 11-55-46).dat"
    BIOS = "Sony - PlayStation - BIOS Datfile (24) (2016-10-21).dat"

    def fake(self, url):
        self.calls.append(url)
        served = t_en_route(url)
        if served:
            return served
        if url.endswith("/psx/"):
            return zipped({self.PSX: XML}), ""
        if url.endswith("/psx-bios/"):
            return CMP, self.BIOS  # the BIOS datfiles are served as a raw .dat
        raise OSError("no route")

    def setUp(self):
        super().setUp()
        self.calls = []
        self.enterContext(mock.patch.object(dats, "download", self.fake))

    def fetch(self, *systems, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            return dats.fetch(list(systems), **kw)

    def test_fetch_and_skip(self):
        self.assertEqual(self.fetch("psx"), 0)
        self.assertEqual(self.stored("os/dats/redump/Sony - PlayStation.dat"), XML)
        self.assertEqual(self.stored("os/dats/redump/Sony - PlayStation - BIOS.dat"), CMP)
        entry = self.index()["os/dats/redump/Sony - PlayStation.dat"]
        self.assertEqual(entry, {"source": "redump", "systems": ["psx"], "version": "20260101"})
        self.assertEqual(self.index()["os/dats/redump/Sony - PlayStation - BIOS.dat"]["version"], "2026-02-02")
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(self.fetch("psx"), 0)
        self.assertEqual(len(self.calls), 4)

    def test_default_fetch_lists_each_system_once(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(dats.ui, "warn"):
            dats.fetch([], dry_run=True)
        lines = [line for line in out.getvalue().splitlines() if line.startswith("would fetch psx:")]
        self.assertEqual(len(lines), len(set(lines)))
        self.assertEqual(len([line for line in lines if line.endswith("/psx/")]), 1)

    def test_refresh_rewrites_only_changes(self):
        self.fetch("psx")
        path = os.path.join(self.root.name, "os/dats/redump/Sony - PlayStation.dat")
        before = os.stat(path).st_mtime_ns
        self.fetch("psx", refresh=True)
        self.assertEqual(len(self.calls), 8)
        self.assertEqual(os.stat(path).st_mtime_ns, before)

    def test_index_keeps_entries_added_meanwhile(self):
        other = {"os/dats/redump/Other.dat": {"source": "redump", "systems": ["x"], "version": "1"}}
        real = dats.download

        def download(url):
            if not self.calls:  # another machine writes the index during the first download
                self.put("os/dats/index.json", 0)
                with open(os.path.join(self.root.name, "os/dats/index.json"), "w") as f:
                    json.dump(other, f)
            return self.fake(url)
        with mock.patch.object(dats, "download", download):
            self.fetch("psx")
        self.assertIn("os/dats/redump/Other.dat", self.index())
        self.assertIn("os/dats/redump/Sony - PlayStation.dat", self.index())

    def test_interrupted_download_warns_and_goes_on(self):
        def download(url):
            if url.endswith("/ps2/"):
                raise http.client.IncompleteRead(b"x")
            return self.fake(url)
        with mock.patch.object(dats, "download", download), mock.patch.object(dats.ui, "warn") as warn:
            self.assertEqual(self.fetch("ps2", "psx"), 1)
        self.assertTrue(warn.called)
        self.assertEqual(self.stored("os/dats/redump/Sony - PlayStation.dat"), XML)
        self.assertIn("os/dats/redump/Sony - PlayStation.dat", self.index())

    def test_raw_download_needs_a_dat_name(self):
        with self.assertRaises(ValueError):
            dats.dat_member(b"not a zip", "")

    def test_oversize_member_is_refused(self):
        with mock.patch.object(dats, "MAX_BYTES", 5), mock.patch.object(dats.ui, "warn") as warn:
            self.assertEqual(self.fetch("psx"), 1)
        self.assertTrue(warn.called)
        self.assertIsNone(self.stored("os/dats/redump/Sony - PlayStation.dat"))

    def test_dry_run_downloads_nothing(self):
        self.assertEqual(self.fetch("psx", dry_run=True), 0)
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.stored("os/dats/index.json"))

    def test_one_failure_warns_and_goes_on(self):
        with mock.patch.object(dats.ui, "warn") as warn:
            self.assertEqual(self.fetch("ps2", "psx"), 1)
        self.assertTrue(warn.called)
        self.assertTrue(all(c[0][0].startswith(("ps2:", "t-en:")) for c in warn.call_args_list))
        self.assertEqual(self.stored("os/dats/redump/Sony - PlayStation.dat"), XML)


class TEn(Storage):
    KEY = "os/dats/t-en/Nintendo - Game Boy [T-En] Collection.dat"

    def setUp(self):
        super().setUp()
        self.calls = []
        self.files = T_EN_FILES
        self.body = None
        self.enterContext(mock.patch.object(dats, "download", self.fake))

    def fake(self, url):
        self.calls.append(url)
        if self.body is not None and url == dats.T_EN_METADATA:
            return self.body, ""
        served = t_en_route(url, self.files)
        if served:
            return served
        raise OSError("no route")

    def fetch(self, *systems, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            return dats.fetch(list(systems), **kw)

    def test_t_en_name(self):
        self.assertEqual(dats.t_en_name("x/" + GB), "Nintendo - Game Boy [T-En] Collection")

    def test_newest_t_en_pack(self):
        self.assertEqual(dats.newest_t_en_pack(T_EN_FILES), "DATs/DATs [T-En] Collection - 2026-09-20.zip")
        self.assertIsNone(dats.newest_t_en_pack([]))

    def test_t_en_stores_mapped_dats_without_date(self):
        self.assertEqual(self.fetch("gb"), 0)
        self.assertEqual(self.stored(self.KEY), GB_DAT)
        index = self.index()
        self.assertEqual(index[self.KEY], {"source": "t-en", "systems": ["gb", "sgb"], "version": "2026-09-08"})
        self.assertFalse(any("Loopy" in k for k in index))
        self.assertFalse(any("Loopy" in k for k in os.listdir(os.path.join(self.root.name, "os/dats/t-en"))))
        self.assertNotIn(t_en_pack_url("DATs/DATs [T-En] Collection - 2026-09-08.zip"), self.calls)

    def test_t_en_only_system_is_known(self):
        with mock.patch.object(dats.ui, "warn") as warn:
            self.assertEqual(self.fetch("gb"), 0)
        warn.assert_not_called()

    def test_t_en_skips_when_stored_and_refreshes(self):
        self.fetch("gb")
        count = len(self.calls)
        path = os.path.join(self.root.name, self.KEY)
        before = os.stat(path).st_mtime_ns
        self.assertEqual(self.fetch("gb"), 0)
        self.assertEqual(len(self.calls), count)
        self.assertEqual(self.fetch("gb", refresh=True), 0)
        self.assertEqual(len(self.calls), count + 2)
        self.assertEqual(os.stat(path).st_mtime_ns, before)

    def test_t_en_dry_run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dats.fetch(["gb"], dry_run=True), 0)
        self.assertEqual(self.calls, [])
        self.assertIn("t-en", out.getvalue())

    def test_t_en_no_pack_warns(self):
        for files, body in (([], None), (None, b"not json")):
            self.files = files if files is not None else T_EN_FILES
            self.body = body
            with mock.patch.object(dats.ui, "warn") as warn:
                self.assertEqual(self.fetch("gb"), 1)
            self.assertTrue(warn.call_args[0][0].startswith("t-en:"))
            self.assertIsNone(self.stored(self.KEY))
            self.assertFalse(os.path.exists(os.path.join(self.root.name, "os/dats/t-en")))

    def test_t_en_pack_without_a_wanted_dat_warns(self):
        with mock.patch.object(dats.ui, "warn") as warn:
            self.assertEqual(self.fetch("gba"), 1)
        self.assertIn("t-en: no DAT for gba in DATs/DATs [T-En] Collection - 2026-09-20.zip",
                      [c[0][0] for c in warn.call_args_list])

    def test_list_shows_t_en(self):
        self.fetch("gb")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            dats.list_dats()
        self.assertIn(f"t-en gb: {self.KEY} (2026-09-08)", out.getvalue())
        self.assertIn("t-en nes: missing", out.getvalue())


class GithubDate(Storage):
    URL = "https://raw.githubusercontent.com/o/r/master/metadata/a%20b.xml"
    BARE = b"<mame><game name='a'/></mame>"

    def fetch(self, download, **kw):
        arcade = {"mame": {"dat": self.URL}}
        with mock.patch.object(dats.arcade_sets, "ITEMS", arcade), mock.patch.object(dats, "download", download), \
                contextlib.redirect_stdout(io.StringIO()):
            return dats.fetch(["mame"], **kw)

    def good(self, url, **kw):
        if url.startswith("https://api.github.com/"):
            self.api = url
            return b'[{"commit": {"committer": {"date": "2021-03-20T10:00:00Z"}}}]', ""
        return self.BARE, ""

    def test_commit_date_is_the_version(self):
        self.assertEqual(self.fetch(self.good), 0)
        self.assertEqual(self.index()["os/dats/arcade/mame.dat"]["version"], "2021-03-20")
        self.assertIn("path=metadata%2Fa+b.xml&sha=master&per_page=1", self.api)

    def test_api_failure_leaves_no_version(self):
        def download(url, **kw):
            if url.startswith("https://api.github.com/"):
                raise OSError("down")
            return self.BARE, ""
        with mock.patch.object(dats.ui, "warn") as warn:
            self.assertEqual(self.fetch(download), 0)
        warn.assert_called_once()
        self.assertEqual(self.index()["os/dats/arcade/mame.dat"]["version"], "")

    def seed(self, version):
        self.put("os/dats/arcade/mame.dat", 0)
        with open(os.path.join(self.root.name, "os/dats/arcade/mame.dat"), "wb") as f:
            f.write(self.BARE)
        with open(os.path.join(self.root.name, "os/dats/index.json"), "w") as f:
            json.dump({"os/dats/arcade/mame.dat": {"source": "arcade", "systems": ["mame"], "version": version}}, f)

    def test_refresh_keeps_a_version_when_the_lookup_fails(self):
        self.seed("2026-11-11")
        calls = []

        def download(url, **kw):
            calls.append(url)
            if url.startswith("https://api.github.com/"):
                raise OSError("rate limited")
            return self.BARE, ""
        with mock.patch.object(dats.ui, "warn") as warn:
            self.assertEqual(self.fetch(download, refresh=True), 0)
        self.assertEqual(self.index()["os/dats/arcade/mame.dat"]["version"], "2026-11-11")
        self.assertFalse(warn.called)
        self.assertEqual(calls, [self.URL])  # unchanged bytes and a version: no API call

    def test_refresh_fills_an_empty_version(self):
        self.seed("")
        self.assertEqual(self.fetch(self.good, refresh=True), 0)
        self.assertEqual(self.index()["os/dats/arcade/mame.dat"]["version"], "2021-03-20")


if __name__ == "__main__":
    unittest.main()
