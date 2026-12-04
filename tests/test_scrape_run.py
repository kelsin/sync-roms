import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from helpers import StorageDir  # noqa: E402
from PIL import Image  # noqa: E402
from sync_roms import ignore, s3, scrape_online, scrape_plan, scrape_review, scrape_state, screenscraper, store, ui, upload, usersettings  # noqa: E402

GBA = {"name": "Game Boy Advance", "bucket": "gba", "screenscraper": 12, "full_system": True, "folders": {}}
NES = {"name": "NES", "bucket": "nes", "screenscraper": 3, "full_system": True, "folders": {}}
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 8
REAL_MAKE_ART = scrape_plan.make_art


def image_bytes(size=(600, 400)):
    out = io.BytesIO()
    Image.new("RGB", size, (200, 10, 10)).save(out, "PNG")
    return out.getvalue()
CREDS = {"screenscraper_user": "me", "screenscraper_password": "hunter2"}
STATE = ("/matches.json", "/unknown.json", "/nomedia.json", "/hashes.json", "scrapes/notgames.json")


def game(gid, name, media=("box-2D", "ss")):
    return {"id": gid, "noms": [{"region": "wor", "text": name}],
            "medias": [{"type": t, "region": "wor", "url": f"http://media/{gid}/{t}"} for t in media]}


class FakeClient:
    def __init__(self, games, quota_at=None, fail_urls=(), errors=None):
        self.games = games  # ROM file name -> game dict
        self.quota_at = quota_at  # ROM file name whose lookup hits the daily quota
        self.fail_urls = set(fail_urls)
        self.errors = errors or {}  # ROM file name -> list of exceptions raised by its lookups, in order
        self.download_errors = {}  # URL -> exception its download raises
        self.quota_errors = []
        self.threads = 2
        self.used_today = 0  # requests used today before the run
        self.last_quota = None
        self.lookups, self.downloads, self.games_asked, self.quota_calls = [], [], [], 0

    def quota(self):
        self.quota_calls += 1
        if self.quota_errors:
            raise self.quota_errors.pop(0)
        self.last_quota = screenscraper.Quota(self.threads, self.used_today, 1000)
        return self.last_quota

    def lookup(self, system_id, rom_name, size, md5=None, sha1=None, crc=None):
        self.lookups.append(rom_name)
        self.last_quota = screenscraper.Quota(self.threads, self.used_today + len(self.lookups), 1000)
        if rom_name == self.quota_at:
            raise screenscraper.QuotaExceeded("quota")
        if self.errors.get(rom_name):
            raise self.errors[rom_name].pop(0)
        if rom_name not in self.games:
            raise screenscraper.NotFound("not found")
        return self.games[rom_name]

    def game(self, game_id):
        self.games_asked.append(game_id)
        for g in self.games.values():
            if g["id"] == game_id:
                return g
        raise screenscraper.NotFound("not found")

    def download(self, url, dest, limit=None, stop=None):
        self.downloads.append(url)
        if url in self.fail_urls:
            raise screenscraper.ApiError("ScreenScraper request failed (HTTP 500)")
        if url in self.download_errors:
            raise self.download_errors[url]
        with open(dest, "wb") as f:
            f.write(PNG)


class RetryTest(unittest.TestCase):
    def test_retry_is_bounded_and_ends_when_stopped(self):
        self.assertGreaterEqual(sum(scrape_online.RETRY_WAIT * 2 ** i for i in range(scrape_online.RETRIES)), 60,
                                "the waits must outlast a per-minute cap")
        calls = []

        def down():
            calls.append(1)
            raise screenscraper.Transient("down")
        with mock.patch.object(scrape_online, "RETRY_WAIT", 0), self.assertRaises(screenscraper.Transient):
            scrape_online._retry(None, down)
        self.assertEqual(len(calls), scrape_online.RETRIES + 1)
        stop, calls[:] = threading.Event(), []
        stop.set()
        with mock.patch.object(scrape_online, "RETRY_WAIT", 1000), self.assertRaises(screenscraper.Stopped):
            scrape_online._retry(stop, down)  # returns at once instead of waiting 1000 s
        self.assertEqual(len(calls), 1)


class RunBase(StorageDir):
    systems = [GBA]

    def setUp(self):
        super().setUp()
        self.client = FakeClient({"a.zip": game(1, "Alpha"), "b.zip": game(2, "Beta"), "c.zip": game(3, "Gamma"),
                                  "d.zip": game(4, "Delta")})
        self.settings = dict(CREDS)
        self.confirm = mock.Mock(return_value=True)
        self.out = io.StringIO()
        self.err = io.StringIO()
        for p in (mock.patch.object(store, "load_manifest", side_effect=lambda *a: {"systems": self.systems}),
                  mock.patch.object(usersettings, "load_settings", side_effect=lambda: dict(self.settings)),
                  mock.patch.object(screenscraper, "Client", side_effect=lambda *a, **k: self.client),
                  mock.patch.object(ui, "confirm", self.confirm),
                  mock.patch.object(scrape_plan, "can_shrink", return_value=True),
                  mock.patch.object(scrape_plan, "make_art", side_effect=lambda src, dst, box=None: shutil.copyfile(src, dst)),
                  mock.patch.object(upload, "ProcessPoolExecutor", ThreadPoolExecutor),  # so the stub reaches the conversion
                  mock.patch.object(scrape_online, "RETRY_WAIT", 0)):
            self.enterContext(p)
        threads = set(threading.enumerate())
        self.addCleanup(self.join_threads, threads)  # runs before the patches stop

    def join_threads(self, before):
        """No worker thread may outlive the test (it would run unpatched)."""
        for t in set(threading.enumerate()) - before:
            t.join(5)
            self.assertFalse(t.is_alive(), f"thread {t.name} outlived the test")

    def run_scrape(self, **kw):
        args = SimpleNamespace(**{"system": None, "retry": False, "skip_media": [], "dry_run": False, **kw})
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            return scrape_online.scrape_command(args)

    def metadata(self, system="gba"):
        path = os.path.join(self.root, "scrapes", system, "metadata.json")
        if not os.path.exists(path):
            return {}
        with open(path) as f:
            return json.load(f)

    def read(self, key):
        with open(os.path.join(self.root, key), "rb") as f:
            return f.read()

    def stored(self, prefix="scrapes/"):
        """The media and metadata keys under prefix (not the scrape state files)."""
        return {k for k in s3.list_sizes(prefix) if not k.endswith(STATE)}


