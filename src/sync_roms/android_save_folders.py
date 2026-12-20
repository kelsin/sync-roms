"""Prepares the save folders of PPSSPP, Azahar and WatermelonDS on a device over adb, for Syncthing to share."""
from . import adb, android_ps2, applied, report, spruce_syncthing, ui

# (name, packages, systems (any the device plays), `syncthing.json` folder keys)
EMULATORS = (("PPSSPP", ("org.ppsspp.ppssppgold", "org.ppsspp.ppsspp"), ("psp",), ("psp-saves", "psp-states")),
             ("Azahar", ("org.azahar_emu.azahar",), ("3ds", "n3ds"), ("3ds-saves", "3ds-states")),
             ("WatermelonDS", ("me.magnum.melondualds",), ("nds",), ("nds",)))
WHAT = "PSP, 3DS and NDS saves"


def path(volume, key):
    """The folder `key` names (`syncthing.json`'s android folders) on the volume."""
    return f"/storage/{volume}/{spruce_syncthing.data()['android']['folders'][key]['path']}"


def apply(serial, target, dry_run, failed):
    """Make the save folders of the installed emulators the device plays; `{key: device path}` of those to share.

    Trouble is warned about, adb errors counted in `failed`."""
    srv = spruce_syncthing.enabled(target.card) and spruce_syncthing.server()
    if not srv:
        return {}
    wanted = [(name, packages, [k for k in keys if srv.get(k)])
              for name, packages, systems, keys in EMULATORS
              if any(android_ps2.plays(target.card, s) for s in systems)]
    wanted = [w for w in wanted if w[2]]
    if not wanted:
        return {}
    try:
        installed = set(adb.shell(serial, "pm", "list", "packages").split())
        shared, entries = {}, []
        for name, packages, keys in wanted:
            if not any(f"package:{p}" in installed for p in packages):
                text = f"{name} isn't installed: {' and '.join(keys)} aren't shared"
                print(ui.dim(text))
                report.skipped(text)
                continue
            for key in keys:
                where = path(target.volume, key)
                exists = adb.is_dir(serial, where)
                entries.append(applied.Entry(name, f"folder {key}", where if exists else None, where, False))
                if not exists and not dry_run:
                    adb.shell(serial, "mkdir", "-p", where)
                shared[key] = where
        if entries:
            applied.show(entries, dry_run)
        return shared
    except (adb.AdbError, OSError, ValueError) as e:
        ui.warn(f"{WHAT}: {e}")
        failed.append(WHAT)
        return {}
