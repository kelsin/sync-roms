"""An Android device over adb: its SD card, RetroArch and RetroArch's save folders."""
import copy
import os
import posixpath
import shutil
import tempfile
import time
from collections import namedtuple

from . import adb, picker, report, store, ui
from .saves_emulators import EMULATORS

Folders = namedtuple("Folders", "saves states sort_saves sort_states")
Target = namedtuple("Target", "serial model volume card")

DEFAULT_SAVES = "/storage/emulated/0/RetroArch/saves"
DEFAULT_STATES = "/storage/emulated/0/RetroArch/states"
NOT_SUPPORTED = (
    ("savefiles_in_content_dir", "Save files in the content folder"),
    ("savestates_in_content_dir", "Save states in the content folder"),
    ("sort_savefiles_by_content_enable", "Sort save files into folders by content directory"),
    ("sort_savestates_by_content_enable", "Sort save states into folders by content directory"),
)


def is_android(entry):
    return entry.get("layout") == "esde" and entry.get("device") != "windows-pc"


CARD_DIRS = ("PSP", "PS2", "3DS", "NDS", "N64")  # PPSSPP's, ARMSX2's, Azahar's, WatermelonDS's and the N64 emulator's data folders, at the root of an Android card


def card_dirs(device_id, layout_name, guest):
    """The folders sync makes at the root of the card: none for a guest card or a layout that isn't Android."""
    if guest or not is_android({"layout": layout_name, "device": device_id}):
        return ()
    return CARD_DIRS


def card_volumes(serial, roms_dir):
    """The ids of the SD cards and USB drives that hold the ROM folder."""
    ids = [i for i in adb.shell(serial, "ls", "/storage").split() if i not in ("emulated", "self")]
    return [i for i in ids if adb.is_dir(serial, f"/storage/{i}/{roms_dir}")]


def model(serial):
    return next((d.model for d in adb.devices() if d.serial == serial and d.model), serial)


def packages(serial):
    """The output of `pm list packages`: a `package:<id>` line per installed package."""
    return adb.shell(serial, "pm", "list", "packages")


def retroarch_package(serial, required=True, listing=None):
    """RetroArch's package; none installed fails, or returns None with required=False. listing: `packages(serial)`
    already read."""
    out = packages(serial) if listing is None else listing
    pkgs = [line[8:].strip() for line in out.splitlines() if line.startswith("package:com.retroarch")]
    if not pkgs:
        if not required:
            return None
        ui.fail(f"No RetroArch installed on {model(serial)}", 2)
    if len(pkgs) == 1:
        return pkgs[0]
    pick = picker.filter_list("🕹️  Which RetroArch?", pkgs)
    if pick is None:
        raise SystemExit(0)
    return pkgs[pick]


def parse_config(text):
    out = {}
    for line in text.splitlines():
        key, eq, value = line.partition("=")
        if eq:
            out[key.strip()] = value.strip().strip('"')
    return out


def ra_folders(cfg):
    for key, label in NOT_SUPPORTED:
        if cfg.get(key) == "true":
            ui.fail(f"RetroArch's \"{label}\" ({key}) is on: turn it off in RetroArch's settings", 2)

    def folder(key, default):
        value = cfg.get(key, "")
        return default if value in ("", "default") else value.rstrip("/")
    return Folders(folder("savefile_directory", DEFAULT_SAVES), folder("savestate_directory", DEFAULT_STATES),
                   cfg.get("sort_savefiles_enable") == "true", cfg.get("sort_savestates_enable") == "true")


def read_folders(serial, pkg):
    path = f"/storage/emulated/0/Android/data/{pkg}/files/retroarch.cfg"
    try:
        text = adb.shell(serial, "cat", path)
    except adb.AdbError as e:
        ui.fail(f"Can't read RetroArch's settings at {path}: {e}", 2)
    return ra_folders(parse_config(text))


def running(serial, pkg):
    return adb.shell_ok(serial, "pidof", pkg)


def wait_closed(serial, pkg):
    """Wait while the app (RetroArch, or an emulator of EMULATORS by its package) is open on the device."""
    name = next((m.NAME for m in EMULATORS.values() if m.PACKAGE == pkg), "RetroArch")
    while running(serial, pkg):
        if ui.ASSUME_YES or not ui.has_terminal():
            ui.fail(f"{name} is open on {model(serial)}: save in-game, close it, then run again", 1)
        print(f"{name} is open on the device: save in-game, then close {name} on the device.")
        if not ui.confirm("Closed it? (Enter checks again)", default=True):
            print(ui.yellow(f"↩️  Stopped: {name} is still open"))
            report.skipped(f"stopped while {name} was open")
            raise SystemExit(0)


