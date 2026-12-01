import contextlib
import io
import os
import shutil
import sys
import tempfile
import threading
import time
import unicodedata
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import boto3
from botocore.awsrequest import AWSResponse
from botocore.exceptions import ClientError
from botocore.stub import Stubber

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import inventory, runtime, s3, scrape_files, scrape_plan, shared, store  # noqa: E402

BUCKET = "test-bucket"


def fake_client():
    """An S3 client with dummy credentials; every call goes through a Stubber, never the network."""
    return boto3.Session(aws_access_key_id="x", aws_secret_access_key="x",
                         region_name="us-east-1").client("s3")


class S3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.read, cls.write = fake_client(), fake_client()  # building a client is slow, so once; each test gets fresh Stubbers

    def setUp(self):
        self.rs, self.ws = Stubber(self.read), Stubber(self.write)
        self.rs.activate()
        self.ws.activate()
        patches = [mock.patch.object(runtime, "BUCKET", BUCKET), mock.patch.object(runtime, "_mirror_root", None),
                   mock.patch.dict(s3._s3, {runtime.PROFILE: self.read, runtime.WRITE_PROFILE: self.write}, clear=True)]
        for p in patches:
            self.enterContext(p)

    def tearDown(self):
        self.rs.deactivate()
        self.ws.deactivate()
        self.rs.assert_no_pending_responses()
        self.ws.assert_no_pending_responses()

    def test_list_sizes_paginates(self):
        self.rs.add_response("list_objects_v2",
                             {"Contents": [{"Key": "gba/a.zip", "Size": 1}, {"Key": "gba/", "Size": 0}],
                              "IsTruncated": True, "NextContinuationToken": "t"},
                             {"Bucket": BUCKET, "Prefix": "gba/"})
        self.rs.add_response("list_objects_v2", {"Contents": [{"Key": "gba/b.zip", "Size": 2}], "IsTruncated": False},
                             {"Bucket": BUCKET, "Prefix": "gba/", "ContinuationToken": "t"})
        self.assertEqual(s3.list_sizes("gba/"), {"gba/a.zip": 1, "gba/": 0, "gba/b.zip": 2})

    def test_list_sizes_empty(self):
        self.rs.add_response("list_objects_v2", {"IsTruncated": False}, {"Bucket": BUCKET, "Prefix": "none/"})
        self.assertEqual(s3.list_sizes("none/"), {})

    def test_list_folders(self):
        self.rs.add_response("list_objects_v2", {"CommonPrefixes": [{"Prefix": "BIOS/"}, {"Prefix": "gba/"}],
                                                 "Contents": [{"Key": "readme.txt", "Size": 1}], "IsTruncated": False},
                             {"Bucket": BUCKET, "Delimiter": "/"})
        self.assertEqual(s3.list_folders(), {"BIOS", "gba"})

    def test_get_text(self):
        self.rs.add_response("get_object", {"Body": io.BytesIO("héllo".encode("utf-8"))},
                             {"Bucket": BUCKET, "Key": "scrapes/x/metadata.json"})
        self.assertEqual(s3.get_text("scrapes/x/metadata.json"), "héllo")

    def test_get_text_missing_key_raises_client_error(self):
        self.rs.add_client_error("get_object", "NoSuchKey", http_status_code=404)
        with self.assertRaises(ClientError):
            s3.get_text("nope")

    def test_put_text_uses_write_profile(self):
        self.ws.add_response("put_object", {}, {"Bucket": BUCKET, "Key": "k", "Body": "é".encode("utf-8")})
        s3.put_text("k", "é")

    def test_download(self):
        client = mock.Mock()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(s3._s3, {runtime.PROFILE: client}):
            path = os.path.join(tmp, "sub", "a.zip")
            s3.download(("gba/a.zip", path, 1))
            self.assertTrue(os.path.isdir(os.path.dirname(path)))
        self.assertEqual(client.download_fileobj.call_args.args[:2], (BUCKET, "gba/a.zip"))
        kwargs = client.download_fileobj.call_args.kwargs
        self.assertIsNone(kwargs["Callback"])
        self.assertEqual(kwargs["Config"].max_concurrency, s3.DOWNLOAD_PARTS)

    def test_delete_keys_batches_and_returns_errors(self):
        keys = [f"k{i}" for i in range(1001)]
        err = {"Key": "k1000", "Code": "AccessDenied", "Message": "no"}
        self.ws.add_response("delete_objects", {},
                             {"Bucket": BUCKET, "Delete": {"Objects": [{"Key": k} for k in keys[:1000]], "Quiet": True}})
        self.ws.add_response("delete_objects", {"Errors": [err]},
                             {"Bucket": BUCKET, "Delete": {"Objects": [{"Key": "k1000"}], "Quiet": True}})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(s3.delete_keys(keys), [err])
        self.assertIn("deleted 1000/1001", out.getvalue())
        self.assertIn("deleted 1001/1001", out.getvalue())

    def test_clean_scrapes_client_error_exits(self):
        self.rs.add_client_error("list_objects_v2", "AccessDenied", "Access Denied")
        with mock.patch.object(store, "load_manifest", return_value={"systems": []}), \
                mock.patch.object(scrape_files, "bucket_roms", return_value={}), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                scrape_files.clean_scrapes(mock.Mock(dry_run=True))
        self.assertEqual(cm.exception.code, 3)


