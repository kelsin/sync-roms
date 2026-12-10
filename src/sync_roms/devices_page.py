"""The public devices page: every device sync-roms knows, its screens, firmwares, flags and recommended systems, and its writer."""
import os
import shutil

from . import collections_page, store

TEMPLATE_DIR = os.path.join(store.REPO_DATA, "devices-page")


def _flags(d):
    """Short labels for what sets a device apart, from its devices.json fields."""
    flags = []
    if d.get("network") is False:
        flags.append("No WiFi")
    if d.get("play_store") is False:
        flags.append("No Play Store")
    if d.get("syncthing") is False:
        flags.append("Syncthing off")
    if d.get("portmaster"):
        flags.append("PortMaster")
    if d.get("wifi_band"):
        flags.append(f"WiFi {d['wifi_band']} GHz only")
    if d.get("screen2"):
        flags.append("Dual screen")
    return flags


def page_data():
    """The page's data: repo defaults only (never the personal overlay), no storage."""
    systems = store.repo_json("systems")
    names = {s["bucket"]: store.short_name(s) for s in systems}
    layouts = store.repo_json("layouts")
    tiers = {t["id"]: t for t in store.repo_json("device-systems")["tiers"]}
    assigned = store.repo_json("device-systems")["devices"]
    defaults = store.device_defaults(systems)
    devices = []
    for d in store.repo_json("devices"):
        picked = store.recommended_systems(d, systems)  # no "systems" key: the repo defaults
        entry = defaults.get(d["id"], {"systems": [], "note": ""})
        out = {"id": d["id"], "name": d["name"], "soc": d.get("soc", ""), "screen": d.get("screen", ""),
               "resolution": d.get("resolution", ""), "firmwares": d.get("firmwares", []),
               "flags": _flags(d), "tier": assigned.get(d["id"], {}).get("tier", ""),
               "note": entry["note"],
               "systems": [{"id": sid, "name": names[sid], "match": sid in picked} for sid in entry["systems"]]}
        if d.get("screen2"):
            out["screen2"] = d["screen2"]
            out["resolution2"] = d.get("resolution2", "")
        devices.append(out)
    return {"devices": devices, "layouts": {k: v["label"] for k, v in layouts.items()},
            "tiers": [{"id": t, "label": t.upper() if len(t) <= 3 else t.replace("-", " ").title()} for t in tiers]}


def write(out_dir):
    """Build the page in out_dir, emptied first: index.html (page.html with its data), page.css and page.js."""
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir)
    files = {}
    for name in ("page.html", "page.css", "page.js"):
        with open(os.path.join(TEMPLATE_DIR, name), encoding="utf-8") as f:
            files[name] = f.read()
    store.write_text(os.path.join(out_dir, "index.html"), collections_page.fill(files["page.html"], page_data()))
    for name in ("page.css", "page.js"):
        store.write_text(os.path.join(out_dir, name), files[name])