class ScrapeRunTest(RunBase):
    def test_dry_run_writes_nothing(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.assertEqual(self.run_scrape(dry_run=True), 0)
        self.assertEqual(self.stored(), set())
        self.assertEqual(self.client.lookups, [])
        self.confirm.assert_not_called()
        self.assertIn("a.zip", self.out.getvalue())
        self.assertIn("2 to scrape", self.out.getvalue())

    def test_media_uploaded_before_metadata_entry(self):
        self.put("gba/a.zip")
        order = []
        real_put = s3.put_text

        def put_text(key, text):
            if key.endswith("/metadata.json"):
                order.append(("metadata", key, set(s3.list_sizes("scrapes/gba/covers/"))))
            return real_put(key, text)
        with mock.patch.object(upload, "run_uploads", wraps=upload.run_uploads) as ru, \
                mock.patch.object(s3, "put_text", side_effect=put_text):
            ru.side_effect = lambda todo, quiet=False: order.append(("media", sorted(j[0] for j in todo))) or upload.run_copies(todo, quiet)
            self.assertEqual(self.run_scrape(), 0)
        self.assertEqual([o[0] for o in order], ["media", "metadata"])
        self.assertIn("scrapes/gba/covers/a.png", order[0][1])
        self.assertEqual(order[1][2], {"scrapes/gba/covers/a.png"})
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Alpha"}})
        self.assertIn("scrapes/gba/screenshots/a.png", self.stored())
        self.confirm.assert_called_once()

    def test_existing_metadata_entries_preserved_and_rerun_is_noop(self):
        self.put("gba/old.zip")
        self.put("gba/a.zip")
        self.put("scrapes/gba/metadata.json", json.dumps({"old.zip": {"name": "Old", "desc": "kept"}}).encode())
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.metadata(), {"old.zip": {"name": "Old", "desc": "kept"}, "a.zip": {"name": "Alpha"}})
        self.assertEqual(self.client.lookups, ["a.zip"])
        before = self.metadata()
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.client.lookups, ["a.zip"])
        self.assertEqual(self.confirm.call_count, 1)
        self.assertEqual(self.metadata(), before)

    def test_metadata_reread_before_each_batch_write(self):
        self.put("gba/a.zip")
        real_run = upload.run_copies

        def run_copies(todo, quiet=False):  # someone else writes metadata.json while the batch uploads
            s3.put_text("scrapes/gba/metadata.json", json.dumps({"other.zip": {"name": "Other"}}))
            return real_run(todo, quiet)
        with mock.patch.object(upload, "run_copies", side_effect=run_copies):
            self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(set(self.metadata()), {"a.zip", "other.zip"})

    def test_quota_exceeded_stops_cleanly_and_keeps_finished_roms(self):
        for r in ("a.zip", "b.zip", "c.zip", "d.zip", "e.zip", "f.zip"):
            self.put(f"gba/{r}")
        self.client.quota_at = "c.zip"
        self.client.threads = 1  # with two, c.zip can hit the quota while b.zip is still downloading, which stops it
        with mock.patch.object(scrape_online, "BATCH", 2):
            self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(set(self.metadata()), {"a.zip", "b.zip"})  # d.zip never starts once c.zip stops the run
        self.assertNotIn("c.zip", self.metadata())
        self.assertNotIn("e.zip", self.client.lookups)
        self.assertNotIn("f.zip", self.client.lookups)
        self.assertFalse(scrape_state.is_unknown("gba", "c.zip"))
        self.assertIn("quota", self.err.getvalue().lower())
        self.assertIn("again", self.err.getvalue().lower())

    def test_not_found_marks_unknown_and_writes_nothing_for_it(self):
        self.put("gba/a.zip")
        self.put("gba/zzz.zip")
        self.assertEqual(self.run_scrape(), 0)
        self.assertTrue(scrape_state.is_unknown("gba", "zzz.zip"))
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        self.assertEqual(set(self.metadata()), {"a.zip"})
        self.assertFalse(any("/zzz." in k for k in self.stored()))
        self.assertIn("zzz.zip", self.out.getvalue())
        self.client.lookups.clear()
        self.run_scrape()
        self.assertEqual(self.client.lookups, [])
        self.run_scrape(retry=True)
        self.assertEqual(self.client.lookups, ["zzz.zip"])

    def test_skip_media_type_not_downloaded(self):
        self.put("gba/a.zip")
        self.assertEqual(self.run_scrape(skip_media=["screenshots"]), 0)
        self.assertNotIn("http://media/1/ss", self.client.downloads)
        self.assertIn("http://media/1/box-2D", self.client.downloads)
        self.assertFalse(any("/screenshots/" in k for k in self.stored()))
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def test_failed_media_download_leaves_no_metadata_entry(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.client.fail_urls = {"http://media/1/ss"}
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(set(self.metadata()), {"b.zip"})
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        self.assertIn("a.zip", self.err.getvalue())

    def test_missing_media_type_is_not_a_failure(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("box-2D",))
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def test_network_errors_skip_only_that_rom(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.put("gba/c.zip")
        self.client.errors = {"a.zip": [ValueError("unknown url type")],
                              "b.zip": [screenscraper.ApiError("ScreenScraper request failed (HTTP 500)")]}
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(set(self.metadata()), {"c.zip"})
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        self.assertFalse(scrape_state.is_unknown("gba", "b.zip"))

    def test_rate_limit_is_retried(self):
        self.put("gba/a.zip")
        self.client.errors = {"a.zip": [screenscraper.RateLimited("429"), screenscraper.RateLimited("429")]}
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.client.lookups, ["a.zip"] * 3)
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def test_transient_media_error_is_retried_and_rom_completes(self):
        self.put("gba/a.zip")
        real, fails = self.client.download, [screenscraper.Transient("ScreenScraper request failed (HTTP 502)")]

        def download(url, dest, limit=None, stop=None):
            if url == "http://media/1/ss" and fails:
                self.client.downloads.append(url)
                raise fails.pop()
            return real(url, dest, limit, stop)
        self.client.download = download
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.client.downloads.count("http://media/1/ss"), 2)
        self.assertEqual(self.client.lookups, ["a.zip"])
        self.assertEqual(set(self.metadata()), {"a.zip"})
        self.assertIn("scrapes/gba/screenshots/a.png", self.stored())

    def test_media_file_that_keeps_failing_is_skipped_and_the_rom_recorded(self):
        for r in ("a.zip", "b.zip", "c.zip", "d.zip"):
            self.put(f"gba/{r}")
        self.client.threads = 1
        for gid in (1, 2, 3):  # three ROMs in a row: the run isn't stopped as unreachable
            self.client.download_errors[f"http://media/{gid}/ss"] = screenscraper.Transient("ScreenScraper download failed (IncompleteRead)")
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.client.lookups, ["a.zip", "b.zip", "c.zip", "d.zip"])
        self.assertEqual(self.client.downloads.count("http://media/1/ss"), scrape_online.RETRIES + 1)
        self.assertEqual(set(self.metadata()), {"a.zip", "b.zip", "c.zip", "d.zip"})
        self.assertIn("scrapes/gba/covers/a.png", self.stored())
        self.assertNotIn("scrapes/gba/screenshots/a.png", self.stored())
        self.assertIn("scrapes/gba/screenshots/d.png", self.stored())
        self.assertIn("gba/a.zip: screenshots skipped (ScreenScraper download failed (IncompleteRead))", self.out.getvalue())
        self.assertNotIn("couldn't be reached", self.out.getvalue() + self.err.getvalue())
        self.assertIn("3 media file(s) skipped; run `sync-roms scrape --fill-media` to fetch them", self.out.getvalue())
        self.assertNotIn("screenshots", scrape_state.snapshot().not_offered("gba", "a.zip"))  # it was offered
        self.client.download_errors.clear()
        self.client.lookups.clear()
        self.assertEqual(self.run_scrape(fill_media=True), 0)  # so --fill-media asks for it again
        self.assertEqual(self.client.lookups, ["a.zip", "b.zip", "c.zip"])
        self.assertIn("scrapes/gba/screenshots/a.png", self.stored())

    def test_roms_whose_media_all_keeps_failing_stop_the_run_as_unreachable(self):
        for r in ("a.zip", "b.zip", "c.zip", "d.zip"):
            self.put(f"gba/{r}")
        self.client.threads = 1
        for gid in (1, 2, 3, 4):  # the lookups answer, no media file can be downloaded
            for mtype in ("box-2D", "ss"):
                self.client.download_errors[f"http://media/{gid}/{mtype}"] = screenscraper.Transient("ScreenScraper download failed (TimeoutError)")
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.client.lookups, ["a.zip", "b.zip", "c.zip"])
        self.assertEqual(self.metadata(), {})
        self.assertEqual(self.stored(), set())
        out = self.out.getvalue()
        self.assertIn("gba/a.zip: ScreenScraper download failed (TimeoutError); skipped", self.err.getvalue())
        self.assertIn("couldn't be reached for 3 ROMs in a row", self.err.getvalue())
        self.assertIn("run `sync-roms scrape` again later", self.err.getvalue())
        self.assertNotIn("media file(s) skipped", out)

    def test_rom_whose_only_media_file_keeps_failing_is_unreachable(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("ss",))
        self.client.download_errors["http://media/1/ss"] = error = screenscraper.Transient("ScreenScraper download failed (IncompleteRead)")
        with tempfile.TemporaryDirectory() as tmp:
            got = scrape_online.scrape_rom(self.client, GBA, ("a.zip", 3, '"x-1"'), tmp, set(), threading.Event())
        self.assertEqual(got, ("unreachable", error))

    def test_rate_limited_media_file_is_skipped_and_the_rom_kept(self):
        self.put("gba/a.zip")
        self.client.download_errors["http://media/1/ss"] = screenscraper.RateLimited("ScreenScraper answered HTTP 429")
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(set(self.metadata()), {"a.zip"})
        self.assertIn("scrapes/gba/covers/a.png", self.stored())
        self.assertNotIn("scrapes/gba/screenshots/a.png", self.stored())

    def test_rom_whose_only_media_file_is_rate_limited_is_unreachable(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("ss",))
        self.client.download_errors["http://media/1/ss"] = error = screenscraper.RateLimited("ScreenScraper answered HTTP 429")
        with tempfile.TemporaryDirectory() as tmp:
            got = scrape_online.scrape_rom(self.client, GBA, ("a.zip", 3, '"x-1"'), tmp, set(), threading.Event())
        self.assertEqual(got, ("unreachable", error))

    def test_roms_that_keep_being_rate_limited_stop_the_run_as_unreachable(self):
        for r in ("a.zip", "b.zip", "c.zip", "d.zip"):
            self.put(f"gba/{r}")
        self.client.threads = 1
        for gid in (1, 2, 3, 4):
            for mtype in ("box-2D", "ss"):
                self.client.download_errors[f"http://media/{gid}/{mtype}"] = screenscraper.RateLimited("ScreenScraper answered HTTP 429")
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.client.lookups, ["a.zip", "b.zip", "c.zip"])
        self.assertIn("couldn't be reached for 3 ROMs in a row", self.err.getvalue())

    def test_refused_login_stops_the_run_after_one_rom(self):
        for r in ("a.zip", "b.zip", "c.zip", "d.zip"):
            self.put(f"gba/{r}")
        self.client.threads = 1
        self.client.errors = {"a.zip": [screenscraper.Refused("ScreenScraper refused the login (HTTP 403); check it with "
                                                              "`sync-roms scrape --set-credentials`")]}
        with mock.patch.object(scrape_online, "BATCH", 2):
            self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.client.lookups, ["a.zip"])
        self.assertEqual(self.metadata(), {})
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        self.assertEqual(scrape_state.snapshot().not_offered("gba", "a.zip"), set())
        out = self.out.getvalue()
        self.assertIn("refused the login", self.err.getvalue())
        self.assertIn("scrape --set-credentials", self.err.getvalue())
        self.assertNotIn("Done", out)

    def down(self, *roms):
        """Every lookup of these ROMs fails to reach ScreenScraper, retries included."""
        for r in roms:
            self.client.errors[r] = [screenscraper.Transient("ScreenScraper request failed (URLError)") for _ in range(10)]

    def test_three_roms_in_a_row_that_cant_reach_screenscraper_stop_the_run(self):
        for r in "abcdef":
            self.put(f"gba/{r}.zip")
        self.client.threads = 1
        self.down("a.zip", "b.zip", "c.zip", "d.zip")
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.client.lookups, ["a.zip"] * 4 + ["b.zip"] * 4 + ["c.zip"] * 4)  # each tried RETRIES more times
        self.assertEqual(self.metadata(), {})
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        out = self.out.getvalue()
        self.assertIn("couldn't be reached for 3 ROMs in a row", self.err.getvalue())
        self.assertIn("URLError", self.err.getvalue())
        self.assertIn("run `sync-roms scrape` again later", self.err.getvalue())

    def test_systems_with_unreadable_metadata_are_skipped_in_the_manifests_order(self):
        self.systems = [NES, {**GBA, "bucket": "gb"}, GBA]
        for name, text in (("nes", b"[]"), ("gb", b"{nope"), ("gba", b"{}")):
            self.put(f"{name}/a.zip")
            self.put(f"scrapes/{name}/metadata.json", text)
        self.assertEqual(self.run_scrape(), 0)
        out = self.out.getvalue()
        warnings = [f"  ⚠️  scrapes/{name}/metadata.json isn't valid JSON; skipping {name}\n" for name in ("nes", "gb")]
        self.assertIn("".join(warnings), out)
        self.assertNotIn("skipping gba", out)
        self.assertEqual(self.client.lookups, ["a.zip"])
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def test_count_of_roms_in_a_row_spans_systems(self):
        self.systems = [GBA, NES]
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.put("nes/c.zip")
        self.put("nes/d.zip")
        self.client.threads = 1
        self.down("a.zip", "b.zip", "c.zip")
        self.assertEqual(self.run_scrape(all=True), 1)
        self.assertNotIn("d.zip", self.client.lookups)
        self.assertIn("in a row", self.err.getvalue())

    def test_a_success_resets_the_count(self):
        for r in "abcdef":
            self.put(f"gba/{r}.zip")
            self.client.games.setdefault(f"{r}.zip", game(ord(r), r))
        self.client.threads = 1
        self.down("a.zip", "b.zip", "d.zip", "e.zip")
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(set(self.metadata()), {"c.zip", "f.zip"})
        self.assertNotIn("in a row", self.out.getvalue())
        self.assertIn("Done with 4 failure(s)", self.out.getvalue())

    def test_single_rom_batch_failing_does_not_stop_the_run(self):
        for r in ("a.zip", "b.zip", "c.zip"):
            self.put(f"gba/{r}")
        self.client.threads = 1
        self.down("a.zip")
        with mock.patch.object(scrape_online, "BATCH", 1):
            self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(set(self.metadata()), {"b.zip", "c.zip"})
        self.assertIn("a.zip: ScreenScraper request failed (URLError); skipped", self.err.getvalue())
        self.assertNotIn("in a row", self.out.getvalue())

    def test_local_save_errors_are_not_retried_or_counted(self):
        for r in ("a.zip", "b.zip", "c.zip", "d.zip"):
            self.put(f"gba/{r}")
        self.client.threads = 1
        full = screenscraper.ApiError("Couldn't save a ScreenScraper download (No space left on device)")
        for gid in (1, 2, 3):
            self.client.download_errors[f"http://media/{gid}/box-2D"] = full
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.client.downloads.count("http://media/1/box-2D"), 1)
        self.assertEqual(set(self.metadata()), {"d.zip"})
        self.assertIn("a.zip: Couldn't save a ScreenScraper download (No space left on device); skipped", self.err.getvalue())
        self.assertNotIn("in a row", self.out.getvalue())

    def test_quota_checked_before_the_confirm(self):
        self.put("gba/a.zip")
        self.confirm.side_effect = lambda *a, **k: self.client.quota_calls == 1
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def test_quota_without_account_warns(self):
        self.put("gba/a.zip")
        self.client.quota = lambda: None
        self.assertEqual(self.run_scrape(), 0)
        self.assertIn("no account details", self.out.getvalue())
        self.assertIn("--set-credentials", self.out.getvalue())
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def test_lookup_result_reused_not_fetched_again(self):
        self.put("gba/a.zip")
        self.run_scrape()
        self.assertEqual(self.client.games_asked, [])

    def test_cancel_writes_nothing(self):
        self.put("gba/a.zip")
        self.confirm.return_value = False
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.client.lookups, [])
        self.assertEqual(self.stored(), set())

    def test_credentials_missing_fails_with_how_to_set_them(self):
        self.put("gba/a.zip")
        self.settings = {"screenscraper_user": "me"}
        with self.assertRaises(SystemExit) as cm:
            self.run_scrape()
        self.assertEqual(cm.exception.code, 3)
        err = self.err.getvalue()
        self.assertIn("screenscraper_password", err)
        self.assertIn("scrape --set-credentials", err)
        self.assertNotIn("hunter2", err + self.out.getvalue())
        self.assertEqual(self.stored(), set())


