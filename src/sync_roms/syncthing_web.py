"""`sync-roms syncthing [CARD]`: open a device's Syncthing web UI, `https://<host>.local:8384`, in the browser."""
import webbrowser

from . import adb, android, android_mdns, local_ca, picker, ui

PORT = 8384


def url(host):
    return f"https://{host}.local:{PORT}"


def _open(host):
    link = url(host)
    print(link)
    if not webbrowser.open(link):
        ui.fail("Couldn't open a browser: open the URL above yourself", 1)
    return 0


def _devices():
    """[(host, label)] of the connected Android devices that have a device name (android-mdns publishes it)."""
    adb.require()
    android.reconnect()
    found = []
    for d in adb.devices():
        if d.state != "device":
            hint = "offline — reconnect Wireless debugging" if d.state == "offline" else \
                "unauthorized — accept the prompt on the device"
            print(ui.dim(f"  {d.serial}: {hint}"))
            continue
        model = d.model or "Android"
        try:
            name = adb.shell(d.serial, "settings", "get", "global", "device_name").strip()
        except adb.AdbError as e:
            ui.warn(f"{model} ({d.serial}): {e}")
            continue
        if name in ("", "null"):
            print(ui.dim(f"  {model} ({d.serial}): no device name, run `sync-roms config apply` for its card"))
            continue
        host = android_mdns.host(name)
        found.append((host, f"{host}.local  {model} ({d.serial})"))
    return found


def run(card):
    """Open the card's device's web UI, or (without a card) a connected Android device's, picked when there are several."""
    if card:
        host = local_ca.usable_host(card)
        if not host:
            raise SystemExit(1)
        return _open(host)
    found = _devices()
    if not found:
        ui.fail("No connected Android device with a .local name: turn on Wireless debugging, or pass a card name "
                "(`sync-roms syncthing CARD`, which also works for spruce cards)", 1)
    if len(found) == 1:
        return _open(found[0][0])
    pick = picker.filter_list("🔄 Which device?", [label for _, label in found])
    if pick is None:
        return 0
    return _open(found[pick][0])
