"""The public site's pictures on a CDN (a Cloudflare R2 bucket): `offload` uploads a built page folder's images under content-hashed
keys and points the page's `index.html` at them, so the GitHub Pages repo holds no pictures. The bucket is separate from storage;
its credentials live in the AWS profile `cdn_profile`, never in settings.json."""
import hashlib
import json
import os
import re
import urllib.parse

from . import usersettings

CACHE_CONTROL = "public, max-age=31536000, immutable"
EXTENSIONS = (".png", ".webp")
TYPES = {".png": "image/png", ".webp": "image/webp"}


class Cdn:
    def __init__(self, bucket, base_url, endpoint, profile):
        self.bucket = bucket
        self.base_url = base_url
        self.endpoint = endpoint
        self.profile = profile
        self._client = None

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
        files = {}  # relative posix path -> (absolute path, key)
        for sub in subdirs:
            for root, _, names in os.walk(os.path.join(page_dir, sub)):
                for name in sorted(names):
                    if name.lower().endswith(EXTENSIONS):
                        path = os.path.join(root, name)
                        files[os.path.relpath(path, page_dir).replace(os.sep, "/")] = (path, self.key(path))
        urls = {rel: self.url(key) for rel, (_, key) in files.items()}
        if not files:
            return urls
        if not dry_run:
            have = self.keys()
            for rel, (path, key) in sorted(files.items()):
                if key in have:
                    continue
                with open(path, "rb") as f:
                    body = f.read()
                ext = os.path.splitext(path)[1].lower()
                self.client().put_object(Bucket=self.bucket, Key=key, Body=body, CacheControl=CACHE_CONTROL,
                                         ContentType=TYPES[ext])
                have.add(key)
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
            for rel, url in urls.items():
                for ascii_only in (True, False):
                    text = text.replace(json.dumps(rel, ensure_ascii=ascii_only), json.dumps(url))
            with open(index, "w", encoding="utf-8") as f:
                f.write(text)
        return urls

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
