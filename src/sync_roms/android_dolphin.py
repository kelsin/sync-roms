"""Dolphin's controller binds on Android handhelds (data/dolphin-controls.json): the Wii Remote profiles in `Config/Profiles/Wiimote/`, and Wii Remote 1 and GameCube controller 1 while unbound. Planning only: no adb here."""
from . import applied, store

CONFIG = "/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config"
WIIMOTE, GCPAD = CONFIG + "/WiimoteNew.ini", CONFIG + "/GCPadNew.ini"
PROFILES = CONFIG + "/Profiles/Wiimote"
WHERE = "Dolphin controls"
BINDS = "sync-roms binds"


def vendor(device_id):
    """The data's vendor whose prefix the device id starts with, or None."""
    if not device_id:
        return None
    for v in store.repo_json("dolphin-controls")["vendors"]:
        if device_id.startswith(v["prefix"]):
            return v
    return None


def profile_path(name):
    return f"{PROFILES}/{name}.ini"


def profile_text(values):
    """The profile file: a `[Profile]` header, then `Key = value` lines."""
    return "[Profile]\n" + "".join(f"{k} = {v}\n" for k, v in values.items())


def replace_section(text, section, values):
    """text with the section's body replaced whole by `Key = value` lines: line ends and the blank lines before the next section are kept, a missing section goes at the end of the file."""
    from . import android_emulators as em  # imports this module back
    lines = text.splitlines(keepends=True)
    span = em._section(lines, section)
    if span is None:
        return em.ini_set(text, section, values)
    start, end = span
    eol = em._eol(text)
    if start == len(lines) and not em._split(lines[-1])[1]:  # the header is the last line with no line end
        lines[-1] += eol
    keep = end
    while keep > start and not em._split(lines[keep - 1])[0].strip():
        keep -= 1
    lines[start:keep] = [f"{k} = {v}{eol}" for k, v in values.items()]
    return "".join(lines)


def remotes(device_id):
    """The remote paths `plan` needs."""
    v = vendor(device_id)
    return [] if v is None else [WIIMOTE, GCPAD] + [profile_path(n) for n in v["profiles"]]


def _unbound(text, section):
    from . import android_emulators as em
    return em.ini_get(text or "", section, "Buttons/A") is None


def plan(device_id, texts):
    """(entries, writes): `texts` maps each of `remotes` to its text or None when missing; writes is {remote path: new text} for what needs writing."""
    v = vendor(device_id)
    if v is None:
        return [], {}
    entries, writes = [], {}
    for name, values in v["profiles"].items():
        remote, new = profile_path(name), profile_text(values)
        old = texts.get(remote)
        entries.append(applied.Entry(WHERE, f"profile {name}", None if old is None else (BINDS if old == new else "other binds"), BINDS, False))
        if old != new:
            writes[remote] = new
    for remote, section, label, values, shown in (
            (WIIMOTE, "Wiimote1", "Wii Remote 1", v["profiles"][v["wiimote"]], v["wiimote"]),
            (GCPAD, "GCPad1", "GameCube controller 1", v["gcpad"], BINDS)):
        text = texts.get(remote)
        if _unbound(text, section):
            entries.append(applied.Entry(WHERE, label, "unbound", shown, False))
            writes[remote] = replace_section(text or "", section, values)
    return entries, writes
