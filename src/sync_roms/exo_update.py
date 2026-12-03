"""`exo update`: refresh the eXo torrents in storage (`os/exo/<stem>.torrent`) from retro-exo.com, then offer to import
the ones that changed."""
import os
import tempfile
import urllib.parse
import urllib.request

from . import __version__, drivers, exo_torrent, exo_torrent_import, s3, ui

URLS = (
    "https://www.retro-exo.com/eXoDOS.torrent",
    "https://www.retro-exo.com/eXoWin3x.torrent",
    "https://www.retro-exo.com/eXoWin9x%2095-97.torrent",
    "https://www.retro-exo.com/eXoIF.torrent",
    "https://www.retro-exo.com/eXoScummVM.torrent",
    "https://www.retro-exo.com/eXoDREAMM.torrent",
    "https://www.retro-exo.com/eXoAppleIIGS.torrent",
)
TIMEOUT = 60


def fetch(url):
    """The bytes at url."""
    req = urllib.request.Request(url, headers={"User-Agent": f"sync-roms/{__version__}"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def stem(url):
    name = urllib.parse.unquote(url.rsplit("/", 1)[-1])
    return name[:-len(".torrent")] if name.endswith(".torrent") else name


def _write(key, data):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "x.torrent")
        with open(path, "wb") as f:
            f.write(data)
        s3.put_file(key, path)


def _commands(written):
    print("\nImport the changed torrents with:")
    for t in written:
        print(f"  sync-roms exo import '{t.stem}'")


def update_command(args):
    dry_run = args.dry_run
    if not dry_run and not drivers.can_write():
        ui.fail("storage isn't writable", 3)
    failed, written = False, []
    for url in URLS:
        name = stem(url)
        key = f"os/exo/{name}.torrent"
        try:
            data = fetch(url)
            torrent = exo_torrent.parse(data, name)
        except (OSError, ValueError) as e:  # URLError and HTTPError are OSErrors
            ui.warn(f"{name}: {e}")
            failed = True
            continue
        try:
            old = exo_torrent.stored_bytes(name)  # storage itself: an unmounted share must not read as "none stored"
            if old == data:
                print(f"{name}: unchanged")
                continue
            print(f"{name}: {'new' if old is None else 'updated'}" + (ui.dim(" (dry run)") if dry_run else ""))
            if not dry_run:
                _write(key, data)
        except s3.ERRORS as e:
            if written and not dry_run:
                _commands(written)
            ui.fail(f"{e}", 3)
        written.append(torrent)
    if dry_run or not written:
        return 1 if failed else 0
    if not (ui.ASSUME_YES or ui.has_terminal()):
        _commands(written)
        return 1 if failed else 0
    for t in written:
        if ui.confirm(f"Import {t.stem} now?", default=True):
            try:
                failed |= exo_torrent_import.run(t) != 0
            except SystemExit as e:  # an import that fails still leaves the other offers
                failed |= e.code not in (0, None)
    return 1 if failed else 0
