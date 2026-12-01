"""PortMaster ports and runtimes in storage: `ports download` puts them there, with each port's facts in
scrapes/ports/metadata.json so a sync never opens a zip."""
import hashlib
import http.client
import os
import tempfile

from . import drivers, github, inventory, portmaster_catalog, s3, scrape_plan, shared, ui, usersettings

PORTS = "ports/"
RUNTIMES = "os/portmaster/runtimes/"
META = scrape_plan.metadata_key("ports")
_HTTP_ERRORS = (OSError, http.client.HTTPException)


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _title(zip_, entry):
    return (entry.get("attr") or {}).get("title") or zip_


def _facts(entry):
    """The port facts sync needs, as kept under "portmaster" in the metadata."""
    attr, source = entry.get("attr") or {}, entry.get("source") or {}
    items = list(entry.get("items") or [])
    folder = next((i.rstrip("/") for i in items if not i.endswith(".sh")), None)
    return {"folder": folder, "items": items, "rtr": attr.get("rtr") is True, "inst": attr.get("inst") or "",
            "runtime": portmaster_catalog.runtimes(entry), "md5": source.get("md5"), "size": source.get("size")}


def outdated(catalog):
    """The catalogue's zips in storage whose metadata md5 (none counts) differs from the catalogue's source md5."""
    stored = set(inventory.files(PORTS, sizes=False))
    meta = scrape_plan.load_metadata("ports")
    return sorted(zip_ for zip_, entry in portmaster_catalog.ports(catalog).items() if PORTS + zip_ in stored
                  and ((meta.get(zip_) or {}).get("portmaster") or {}).get("md5") != (entry.get("source") or {}).get("md5"))


def remind_outdated(catalog):
    try:
        old = outdated(catalog)
    except (*s3.ERRORS, ValueError):
        return
    if old:
        ports = portmaster_catalog.ports(catalog)
        titles = ", ".join(_title(z, ports[z]) for z in old)
        have = "1 port in storage has a newer version" if len(old) == 1 else f"{len(old)} ports in storage have newer versions"
        print(ui.yellow(f"{have}: {titles}. Run sync-roms ports download --update"))


def _fetch(url, md5, path):
    """Download url to path and check its md5. The problem as text, or None."""
    try:
        github.download(url, path)
    except _HTTP_ERRORS as e:
        return f"couldn't download {url} ({e})"
    if not md5:
        return f"the catalogue gives no checksum for {url}"
    if _md5(path) != md5:
        return f"the md5 of {url} isn't the catalogue's"
    return None


def _put(key, url, md5, tmp):
    """Download to tmp, check and upload to key. True when it is in storage."""
    path = os.path.join(tmp, os.path.basename(key))
    problem = _fetch(url, md5, path)
    if problem is None:
        try:
            s3.put_file(key, path)
        except s3.ERRORS as e:
            problem = f"couldn't write {key} to {s3.location()} ({e})"
    if os.path.exists(path):
        os.remove(path)
    if problem:
        ui.warn(problem)
        return False
    print(ui.green(f"  ✅ {key}"))
    return True


def _record(zip_, entry):
    def change(data):
        fields = data.setdefault(zip_, {})
        fields.setdefault("name", _title(zip_, entry))
        fields["portmaster"] = _facts(entry)
    shared.update(META, lambda text: scrape_plan.parse_metadata(text, META), {}, change, scrape_plan.dump_json)


def _put_runtimes(catalog, zip_, needed, runtimes, tmp):
    """Fetch the runtimes into storage, adding each to runtimes. False if any failed."""
    ok = True
    for rt in needed:
        src = portmaster_catalog.runtime_source(catalog, rt)
        if src is None:
            ui.warn(f"{rt}, a runtime of {zip_}, isn't in PortMaster's catalogue")
            ok = False
        elif _put(RUNTIMES + rt, src.get("url"), src.get("md5"), tmp):
            runtimes.add(RUNTIMES + rt)
        else:
            ok = False
    return ok