def wait_for(what, check):
    """Wait for the user to do `what` on the device while check() is false: Enter checks again, `s` skips. True once
    check() holds; False when skipped, or at once with --yes or without a terminal (the caller then skips that step)."""
    while not check():
        if ui.ASSUME_YES or not ui.has_terminal():
            return False
        print(f"📱 On the device: {what}")
        if ui.ask("Enter checks again, s skips this step: ").strip().lower() == "s":
            return False
    return True


def reconnect():
    """Connect the wireless devices adb sees on the network that aren't connected yet."""
    try:
        serials = [d.serial for d in adb.devices()]
        for name, kind, addr in adb.mdns_services():
            if kind == "_adb-tls-connect._tcp" and not any(s.startswith(name) for s in serials):
                adb.connect(addr)
    except adb.AdbError:
        pass


def setup_device():
    print("On the Android device:")
    print("  1. Settings → About → tap Build number 7 times")
    print("  2. Developer options → turn Wireless debugging on (same Wi-Fi as this computer)")
    print("  3. Wireless debugging → Pair device with pairing code")
    ui.ask("Press Enter once the pairing code is on screen: ")
    addr = ""
    try:
        for _ in range(30):
            addr = next((a for _, kind, a in adb.mdns_services() if kind == "_adb-tls-pairing._tcp"), "")
            if addr:
                break
            time.sleep(1)
    except adb.AdbError:
        pass
    try:
        addr = addr or ui.ask("Pairing IP:port shown on the device: ").strip()
        code = ui.ask("6-digit pairing code: ").strip() if addr else ""
        if not code:
            return
        before = {d.serial for d in adb.devices() if d.state == "device"}
        adb.pair(addr, code)
        reconnect()
        for _ in range(10):
            if any(d.state == "device" and d.serial not in before for d in adb.devices()):
                return
            time.sleep(1)
        addr = ui.ask("IP:port under Wireless debugging (not the pairing one): ").strip()
        if addr and not adb.connect(addr):
            ui.warn(f"Couldn't connect to {addr}")
    except adb.AdbError as e:
        print(ui.yellow(f"⚠️  {e}"))


def holder(cards, volume):
    return next((name for name, c in cards.items() if is_android(c) and c.get("android_volume") == volume), None)


def pick_device(cards, roms_dir):
    """A connected device, picked from the list; Esc exits and the last row pairs a new one."""
    while True:
        devs = adb.devices()
        for d in devs:
            if d.state != "device":
                hint = "offline — reconnect Wireless debugging" if d.state == "offline" else \
                    "unauthorized — accept the prompt on the device"
                print(ui.dim(f"  {d.serial}: {hint}"))
        ready = [d for d in devs if d.state == "device"]
        labels = []
        for d in ready:
            card = next((holder(cards, v) for v in card_volumes(d.serial, roms_dir) if holder(cards, v)), None)
            labels.append(f"{d.model or 'Android'}  ({d.serial})  {card or 'new card'}")
        pick = picker.filter_list("📱 Which device?", labels + ["➕ Set up a new device"],
                                  hint="Wireless debugging must be on")
        if pick is None:
            raise SystemExit(0)
        if pick < len(ready):
            return ready[pick]
        setup_device()


def resolve(card, cards, roms_dir="ROMs", dry_run=False):
    """The device, its SD card's volume and the card name for a saves command; the volume is remembered."""
    adb.require()
    reconnect()
    volume = (cards.get(card) or {}).get("android_volume") if card else None
    if volume:
        for d in adb.devices():
            if d.state == "device" and volume in card_volumes(d.serial, roms_dir):
                return Target(d.serial, d.model, volume, card)
    dev = pick_device(cards, roms_dir)
    model = dev.model or "Android"
    vols = card_volumes(dev.serial, roms_dir)
    if not vols:
        ui.fail(f"No SD card with {roms_dir}/ in {model}", 2)
    if len(vols) == 1:
        vol = vols[0]
    else:
        vol = next((v for v in vols if card and holder(cards, v) == card), None) or \
            next((v for v in vols if holder(cards, v)), None)
        if not vol:
            pick = picker.filter_list("💾 Which SD card?", vols)
            if pick is None:
                raise SystemExit(0)
            vol = vols[pick]
    owner = holder(cards, vol)
    if card and owner and owner != card:
        ui.fail(f"{model}'s SD card is {owner}, not {card}", 2)
    name = owner or card
    if not name:
        names = store.load_catalog()["devices"]
        android = {n: c for n, c in cards.items() if is_android(c)}
        if not android:
            ui.fail("No Android cards: make one with sync-roms cards new", 2)
        label = {d["id"]: d["name"] for d in names}
        opts = sorted(android, key=lambda n: label.get(android[n].get("device")) != model)
        pick = picker.filter_list("🃏 Which card is this?", opts)
        if pick is None:
            raise SystemExit(0)
        name = opts[pick]
    if not dry_run:
        saved = store.load_cards()
        if name in saved and saved[name].get("android_volume") != vol:
            for c in saved.values():
                if c.get("android_volume") == vol:
                    c.pop("android_volume")
            saved[name]["android_volume"] = vol
            store.write_cards(saved)
    for n, c in cards.items():
        if n != name and c.get("android_volume") == vol:
            c.pop("android_volume")
    if name in cards:
        cards[name]["android_volume"] = vol
    return Target(dev.serial, model, vol, name)