class ProfileTest(unittest.TestCase):
    def test_missing_profile_exits(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = os.path.join(tmp, "empty")
            open(empty, "w").close()
            env = {"HOME": tmp, "AWS_CONFIG_FILE": empty, "AWS_SHARED_CREDENTIALS_FILE": empty}
            with mock.patch.dict(os.environ, env), mock.patch.dict(s3._s3, {}, clear=True):
                with self.assertRaises(SystemExit) as cm:
                    s3.s3_client("no-such-profile")
        self.assertEqual(cm.exception.code, 3)


class MirrorListTest(unittest.TestCase):
    def test_list_sizes_reads_the_mirror(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "gba"))
            with open(os.path.join(tmp, "gba", "a.zip"), "w") as f:
                f.write("xyz")
            with mock.patch.object(runtime, "_mirror_root", tmp):
                self.assertEqual(s3.list_sizes("gba/"), {"gba/a.zip": 3})


class FolderListTest(unittest.TestCase):
    def test_list_folders_reads_the_storage_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "gba"))
            open(os.path.join(tmp, "notes.txt"), "w").close()
            with mock.patch.object(runtime, "ROOT", tmp):
                self.assertEqual(s3.list_folders(), {"gba"})


class CopyFileTest(unittest.TestCase):
    def test_copies_and_reports_every_byte(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst, seen = os.path.join(d, "a"), os.path.join(d, "b"), []
            with open(src, "wb") as f:
                f.write(b"x" * (2 * 1024 * 1024 + 5))
            s3.copy_file(src, dst, seen.append)
            with open(dst, "rb") as f:
                self.assertEqual(f.read(), b"x" * (2 * 1024 * 1024 + 5))
            self.assertEqual(sum(seen), 2 * 1024 * 1024 + 5)
            self.assertEqual(len(seen), 3)


class DownloadTest(unittest.TestCase):
    def test_reports_written_bytes_and_replaces_part_file(self):
        with tempfile.TemporaryDirectory() as d:
            path, wrote = os.path.join(d, "g.zip"), []

            def fake_download(bucket, key, fileobj, Callback=None, Config=None):
                fileobj.write(b"abc")
                Callback(3)

            client = mock.Mock(download_fileobj=fake_download)
            with mock.patch.object(s3, "s3_client", return_value=client), mock.patch.object(s3, "read_root", return_value=None):
                s3.download(("gba/g.zip", path, 3), lambda n: None, wrote.append)
            self.assertEqual(wrote, [3])
            with open(path, "rb") as f:
                self.assertEqual(f.read(), b"abc")
            self.assertFalse(os.path.exists(path + ".part"))

    def test_failed_download_leaves_no_part_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "g.zip")

            def fail(bucket, key, fileobj, Callback=None, Config=None):
                fileobj.write(b"ab")
                raise OSError("boom")

            with mock.patch.object(s3, "s3_client", return_value=mock.Mock(download_fileobj=fail)), \
                    mock.patch.object(s3, "read_root", return_value=None), self.assertRaises(OSError):
                s3.download(("gba/g.zip", path, 3))
            self.assertEqual(os.listdir(d), [])

    def test_storage_reads_past_the_mirror(self):
        with tempfile.TemporaryDirectory() as d:
            for folder, body in (("storage", b"storage"), ("mirror", b"mirror")):
                os.makedirs(os.path.join(d, folder))
                with open(os.path.join(d, folder, "g.zip"), "wb") as f:
                    f.write(body)
            path = os.path.join(d, "out", "g.zip")
            with mock.patch.object(runtime, "ROOT", os.path.join(d, "storage")), \
                    mock.patch.object(runtime, "_mirror_root", os.path.join(d, "mirror")):
                s3.download(("g.zip", path, None), storage=True)
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), b"storage")
                s3.download(("g.zip", path, None))
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), b"mirror")