def download(names, update=False, refresh=False, dry_run=False):
    """Put the named ports (all outdated ones for update with no names) and their runtimes in storage. Exit code."""
    usersettings.ensure_bucket()
    if problem := s3.root_problem():
        ui.warn(problem)
        return 3
    if not dry_run and not drivers.can_write():
        ui.fail(f"No write access to {s3.location()}: `ports download` adds files to storage")
    catalog = portmaster_catalog.load(refresh=refresh)
    if catalog is None:
        return 1
    failed = False
    try:
        if update and not names:
            names = outdated(catalog)
            if not names:
                print(ui.green("✅ every port in storage is up to date"))
        stored = set(inventory.files(PORTS, sizes=False))
        runtimes = set(inventory.files(RUNTIMES, sizes=False))
        meta = scrape_plan.load_metadata("ports", fresh=True)
    except (*s3.ERRORS, ValueError) as e:
        ui.warn(f"Couldn't read storage ({e})")
        return 1
    ports = portmaster_catalog.ports(catalog)
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            zip_ = portmaster_catalog.resolve(catalog, name)
            if zip_ is None:
                ui.warn(f"{name} isn't an aarch64 port in PortMaster's catalogue")
                failed = True
                continue
            entry, key = ports[zip_], PORTS + zip_
            source = entry.get("source") or {}
            needed = [r for r in portmaster_catalog.runtimes(entry) if RUNTIMES + r not in runtimes]
            if key in stored and (not update or ((meta.get(zip_) or {}).get("portmaster") or {}).get("md5") == source.get("md5")):
                if not needed:
                    print(ui.dim(f"  {key}: in storage"))
                elif dry_run:
                    print("  would download " + ", ".join(RUNTIMES + r for r in needed))
                elif not _put_runtimes(catalog, zip_, needed, runtimes, tmp):
                    failed = True
                continue
            if dry_run:
                print(f"  would download {key}" + "".join(f", {RUNTIMES}{r}" for r in needed))
                continue
            print(ui.bold(f"⬇️  {_title(zip_, entry)} ({zip_})"))
            if not _put(key, source.get("url"), source.get("md5"), tmp):
                failed = True
                continue
            stored.add(key)
            if not _put_runtimes(catalog, zip_, needed, runtimes, tmp):
                failed = True
            try:
                _record(zip_, entry)
            except (*s3.ERRORS, ValueError) as e:
                ui.warn(f"Couldn't write {META} ({e})")
                failed = True
    if dry_run:
        print(ui.dim("🧪 Dry run: nothing downloaded or written"))
    if not update:
        remind_outdated(catalog)
    return 1 if failed else 0


def _row(entry, stored):
    attr, source = entry.get("attr") or {}, entry.get("source") or {}
    row = f"{_title(entry['zip'], entry)}  {entry['zip']}  {', '.join(attr.get('genres') or [])}  {ui.human_size(source.get('size') or 0)}"
    if attr.get("rtr") is not True:
        row += " · needs game data"
    if PORTS + entry["zip"] in stored:
        row += " · in storage"
    return row


def search_command(text, needs_data, refresh, yes, dry_run):
    """List the catalogue's ports matching text; with a terminal, pick ports to download. Exit code."""
    from . import picker
    catalog = portmaster_catalog.load(refresh=refresh)
    if catalog is None:
        return 1
    try:
        stored = set(inventory.files(PORTS, sizes=False))
    except (*s3.ERRORS, ValueError) as e:
        ui.warn(f"Couldn't read storage ({e})")
        return 1
    found = portmaster_catalog.search(catalog, text, needs_data)
    if not found:
        print("No ports match")
    else:
        labels = [_row(e, stored) for e in found]
        if ui.has_terminal() and not yes:
            picks = picker.filter_list("Download which ports?", labels, multi=True)
            names = [e["zip"] for e, p in zip(found, picks or []) if p and PORTS + e["zip"] not in stored]
            if names:
                code = download(names, refresh=False, dry_run=dry_run)
                return code
        else:
            print("\n".join(labels))
    remind_outdated(catalog)
    return 0
