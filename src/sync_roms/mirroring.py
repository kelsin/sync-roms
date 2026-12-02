"""Local mirror of storage."""
import contextlib
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor

from . import bezels, dosbox_conf, downloads, drivers, guest, inventory, onion_surprise, portmaster, portmaster_catalog, portmaster_needed, raofflineproxy, runtime, s3, scrape_plan, spruce_os, spruce_themes, store, themeart, ui, usersettings


MIRROR_PRUNE_ASK = 25  # delete more unreferenced mirror files than this (or over a tenth of it) only after confirming


def mirror_wanted(manifest):
    """{bucket key: size} of everything the game lists and BIOS requirements reference that is in storage: the ROMs a sync
    installs with the .conf files of its DOS games, every system's BIOS files, the scraped data of those ROMs, storage's Onion themes, its ES-DE theme archives,
    its GPU driver zips, its PICO-8 zips, its Android APKs folder and Obtainium app list, the bezels, the newest Surprise app zip, the newest RAOfflineProxy
    file of each layout, the newest spruceOS 7z, and the PyUI themes of the default list and the cards' current themes."""
    systems = manifest["systems"]
    todo = [s for s in systems if s.get("full_system") or store.listed(s)]
    with ThreadPoolExecutor(runtime.WORKERS) as ex:
        others = [ex.submit(inventory.files, prefix) for prefix in ("BIOS/", runtime.THEMES_PREFIX, runtime.ESDE_THEMES_PREFIX, drivers.PREFIX, runtime.PICO8_PREFIX, runtime.APKS_PREFIX, bezels.PREFIX, runtime.ONION_PREFIX, runtime.SPRUCE_PREFIX, runtime.SPRUCE_THEMES_PREFIX, portmaster.RUNTIMES, portmaster_needed.GAMEDATA, dosbox_conf.PREFIX)]
        proxy_listings = {prefix: ex.submit(inventory.files, prefix) for prefix in raofflineproxy.prefixes()}
        roms = list(ex.map(store.list_system, todo))
        scrapes = list(ex.map(lambda s: scrape_plan.scrape_listing(s["bucket"]), todo))
        bios, themes, esde_themes, driver_zips, pico8_zips, apks, bezel_files, onion, spruce, spruce_theme_files, port_runtimes, port_data, confs = (f.result() for f in others)
    wanted, picked_ports = {}, set()
    for s, have, scraped in zip(todo, roms, scrapes):
        keys = [k for k in store.available_keys(s, have) if k in have]
        wanted.update((k, have[k]) for k in keys)
        if s["bucket"] == portmaster.PORTS:
            picked_ports.update(k.split("/", 1)[1] for k in keys)
        if s["bucket"] == "dos":  # each game's .conf, copied beside its zip
            wanted.update((c, confs[c]) for c in map(dosbox_conf.conf_key, keys) if c in confs)
        stems = {os.path.splitext(k.split("/", 1)[1])[0] for k in keys}
        for key, size in scraped.items():
            parts = key.split("/")
            if key == scrape_plan.metadata_key(s["bucket"]) or (
                    len(parts) > 3 and parts[2] in scrape_plan.BUCKET_MEDIA and os.path.splitext("/".join(parts[3:]))[0] in stems):
                wanted[key] = size
    for s in systems:
        for f in s["bios"]["files"] + s["bios"].get("rom_files", []):
            if "BIOS/" + f in bios:
                wanted["BIOS/" + f] = bios["BIOS/" + f]
    wanted.update((k, v) for k, v in {**themes, **esde_themes, **driver_zips, **pico8_zips, **apks, **bezel_files}.items() if not k.endswith("/"))
    wanted.update(inventory.stat_one(runtime.OBTAINIUM_LIST))
    chosen = set(spruce_themes.default_list()) | {c["spruce_theme"] for c in store.load_cards().values()
                                                 if isinstance(c, dict) and isinstance(c.get("spruce_theme"), str)}
    prefix = runtime.SPRUCE_THEMES_PREFIX
    wanted.update((k, v) for k, v in spruce_theme_files.items()
                  if not k.endswith("/") and k[len(prefix):].split("/")[0] in chosen)
    wanted.update(_port_files(picked_ports, port_runtimes, port_data))
    app = inventory.newest(onion, runtime.ONION_PREFIX, onion_surprise.PATTERN)
    if app:
        wanted[app] = onion[app]
    spruce_key = inventory.newest(spruce, runtime.SPRUCE_PREFIX, spruce_os.PATTERN)
    if spruce_key:
        wanted[spruce_key] = spruce[spruce_key]
    for prefix, pattern, *_ in raofflineproxy.KINDS.values():
        listing = proxy_listings[prefix].result()
        key = inventory.newest(listing, prefix, pattern)
        if key:
            wanted[key] = listing[key]
    return wanted


