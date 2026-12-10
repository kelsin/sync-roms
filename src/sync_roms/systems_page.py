"""The public systems page: every system sync-roms knows, its ROM folders, BIOS and the devices that recommend it, and its writer."""
import os
import shutil

from . import collections_page, store

TEMPLATE_DIR = os.path.join(store.REPO_DATA, "systems-page")


def page_data():
    """The page's data: repo defaults only (never the personal overlay), no storage."""
    systems = store.repo_json("systems")
    layouts = store.repo_json("layouts")
    defaults = store.device_defaults(systems)
    recommended = {}
    for d in store.repo_json("devices"):
        for sid in defaults.get(d["id"], {}).get("systems", []):
            recommended.setdefault(sid, []).append({"id": d["id"], "name": d["name"]})
    out = []
    for s in systems:
        bios = s.get("bios", {})
        entry = {"id": s["bucket"], "name": s["name"], "short": store.short_name(s), "company": s.get("company", ""),
                 "media": s.get("media", ""), "generation": s.get("generation"), "kind": s.get("kind", ""),
                 "portable": bool(s.get("portable")), "ratio": s.get("ratio", ""),
                 "folders": {k: s.get("folders", {}).get(k) for k in layouts},
                 "bios": {"files": bios.get("files", []), "rom_files": bios.get("rom_files", []),
                          "cores": bios.get("libretro_cores", []), "note": bios.get("note", "")},
                 "screenscraper": s.get("screenscraper"), "chd": (s.get("chd") or {}).get("mode", ""),
                 "devices": recommended.get(s["bucket"], [])}
        out.append(entry)
    return {"systems": out, "layouts": {k: v["label"] for k, v in layouts.items()}}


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