class FlushTest(unittest.TestCase):
    """Downloads fsync every FLUSH_BYTES (patched small here) and report bytes as written only once flushed."""
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.events = []  # ("wrote", n) and ("fsync", bytes on disk so far)
        for p in (mock.patch.object(s3, "FLUSH_BYTES", 10), mock.patch.object(os, "fsync", self.fsync),
                  mock.patch.object(s3, "read_root", return_value=self.tmp)):
            self.enterContext(p)

    def fsync(self, fd):
        self.events.append(("fsync", os.fstat(fd).st_size))

    def download(self, size):
        with open(os.path.join(self.tmp, "src"), "wb") as f:
            f.write(b"x" * size)
        with mock.patch("builtins.open", self.small_reads(open)):
            s3.download(("src", os.path.join(self.tmp, "out", "a"), None), None, lambda n: self.events.append(("wrote", n)))
        self.assertEqual(os.path.getsize(os.path.join(self.tmp, "out", "a")), size)
        self.assertEqual(sum(n for e, n in self.events if e == "wrote"), size)

    @staticmethod
    def small_reads(real_open):
        """open whose reads return at most 4 bytes, so a tiny file takes several chunks."""
        def opener(path, mode="r", *args, **kwargs):
            f = real_open(path, mode, *args, **kwargs)
            if mode == "rb":
                read = f.read
                f.read = lambda n=-1: read(4)
            return f
        return opener

    def test_small_file_is_never_fsynced_and_reports_each_write(self):
        self.download(9)
        self.assertEqual(self.events, [("wrote", 4), ("wrote", 4), ("wrote", 1)])

    def test_big_file_reports_only_after_each_fsync(self):
        self.download(25)
        self.assertEqual(self.events, [("fsync", 12), ("wrote", 12), ("fsync", 24), ("wrote", 12),
                                       ("fsync", 25), ("wrote", 1)])

    def test_at_most_flushers_fsync_at_once(self):
        lock, now, peak = threading.Lock(), [0], [0]

        def slow_fsync(fd):
            with lock:
                now[0] += 1
                peak[0] = max(peak[0], now[0])
            time.sleep(0.02)
            with lock:
                now[0] -= 1

        def write_one(i):
            with open(os.path.join(self.tmp, f"f{i}"), "wb") as f:
                out = s3.FlushingWriter(f, None, 100)
                for _ in range(5):
                    out.write(b"x" * 10)
                out.finish()

        with mock.patch.object(os, "fsync", slow_fsync), ThreadPoolExecutor(8) as ex:
            list(ex.map(write_one, range(8)))
        self.assertEqual(peak[0], s3.FLUSHERS)


class FlushingWriterTest(unittest.TestCase):
    def test_is_not_seekable_so_s3transfer_writes_in_order(self):
        self.assertFalse(s3.FlushingWriter(io.BytesIO(), None).seekable())