def _port_files(picked, runtimes, gamedata):
    """{key: size} of the runtimes of the picked port zips, and the game data of their folders that need it and of the
    folders the cards' `portmaster_ports` name."""
    try:
        metadata = scrape_plan.load_metadata(portmaster.PORTS) if picked or any(
            isinstance(c, dict) and c.get("portmaster_ports") for c in store.load_cards().values()) else {}
    except (ValueError, *s3.ERRORS):
        metadata = {}
    wanted, folders = {}, set()
    for zip_name in picked:
        entry = metadata.get(zip_name)
        facts = entry.get("portmaster") if isinstance(entry, dict) else None
        if not isinstance(facts, dict):
            continue
        for rt in facts.get("runtime") or []:
            key = portmaster.RUNTIMES + portmaster_catalog.runtime_name(rt) if isinstance(rt, str) and rt else None
            if key in runtimes:
                wanted[key] = runtimes[key]
        if facts.get("rtr") is not True and isinstance(facts.get("folder"), str) and facts["folder"].strip("/"):
            folders.add(facts["folder"].strip("/"))
    for card in store.load_cards().values():
        if isinstance(card, dict):
            folders.update(n.strip("/") for n in card.get("portmaster_ports") or [] if isinstance(n, str) and n.strip("/"))
    wanted.update((k, v) for k, v in gamedata.items() if not k.endswith("/")
                  and k[len(portmaster_needed.GAMEDATA):].split("/")[0] in folders)
    return wanted


def commit_changed(path):
    """Whether the mirror's copy of the theme's commit file differs from storage's. It is always the same size, so its MD5
    is checked against the ETag the cache has; one that isn't known, or a copy that can't be read, counts as changed."""
    name = themeart.ESDE_COMMIT[len(runtime.ESDE_THEMES_PREFIX):]
    tag = inventory.etags(runtime.ESDE_THEMES_PREFIX).get(name, (None, "-"))[1]
    try:
        with open(path, "rb") as f:
            return hashlib.md5(f.read(), usedforsecurity=False).hexdigest() != tag.strip('"')
    except OSError:
        return True