class Session:
    """A temp folder shaped like an esde card, holding the device's saves and states, so the saves code runs on it.
    emulators: {emulator id: local copy of its root folder} of the set-up emulators (`base/emulators/<id>/`)."""
    def __init__(self, target, pkg, folders, base, layout, emulators=None):
        self.target, self.pkg, self.folders, self.base, self.layout = target, pkg, folders, base, layout
        self.retroarch_dir = os.path.join(base, "RetroArch")
        self.emulators = dict(emulators or {})

    def _owner(self, local):
        """(package, remote root, local root) of the folder holding local."""
        roots = [(self.pkg, getattr(self.folders, kind), os.path.join(self.retroarch_dir, kind))
                 for kind in ("saves", "states")]
        roots += [(EMULATORS[i].PACKAGE, EMULATORS[i].root(self.target.volume), root) for i, root in self.emulators.items()]
        for found in roots:
            if local == found[2] or local.startswith(found[2] + os.sep):
                return found
        raise ValueError(f"{local} isn't a saves or states path")

    def remote(self, local):
        _, remote, root = self._owner(local)
        return remote + local[len(root):].replace(os.sep, "/")

    def packages(self, paths):
        """The packages whose folders hold the paths."""
        return {self._owner(p)[0] for p in paths}

    def push(self, paths):
        """Copy the files to the device; (remote path, error) of those that failed."""
        failed = []
        for path in paths:
            remote = self.remote(path)
            try:
                adb.shell(self.target.serial, "mkdir", "-p", posixpath.dirname(remote))
                adb.push(self.target.serial, path, remote)
            except adb.AdbError as e:
                failed.append((remote, str(e)))
        return failed

    def close(self):
        shutil.rmtree(self.base, ignore_errors=True)


def open_session(target, layout, layout_name, systems):
    serial = target.serial
    listing = packages(serial)
    installed = {line[8:].strip() for line in listing.splitlines() if line.startswith("package:")}
    pkg = retroarch_package(serial, listing=listing)
    folders = read_folders(serial, pkg)
    wait_closed(serial, pkg)
    base = tempfile.mkdtemp(prefix="sync-roms-android-")
    try:
        layout = copy.deepcopy(layout)
        ra = layout["retroarch"]
        ra["dir"] = "RetroArch"
        ra["saves"] = "saves/{core}" if folders.sort_saves else "saves"
        ra["states"] = "states/{core}" if folders.sort_states else "states"
        roms = f"/storage/{target.volume}/{layout['roms_dir']}"
        wanted = sorted({s["folders"].get(layout_name) for s in systems} - {None})
        script = 'r=$1; shift; for f; do [ -d "$r/$f" ] && find "$r/$f" -type f; done; true'
        for line in adb.shell(serial, "sh", "-c", script, "_", roms, *wanted).splitlines():
            if line.startswith(roms + "/"):
                path = os.path.join(base, layout["roms_dir"], *line[len(roms) + 1:].split("/"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, "w").close()
        for kind in ("saves", "states"):
            dest = os.path.join(base, "RetroArch", kind)
            remote = getattr(folders, kind)
            if adb.is_dir(serial, remote):
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                tmp = dest + ".pull"
                adb.pull(serial, remote, tmp)
                os.rename(tmp, dest)
            else:
                os.makedirs(dest)
        emulators = _pull_emulators(serial, target.volume, installed, base)
    except BaseException:
        shutil.rmtree(base, ignore_errors=True)
        raise
    names = "".join(f", {EMULATORS[i].NAME}" for i in emulators)
    print(f"📱 {target.card} on {target.model} (RetroArch {pkg}{names})")
    return Session(target, pkg, folders, base, layout, emulators)


def _pull_emulators(serial, volume, installed, base):
    """{emulator id: local root} of the installed emulators whose root folder is on the device, each root's PULL
    sub-paths that exist copied into `base/emulators/<id>/`."""
    out = {}
    for eid, mod in EMULATORS.items():
        root = mod.root(volume)
        if mod.PACKAGE not in installed or not adb.is_dir(serial, root):
            continue
        wait_closed(serial, mod.PACKAGE)  # never read a folder the emulator is writing
        local = os.path.join(base, "emulators", eid)
        for sub in mod.PULL:
            remote = f"{root}/{sub}" if sub else root
            if sub and not (adb.is_dir(serial, remote) or adb.is_file(serial, remote)):
                continue
            dest = os.path.join(local, *sub.split("/")) if sub else local
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            adb.pull(serial, remote, dest)
        os.makedirs(local, exist_ok=True)
        out[eid] = local
    return out
