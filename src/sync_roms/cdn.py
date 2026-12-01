"""The public site's pictures on a CDN (a Cloudflare R2 bucket): `offload` uploads a built page folder's images under content-hashed
keys and points the page's `index.html` at them, so the GitHub Pages repo holds no pictures. The bucket is separate from storage;
its credentials live in the AWS profile `cdn_profile`, never in settings.json."""
import hashlib
import json
import os
import queue
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from . import ui, usersettings

CACHE_CONTROL = "public, max-age=31536000, immutable"
EXTENSIONS = (".png", ".webp")
UPLOAD_WORKERS = 16
TYPES = {".png": "image/png", ".webp": "image/webp"}


class Cdn:
    def __init__(self, bucket, base_url, endpoint, profile):
        self.bucket = bucket
        self.base_url = base_url
        self.endpoint = endpoint
        self.profile = profile
        self._client = None
        self._have = None  # the bucket's keys, listed once by offload and kept current

    @classmethod
    def from_settings(cls):
        """The CDN the settings name, or None unless cdn_bucket, cdn_url and cdn_endpoint are all set."""
        s = usersettings.load_settings()
        if not (s.get("cdn_bucket") and s.get("cdn_url") and s.get("cdn_endpoint")):
            return None
        return cls(s["cdn_bucket"], s["cdn_url"], s["cdn_endpoint"], s.get("cdn_profile") or "roms-cdn")

    def client(self):
        if self._client is None:
            import boto3  # slow to import
            self._client = boto3.Session(profile_name=self.profile).client("s3", endpoint_url=self.endpoint, region_name="auto")
        return self._client

    def key(self, path):
        """`<first 16 hex of the file's sha256>/<file name>`: the same picture is always the same key."""
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        return f"{h.hexdigest()[:16]}/{os.path.basename(path)}"

    def url(self, key):
        return self.base_url.rstrip("/") + "/" + urllib.parse.quote(key)

    def keys(self):
        """Every key in the bucket."""
        out, token = set(), None
        while True:
            kw = {"Bucket": self.bucket, **({"ContinuationToken": token} if token else {})}
            page = self.client().list_objects_v2(**kw)
            out.update(o["Key"] for o in page.get("Contents", []))
            if not page.get("IsTruncated"):
                return out
            token = page["NextContinuationToken"]

    def offload(self, page_dir, subdirs, dry_run=False):
        """Upload the images under page_dir/<subdir>, delete them locally and rewrite page_dir/index.html's quoted paths to their URLs.
        Returns {path relative to page_dir (posix): url}. Raises on a failed upload before anything is deleted or rewritten.
        A dry run still removes the local images and rewrites the HTML, so call it on a throwaway build folder."""
        found = {}  # relative posix path -> absolute path
        for sub in subdirs:
            for root, _, names in os.walk(os.path.join(page_dir, sub)):
                for name in sorted(names):
                    if name.lower().endswith(EXTENSIONS):
                        path = os.path.join(root, name)
                        found[os.path.relpath(path, page_dir).replace(os.sep, "/")] = path
        if found:
            print(ui.dim(f"Hashing {len(found)} picture(s)"), flush=True)
        files = {rel: (path, self.key(path)) for rel, path in found.items()}  # relative posix path -> (absolute path, key)
        urls = {rel: self.url(key) for rel, (_, key) in files.items()}
        if not files:
            return urls
        if not dry_run:
            if self._have is None:
                self._have = self.keys()
            have = self._have
            new = {}  # one upload per key, however many files share it
            for _, (path, key) in sorted(files.items()):
                if key not in have:
                    new.setdefault(key, path)
            todo = [(path, key) for key, path in new.items()]
            if todo:
                self._upload(todo)
                have.update(key for _, key in todo)
        for path, _ in files.values():
            os.remove(path)
        for sub in subdirs:
            for root, _, _ in os.walk(os.path.join(page_dir, sub), topdown=False):
                if not os.listdir(root):
                    os.rmdir(root)
        index = os.path.join(page_dir, "index.html")
        if os.path.exists(index):
            with open(index, encoding="utf-8") as f:
                text = f.read()
            # One regex pass over the page: a replace per picture would rescan the whole page N times.
            quoted = re.compile(r'"(?:%s)/(?:[^"\\]|\\.)*"' % "|".join(map(re.escape, subdirs)))
            swap = {json.dumps(rel, ensure_ascii=a): json.dumps(url) for rel, url in urls.items() for a in (True, False)}
            text = quoted.sub(lambda m: swap.get(m.group(0), m.group(0)), text)
            with open(index, "w", encoding="utf-8") as f:
                f.write(text)
        return urls

    def _upload(self, todo):
        """Put each (path, key) in the bucket, UPLOAD_WORKERS at a time, under a progress bar by size. The first failure
        is raised once the uploads in flight end."""
        print(ui.bold(f"\n☁️  Uploading {len(todo)} picture(s)") + ui.dim(f"  to the CDN {self.bucket}"), flush=True)
        todo = sorted(todo, key=lambda j: j[0])
        moved = ui.ByteProgress([os.path.getsize(path) for path, _ in todo])
        names = [key for _, key in todo]
        bar = ui.ProgressBar(len(todo), moved.fraction, moved.total, active=lambda: moved.active(names), glyph="↑")
        client = self.client()  # made once, before the threads share it

        def put(n):
            path, key = todo[n]
            moved.start(n)
            with open(path, "rb") as f:
                body = f.read()
            client.put_object(Bucket=self.bucket, Key=key, Body=body, CacheControl=CACHE_CONTROL,
                              ContentType=TYPES[os.path.splitext(path)[1].lower()])
            moved.finish(n)

        finishing = queue.Queue()
        error = None
        with ThreadPoolExecutor(UPLOAD_WORKERS) as pool:
            futures = [pool.submit(put, n) for n in range(len(todo))]
            for f in futures:
                f.add_done_callback(finishing.put)
            try:
                for finished in range(1, len(todo) + 1):
                    f = ui.wait_drawing(bar, finished - 1, finishing.get)
                    if not f.cancelled() and f.exception() and error is None:
                        error = f.exception()
                        for other in futures:
                            other.cancel()
                    bar.draw(finished)
            except KeyboardInterrupt:  # the queued uploads must not run on
                pool.shutdown(wait=False, cancel_futures=True)
                raise
            finally:
                bar.clear()
        if error:
            raise error

    def referenced_keys(self, site_dir):
        """Keys of this CDN that any index.html under site_dir points at."""
        prefix = self.base_url.rstrip("/") + "/"
        found = re.compile(r'"(' + re.escape(prefix) + r'[^"]*)"')
        out, pages, mentions = set(), 0, 0
        for root, _, names in os.walk(site_dir):
            if "index.html" in names:
                pages += 1
                with open(os.path.join(root, "index.html"), encoding="utf-8") as f:
                    text = f.read()
                mentions += prefix in text
                out.update(urllib.parse.unquote(u[len(prefix):]) for u in found.findall(text))
        if not pages:
            raise ValueError(f"no index.html under {site_dir}: refusing to treat every picture as unreferenced")
        if not mentions:
            raise ValueError(f"no index.html under {site_dir} mentions {prefix}: refusing to treat every picture as unreferenced")
        return out

    def delete(self, keys):
        """Delete exactly these keys from the bucket; OSError naming the ones it couldn't."""
        keys = list(keys)
        self._have = None  # deleted keys must not read as present
        for i in range(0, len(keys), 1000):
            done = self.client().delete_objects(Bucket=self.bucket, Delete={"Objects": [{"Key": k} for k in keys[i:i + 1000]]})
            if done and done.get("Errors"):
                raise OSError("couldn't delete " + ", ".join(e.get("Key", "?") for e in done["Errors"]))

    def prune(self, site_dir, dry_run):
        """Delete (unless dry_run) the bucket's keys no index.html under site_dir references; the sorted keys."""
        stale = sorted(self.keys() - self.referenced_keys(site_dir))
        if not dry_run:
            self.delete(stale)
        return stale
