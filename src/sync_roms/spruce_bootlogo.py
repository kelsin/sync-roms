"""The user's own boot logos from storage's os/spruceos/bootlogos/<resolution>/, copied into a spruce card's App/BootLogo/Imgs."""
import os

from . import inventory, s3, store, ui

PREFIX = "os/spruceos/bootlogos/"
IMGS = os.path.join("App", "BootLogo", "Imgs")
UNSUPPORTED = {"magicx-zero40"}  # spruce devices whose Boot Logo app can't run
CONFIRM = "Yes, flash "  # the app's confirm copy of a logo is Imgs/<CONFIRM><name>


def _wanted(resolution):
    """{card file name: storage key} of the logos directly in the resolution's folder. Raises s3.ERRORS when storage
    can't be listed."""
    folder = PREFIX + resolution + "/"
    keys = [k for k in inventory.files(folder) if "/" not in k[len(folder):]
            and k.endswith((".png", ".bmp")) and CONFIRM[:-1] not in k[len(folder):]]
    return {k[len(folder):]: k for k in sorted(keys, key=lambda k: k[len(folder):])}


def install(card, layout_name, device, base, dry_run, wrote=None, keep=False):
    """Copy the user's boot logos for the card's screen resolution into a spruce card's App/BootLogo/Imgs, and clean
    up the ones sync copied earlier that are gone from storage. The failure count. wrote, a list, gets the
    card paths copied. device: the card's device dict (None for Full). keep (--no-delete): leave stale ones. Imgs/ is
    never created and only recorded names are overwritten or removed (flashing is the user's step in Apps -> Boot
    Logo)."""
    device = device or {}  # None for a Full card
    resolution = device.get("resolution")
    if layout_name != "spruce" or not resolution or device.get("id") in UNSUPPORTED:
        return 0
    try:
        wanted = _wanted(resolution)
    except s3.ERRORS as e:
        ui.warn(f"Couldn't read boot logos from storage: {e}")
        return 1
    saved = store.saved_card(card).get("boot_logos")
    saved = saved if isinstance(saved, list) else []
    recorded = [n for n in saved if isinstance(n, str) and n and n == os.path.basename(n)]  # plain file names only
    if not wanted and not saved:
        return 0
    imgs = os.path.join(base, IMGS)
    if not os.path.isdir(imgs):
        ui.warn(f"The card has no {IMGS.replace(os.sep, '/')}: install spruceOS first, then sync again to stage boot logos")
        return 0
    stale = [n for n in recorded if n not in wanted]

    def plan():
        """The names to copy with their bytes, those already on the card (ours) and the storage read failures."""
        own = {n.lower() for n in os.listdir(imgs)} - {n.lower() for n in recorded}  # spruce's own names
        todo, ours, failed = {}, set(recorded) & set(wanted), 0
        for name, key in wanted.items():
            target = os.path.join(imgs, name)
            if name not in recorded and name.lower() in own:
                ui.warn(f"Boot logo {name} is one of spruce's own names: skipping it")
                continue
            try:
                data = s3.get_bytes(key)
            except s3.ERRORS as e:
                ui.warn(f"Couldn't read boot logo {name} from storage: {e}")
                failed += 1
                continue
            try:
                with open(target, "rb") as f:
                    same = f.read() == data
            except OSError:
                same = False
            if same:
                ours.add(name)
            else:
                todo[name] = data
        return todo, ours, failed
    if dry_run:
        on_card = {n.lower() for n in os.listdir(imgs)}
        todo = [n for n in wanted if n.lower() not in on_card]
        if todo or (stale and not keep):
            parts = ([f"copy {len(todo)} boot logo(s) to {IMGS.replace(os.sep, '/')}"] if todo else []) + \
                    ([f"remove {len(stale)} stale one(s)"] if stale and not keep else [])
            print(ui.dim(f"🧪 Dry run: would {' and '.join(parts)}"))
        return 0
    failures, copied, kept = 0, [], set()
    for name in stale:  # before the copies: on a case-insensitive card a stale K.png is the new k.png's slot
        if keep:
            kept.add(name)
            continue
        for gone in (name, CONFIRM + name):
            try:
                os.remove(os.path.join(imgs, gone))
            except FileNotFoundError:
                pass
            except OSError as e:
                ui.warn(f"Couldn't remove boot logo {gone}: {e}")
                failures += 1
                kept.add(name)
    todo, ours, failed = plan()
    failures += failed
    ours |= kept
    for name, data in todo.items():
        target = os.path.join(imgs, name)
        try:
            store.replace_file(target, data)
        except OSError as e:
            ui.warn(f"Couldn't copy boot logo {name}: {e}")
            failures += 1
            continue
        copied.append(name)
        ours.add(name)
        if wrote is not None:
            wrote.append(target)
    if sorted(ours) != sorted(saved):
        store.update_card(card, boot_logos=sorted(ours))
    if copied:
        print(f"🖼️  {len(copied)} boot logo(s) {ui.green('→ ' + IMGS.replace(os.sep, '/'))} (run Apps → Boot Logo on the device)")
    return failures