class FakeObject:
    """One bucket object served through a client's events, answering each request by what it asks (so ranged GETs may
    come in any order): HEAD, GET with Range and If-Match (412 when the ETag isn't the object's), 404 when body is None.
    calls records (operation, If-Match, Range). After changes GETs, the object becomes after (body, ETag); a 412 is held
    for wait seconds, so the GETs in flight finish first."""
    def __init__(self, client, body, etag, changes=None, after=None, wait=0, slow_first=0):
        self.body, self.etag, self.changes, self.after, self.wait, self.calls = body, etag, changes, after, wait, []
        self.slow_first = slow_first  # seconds the range starting at 0 is held, so the later range arrives first
        self.lock = threading.Lock()
        client.meta.events.register_first("before-call.s3", self.serve, unique_id="fake-object")

    def serve(self, model, params, **kwargs):
        headers, meta = params["headers"], {"HTTPStatusCode": 200, "HTTPHeaders": {}}
        with self.lock:
            self.calls.append((model.name, headers.get("If-Match"), headers.get("Range")))
            body, etag = self.body, self.etag
            if model.name == "GetObject" and self.changes is not None:
                self.changes -= 1
                if self.changes == 0:
                    self.body, self.etag = self.after
        if body is None:
            return AWSResponse(None, 404, {}, None), {"Error": {"Code": "NoSuchKey", "Message": "gone"}, "ResponseMetadata": meta}
        if headers.get("If-Match") not in (None, etag):
            time.sleep(self.wait)
            return AWSResponse(None, 412, {}, None), {"Error": {"Code": "PreconditionFailed", "Message": "no"}, "ResponseMetadata": meta}
        if model.name == "HeadObject":
            return AWSResponse(None, 200, {}, None), {"ContentLength": len(body), "ETag": etag, "ResponseMetadata": meta}
        start, end = 0, len(body) - 1
        if headers.get("Range"):
            a, b = headers["Range"][len("bytes="):].split("-")
            start, end = int(a), min(int(b) if b else end, end)
        if start == 0 and headers.get("Range"):
            time.sleep(self.slow_first)
        out = {"Body": io.BytesIO(body[start:end + 1]), "ContentLength": end + 1 - start, "ETag": etag, "ResponseMetadata": meta}
        if headers.get("Range"):
            out["ContentRange"] = f"bytes {start}-{end}/{len(body)}"
        return AWSResponse(None, 200, {}, None), out


