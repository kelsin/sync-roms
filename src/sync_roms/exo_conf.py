"""Convert an eXoDOS game's DOSBox config into a DOSBox Pure `.conf`."""

import re
from typing import NamedTuple


class Result(NamedTuple):
    text: str | None
    kind: str  # "clean", "subst", "approximate" or "skipped"
    reason: str | None


# Kept sections: None keeps every setting, a set keeps only those keys.
KEPT = {
    "dosbox": {"machine", "memsize"},
    "cpu": {"core", "cputype", "cycles"},
    "sblaster": None,
    "gus": None,
    "speaker": None,
    "midi": {"mididevice"},
    "joystick": None,
    "dos": None,
    "voodoo": None,
    "composite": None,
}

MOUNT = re.compile(r'^mount\s+(\w)\s+(?:"([^"]*)"|(\S+))', re.I)
IMGMOUNT = re.compile(r"^imgmount\s", re.I)
TOKEN = re.compile(r'"[^"]*"|\S+')


def _skip(line):
    return Result(None, "skipped", line)


def _is_exodos(path, prefix):
    return (path.lower().rstrip("\\") + "\\").startswith(prefix)


def _split(path, short, prefix):
    """Split a `.\\<pack>\\...` path into (folder, rest), or None when it is another game's."""
    rest = path[len(prefix):].strip("\\")
    if not rest:
        return "", ""
    head, _, sub = rest.partition("\\")
    if head.lower() != short.lower():
        return None
    return head, sub


def _mount_path(m):
    return (m.group(2) if m.group(2) is not None else m.group(3)).strip()


def _convert_autoexec(short, lines, prefix):
    out, kind, cd, c_done = [], "clean", None, False
    for line in lines:
        if not line.strip():
            continue
        low = line.lower()
        if "..\\" in low or ".\\util\\" in low:
            return _skip(line)
        bare = line.lstrip("@").strip()
        m = MOUNT.match(bare)
        if m:
            drive = m.group(1).lower()
            path = _mount_path(m)
            split = _split(path, short, prefix) if _is_exodos(path, prefix) else None
            if split is None:
                return _skip(line)
            folder, sub = split
            if drive == "c":
                if folder:
                    cd = f"cd \\{short}\\{sub}" if sub else f"cd \\{short}"
                    if sub:
                        kind = "approximate"
                continue
            if not folder:
                return _skip(line)
            out.append(f"subst {drive}: C:\\{short}\\{sub}" if sub else f"subst {drive}: C:\\{short}")
            if kind == "clean":
                kind = "subst"
            continue
        if re.match(r"mount\s", bare, re.I):
            return _skip(line)
        if IMGMOUNT.match(bare):
            parts = []
            for tok in TOKEN.findall(line):
                raw = tok.strip('"')
                if _is_exodos(raw, prefix):
                    split = _split(raw, short, prefix)
                    if split is None or not split[0]:
                        return _skip(line)
                    tok = f'"C:\\{short}\\{split[1]}"' if split[1] else f'"C:\\{short}"'
                elif raw.startswith(".\\"):
                    tok = f'"C:\\{short}\\{raw[2:]}"'
                parts.append(tok)
            out.append(" ".join(parts))
            continue
        out.append(line)
        if cd and not c_done and bare.lower() == "c:":
            c_done = True
            out.append(cd)
    return out, kind


def convert(short, source, pack="eXoDOS"):
    prefix = ".\\" + pack.lower() + "\\"
    sections, name = [], None
    for line in source.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            name = s[1:-1].strip().lower()
            sections.append([s, name, []])
        elif name is not None:
            sections[-1][2].append(line.strip() if name != "autoexec" else line.rstrip())
    out, kind = [], "clean"
    for header, name, lines in sections:
        if name == "autoexec":
            res = _convert_autoexec(short, lines, prefix)
            if isinstance(res, Result):
                return res
            body, k = res
            if k == "approximate" or (k == "subst" and kind == "clean"):
                kind = k
        elif name in KEPT:
            keys = KEPT[name]
            body = []
            for text in lines:
                if not text or text.startswith("#") or ".\\" in text:
                    continue
                if keys is not None and text.split("=", 1)[0].strip().lower() not in keys:
                    continue
                body.append(text)
            if not body:
                continue
        else:
            continue
        out.append(header)
        out.extend(body)
    return Result("".join(text + "\r\n" for text in out), kind, None)
