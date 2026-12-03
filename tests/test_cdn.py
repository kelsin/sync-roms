import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

import helpers  # noqa: F401  (isolates HOME before sync_roms is imported)
from sync_roms import cdn, collections_page, usersettings

PNG = b"\x89PNG fake a"
PNG2 = b"\x89PNG fake b"


class FakeClient:
    def __init__(self, fail=False):
        self.objects = {}
        self.puts = []
        self.deleted = []
        self.fail = fail

    def list_objects_v2(self, Bucket, ContinuationToken=None, **kw):
        keys = sorted(self.objects)
        start = int(ContinuationToken or 0)
        page = keys[start:start + 2]  # small pages exercise pagination
        out = {"Contents": [{"Key": k} for k in page], "IsTruncated": start + 2 < len(keys)}
        if out["IsTruncated"]:
            out["NextContinuationToken"] = str(start + 2)
        return out

    def put_object(self, Bucket, Key, Body, ContentType, CacheControl):
        if self.fail:
            raise OSError("network down")
        self.puts.append({"Key": Key, "ContentType": ContentType, "CacheControl": CacheControl})
        self.objects[Key] = Body

    def delete_objects(self, Bucket, Delete):
        for o in Delete["Objects"]:
            self.deleted.append(o["Key"])
            self.objects.pop(o["Key"], None)


class CdnTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.page = os.path.join(self._tmp.name, "page")
        self.client = FakeClient()
        self.cdn = cdn.Cdn("bkt", "https://art.example/", "https://r2.example", "roms-cdn")
        self.cdn._client = self.client

    def write(self, rel, data=PNG):
        path = os.path.join(self.page, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def html(self, text=None):
        path = os.path.join(self.page, "index.html")
        if text is not None:
            os.makedirs(self.page, exist_ok=True)
            with open(path, "w") as f:
                f.write(text)
        with open(path) as f:
            return f.read()

    def test_key_is_content_hash_and_keeps_name(self):
        path = self.write("img/a/Name.png")
        self.assertEqual(self.cdn.key(path), hashlib.sha256(PNG).hexdigest()[:16] + "/Name.png")

    def test_url_quotes_spaces_and_unicode(self):
        self.assertEqual(self.cdn.url("abc/Zelda é #1.png"), "https://art.example/abc/Zelda%20%C3%A9%20%231.png")

    def test_offload_uploads_missing_only(self):
        self.write("img/a/x.png")
        self.write("art/y.webp", PNG2)
        self.html(json.dumps(["img/a/x.png", "art/y.webp"]))
        urls = self.cdn.offload(self.page, ("img", "art"))
        self.assertEqual(set(urls), {"img/a/x.png", "art/y.webp"})
        self.assertEqual(len(self.client.puts), 2)
        put = {p["Key"].split("/")[1]: p for p in self.client.puts}
        self.assertEqual(put["x.png"]["ContentType"], "image/png")
        self.assertEqual(put["y.webp"]["ContentType"], "image/webp")
        self.assertEqual(put["x.png"]["CacheControl"], "public, max-age=31536000, immutable")
        self.write("img/a/x.png")
        self.write("art/y.webp", PNG2)
        self.cdn.offload(self.page, ("img", "art"))
        self.assertEqual(len(self.client.puts), 2)

    def test_second_offload_lists_the_bucket_no_more_and_skips_uploaded_keys(self):
        lists = []
        real = self.client.list_objects_v2
        self.client.list_objects_v2 = lambda **kw: (lists.append(kw), real(**kw))[1]
        self.write("img/a/x.png")
        self.cdn.offload(self.page, ("img",))
        self.write("img/a/x.png")
        self.write("img/b/y.png", PNG2)
        self.cdn.offload(self.page, ("img",))
        self.assertEqual(len(lists), 1)
        self.assertEqual(len(self.client.puts), 2)

    def test_same_picture_in_two_places_uploads_once(self):
        self.write("img/a/x.png")
        self.write("img/b/x.png")
        self.cdn.offload(self.page, ("img",))
        self.assertEqual(len(self.client.puts), 1)

    def test_offload_rewrites_exact_quoted_paths_only(self):
        self.write("img/a/b.png")
        self.html(json.dumps({"p": "img/a/b.png", "q": "img/a/b.png.x", "r": "x/img/a/b.png"}))
        urls = self.cdn.offload(self.page, ("img",))
        data = json.loads(self.html())
        self.assertEqual(data["p"], urls["img/a/b.png"])
        self.assertEqual(data["q"], "img/a/b.png.x")
        self.assertEqual(data["r"], "x/img/a/b.png")

    def test_offload_rewrites_escaped_and_neighbouring_paths(self):
        rels = ['img/q"b\\c.png', "img/caf\u00e9.png", "art/a.png", "img/a/b.png"]
        for i, rel in enumerate(rels):
            self.write(rel, PNG + str(i).encode())
        page = {"list": rels, "ascii": [json.dumps(r) for r in rels], "q": "img/a/b.png.x", "r": "x/img/a/b.png"}
        os.makedirs(self.page, exist_ok=True)
        with open(os.path.join(self.page, "index.html"), "w", encoding="utf-8") as f:
            f.write(json.dumps(page, ensure_ascii=False) + json.dumps(rels))  # both escape forms
        urls = self.cdn.offload(self.page, ("img", "art"))
        with open(os.path.join(self.page, "index.html"), encoding="utf-8") as f:
            text = f.read()
        decoder = json.JSONDecoder()
        first, end = decoder.raw_decode(text)
        second, _ = decoder.raw_decode(text[end:])
        self.assertEqual(first["list"], [urls[r] for r in rels])
        self.assertEqual(first["ascii"], [json.dumps(r) for r in rels])  # strings, not rels: untouched
        self.assertEqual((first["q"], first["r"]), ("img/a/b.png.x", "x/img/a/b.png"))
        self.assertEqual(second, [urls[r] for r in rels])

    def test_offload_rewrites_thousands_of_pictures(self):
        rels = [f"img/p{i}.png" for i in range(2000)]
        for i, rel in enumerate(rels):
            self.write(rel, PNG + str(i).encode())
        self.html(json.dumps(rels))
        urls = self.cdn.offload(self.page, ("img",))
        self.assertEqual(json.loads(self.html()), [urls[r] for r in rels])

    def test_offload_removes_local_images(self):
        self.write("img/a/b.png")
        self.write("img/a/readme.txt", b"keep")
        self.write("img/c/d/e.png")
        self.html("[]")
        self.cdn.offload(self.page, ("img",))
        self.assertFalse(os.path.exists(os.path.join(self.page, "img/a/b.png")))
        self.assertTrue(os.path.exists(os.path.join(self.page, "img/a/readme.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.page, "img/c")))

    def test_dry_run_uploads_nothing_but_rewrites(self):
        self.write("img/a/b.png")
        self.html(json.dumps("img/a/b.png"))
        urls = self.cdn.offload(self.page, ("img",), dry_run=True)
        self.assertEqual(self.client.puts, [])
        self.assertEqual(json.loads(self.html()), urls["img/a/b.png"])
        self.assertFalse(os.path.exists(os.path.join(self.page, "img/a/b.png")))

    def test_upload_failure_leaves_files_and_html_untouched(self):
        self.write("img/a/b.png")
        self.html(json.dumps("img/a/b.png"))
        self.client.fail = True
        with self.assertRaises(OSError):
            self.cdn.offload(self.page, ("img",))
        self.assertTrue(os.path.exists(os.path.join(self.page, "img/a/b.png")))
        self.assertEqual(json.loads(self.html()), "img/a/b.png")

    def test_many_pictures_all_upload(self):
        for i in range(40):
            self.write(f"img/p{i}.png", PNG + str(i).encode())
        self.html(json.dumps("img/p0.png"))
        urls = self.cdn.offload(self.page, ("img",))
        self.assertEqual(len(urls), 40)
        self.assertEqual(len(self.client.puts), 40)

    def test_upload_failure_among_many_raises(self):
        for i in range(40):
            self.write(f"img/p{i}.png", PNG + str(i).encode())
        self.client.fail = True
        with self.assertRaises(OSError):
            self.cdn.offload(self.page, ("img",))
        self.assertTrue(os.path.exists(os.path.join(self.page, "img/p0.png")))

    def test_ctrl_c_stops_queued_uploads(self):
        for i in range(200):
            self.write(f"img/p{i}.png", PNG + str(i).encode())
        self.html(json.dumps("img/p0.png"))
        put = self.client.put_object

        def slow(**kw):
            time.sleep(0.02)
            put(**kw)

        self.client.put_object = lambda Bucket, Key, Body, ContentType, CacheControl: slow(
            Bucket=Bucket, Key=Key, Body=Body, ContentType=ContentType, CacheControl=CacheControl)
        with mock.patch.object(cdn.ui, "wait_drawing", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.cdn.offload(self.page, ("img",))
        self.assertLess(len(self.client.puts), 200)

    def test_ctrl_c_stops_queued_game_arts(self):
        ran = []

        def art(bucket, art_dir):
            time.sleep(0.02)
            ran.append(bucket)

        buckets = [f"gba/{i}.gba" for i in range(200)]
        with mock.patch.object(collections_page, "_game_art", art), \
                mock.patch.object(collections_page.concurrent.futures, "wait", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                collections_page._game_arts(buckets, self._tmp.name)
        self.assertLess(len(ran), 200)

    def test_from_settings_none_when_unset(self):
        usersettings.save_settings({"cdn_bucket": "b", "cdn_url": "https://u"})
        self.assertIsNone(cdn.Cdn.from_settings())
        usersettings.save_settings({"cdn_bucket": "b", "cdn_url": "https://u", "cdn_endpoint": "https://e"})
        c = cdn.Cdn.from_settings()
        self.assertEqual((c.bucket, c.base_url, c.endpoint, c.profile), ("b", "https://u", "https://e", "roms-cdn"))
        usersettings.save_settings({"cdn_bucket": "b", "cdn_url": "https://u", "cdn_endpoint": "https://e", "cdn_profile": "p"})
        self.assertEqual(cdn.Cdn.from_settings().profile, "p")

    def _site(self):
        site = os.path.join(self._tmp.name, "site")
        keep = self.cdn.key(self.write("img/a/keep.png"))
        gone = self.cdn.key(self.write("img/a/gone.png", PNG2))
        self.client.objects[keep] = b"1"
        self.client.objects[gone] = b"2"
        self.client.objects["zz/other.png"] = b"3"
        os.makedirs(os.path.join(site, "u1"))
        with open(os.path.join(site, "u1", "index.html"), "w") as f:
            f.write(json.dumps([self.cdn.url(keep)]))
        return site, keep, gone

    def test_prune_keeps_referenced_deletes_rest(self):
        site, keep, gone = self._site()
        self.assertEqual(self.cdn.referenced_keys(site), {keep})
        self.assertEqual(sorted(self.cdn.prune(site, False)), sorted([gone, "zz/other.png"]))
        self.assertEqual(set(self.client.objects), {keep})

    def test_prune_dry_run_deletes_nothing(self):
        site, keep, gone = self._site()
        self.assertEqual(len(self.cdn.prune(site, True)), 2)
        self.assertEqual(self.client.deleted, [])
        self.assertEqual(len(self.client.objects), 3)

    def test_prune_refuses_without_index_html(self):
        site, _, _ = self._site()
        empty = os.path.join(self._tmp.name, "empty")
        os.makedirs(empty)
        with self.assertRaises(ValueError):
            self.cdn.prune(empty, False)
        self.assertEqual(self.client.deleted, [])

    def test_prune_refuses_when_no_page_mentions_the_cdn(self):
        site, _, _ = self._site()
        with open(os.path.join(site, "u1", "index.html"), "w") as f:
            f.write("[]")
        with self.assertRaises(ValueError):
            self.cdn.prune(site, False)
        self.assertEqual(self.client.deleted, [])

    def test_prune_raises_when_a_delete_fails(self):
        site, _, gone = self._site()
        self.client.delete_objects = lambda Bucket, Delete: {"Errors": [{"Key": gone, "Code": "AccessDenied"}]}
        with self.assertRaises(OSError):
            self.cdn.prune(site, False)

    def test_offload_non_ascii_name(self):
        self.write("img/a/Zelda é.png")
        self.html(json.dumps("img/a/Zelda é.png") + json.dumps("img/a/Zelda é.png", ensure_ascii=False))
        urls = self.cdn.offload(self.page, ("img",))
        url = urls["img/a/Zelda é.png"]
        self.assertTrue(url.endswith("/Zelda%20%C3%A9.png"))
        self.assertEqual(self.html(), json.dumps(url) * 2)


def load_tests(loader, tests, pattern):
    """Publishing the site's pictures to the CDN is tooling that Windows users don't need."""
    return unittest.TestSuite() if sys.platform == "win32" else tests


if __name__ == "__main__":
    unittest.main()