class CachedDownloadTest(unittest.TestCase):
    """A bucket download given the object's size and ETag from the cache skips the HEAD request."""
    BIG = 9 * 1024 * 1024  # over s3transfer's multipart threshold, so the GETs are ranged and carry If-Match

    @classmethod
    def setUpClass(cls):
        cls.client = fake_client()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.addCleanup(self.client.meta.events.unregister, "before-call.s3", unique_id="fake-object")
        patches = [mock.patch.object(runtime, "BUCKET", BUCKET), mock.patch.object(runtime, "ROOT", None),
                   mock.patch.object(runtime, "_mirror_root", None),
                   mock.patch.dict(s3._s3, {runtime.PROFILE: self.client}, clear=True)]
        for p in patches:
            self.enterContext(p)

    def download(self, files, etags):
        """Download gba/a.zip with this cache; returns (file contents, bytes received, bytes written)."""
        path, got, wrote = os.path.join(self.tmp, "a.zip"), [], []
        tree = inventory.Tree(f"s3://{BUCKET}", 0, files, etags)
        with mock.patch.object(inventory, "current", return_value=tree):
            s3.download(("gba/a.zip", path, None), got.append, wrote.append)
        with open(path, "rb") as f:
            data = f.read()
        self.assertEqual(os.listdir(self.tmp), ["a.zip"])
        return data, sum(got), sum(wrote)

    def test_cached_size_and_etag_skip_the_head(self):
        fake = FakeObject(self.client, b"abc", '"e1"')
        self.assertEqual(self.download({"gba/a.zip": 3}, {"gba/a.zip": '"e1"'}), (b"abc", 3, 3))
        self.assertEqual(fake.calls, [("GetObject", None, None)])

    def test_multipart_object_gets_ranges_with_if_match_and_no_head(self):
        body = os.urandom(self.BIG)
        fake = FakeObject(self.client, body, '"e1-2"')
        self.assertEqual(self.download({"gba/a.zip": self.BIG}, {"gba/a.zip": '"e1-2"'}), (body, self.BIG, self.BIG))
        self.assertEqual(sorted(fake.calls), [("GetObject", '"e1-2"', "bytes=0-8388607"),
                                              ("GetObject", '"e1-2"', "bytes=8388608-")])

    def test_ranges_arriving_out_of_order_are_written_in_order(self):
        body = os.urandom(self.BIG)
        FakeObject(self.client, body, '"e1-2"', slow_first=0.3)
        writes, path = [], os.path.join(self.tmp, "a.zip")

        class Recorder(io.FileIO):
            def write(self, data):
                writes.append(bytes(data))
                return super().write(data)

        tree = inventory.Tree(f"s3://{BUCKET}", 0, {"gba/a.zip": self.BIG}, {"gba/a.zip": '"e1-2"'})
        with mock.patch.object(inventory, "current", return_value=tree), mock.patch("builtins.open", Recorder):
            s3.download(("gba/a.zip", path, None))
        self.assertEqual(b"".join(writes), body)  # the first byte written is the file's first byte, and so on

    def test_stale_etag_falls_back_to_a_head_once(self):
        fake = FakeObject(self.client, b"new", '"e2"')
        self.assertEqual(self.download({"gba/a.zip": self.BIG}, {"gba/a.zip": '"e1"'}), (b"new", 3, 3))
        self.assertEqual(fake.calls[0][:2], ("GetObject", '"e1"'))
        self.assertEqual(fake.calls[-2:], [("HeadObject", None, None), ("GetObject", None, None)])
        self.assertEqual([c for c in fake.calls[:-2] if c != ("GetObject", '"e1"', "bytes=0-8388607")
                          and c != ("GetObject", '"e1"', "bytes=8388608-")], [])

    def test_change_during_download_restarts_the_file_and_its_progress(self):
        old, new = os.urandom(self.BIG), b"short"
        fake = FakeObject(self.client, old, '"e1"', changes=1, after=(new, '"e2"'), wait=0.3)
        self.assertEqual(self.download({"gba/a.zip": self.BIG}, {"gba/a.zip": '"e1"'}), (new, len(new), len(new)))
        self.assertEqual([c[0] for c in fake.calls].count("HeadObject"), 1)

    def test_fsynced_download_reports_every_byte_once_across_a_restart(self):
        old, new = os.urandom(self.BIG), os.urandom(self.BIG + 5)
        fake = FakeObject(self.client, old, '"e1"', changes=1, after=(new, '"e2"'), wait=0.3)
        with mock.patch.object(s3, "FLUSH_BYTES", 1024 * 1024), mock.patch.object(os, "fsync") as fsync:
            self.assertEqual(self.download({"gba/a.zip": self.BIG}, {"gba/a.zip": '"e1"'}), (new, len(new), len(new)))
        self.assertGreaterEqual(fsync.call_count, 9)
        self.assertEqual([c[0] for c in fake.calls].count("HeadObject"), 1)

    def test_other_errors_do_not_fall_back(self):
        fake = FakeObject(self.client, None, '"e1"')
        with self.assertRaises(ClientError) as cm:
            self.download({"gba/a.zip": 3}, {"gba/a.zip": '"e1"'})
        self.assertIn("NoSuchKey", str(cm.exception))
        self.assertEqual(fake.calls, [("GetObject", None, None)])
        self.assertEqual(os.listdir(self.tmp), [])

    def test_no_cached_etag_downloads_as_before(self):
        fake = FakeObject(self.client, b"abc", '"e1"')
        self.assertEqual(self.download({"gba/a.zip": 3}, {}), (b"abc", 3, 3))
        self.assertEqual(fake.calls, [("HeadObject", None, None), ("GetObject", None, None)])

    def test_no_cache_downloads_as_before(self):
        fake = FakeObject(self.client, b"abc", '"e1"')
        path = os.path.join(self.tmp, "a.zip")
        with mock.patch.object(inventory, "current", return_value=None):
            s3.download(("gba/a.zip", path, None))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"abc")
        self.assertEqual(fake.calls, [("HeadObject", None, None), ("GetObject", None, None)])

    def test_storage_folder_download_never_uses_the_client(self):
        root = os.path.join(self.tmp, "roms")
        os.makedirs(os.path.join(root, "gba"))
        with open(os.path.join(root, "gba", "a.zip"), "wb") as f:
            f.write(b"abc")
        tree = inventory.Tree(root, 0, {"gba/a.zip": 3}, {"gba/a.zip": '"e1"'})
        path = os.path.join(self.tmp, "out", "a.zip")
        with mock.patch.object(runtime, "ROOT", root), mock.patch.object(inventory, "current", return_value=tree), \
                mock.patch.object(s3, "s3_client") as client:
            s3.download(("gba/a.zip", path, None))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"abc")
        client.assert_not_called()