def refresh_mirror(root, dry_run=False):
    """Make root hold exactly what the game lists reference: download what's missing or a different size (or, for the
    theme's commit file, different), delete the rest. Returns the number of failed downloads."""
    if not os.path.exists(os.path.join(root, runtime.MIRROR_MARKER)):
        if os.path.isdir(root) and os.listdir(root):
            raise SystemExit(ui.red(f"❌ {root} isn't empty and isn't a sync-roms mirror"))
        if not dry_run:
            os.makedirs(root, exist_ok=True)
            open(os.path.join(root, runtime.MIRROR_MARKER), "w").close()
    print("📄 Reading the cards' games lists...")
    cards = store.load_cards()  # a guest card's games are a friend's: its syncs read storage itself
    manifest = store.load_manifest([n for n in store.all_card_names(cards) if not guest.is_guest(cards.get(n))])
    print("📏 Listing storage...")
    wanted = mirror_wanted(manifest)
    have = {k: s for k, s in s3.mirror_sizes(root, parts=True).items() if k != runtime.MIRROR_MARKER}
    jobs = []
    for k, s in wanted.items():
        downloads.add_job(jobs, k, root, k, s)
    todo = [j for j in jobs if have.get(j[0]) != j[2]  # the mirror listing already has every size
            or j[0] == themeart.ESDE_COMMIT and commit_changed(j[1])]
    commit = next((j for j in todo if j[0] == themeart.ESDE_COMMIT), None)
    if commit:  # with the archive (even one of the same size), and only once it is in: a card that saw the new commit
        # with the old archive would keep the old theme
        todo.remove(commit)
        todo += [j for j in jobs if j[0] == themeart.ESDE_ARCHIVE and j not in todo] + [commit]
    stale = sorted(set(have) - set(wanted))
    print(f"🪞 Mirror: {ui.bold(str(len(todo)))} to download ({ui.human_size(sum(j[2] for j in todo))}), "
          f"{len(wanted) - len(todo)} up to date, {ui.bold(str(len(stale)))} to delete")
    if dry_run:
        for key, _, _ in todo:
            print(f"  {key}")
        for key in stale:
            print(f"  {ui.red('would delete')} {key}")
        return 0
    failures = []
    failed = downloads.run_downloads([j for j in todo if j is not commit], "Mirror", "🪞", root, failures)
    if commit and themeart.ESDE_ARCHIVE not in {k for k, _ in failures}:
        failed += downloads.run_downloads([commit], "Mirror", "🪞", root)
    if stale and failed:
        print(ui.yellow(f"  ⚠️  Not deleting the {len(stale)} unreferenced file(s): {failed} download(s) failed, so the list may be incomplete"))
        stale = []
    elif stale and (len(stale) > MIRROR_PRUNE_ASK or len(stale) * 10 > len(have)):
        # a lot of the mirror going at once is more likely a listing glitch or a trimmed list than intent
        ui.print_head(stale, 10, indent=5)
        if not ui.confirm(f"🗑️  Delete these {len(stale)} file(s) no longer referenced?", default=False):
            print(ui.yellow("  ↩️  Keeping them"))
            stale = []
    folders = set()
    for key in stale:
        path = s3.safe_join(root, key)
        os.remove(path)
        folders.add(os.path.dirname(path))
    for folder in sorted(folders, key=len, reverse=True):  # prune the folders the deletions emptied, up to root
        while folder != root and os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)
            folder = os.path.dirname(folder)
    if stale:
        print(ui.green(f"  🧹 Deleted {len(stale)} file(s) no longer referenced"))
    return failed


@contextlib.contextmanager
def storage_reads():
    """Read from storage itself, past the mirror, inside the block."""
    saved = runtime._mirror_root
    runtime._mirror_root = None
    try:
        yield
    finally:
        runtime._mirror_root = saved


def use_mirror(root, dry_run):
    """Refresh the saved mirror from storage, then make this run read from it. A root folder needs no mirror."""
    if runtime.ROOT:
        return
    if not os.path.exists(os.path.join(root, runtime.MIRROR_MARKER)):
        print(ui.yellow(f"  ⚠️  Mirror {root} not found; using storage"))
        return
    print(ui.bold(f"🪞 Local mirror {ui.cyan(root)}"))
    try:
        failed = refresh_mirror(root, dry_run)
        if failed:
            ui.warn(f"{failed} mirror download(s) failed; files missing from the mirror will fail to copy. Re-run to retry")
    except (*s3.ERRORS, SystemExit) as e:  # S3 failed, or the folder isn't a mirror
        ui.warn(f"Couldn't refresh the mirror ({e}); using what it has")
    if dry_run:
        print(ui.dim("  (dry run: the mirror was not refreshed, so this plan reads what it already has)"))
    runtime._mirror_root = root


def mirror_command(args):
    if runtime.ROOT:
        ui.fail("A mirror isn't used with a storage folder: it already reads from a folder", 2)
    if args.action == "clear":
        usersettings.save_setting("mirror", None)
        print(ui.green("🪞 Mirror setting cleared") + ui.dim(" (the mirror's files are left alone)"))
        return 0
    root = args.dir or usersettings.load_settings().get("mirror")
    if not root:
        ui.fail("No mirror folder: give one (`sync-roms mirror DIR`) or save one with `sync-roms mirror use DIR`", 2)
    root = os.path.abspath(os.path.expanduser(root))
    print(ui.bold(f"🪞 Mirror {ui.cyan(root)}") + ui.dim(f"  {s3.access()}"))
    failed = refresh_mirror(root, args.dry_run)
    if args.action == "use":
        if args.dry_run:
            print(ui.dim(f"  (dry run: {root} was not saved as the local mirror)"))
        else:
            usersettings.save_setting("mirror", root)
            print(ui.green(f"💾 Saved {root} as the local mirror"))
    if args.dry_run:
        print(ui.yellow("\n🧪 Dry run — nothing downloaded or deleted"))
    else:
        print(ui.green("\n🎉 Done!") if not failed else ui.red(f"\n⚠️  Done with {failed} failure(s)"))
    return 1 if failed else 0