class FixRoundOneTest(RunBase):
    def test_unknown_error_text_never_printed(self):
        self.put("gba/a.zip")
        url = "http://media/1/ss?ssid=me&sspassword=hunter2&devpassword=devpw"
        self.client.games["a.zip"]["medias"][1]["url"] = url
        self.client.download_errors[url] = ValueError("bad URL " + url)
        self.assertEqual(self.run_scrape(), 1)
        printed = self.out.getvalue() + self.err.getvalue()
        self.assertIn("a.zip", printed)
        self.assertIn("ValueError", printed)
        self.assertNotIn("hunter2", printed)
        self.assertNotIn("devpw", printed)
        self.assertEqual(self.metadata(), {})

    def test_manual_match_overrides_unknown_ledger(self):
        self.put("gba/a.zip")
        scrape_state.mark_unknown("gba", "a.zip")
        self.assertEqual(self.run_scrape(dry_run=True), 0)
        self.assertIn("Nothing to scrape", self.out.getvalue())
        scrape_state.save_match("gba", "a.zip", 1)
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Alpha"}})
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))

    def test_scraped_rom_leaves_unknown_ledger(self):
        self.put("gba/a.zip")
        self.put("gba/zzz.zip")
        scrape_state.mark_unknown("gba", "a.zip")
        scrape_state.mark_unknown("gba", "zzz.zip")
        self.assertEqual(self.run_scrape(retry=True), 0)
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        self.assertTrue(scrape_state.is_unknown("gba", "zzz.zip"))

    def test_failed_upload_leaves_no_metadata_entry(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        real = upload.run_copies

        def run_copies(todo, quiet=False):
            bad = [j for j in todo if "/a." in j[0]]
            return real([j for j in todo if j not in bad], quiet) + len(bad)
        with mock.patch.object(upload, "run_copies", side_effect=run_copies):
            self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(set(self.metadata()), {"b.zip"})
        self.assertIn("a.zip", self.out.getvalue())

    def test_ctrl_c_stops_queued_roms(self):
        for r in "abcdef":
            self.put(f"gba/{r}.zip")
            self.client.games.setdefault(f"{r}.zip", game(ord(r), r))
        self.client.threads = 1
        self.put("scrapes/gba/metadata.json", b'{"old.zip": {"name": "Old"}}')
        self.client.errors = {"a.zip": [KeyboardInterrupt()]}
        self.assertEqual(self.run_scrape(), 130)
        # the one worker may have taken b.zip before the stop was set; nothing queued after it starts
        self.assertEqual(self.client.lookups[0], "a.zip")
        self.assertLessEqual(set(self.client.lookups), {"a.zip", "b.zip"})
        self.assertEqual(threading.active_count(), 1)  # the workers were joined before the error left the run
        self.assertEqual(self.metadata(), {"old.zip": {"name": "Old"}})
        self.assertFalse(any("/a." in k for k in self.stored()))

    def test_quota_call_retried_when_rate_limited(self):
        self.put("gba/a.zip")
        self.client.quota_errors = [screenscraper.RateLimited("429"), screenscraper.RateLimited("429")]
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.client.quota_calls, 3)
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def test_storage_error_fails_cleanly_and_keeps_earlier_batches(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        real, calls = upload.run_copies, []

        def run_copies(todo, quiet=False):
            calls.append(todo)
            if len(calls) == 2:
                raise OSError("disk gone ?sspassword=hunter2")
            return real(todo, quiet)
        with mock.patch.object(scrape_online, "BATCH", 1), \
                mock.patch.object(upload, "run_copies", side_effect=run_copies), self.assertRaises(SystemExit) as cm:
            self.run_scrape()
        self.assertEqual(cm.exception.code, 3)
        self.assertEqual(set(self.metadata()), {"a.zip"})
        self.assertNotIn("hunter2", self.out.getvalue() + self.err.getvalue())


class FinalReviewTest(RunBase):
    def test_notgame_result_is_pending_and_writes_nothing(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = dict(game(1, "ZZZ(notgame):Test Cart"), id=1)
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(scrape_state.notgames()["gba/a.zip"]["name"], "Test Cart")
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        self.assertEqual(self.metadata(), {})
        self.assertEqual(self.client.downloads, [])
        self.assertEqual(self.stored(), set())

    @unittest.skipIf(sys.platform == "win32", "scrape tooling: notgames.json is written once per ROM on Windows")
    def test_a_batch_of_notgames_writes_notgames_json_once(self):
        for rom in ("a.zip", "b.zip", "c.zip"):
            self.put(f"gba/{rom}")
            self.client.games[rom] = dict(game(1, "ZZZ(notgame):Test Cart"), id=1)
        with mock.patch.object(s3, "put_text", wraps=s3.put_text) as put:
            self.assertEqual(self.run_scrape(), 0)
        self.assertEqual([c.args[0] for c in put.call_args_list].count("scrapes/notgames.json"), 1)
        self.assertEqual(set(scrape_state.notgames()), {"gba/a.zip", "gba/b.zip", "gba/c.zip"})

    def test_run_scrape_offers_review_on_tty(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = dict(game(1, "ZZZ(notgame):Test Cart"), id=1)
        seen = []
        with mock.patch.object(sys.stdin, "isatty", lambda: True), \
                mock.patch.object(scrape_review, "review", lambda systems, keys, sizes, client=None: seen.append(keys)):
            self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(seen, [["gba/a.zip"]])

    def test_run_scrape_on_pipe_prints_hint(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = dict(game(1, "ZZZ(notgame):Test Cart"), id=1)
        with mock.patch.object(sys.stdin, "isatty", lambda: False), \
                mock.patch.object(scrape_review, "review", side_effect=AssertionError("asked on a pipe")):
            self.assertEqual(self.run_scrape(), 0)
        self.assertIn("sync-roms scrape review", self.out.getvalue())

    def test_run_scrape_without_review_never_offers_it(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = dict(game(1, "ZZZ(notgame):Test Cart"), id=1)
        real = scrape_online.run_scrape
        with mock.patch.object(sys.stdin, "isatty", lambda: True), \
                mock.patch.object(scrape_online, "run_scrape", lambda *a, **k: real(*a, **k, ask=False, review=False)), \
                mock.patch.object(ui, "confirm", side_effect=AssertionError("asked")), \
                mock.patch.object(scrape_review, "review", side_effect=AssertionError("reviewed")):
            self.assertEqual(self.run_scrape(), 0)
        self.assertIn("1 ROM(s) came back as non-games", self.out.getvalue())
        self.assertIn("sync-roms scrape review gba", self.out.getvalue())

    def test_game_with_no_data_fails_and_writes_no_empty_entry(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.client.games["a.zip"] = {"id": 1}
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(set(self.metadata()), {"b.zip"})
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        self.assertIn("a.zip", self.err.getvalue())

    def test_existing_media_and_derived_art_kept(self):
        self.put("gba/a.zip")
        self.put("scrapes/gba/covers/a.jpg", b"old cover")
        self.put("scrapes/gba/onion/a.png", b"old onion")
        self.assertEqual(self.run_scrape(), 0)
        self.assertNotIn("http://media/1/box-2D", self.client.downloads)
        self.assertIn("http://media/1/ss", self.client.downloads)
        self.assertEqual(self.read("scrapes/gba/covers/a.jpg"), b"old cover")
        self.assertEqual(self.read("scrapes/gba/onion/a.png"), b"old onion")
        self.assertNotIn("scrapes/gba/covers/a.png", self.stored())
        self.assertIn("scrapes/gba/screenshots/a.png", self.stored())
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Alpha"}})
        self.assertIn("2 media file(s) already there are kept", self.confirm.call_args.args[0])

    def test_derived_art_not_made_from_a_lesser_image_when_the_cover_exists(self):
        self.put("gba/a.zip")
        self.put("scrapes/gba/covers/a.png", b"old cover")
        self.assertEqual(self.run_scrape(), 0)
        self.assertFalse(any("/onion/" in k for k in self.stored()))

    def test_bodies_that_are_not_media_are_not_stored(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("box-2D", "ss", "video", "manuel"))
        bodies = {"http://media/1/box-2D": b"<html>error</html>", "http://media/1/ss": b"NOMEDIA",
                  "http://media/1/video": PNG, "http://media/1/manuel": PNG}
        real = self.client.download

        def download(url, dest, limit=None, stop=None):
            real(url, dest)
            with open(dest, "wb") as f:
                f.write(bodies[url])
        self.client.download = download
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.stored(), {"scrapes/gba/metadata.json"})
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Alpha"}})

    def test_blank_picture_is_not_kept_and_marked_nomedia(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("mixrbv2", "box-2D"))
        blank = io.BytesIO()
        Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(blank, "PNG")
        bodies = {"http://media/1/mixrbv2": blank.getvalue(), "http://media/1/box-2D": image_bytes()}
        self.client.download = lambda url, dest, limit=None, stop=None: open(dest, "wb").write(bodies[url])
        with tempfile.TemporaryDirectory() as tmp:
            status, (_, _, files) = scrape_online.scrape_rom(
                self.client, GBA, ("a.zip", 3, '"x-1"'), tmp, set(), scrape_online.threading.Event())
        self.assertEqual(status, "done")
        self.assertIn("covers", files)
        self.assertNotIn("miximages", files)
        self.assertIn("miximages", scrape_state.nomedia()["gba/a.zip"])

    def test_blank_marquee_is_kept(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("wheel",))
        blank = io.BytesIO()
        Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(blank, "PNG")
        self.client.download = lambda url, dest, limit=None, stop=None: open(dest, "wb").write(blank.getvalue())
        with tempfile.TemporaryDirectory() as tmp:
            status, (_, _, files) = scrape_online.scrape_rom(
                self.client, GBA, ("a.zip", 3, '"x-1"'), tmp, set(), scrape_online.threading.Event())
        self.assertEqual(status, "done")
        self.assertIn("marquees", files)
        self.assertNotIn("marquees", scrape_state.nomedia().get("gba/a.zip", []))

    def test_real_video_and_manual_kept(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("video", "manuel"))
        bodies = {"http://media/1/video": b"\x00\x00\x00\x18ftypmp42" + b"x" * 8, "http://media/1/manuel": b"%PDF-1.4 x"}
        self.client.download = lambda url, dest, limit=None, stop=None: open(dest, "wb").write(bodies[url])
        self.assertEqual(self.run_scrape(), 0)
        self.assertLessEqual({"scrapes/gba/videos/a.mp4", "scrapes/gba/manuals/a.pdf"}, self.stored())

    def test_stop_checked_before_each_download(self):
        self.put("gba/a.zip")
        stop = scrape_online.threading.Event()
        self.client.games["a.zip"] = game(1, "Alpha", media=("box-2D", "ss", "sstitle"))
        real = self.client.download
        self.client.download = lambda url, dest, **kw: real(url, dest) or stop.set()
        with tempfile.TemporaryDirectory() as tmp:
            status, _ = scrape_online.scrape_rom(self.client, GBA, ("a.zip", 3, '"x-1"'), tmp, set(), stop)
        self.assertEqual(status, "skipped")
        self.assertEqual(len(self.client.downloads), 1)

    def test_same_stem_roms_get_their_own_temp_files(self):
        self.put("gba/Game.zip")
        self.put("gba/Game.7z")
        self.client.games["Game.zip"] = game(1, "One")
        self.client.games["Game.7z"] = game(2, "Two")
        with tempfile.TemporaryDirectory() as tmp:
            stop = scrape_online.threading.Event()
            _, (_, _, one) = scrape_online.scrape_rom(self.client, GBA, ("Game.zip", 3, '"x-1"'), tmp, set(), stop)
            _, (_, _, two) = scrape_online.scrape_rom(self.client, GBA, ("Game.7z", 3, '"x-1"'), tmp, set(), stop)
            self.assertTrue(set(one.values()).isdisjoint(two.values()))
            self.assertTrue(all(os.path.exists(p) for p in list(one.values()) + list(two.values())))


class TranslatedRecordTest(RunBase):
    def scrape(self, rom, **kw):
        self.put(f"gba/{rom}")
        self.client.games[rom] = game(1, "One")
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            return scrape_online.run_scrape(self.client, {"gba": GBA}, {"gba": [(rom, 1, "e")]}, set(), ask=False, **kw)

    def test_tagged_rom_gets_suffix(self):
        self.assertEqual(self.scrape("Game (T).zip"), 0)
        entry = self.metadata()["Game (T).zip"]
        self.assertEqual(entry["name"], "One - Translated")
        self.assertIs(entry["translated"], True)

    def test_untagged_rom_unchanged(self):
        self.assertEqual(self.scrape("Game.zip"), 0)
        entry = self.metadata()["Game.zip"]
        self.assertEqual(entry["name"], "One")
        self.assertNotIn("translated", entry)

    def test_forced_translated(self):
        self.assertEqual(self.scrape("Game.zip", translated={"Game.zip"}), 0)
        entry = self.metadata()["Game.zip"]
        self.assertEqual(entry["name"], "One - Translated")
        self.assertIs(entry["translated"], True)

    def test_replace_keeps_old_flag(self):
        self.put("scrapes/gba/metadata.json", json.dumps({"Game.zip": {"name": "One - Translated", "translated": True}}).encode())
        self.assertEqual(self.scrape("Game.zip", replace=True), 0)
        entry = self.metadata()["Game.zip"]
        self.assertEqual(entry["name"], "One - Translated")
        self.assertIs(entry["translated"], True)

    def test_fill_keeps_one_suffix(self):
        self.put("scrapes/gba/metadata.json", json.dumps({"Game (T).zip": {"name": "One - Translated", "translated": True}}).encode())
        self.assertEqual(self.scrape("Game (T).zip", fill=True), 0)
        self.assertEqual(self.metadata()["Game (T).zip"]["name"], "One - Translated")


class Pico8RecordTest(RunBase):
    PICO = {**GBA, "bucket": "pico8"}

    def scrape(self, rom, media=("box-2D", "ss"), **kw):
        self.put(f"pico8/{rom}")
        self.client.games[rom] = {**game(1, "One", media), "synopsis": [{"langue": "en", "text": "A cart"}]}
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            return scrape_online.run_scrape(self.client, {"pico8": self.PICO}, {"pico8": [(rom, 1, "e")]}, set(), ask=False, **kw)

    def test_a_scrape_keeps_the_bbs_title_and_author_and_adds_the_rest(self):
        self.put("scrapes/pico8/metadata.json", json.dumps({"a.p8.png": {"name": "BBS Title", "developer": "Zep"}}).encode())
        self.assertEqual(self.scrape("a.p8.png"), 0)
        entry = self.metadata("pico8")["a.p8.png"]
        self.assertEqual((entry["name"], entry["developer"]), ("BBS Title", "Zep"))
        self.assertIn("desc", entry)

    def test_replace_does_not_drop_them_either(self):
        self.put("scrapes/pico8/metadata.json", json.dumps({"a.p8.png": {"name": "BBS Title", "developer": "Zep"}}).encode())
        self.assertEqual(self.scrape("a.p8.png", replace=True), 0)
        self.assertEqual(self.metadata("pico8")["a.p8.png"]["name"], "BBS Title")

    def test_a_cart_with_no_entry_gets_the_scraped_one(self):
        self.assertEqual(self.scrape("a.p8.png"), 0)
        self.assertEqual(self.metadata("pico8")["a.p8.png"]["name"], "One")

    def test_offered_miximage_with_no_usable_file_is_not_looked_up_again(self):
        self.client.download = lambda url, dest, limit=None, stop=None: open(dest, "wb").write(b"NOMEDIA")
        self.assertEqual(self.scrape("a.p8.png", media=("mixrbv2",)), 0)
        self.assertIn("miximages", scrape_state.snapshot().not_offered("pico8", "a.p8.png"))
        roms = {"pico8": ["a.p8.png"]}
        self.assertEqual(scrape_online.find_candidates([self.PICO], roms, self.metadata_all(), listings={"pico8": {}})["pico8"], [])
        self.assertEqual(scrape_online.find_candidates([self.PICO], roms, self.metadata_all(), retry=True,
                                                       listings={"pico8": {}})["pico8"], ["a.p8.png"])

    def metadata_all(self):
        return {"pico8": self.metadata("pico8")}

    def test_art_made_from_the_cart_is_remade_from_a_scraped_miximage(self):
        self.put("scrapes/pico8/metadata.json", json.dumps({"a.p8.png": {"name": "BBS Title"}}).encode())
        self.put("scrapes/pico8/onion/a.p8.png", b"cart onion")
        self.assertEqual(self.scrape("a.p8.png", media=("mixrbv2",)), 0)
        self.assertIn("scrapes/pico8/miximages/a.p8.png", self.stored())
        self.assertNotEqual(self.read("scrapes/pico8/onion/a.p8.png"), b"cart onion")

    def test_pico8_cart_without_scraped_art_gets_art_from_the_cart(self):
        self.put("pico8/foo.p8.png", image_bytes((128, 128)))
        self.client.games["foo.p8.png"] = game(1, "Foo", media=())
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err), \
                mock.patch.object(scrape_plan, "make_art", REAL_MAKE_ART):
            self.assertEqual(scrape_online.run_scrape(self.client, {"pico8": self.PICO}, {"pico8": [("foo.p8.png", 1, "e")]},
                                                      set(), ask=False), 0)
        have = self.stored()
        self.assertIn("scrapes/pico8/onion/foo.p8.png", have)
        self.assertIn("scrapes/pico8/spruce/foo.p8.qoi", have)
        self.assertEqual(self.read("scrapes/pico8/spruce/foo.p8.qoi")[:4], b"qoif")
        self.assertFalse(any("/spruce_" in k for k in have))  # a 128x128 cart is smaller than the medium size


class QualifierRecordTest(RunBase):
    scrape = TranslatedRecordTest.scrape

    def old(self, rom, **entry):
        self.put("scrapes/gba/metadata.json", json.dumps({rom: {"name": "Old (Japan)", "qualifier": "Japan", **entry}}).encode())

    def test_rescrape_keeps_qualifier(self):
        self.old("Game.zip")
        self.assertEqual(self.scrape("Game.zip"), 0)
        entry = self.metadata()["Game.zip"]
        self.assertEqual((entry["name"], entry["qualifier"]), ("One (Japan)", "Japan"))

    def test_replace_keeps_qualifier(self):
        self.old("Game.zip", desc="old")
        self.assertEqual(self.scrape("Game.zip", replace=True), 0)
        entry = self.metadata()["Game.zip"]
        self.assertEqual((entry["name"], entry["qualifier"]), ("One (Japan)", "Japan"))
        self.assertNotIn("desc", entry)

    def test_translated_keeps_qualifier_before_suffix(self):
        self.old("Game (T).zip", name="Old (Japan) - Translated", translated=True)
        self.assertEqual(self.scrape("Game (T).zip", replace=True), 0)
        self.assertEqual(self.metadata()["Game (T).zip"]["name"], "One (Japan) - Translated")

    def test_fill_keeps_one_qualifier(self):
        self.old("Game (T).zip", name="One (Japan) - Translated", translated=True)
        self.assertEqual(self.scrape("Game (T).zip", fill=True), 0)
        self.assertEqual(self.metadata()["Game (T).zip"]["name"], "One (Japan) - Translated")


class MatchBase(RunBase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(ui, "has_terminal", return_value=True))  # to confirm the match on


class MatchReplaceTest(MatchBase):
    def run_match(self, rom="a.zip", game_q="7", **kw):
        args = SimpleNamespace(**{"system": "gba", "rom": rom, "game": game_q, "skip_media": [], "dry_run": False, **kw})
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            return scrape_online.match_command(args)

    def test_declining_saves_no_match(self):
        self.put("gba/a.zip")
        self.client.games["x"] = game(7, "Seven")
        self.confirm.return_value = False
        self.assertEqual(self.run_match(), 0)
        self.assertIsNone(scrape_state.manual_match("gba", "a.zip"))
        self.assertEqual(self.stored(), set())

    def test_confirmed_match_skips_the_question_and_clears_pending(self):
        self.put("gba/a.zip")
        scrape_state.mark_notgame("gba", "a.zip", {"name": "", "genre": "", "year": "", "desc": ""})
        self.client.games["x"] = game(7, "Seven")
        args = SimpleNamespace(system="gba", rom="a.zip", game="7", skip_media=[], dry_run=False, confirmed=True)
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            self.assertEqual(scrape_online.match_command(args), 0)
        self.confirm.assert_not_called()
        self.assertNotIn("gba/a.zip", scrape_state.notgames())

    def test_existing_entry_is_replaced_not_merged(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.put("scrapes/gba/metadata.json", json.dumps({"a.zip": {"name": "Wrong", "desc": "wrong game"},
                                                         "b.zip": {"name": "Beta"}}).encode())
        self.put("scrapes/gba/covers/a.jpg", b"wrong cover")
        self.put("scrapes/gba/fanart/a.png", b"wrong fanart")
        self.put("scrapes/gba/covers/b.png", b"b cover")
        self.client.games["x"] = game(7, "Seven")
        self.assertEqual(self.run_match(), 0)
        self.assertIn("Replace", self.confirm.call_args.args[0])
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Seven"}, "b.zip": {"name": "Beta"}})
        have = self.stored()
        self.assertIn("scrapes/gba/covers/a.png", have)
        self.assertNotIn("scrapes/gba/covers/a.jpg", have)
        self.assertNotIn("scrapes/gba/fanart/a.png", have)
        self.assertIn("scrapes/gba/covers/b.png", have)
        self.assertEqual(scrape_state.manual_match("gba", "a.zip"), 7)

    def ignore_a(self):
        os.makedirs(self.data, exist_ok=True)
        self.put(ignore.KEY, json.dumps({"gba": ["a.zip"], "gb": ["x.zip"]}).encode())
        ignore.reset()
        self.addCleanup(setattr, ignore, "_keys", frozenset())

    def ignored_file(self):
        with open(os.path.join(self.root, ignore.KEY), "rb") as f:
            return f.read()

    def test_match_translated_marks_entry(self):
        self.put("gba/a.zip")
        self.client.games["x"] = game(7, "Seven")
        self.assertEqual(self.run_match(translated=True), 0)
        self.assertEqual(self.metadata()["a.zip"], {"name": "Seven - Translated", "translated": True})

    def test_match_translated_unignores(self):
        self.put("gba/a.zip")
        self.ignore_a()
        self.client.games["x"] = game(7, "Seven")
        self.assertEqual(self.run_match(translated=True), 0)
        self.assertIn("Took gba/a.zip off ignored.json", self.out.getvalue())
        self.assertEqual(json.loads(self.ignored_file()), {"gb": ["x.zip"]})
        self.assertEqual(self.metadata()["a.zip"]["name"], "Seven - Translated")

    def test_match_translated_dry_run_leaves_ignore_file(self):
        self.put("gba/a.zip")
        self.ignore_a()
        before = self.ignored_file()
        self.client.games["x"] = game(7, "Seven")
        self.assertEqual(self.run_match(translated=True, dry_run=True), 0)
        self.assertIn("would take gba/a.zip off ignored.json", self.out.getvalue())
        self.assertEqual(self.ignored_file(), before)
        self.assertEqual(self.metadata(), {})

    def test_match_translated_declined_puts_rom_back_on_ignore_list(self):
        self.put("gba/a.zip")
        self.ignore_a()
        self.client.games["x"] = game(7, "Seven")
        self.confirm.return_value = False
        self.assertEqual(self.run_match(translated=True), 0)
        self.assertEqual(json.loads(self.ignored_file()), {"gba": ["a.zip"], "gb": ["x.zip"]})

    def test_match_translated_cancelled_search_puts_rom_back_on_ignore_list(self):
        self.put("gba/a.zip")
        self.ignore_a()
        with mock.patch.object(scrape_online, "resolve_manual", side_effect=screenscraper.NotFound("cancelled")):
            self.assertEqual(self.run_match(translated=True), 0)
        self.assertEqual(json.loads(self.ignored_file()), {"gba": ["a.zip"], "gb": ["x.zip"]})

    def test_match_translated_interrupt_puts_rom_back_on_ignore_list(self):
        self.put("gba/a.zip")
        self.ignore_a()
        with mock.patch.object(scrape_online, "resolve_manual", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_match(translated=True)
        self.assertEqual(json.loads(self.ignored_file()), {"gba": ["a.zip"], "gb": ["x.zip"]})

    def test_match_translated_failed_scrape_puts_rom_back_on_ignore_list(self):
        self.put("gba/a.zip")
        self.ignore_a()
        self.client.games["x"] = game(7, "Seven")
        with mock.patch.object(scrape_online, "run_scrape", return_value=1):  # quota out, unreachable, ...
            self.assertEqual(self.run_match(translated=True), 1)
        self.assertEqual(json.loads(self.ignored_file()), {"gba": ["a.zip"], "gb": ["x.zip"]})
        self.assertIsNone(scrape_state.manual_match("gba", "a.zip"))

    def test_match_translated_interrupted_scrape_puts_rom_back_on_ignore_list(self):
        self.put("gba/a.zip")
        self.ignore_a()
        self.client.games["x"] = game(7, "Seven")
        with mock.patch.object(scrape_online, "run_scrape", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_match(translated=True)
        self.assertEqual(json.loads(self.ignored_file()), {"gba": ["a.zip"], "gb": ["x.zip"]})

    def test_match_ignored_without_translated_still_fails(self):
        self.put("gba/a.zip")
        self.ignore_a()
        before = self.ignored_file()
        with self.assertRaises(SystemExit) as cm:
            self.run_match()
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("No gba/a.zip", self.err.getvalue())
        self.assertEqual(self.ignored_file(), before)

    def test_match_translated_missing_rom_leaves_ignore_file(self):
        self.ignore_a()
        before = self.ignored_file()
        with self.assertRaises(SystemExit) as cm:
            self.run_match(translated=True)
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("No gba/a.zip", self.err.getvalue())
        self.assertEqual(self.ignored_file(), before)


class RoundTwoRunTest(RunBase):
    def test_same_stem_roms_never_share_a_batch(self):
        for r in ("Game.zip", "Game.7z", "Other.zip"):
            self.put(f"gba/{r}")
            self.client.games[r] = game(len(self.client.games) + 10, r)
        batches = []
        real = scrape_online.run_batch
        with mock.patch.object(scrape_online, "run_batch",
                               side_effect=lambda s, batch, *a, **k: batches.append([r for r, _, _ in batch]) or real(s, batch, *a, **k)):
            self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(len(batches), 2)
        for b in batches:
            stems = [os.path.splitext(r)[0] for r in b]
            self.assertEqual(len(stems), len(set(stems)))
        self.assertEqual(set(self.metadata()), {"Game.zip", "Game.7z", "Other.zip"})

    def test_next_batch_is_scraped_while_the_last_one_uploads(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        seen, real = [], upload.run_copies

        def run_copies(todo, quiet=False):
            if not seen:  # the first upload: the pool must already be on the second batch
                for _ in range(100):
                    if "b.zip" in self.client.lookups:
                        break
                    threading.Event().wait(0.05)
                seen.append("b.zip" in self.client.lookups)
            return real(todo, quiet)
        with mock.patch.object(scrape_online, "BATCH", 1), mock.patch.object(upload, "run_copies", side_effect=run_copies):
            self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(seen, [True])
        self.assertEqual(set(self.metadata()), {"a.zip", "b.zip"})

    def test_metadata_is_written_once_for_many_batches(self):
        for r in ("a.zip", "b.zip", "c.zip", "d.zip"):
            self.put(f"gba/{r}")
        for interval, writes in ((60, 1), (0, 4)):
            with self.subTest(interval=interval), mock.patch.object(scrape_online, "BATCH", 1), \
                    mock.patch.object(scrape_online, "METADATA_INTERVAL", interval), \
                    mock.patch.object(s3, "put_text", wraps=s3.put_text) as put:
                self.assertEqual(self.run_scrape(retry=True), 0)
                self.assertEqual([c.args[0] for c in put.call_args_list].count("scrapes/gba/metadata.json"), writes)
                self.assertEqual(set(self.metadata()), {"a.zip", "b.zip", "c.zip", "d.zip"})
            os.remove(os.path.join(self.root, "scrapes", "gba", "metadata.json"))

    def test_non_object_metadata_entry_stops_that_system(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.put("scrapes/gba/metadata.json", b'{"old.zip": null}')
        with mock.patch.object(scrape_online, "BATCH", 1):
            self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.client.lookups, [])  # found out before any quota is spent
        self.assertEqual(self.metadata(), {"old.zip": None})
        self.assertIn("metadata.json", self.out.getvalue())

    def test_saved_match_to_a_missing_game_is_forgotten(self):
        self.put("gba/a.zip")
        scrape_state.save_match("gba", "a.zip", 999)
        self.assertEqual(self.run_scrape(), 0)
        self.assertIsNone(scrape_state.manual_match("gba", "a.zip"))
        self.assertTrue(scrape_state.is_unknown("gba", "a.zip"))
        self.assertIn("999", self.out.getvalue())
        self.assertEqual(self.metadata(), {})

    def test_quota_from_the_first_quota_call(self):
        self.put("gba/a.zip")
        self.client.quota_errors = [screenscraper.QuotaExceeded("quota")]
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.client.lookups, [])
        self.assertIn("tomorrow", self.err.getvalue())

    def test_refused_login_from_the_first_quota_call_stops_like_mid_run(self):
        self.put("gba/a.zip")
        self.client.quota_errors = [screenscraper.Refused("ScreenScraper refused the login (HTTP 403)")]
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.client.quota_calls, 1)
        self.assertEqual(self.client.lookups, [])
        self.assertIn("⛔ ScreenScraper refused the login (HTTP 403). Everything scraped so far is saved", self.err.getvalue())

    def test_quota_from_a_download(self):
        self.put("gba/a.zip")
        self.client.download_errors["http://media/1/box-2D"] = screenscraper.QuotaExceeded("quota")
        self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.metadata(), {})
        self.assertIn("quota", self.err.getvalue())
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))

    def test_431_reported_as_its_own_condition(self):
        self.put("gba/a.zip")
        self.client.quota_at = None
        self.client.errors = {"a.zip": [screenscraper.TooManyUnrecognized("431")]}
        self.assertEqual(self.run_scrape(), 1)
        self.assertIn("unrecognized", self.err.getvalue())
        self.assertNotIn("daily quota", self.out.getvalue())

    def test_quota_stops_a_sibling_roms_downloads(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("box-2D", "ss", "sstitle"))
        raised = threading.Event()
        downloading = threading.Event()
        events = []
        real_event = threading.Event
        real_lookup = self.client.lookup

        def lookup(system_id, rom_name, *a, **k):
            if rom_name == "b.zip":
                downloading.wait(5)  # let a.zip's download start before the quota error
                raised.set()
                raise screenscraper.QuotaExceeded("quota")
            return real_lookup(system_id, rom_name, *a, **k)
        real_download = self.client.download

        def download(url, dest, limit=None, stop=None):
            real_download(url, dest)
            downloading.set()
            raised.wait(5)
            events[0].wait(5)  # the run's stop event, set once b.zip's quota error is seen
        self.client.lookup, self.client.download = lookup, download
        with mock.patch.object(scrape_online.threading, "Event", side_effect=lambda: events.append(real_event()) or events[-1]):
            self.assertEqual(self.run_scrape(), 1)
        self.assertEqual(self.client.downloads, ["http://media/1/box-2D"])
        self.assertEqual(self.metadata(), {})

    def test_dotted_and_subfolder_rom_keys(self):
        self.put("gba/Game v1.1 (USA).zip")
        self.put("gba/Disc 1/Saga.zip")
        self.client.games["Game v1.1 (USA).zip"] = game(1, "Dotted")
        self.client.games["Saga.zip"] = game(2, "Saga")
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.metadata(), {"Game v1.1 (USA).zip": {"name": "Dotted"}, "Disc 1/Saga.zip": {"name": "Saga"}})
        have = self.stored()
        self.assertLessEqual({"scrapes/gba/covers/Game v1.1 (USA).png", "scrapes/gba/screenshots/Disc 1/Saga.png",
                              "scrapes/gba/onion/Game v1.1 (USA).png"}, have)
        self.assertNotIn("scrapes/gba/onion/Disc 1/Saga.png", have)

    def test_videos_get_the_video_size_limit(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("box-2D", "video"))
        limits = {}
        self.client.download = lambda url, dest, limit=None, stop=None: limits.update({url: limit}) or open(dest, "wb").write(PNG)
        self.run_scrape()
        self.assertEqual(limits, {"http://media/1/box-2D": None, "http://media/1/video": screenscraper.VIDEO_MAX})


class RoundThreeTest(RunBase):
    def test_refused_media_type_skipped_rom_still_recorded(self):
        self.put("gba/a.zip")
        self.client.games["a.zip"] = game(1, "Alpha", media=("box-2D", "manuel"))
        self.client.download_errors["http://media/1/manuel"] = screenscraper.MediaRefused("ScreenScraper media too large")
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Alpha"}})
        self.assertIn("scrapes/gba/covers/a.png", self.stored())
        self.assertFalse(any("/manuals/" in k for k in self.stored()))
        self.assertIn("manuals", self.out.getvalue())
        self.assertNotIn("http://media", self.out.getvalue())
        self.client.lookups.clear()
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.client.lookups, [])

    def test_stopped_download_is_skipped(self):
        self.put("gba/a.zip")
        self.client.download_errors["http://media/1/box-2D"] = screenscraper.Stopped()
        with tempfile.TemporaryDirectory() as tmp:
            status, _ = scrape_online.scrape_rom(self.client, GBA, ("a.zip", 3, '"x-1"'), tmp, set(), threading.Event())
        self.assertEqual(status, "skipped")

    def test_metadata_serialising_type_error_is_not_blamed_on_an_entry(self):
        self.put("gba/a.zip")
        with mock.patch.object(s3, "put_text", side_effect=TypeError("not serialisable")), \
                self.assertRaises(TypeError):
            self.run_scrape()
        self.assertNotIn("isn't an object", self.out.getvalue())


class FillMediaLedgerTest(RunBase):
    def test_second_fill_run_skips_rom_whose_missing_types_were_not_offered(self):
        self.put("gba/a.zip")
        self.assertEqual(self.run_scrape(), 0)
        with open(os.path.join(self.root, "scrapes/gba/nomedia.json")) as f:
            self.assertIn("manuals", json.load(f)["a.zip"])  # written by the end of the run
        self.client.lookups.clear()
        self.assertEqual(self.run_scrape(fill_media=True), 0)
        self.assertEqual(self.client.lookups, [])
        self.assertEqual(self.run_scrape(fill_media=True, retry=True), 0)
        self.assertEqual(self.client.lookups, ["a.zip"])  # --retry asks again

    def test_retry_rewrites_the_entry_from_the_new_answer(self):
        self.put("gba/a.zip")
        self.assertEqual(self.run_scrape(), 0)
        self.client.games["a.zip"] = game(1, "Alpha", media=("box-2D", "ss", "fanart"))
        self.assertEqual(self.run_scrape(fill_media=True, retry=True), 0)
        self.assertIn("scrapes/gba/fanart/a.png", self.stored())
        not_offered = scrape_state.snapshot().not_offered("gba", "a.zip")
        self.assertNotIn("fanart", not_offered)
        self.assertIn("manuals", not_offered)

    def test_offered_type_skipped_by_the_run_is_not_recorded_as_not_offered(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        for i, rom in enumerate(("a.zip", "b.zip", "c.zip"), 1):
            self.client.games[rom] = game(i, rom, media=("box-2D", "manuel"))
        self.client.download_errors["http://media/1/manuel"] = screenscraper.MediaRefused("ScreenScraper media too large")
        self.client.download_errors["http://media/2/manuel"] = screenscraper.NotFound("gone")
        self.assertEqual(self.run_scrape(), 0)
        self.put("gba/c.zip")
        self.assertEqual(self.run_scrape(skip_media=["manuals"]), 0)
        self.assertEqual(set(self.metadata()), {"a.zip", "b.zip", "c.zip"})
        self.assertFalse(any("/manuals/" in k for k in self.stored()))
        self.client.lookups.clear()
        self.assertEqual(self.run_scrape(fill_media=True), 0)
        self.assertEqual(self.client.lookups, ["c.zip"])  # a and b's manuals gave no file: recorded, not asked again


class MatchRoundTwoTest(MatchBase):
    def run_match(self, rom="a.zip", game_q="7", skip=()):
        args = SimpleNamespace(system="gba", rom=rom, game=game_q, skip_media=list(skip), dry_run=False)
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            return scrape_online.match_command(args)

    def existing(self):
        self.put("gba/a.zip")
        self.put("scrapes/gba/metadata.json", json.dumps({"a.zip": {"name": "Wrong", "desc": "old"}}).encode())
        for key in ("covers/a.png", "fanart/a.png", "custom/a.png", "onion/a.png"):
            self.put(f"scrapes/gba/{key}", b"old " + key.encode())
        self.client.games["x"] = game(7, "Seven")

    def test_replace_keeps_custom_and_overwrites_onion(self):
        self.existing()
        self.assertEqual(self.run_match(), 0)
        have = self.stored()
        self.assertEqual(self.read("scrapes/gba/custom/a.png"), b"old custom/a.png")
        self.assertNotIn("scrapes/gba/fanart/a.png", have)
        self.assertNotEqual(self.read("scrapes/gba/onion/a.png"), b"old onion/a.png")
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Seven"}})

    def test_replace_leaves_skipped_types(self):
        self.existing()
        self.assertEqual(self.run_match(skip=["fanart"]), 0)
        self.assertEqual(self.read("scrapes/gba/fanart/a.png"), b"old fanart/a.png")
        self.assertIn("left as they are", self.confirm.call_args.args[0])

    def test_replace_prompt_lists_files_and_destination(self):
        self.existing()
        self.run_match()
        question = self.confirm.call_args.args[0]
        self.assertIn(f"{self.root}/scrapes/", question)
        self.assertIn("3 file(s)", question)
        self.assertIn("scrapes/gba/fanart/a.png", self.out.getvalue())
        self.assertNotIn("scrapes/gba/custom/a.png", self.out.getvalue())

    def test_match_without_entry_says_existing_media_is_kept(self):
        self.put("gba/a.zip")
        self.put("scrapes/gba/covers/a.png", b"cover")
        self.client.games["x"] = game(7, "Seven")
        self.run_match()
        self.assertIn("1 media file(s) already there are kept", self.confirm.call_args.args[0])

    def test_plain_match_and_replace_default_to_yes(self):
        self.put("gba/a.zip")
        self.client.games["x"] = game(7, "Seven")
        self.run_match()
        self.assertTrue(self.confirm.call_args.kwargs.get("default", True))
        self.existing()
        self.run_match()
        self.assertTrue(self.confirm.call_args.kwargs.get("default", True))

    def test_replace_warns_about_same_stem_roms(self):
        self.existing()
        self.put("gba/a.7z")
        self.run_match()
        self.assertIn("a.7z", self.out.getvalue())

    def test_metadata_write_failure_deletes_nothing_and_names_the_match_rerun(self):
        self.existing()
        with mock.patch.object(s3, "put_text", side_effect=OSError("disk gone")), self.assertRaises(SystemExit):
            self.run_match()
        self.assertIn("scrapes/gba/fanart/a.png", self.stored())
        self.assertIn("sync-roms scrape match gba a.zip 7", self.err.getvalue())
        self.assertIsNone(scrape_state.manual_match("gba", "a.zip"))

    def test_replace_with_unknown_game_keeps_old_entry_and_media(self):
        self.existing()
        self.assertEqual(self.run_match(game_q="999"), 1)
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Wrong", "desc": "old"}})
        self.assertIn("scrapes/gba/fanart/a.png", self.stored())
        self.assertIn("no game 999", self.out.getvalue() + self.err.getvalue())

    def test_replace_with_failed_scrape_keeps_old_entry_and_media(self):
        self.existing()
        self.client.fail_urls = {"http://media/7/ss"}
        self.assertEqual(self.run_match(), 1)
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Wrong", "desc": "old"}})
        self.assertEqual(self.read("scrapes/gba/fanart/a.png"), b"old fanart/a.png")
        self.assertIsNone(scrape_state.manual_match("gba", "a.zip"))
        self.assertIn("sync-roms scrape match gba a.zip 7", self.out.getvalue())

    def test_unknown_game_id_is_not_saved_or_retried(self):
        self.put("gba/a.zip")
        self.assertEqual(self.run_match(game_q="999"), 1)
        self.assertNotIn("Done!", self.out.getvalue())
        self.assertIn("1 failure", self.out.getvalue())
        self.assertIsNone(scrape_state.manual_match("gba", "a.zip"))
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        self.assertIn("ScreenScraper has no game 999", self.out.getvalue() + self.err.getvalue())

    def test_forced_notgame_is_a_failure_with_its_own_message(self):
        self.put("gba/a.zip")
        self.client.games["x"] = dict(game(8, screenscraper.NOTGAME), id=8)
        self.assertEqual(self.run_match(game_q="8"), 1)
        out = self.out.getvalue()
        self.assertIn("8 is not a playable game", self.err.getvalue())
        self.assertNotIn("has no game 8", out)
        self.assertNotIn("Done!", out)
        self.assertIsNone(scrape_state.manual_match("gba", "a.zip"))

    def test_quota_while_searching_is_guided(self):
        self.put("gba/a.zip")
        self.client.search = mock.Mock(side_effect=screenscraper.QuotaExceeded("quota"))
        self.assertEqual(self.run_match(game_q="Some Name"), 1)
        self.assertIn("tomorrow", self.out.getvalue())


class SystemsTest(RunBase):
    systems = [GBA, NES, {"name": "No Id", "bucket": "noid", "full_system": True, "folders": {}}]

    def test_onion_jobs_created_for_art(self):
        self.put("gba/a.zip")
        self.put("gba/sub/b.zip")
        self.put("nes/c.zip")
        self.assertEqual(self.run_scrape(), 0)
        have = self.stored()
        self.assertIn("scrapes/gba/onion/a.png", have)
        self.assertNotIn("scrapes/gba/onion/sub/b.png", have)
        self.assertIn("scrapes/nes/onion/c.png", have)

    def test_no_derived_art_without_shrink_tool(self):
        self.put("gba/a.zip")
        with mock.patch.object(scrape_plan, "can_shrink", return_value=False):
            self.assertEqual(self.run_scrape(), 0)
        have = self.stored()
        self.assertFalse(any("/onion/" in k for k in have))
        self.assertIn("Pillow", self.out.getvalue())
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def real_art(self):
        """Download real pictures and convert them for real (the base class copies the file instead)."""
        def download(url, dest, limit=None, stop=None):
            with open(dest, "wb") as f:
                f.write(image_bytes())
        self.client.download = download
        patch = mock.patch.object(scrape_plan, "make_art", REAL_MAKE_ART)
        patch.start()
        self.addCleanup(patch.stop)

    def test_scrape_makes_spruce_art_with_the_onion_art(self):
        self.put("gba/a.zip")
        self.real_art()
        self.assertEqual(self.run_scrape(), 0)
        have = self.stored()
        for key in ("spruce/a.qoi", "spruce_med/a.qoi", "spruce_small/a.qoi", "onion/a.png"):
            self.assertIn(f"scrapes/gba/{key}", have)
        self.assertEqual(self.read("scrapes/gba/spruce/a.qoi")[:4], b"qoif")

    def test_scrape_skips_spruce_art_without_pillow(self):
        self.put("gba/a.zip")
        with mock.patch.object(scrape_plan, "can_make_qoi", return_value=False):
            self.assertEqual(self.run_scrape(), 0)
        have = self.stored()
        self.assertIn("scrapes/gba/onion/a.png", have)
        self.assertFalse(any("/spruce" in k for k in have))
        self.assertIn("Pillow", self.out.getvalue())

    def test_existing_spruce_art_is_kept(self):
        self.put("gba/a.zip")
        self.put("scrapes/gba/spruce/a.qoi", b"old spruce")
        self.real_art()
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.read("scrapes/gba/spruce/a.qoi"), b"old spruce")
        self.assertIn("scrapes/gba/spruce_med/a.qoi", self.stored())

    def test_fill_media_remakes_art_from_a_downloaded_cover(self):
        self.put("gba/a.zip")
        self.put("scrapes/gba/miximages/a.png", b"mix")
        self.put("scrapes/gba/onion/a.png", b"old onion")
        self.assertEqual(self.run_scrape(fill_media=True), 0)
        self.assertIn("scrapes/gba/covers/a.png", self.stored())
        self.assertNotEqual(self.read("scrapes/gba/onion/a.png"), b"old onion")  # made from the cover

    def test_a_small_source_makes_only_the_large_spruce_size(self):
        self.put("gba/a.zip")
        self.real_art()
        self.client.download = lambda url, dest, limit=None, stop=None: open(dest, "wb").write(image_bytes((150, 100)))
        self.assertEqual(self.run_scrape(), 0)
        have = self.stored()
        self.assertIn("scrapes/gba/spruce/a.qoi", have)
        self.assertFalse(any("/spruce_" in k for k in have))

    def test_an_unreadable_source_still_gets_every_spruce_size(self):
        self.put("gba/a.zip")  # the stub's picture is not an image, so its size is unknown
        self.assertEqual(self.run_scrape(), 0)
        self.assertLessEqual({"scrapes/gba/spruce/a.qoi", "scrapes/gba/spruce_med/a.qoi", "scrapes/gba/spruce_small/a.qoi"},
                             self.stored())

    def test_system_without_screenscraper_id_is_skipped_with_warning(self):
        self.put("noid/x.zip")
        self.put("gba/a.zip")
        self.assertEqual(self.run_scrape(), 0)
        self.assertNotIn("x.zip", self.client.lookups)
        self.assertIn("noid", self.out.getvalue())
        self.assertEqual(self.metadata("noid"), {})

    def test_system_filter(self):
        self.put("gba/a.zip")
        self.put("nes/c.zip")
        self.assertEqual(self.run_scrape(system="nes"), 0)
        self.assertEqual(self.client.lookups, ["c.zip"])

    def test_unknown_system_fails(self):
        with self.assertRaises(SystemExit):
            self.run_scrape(system="nope")


class MatchCommandTest(MatchBase):
    def run_match(self, system="gba", rom="a.zip", game_q="7"):
        args = SimpleNamespace(system=system, rom=rom, game=game_q, skip_media=[], dry_run=False)
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            return scrape_online.match_command(args)

    def test_saves_match_and_scrapes_that_rom(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.client.games["x"] = game(7, "Seven")
        self.assertEqual(self.run_match(), 0)
        self.assertEqual(scrape_state.manual_match("gba", "a.zip"), 7)
        self.assertEqual(self.metadata(), {"a.zip": {"name": "Seven"}})
        self.assertEqual(self.client.lookups, [])
        self.assertEqual(self.client.games_asked, [7])

    def test_no_terminal_needs_yes(self):
        self.put("gba/a.zip")
        self.client.games["x"] = game(7, "Seven")
        with mock.patch.object(ui, "has_terminal", return_value=False), self.assertRaises(SystemExit) as e:
            self.run_match()
        self.assertEqual(e.exception.code, 2)
        self.confirm.assert_not_called()
        self.assertEqual(self.client.games_asked, [])
        self.assertIsNone(scrape_state.manual_match("gba", "a.zip"))
        self.assertEqual(self.stored(), set())
        with mock.patch.object(ui, "has_terminal", return_value=False), mock.patch.object(ui, "ASSUME_YES", True):
            self.assertEqual(self.run_match(), 0)
        self.assertEqual(scrape_state.manual_match("gba", "a.zip"), 7)

    def test_unknown_rom_fails(self):
        with self.assertRaises(SystemExit):
            self.run_match(rom="missing.zip")
        self.assertIsNone(scrape_state.manual_match("gba", "missing.zip"))


class BigFileHashTest(RunBase):
    """In a storage folder only files up to HASH_MAX are hashed before their lookup; bigger ones are hashed when their
    name and size find nothing."""

    def setUp(self):
        super().setUp()
        patches = (mock.patch.object(self.client, "lookup", wraps=self.client.lookup),
                   mock.patch.object(scrape_online, "hash_file", wraps=scrape_online.hash_file))
        self.lookup, self.hash_file = (self.enterContext(p) for p in patches)

    def sent(self):
        return [c.kwargs.get("md5") for c in self.lookup.call_args_list]

    def test_big_file_is_not_hashed_on_a_hit(self):
        self.put("gba/a.zip", b"abcd")
        with mock.patch.object(scrape_online, "HASH_MAX", 3):
            self.assertEqual(self.run_scrape(), 0)
        self.hash_file.assert_not_called()
        self.assertEqual(self.sent(), [None])
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def test_big_file_is_hashed_and_looked_up_again_on_a_miss(self):
        self.put("gba/a.zip", b"abcd")
        self.put("gba/zzz.zip", b"abcd")
        self.client.errors = {"a.zip": [screenscraper.NotFound("not found")]}  # found by its hashes only
        with mock.patch.object(scrape_online, "HASH_MAX", 3):
            self.assertEqual(self.run_scrape(), 0)
        md5 = hashlib.md5(b"abcd").hexdigest()
        self.assertEqual(sorted(self.client.lookups), ["a.zip", "a.zip", "zzz.zip", "zzz.zip"])  # one retry each
        self.assertEqual(sorted(self.sent(), key=str), [None, None, md5, md5])
        self.assertEqual(self.hash_file.call_count, 2)
        self.assertEqual(set(self.metadata()), {"a.zip"})
        self.assertFalse(scrape_state.is_unknown("gba", "a.zip"))
        self.assertTrue(scrape_state.is_unknown("gba", "zzz.zip"))

    def test_big_file_with_cached_hashes_sends_them_first(self):
        path = self.put("gba/a.zip", b"abcd")
        scrape_state.save_hashes("gba", "a.zip", 4, int(os.path.getmtime(path)), {"md5": "cached"})
        with mock.patch.object(scrape_online, "HASH_MAX", 3), mock.patch("builtins.open", wraps=open) as op:
            self.assertEqual(self.run_scrape(dry_run=True), 0)
            self.assertIn("1 by hash", self.out.getvalue())
            self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.sent(), ["cached"])
        self.assertNotIn(os.path.realpath(path), [os.path.realpath(c.args[0]) for c in op.call_args_list if c.args and isinstance(c.args[0], str)])

    def test_small_file_is_hashed_before_its_lookup(self):
        self.put("gba/a.zip", b"abc")
        self.assertEqual(self.run_scrape(), 0)
        self.assertEqual(self.sent(), [hashlib.md5(b"abc").hexdigest()])
        self.assertEqual(self.client.lookups, ["a.zip"])

    def test_file_of_exactly_hash_max_is_not_hashed_first(self):
        self.put("gba/a.zip", b"abc")  # an upload this big is multipart, so a bucket has no MD5 for it either
        with mock.patch.object(scrape_online, "HASH_MAX", 3):
            self.assertEqual(self.run_scrape(), 0)
        self.hash_file.assert_not_called()
        self.assertEqual(self.sent(), [None])

    def test_report_says_name_size_for_big_files_and_how_much_is_read(self):
        self.put("gba/a.zip", b"abcd")
        self.put("gba/b.zip", b"ab")
        self.put("gba/c.zip", b"abc")
        with mock.patch.object(scrape_online, "HASH_MAX", 4):
            self.assertEqual(self.run_scrape(dry_run=True), 0)
        out = self.out.getvalue()
        self.assertIn("2 by hash, 1 by name+size", out)
        self.assertIn("5 B to read for hashing", out)

    def test_report_has_no_read_line_when_nothing_is_read(self):
        self.put("gba/a.zip", b"abcd")
        with mock.patch.object(scrape_online, "HASH_MAX", 3):
            self.assertEqual(self.run_scrape(dry_run=True), 0)
        self.assertIn("1 by name+size", self.out.getvalue())
        self.assertNotIn("to read for hashing", self.out.getvalue())

    def test_hashes_are_flushed_on_the_metadata_timer(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        hashes_file = os.path.join(self.root, "scrapes/gba/hashes.json")
        seen = []
        real = s3.put_text

        def put_text(key, text):
            if not seen and key.endswith("/metadata.json"):
                try:
                    with open(hashes_file) as f:
                        seen.append(set(json.load(f)))
                except FileNotFoundError:
                    seen.append(set())
            return real(key, text)
        with mock.patch.object(scrape_online, "BATCH", 1), mock.patch.object(scrape_online, "METADATA_INTERVAL", 0), \
                mock.patch.object(s3, "put_text", side_effect=put_text):
            self.assertEqual(self.run_scrape(), 0)
        self.assertIn("a.zip", seen[0])  # written before the first batch's entries, not only when the run ends

    def test_a_run_writes_each_state_file_once_and_in_order(self):
        """One batch with a scraped ROM (hashes, media not offered) and an unknown one: on the metadata timer the three
        ledgers are written before the entries; without it the unknown one before them and the other two after."""
        for interval, writes in ((60, ["unknown", "metadata", "hashes", "nomedia"]),
                                 (0, ["unknown", "hashes", "nomedia", "metadata"])):
            with self.subTest(interval=interval), mock.patch.object(scrape_online, "METADATA_INTERVAL", interval), \
                    mock.patch.object(s3, "put_text", wraps=s3.put_text) as put:
                self.put("gba/a.zip")
                self.put("gba/zzz.zip")
                self.assertEqual(self.run_scrape(), 0)
                self.assertEqual([c.args[0] for c in put.call_args_list], [f"scrapes/gba/{w}.json" for w in writes])
            shutil.rmtree(self.root)
            os.makedirs(self.root)
            scrape_state.reset()


class ProgressTest(RunBase):
    def run_quiet(self, **kw):
        args = SimpleNamespace(**{"system": None, "retry": False, "skip_media": [], "dry_run": False, **kw})
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.err):
            ui.set_output(True, False)
            try:
                return scrape_online.scrape_command(args)
            finally:
                ui.reset()

    def test_each_rom_gets_a_line_with_its_game_how_it_matched_and_its_media(self):
        for r in ("a.zip", "n.zip", "x.zip", "zzz.zip"):
            self.put(f"gba/{r}")
        self.client.games["n.zip"] = dict(game(5, "ZZZ(notgame):Test Cart"), id=5)
        self.client.games["x.zip"] = game(6, "Broken")
        self.client.fail_urls = {"http://media/6/ss"}
        self.assertEqual(self.run_scrape(), 1)
        out = self.out.getvalue()
        self.assertRegex(out, r"\[\d/4\] ✅ gba/a\.zip → Alpha  name\+size, 2 media")
        self.assertRegex(out, r"\[\d/4\] 🚫 gba/n\.zip → Test Cart: ScreenScraper lists it as a non-game")
        self.assertRegex(self.err.getvalue(), r"\[\d/4\] ⚠️  gba/x\.zip: ScreenScraper request failed \(HTTP 500\); skipped")
        self.assertRegex(out, r"\[\d/4\] ❔ gba/zzz\.zip: not on ScreenScraper")
        self.assertEqual(sorted(int(n) for n in __import__("re").findall(r"\[(\d)/4\]", out + self.err.getvalue())), [1, 2, 3, 4])

    def test_media_is_copied_without_a_line_per_file(self):
        self.put("gba/a.zip")
        self.assertEqual(self.run_scrape(), 0)
        out = self.out.getvalue()
        self.assertNotIn("scrapes/gba/covers/a.png", out)
        self.assertNotIn("Copying", out)
        self.assertIn("scrapes/gba/covers/a.png", self.stored())

    def test_media_copy_failures_are_still_printed(self):
        self.put("gba/a.zip")
        real = s3.write_file

        def write_file(key, write, atomic=True):
            if key == "scrapes/gba/covers/a.png":
                raise OSError("disk full")
            return real(key, write, atomic=atomic)
        with mock.patch.object(s3, "write_file", side_effect=write_file):
            self.assertEqual(self.run_scrape(), 1)
        self.assertIn("❌ scrapes/gba/covers/a.png: disk full", self.out.getvalue())
        self.assertIn("gba/a.zip: its media didn't all upload; skipped", self.err.getvalue())

    def test_batch_header_shows_time_and_quota(self):
        for r in ("a.zip", "b.zip", "c.zip"):
            self.put(f"gba/{r}")
        with mock.patch.object(scrape_online, "BATCH", 1):
            self.assertEqual(self.run_scrape(), 0)
        out = self.out.getvalue()
        self.assertRegex(out, r"ROMs 1-1 of 3  \d+/1000 requests used today")
        self.assertRegex(out, r"ROMs 2-2 of 3  \d+m\d\ds elapsed, \d+m\d\ds left · \d+/1000 requests used today")

    def test_batch_header_without_account_has_no_quota(self):
        self.put("gba/a.zip")
        self.client.quota = lambda: None
        self.client.lookup = lambda *a, **k: self.client.games["a.zip"]
        self.assertEqual(self.run_scrape(), 0)
        self.assertNotIn("requests used today", self.out.getvalue())

    def test_worst_case_requests_shown_before_the_confirm(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.confirm.side_effect = lambda *a, **k: "up to 22 request(s) for 2 ROM(s), 1000 left today" in self.out.getvalue()
        self.assertEqual(self.run_scrape(skip_media=["screenshots"]), 0)
        self.assertEqual(set(self.metadata()), {"a.zip", "b.zip"})
        self.assertNotIn("may use up", self.out.getvalue())

    def test_worst_case_over_the_quota_warns(self):
        self.put("gba/a.zip")
        self.client.used_today = 995
        self.assertEqual(self.run_scrape(), 0)
        self.assertIn("up to 12 request(s) for 1 ROM(s), 5 left today", self.out.getvalue())
        self.assertIn("may use up today's quota", self.out.getvalue())

    def test_ctrl_c_saves_finished_roms_of_both_batches_in_flight(self):
        for r in "abcdef":
            self.put(f"gba/{r}.zip")
            self.client.games.setdefault(f"{r}.zip", game(ord(r), r))
        real_lookup, real_download, batch2_done = self.client.lookup, self.client.download, threading.Event()

        def lookup(system_id, rom_name, *a, **k):
            if rom_name == "b.zip":  # Ctrl-C while batch 1 waits, once batch 2 has finished on the other thread
                self.assertTrue(batch2_done.wait(30))
                raise KeyboardInterrupt
            return real_lookup(system_id, rom_name, *a, **k)

        def download(url, dest, limit=None, stop=None):
            real_download(url, dest, limit, stop)
            if url == f"http://media/{self.client.games['d.zip']['id']}/ss":
                batch2_done.set()
        self.client.lookup, self.client.download = lookup, download
        with mock.patch.object(scrape_online, "BATCH", 2):
            self.assertEqual(self.run_scrape(), 130)
        self.assertEqual(set(self.metadata()), {"a.zip", "c.zip", "d.zip"})
        self.assertIn("scrapes/gba/covers/d.png", self.stored())
        self.assertNotIn("e.zip", self.client.lookups)
        out = self.out.getvalue()
        self.assertIn("Interrupted", out)
        self.assertIn("3 ROM(s) scraped this run are saved and 3 are left", self.err.getvalue())
        self.assertIn("run `sync-roms scrape` again to continue", self.err.getvalue())
        self.assertNotIn("Done", out)

    def test_lookup_without_its_media_is_not_saved_on_ctrl_c(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.client.threads = 1

        def download(url, dest, limit=None, stop=None):  # b.zip's lookup finished; Ctrl-C lands during its media
            if "/2/" in url:
                raise KeyboardInterrupt
            return FakeClient.download(self.client, url, dest, limit, stop)
        self.client.download = download
        self.assertEqual(self.run_scrape(), 130)
        self.assertEqual(set(self.metadata()), {"a.zip"})
        self.assertFalse(any("/b." in k for k in self.stored()))
        self.assertIn("1 ROM(s) scraped this run are saved and 1 are left", self.err.getvalue())

    def test_ctrl_c_during_the_media_copy_keeps_the_roms_copied_whole(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        real = upload.run_copies

        def run_copies(todo, quiet=False):
            real([j for j in todo if "/a." in j[0]], quiet)
            raise KeyboardInterrupt
        with mock.patch.object(upload, "run_copies", side_effect=run_copies):
            self.assertEqual(self.run_scrape(), 130)
        self.assertEqual(set(self.metadata()), {"a.zip"})
        out = self.out.getvalue()
        self.assertNotIn("didn't all upload", out)
        self.assertIn("1 ROM(s) scraped this run are saved and 1 are left", self.err.getvalue())

    def test_ctrl_c_while_waiting_in_the_run_saves_what_finished(self):
        for r in "abcd":
            self.put(f"gba/{r}.zip")
            self.client.games.setdefault(f"{r}.zip", game(ord(r), r))
        self.client.threads = 1
        real_lookup, real_wait, b_running, release, calls = self.client.lookup, scrape_online.wait, threading.Event(), threading.Event(), []

        def lookup(system_id, rom_name, *a, **k):
            if rom_name == "b.zip":  # still working when Ctrl-C lands on the run's thread
                b_running.set()
                self.assertTrue(release.wait(30))
            return real_lookup(system_id, rom_name, *a, **k)

        def wait(fs, **kw):  # 1: a.zip ends; 2: Ctrl-C; 3 on: the drain, after the stop is set, lets b.zip go on
            calls.append(1)
            if len(calls) == 2:
                self.assertTrue(b_running.wait(30))
                raise KeyboardInterrupt
            if len(calls) > 2:
                release.set()
            return real_wait(fs, **kw)
        self.client.lookup = lookup
        with mock.patch.object(scrape_online, "wait", wait):
            self.assertEqual(self.run_scrape(), 130)
        self.assertEqual(set(self.metadata()), {"a.zip"})
        self.assertFalse(any("/b." in k for k in self.stored()))  # its lookup ended after the stop: no media kept
        self.assertIn("1 ROM(s) scraped this run are saved and 3 are left", self.err.getvalue())

    def test_ctrl_c_after_a_quota_stop_still_exits_130(self):
        for r in ("b.zip", "c.zip"):
            self.put(f"gba/{r}")
        real_lookup, c_started = self.client.lookup, threading.Event()

        def lookup(system_id, rom_name, *a, **k):
            if rom_name == "b.zip":  # batch 1 hits the quota while batch 2 is working
                self.assertTrue(c_started.wait(30))
                raise screenscraper.QuotaExceeded("quota")
            if rom_name == "c.zip":  # Ctrl-C while batch 2 drains
                c_started.set()
                raise KeyboardInterrupt
            return real_lookup(system_id, rom_name, *a, **k)
        self.client.lookup = lookup
        with mock.patch.object(scrape_online, "BATCH", 1), mock.patch.object(scrape_online, "_offer_review") as review:
            self.assertEqual(self.run_scrape(), 130)
        review.assert_not_called()
        self.assertIn("Interrupted", self.out.getvalue())

    def test_second_ctrl_c_aborts(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.client.threads = 1
        self.client.errors = {"b.zip": [KeyboardInterrupt()]}
        with mock.patch.object(upload, "run_copies", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_scrape()
        self.assertEqual(self.metadata(), {})

    def test_quiet_prints_nothing_on_a_clean_run(self):
        self.put("gba/a.zip")
        self.assertEqual(self.run_quiet(), 0)
        self.assertEqual(self.out.getvalue(), "")
        self.assertEqual(self.err.getvalue(), "")
        self.assertEqual(set(self.metadata()), {"a.zip"})

    def test_quiet_prints_failures_and_the_interrupt(self):
        self.put("gba/a.zip")
        self.put("gba/b.zip")
        self.client.threads = 1
        self.client.fail_urls = {"http://media/1/ss"}
        self.client.errors = {"b.zip": [KeyboardInterrupt()]}
        self.assertEqual(self.run_quiet(), 130)
        self.assertEqual(self.out.getvalue(), "")
        err = self.err.getvalue()
        self.assertIn("gba/a.zip: ScreenScraper request failed (HTTP 500); skipped", err)
        self.assertIn("Interrupted. 0 ROM(s) scraped this run are saved and 2 are left", err)


class OfferReviewTest(unittest.TestCase):
    def offer(self, assume_yes):
        out = io.StringIO()
        with mock.patch.object(ui, "ASSUME_YES", assume_yes), mock.patch.object(sys.stdin, "isatty", return_value=True), \
                mock.patch.object(ui, "confirm", return_value=True), mock.patch.object(scrape_review, "review") as review, \
                contextlib.redirect_stdout(out):
            scrape_online._offer_review(None, [], {"gba": []}, ["gba/a.zip"])
        return review, out.getvalue()

    def test_yes_prints_the_hint_and_never_opens_the_review(self):
        review, out = self.offer(True)
        review.assert_not_called()
        self.assertIn("sync-roms scrape review gba", out)

    def test_terminal_without_yes_reviews(self):
        review, _ = self.offer(False)
        review.assert_called_once()


class MediaKeysTest(unittest.TestCase):
    def test_every_media_key_of_the_stem_in_that_system(self):
        keys = ["scrapes/gba/covers/a.png", "scrapes/gba/covers/a.jpg", "scrapes/gba/onion/a.png", "scrapes/gba/covers/ab.png",
                "scrapes/gba/covers/sub/a.png", "scrapes/gba/extras/a.png", "scrapes/gba/metadata.json", "scrapes/gba/a.png",
                "scrapes/nes/covers/a.png"]
        listing = dict.fromkeys(keys, 1)
        self.assertEqual(scrape_online._media_keys(listing, "gba", "a"),
                         {"scrapes/gba/covers/a.png": "covers", "scrapes/gba/covers/a.jpg": "covers", "scrapes/gba/onion/a.png": "onion"})
        self.assertEqual(scrape_online._media_keys(listing, "gba", "sub/a"), {"scrapes/gba/covers/sub/a.png": "covers"})
        self.assertEqual(scrape_online._media_keys(listing, "nes", "a"), {"scrapes/nes/covers/a.png": "covers"})
        self.assertEqual(scrape_online._media_keys(listing, "gb", "a"), {})


class ReportTest(unittest.TestCase):
    def test_counts_and_unmatched(self):
        text = scrape_online.report({"gba": ["a.zip", "b.zip", "c.zip", "d.zip"]},
                                    {"gba": {"a.zip": "hash", "b.zip": "name+size", "c.zip": "manual", "d.zip": None}})
        self.assertIn("gba: 4 to scrape", text)
        self.assertIn("1 by hash", text)
        self.assertIn("1 by name+size", text)
        self.assertIn("1 manual", text)
        self.assertIn("d.zip", text)


if __name__ == "__main__":
    unittest.main()