class SafeJoinTest(unittest.TestCase):
    def test_rejects_keys_that_escape_the_base(self):
        for rel in ("../x", "a/../../x", "/etc/passwd", "", "a\\..\\..\\x"):
            with self.assertRaises(ValueError, msg=rel):
                s3.safe_join("/base", rel)

    def test_joins_normal_keys(self):
        self.assertEqual(s3.safe_join("/base", "a/b.zip"), os.path.join("/base", "a/b.zip"))


COMPOSED = unicodedata.normalize("NFC", "psvita/Vacances d'été.zip")
DECOMPOSED = unicodedata.normalize("NFD", COMPOSED)


@contextlib.contextmanager
def decomposing_share():
    """Act like an SMB share that stores accented names decomposed and only finds them by that exact spelling."""
    def exact(p):
        return p == unicodedata.normalize("NFD", p)

    real_lexists, real_replace = os.path.lexists, os.replace

    def lexists(p):
        return exact(p) and real_lexists(p)

    def replace(src, dst):
        if not exact(src):
            raise FileNotFoundError(src)
        real_replace(src, dst)

    with mock.patch.object(s3.os.path, "lexists", lexists), mock.patch.object(s3.os, "replace", replace):
        yield


def share_write(path, data):
    """Write a new file the way that share does: it stores the name decomposed whatever spelling it was given."""
    with open(unicodedata.normalize("NFD", path), "wb") as f:
        f.write(data)


class AccentedNameTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        os.mkdir(os.path.join(self.root, "psvita"))

    def test_safe_join_finds_the_decomposed_name_for_a_composed_key(self):
        open(os.path.join(self.root, DECOMPOSED), "wb").close()
        with decomposing_share():
            self.assertEqual(s3.safe_join(self.root, COMPOSED), os.path.join(self.root, DECOMPOSED))

    def test_write_file_replaces_the_part_file_the_share_renamed(self):
        with mock.patch.object(runtime, "ROOT", self.root), mock.patch("sync_roms.inventory.wrote") as wrote, \
                decomposing_share():
            s3.write_file(COMPOSED, lambda tmp: share_write(tmp, b"abc"))
        names = [unicodedata.normalize("NFC", n) for n in os.listdir(os.path.join(self.root, "psvita"))]
        self.assertEqual(names, [os.path.basename(COMPOSED)])
        wrote.assert_called_once_with(COMPOSED, 3, before={})

    def test_failed_write_leaves_no_part_file(self):
        def fail(tmp):
            share_write(tmp, b"ab")
            raise OSError("boom")

        with mock.patch.object(runtime, "ROOT", self.root), decomposing_share(), self.assertRaises(OSError):
            s3.write_file(COMPOSED, fail)
        self.assertEqual(os.listdir(os.path.join(self.root, "psvita")), [])


class CheckRootTest(unittest.TestCase):
    def test_unset_root_is_fine(self):
        with mock.patch.object(runtime, "ROOT", None):
            s3.check_root()

    def test_existing_folder_is_fine(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runtime, "ROOT", tmp):
            s3.check_root()

    def test_missing_folder_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            gone = os.path.join(tmp, "gone")
            with mock.patch.object(runtime, "ROOT", gone), self.assertRaisesRegex(FileNotFoundError, "gone is missing"):
                s3.check_root()

    def test_root_problem_is_a_message_or_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(runtime, "ROOT", tmp):
                self.assertIsNone(s3.root_problem())
            gone = os.path.join(tmp, "gone")
            with mock.patch.object(runtime, "ROOT", gone):
                self.assertEqual(s3.root_problem(), f"The storage folder {gone} is missing (is the share mounted?)")


class EmptyRootTest(helpers.StorageDir):
    """An empty storage folder that isn't a mount point, though storage was seen there: an unmounted share whose
    mount point folder stays."""

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(s3, "_root_checked", None))
        inventory.reset()
        self.addCleanup(inventory.reset)

    def cache(self):
        os.makedirs(store.cache_dir(), exist_ok=True)
        store.write_json(inventory.path(), {"source": self.root, "updated": 1, "files": {"gba/a.zip": 1}})

    def test_reads_and_writes_raise_with_a_cache(self):
        self.cache()
        for call in (lambda: inventory.tag("tags.json"), lambda: s3.write_file("tags.json", lambda tmp: open(tmp, "w").close())):
            with self.assertRaisesRegex(FileNotFoundError, "is empty"):
                call()
        self.assertEqual(os.listdir(self.root), [])

    def test_listing_raises_with_a_cache(self):
        self.cache()
        with self.assertRaisesRegex(FileNotFoundError, "is empty"):
            inventory.update()

    def test_the_mirror_of_earlier_storage_is_no_evidence(self):
        os.makedirs(os.path.join(self.data, "storage"))
        store.write_json(os.path.join(self.data, "storage", ".tags.json"), {"tags.json": '"etag-of-a-bucket"'})
        s3.check_root()

    def test_os_litter_is_still_empty(self):
        self.cache()
        self.put(".DS_Store")
        with self.assertRaises(FileNotFoundError):
            s3.check_root()

    def test_a_folder_with_files_passes(self):
        self.cache()
        self.put("gba/a.zip")
        s3.check_root()

    def test_an_empty_mount_point_passes(self):
        self.cache()
        with mock.patch.object(os.path, "ismount", return_value=True):
            s3.check_root()

    def test_new_empty_storage_passes(self):
        s3.check_root()
        self.assertEqual(inventory.files("gba/"), {})

    def test_a_cache_of_other_storage_is_no_evidence(self):
        os.makedirs(store.cache_dir(), exist_ok=True)
        store.write_json(inventory.path(), {"source": "elsewhere", "updated": 1, "files": {"gba/a.zip": 1}})
        s3.check_root()


class LoadMetadataTest(unittest.TestCase):
    def test_not_found_means_no_metadata(self):
        err = ClientError({"Error": {"Code": "NotFound"}}, "HeadObject")
        for fresh, name in ((False, "get_text"), (True, "read")):
            target = s3 if name == "get_text" else shared
            with mock.patch.object(target, name, side_effect=err), mock.patch.object(s3, "check_root"):
                self.assertEqual(scrape_plan.load_metadata("gba", fresh=fresh), {})

    def test_fresh_on_an_unmounted_share_raises(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runtime, "ROOT", os.path.join(tmp, "gone")):
            with self.assertRaises(FileNotFoundError):
                scrape_plan.load_metadata("pico8", fresh=True)

    def test_other_errors_are_raised(self):
        err = ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject")
        with mock.patch.object(s3, "get_text", side_effect=err), self.assertRaises(ClientError):
            scrape_plan.load_metadata("gba")

    def test_not_an_object_raises(self):
        with mock.patch.object(s3, "get_text", return_value="[]"), self.assertRaises(ValueError):
            scrape_plan.load_metadata("gba")

    def test_fresh_reads_storage_not_the_mirror(self):
        with mock.patch.object(shared, "read", return_value='{"a": {}}'), mock.patch.object(s3, "check_root"), \
                mock.patch.object(s3, "get_text", side_effect=AssertionError("mirror")):
            self.assertEqual(scrape_plan.load_metadata("pico8", fresh=True), {"a": {}})


if __name__ == "__main__":
    unittest.main()
