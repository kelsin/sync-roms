"""The Mac's ScummVM, asked which game a folder holds (`scummvm --detect`)."""

import os
import re
import shutil
import subprocess

APP = "/Applications/ScummVM.app/Contents/MacOS/scummvm"
TIMEOUT = 120
_LINE = re.compile(r"^([A-Za-z0-9_-]+:\S+)\s+")


def binary() -> str | None:
    found = shutil.which("scummvm")
    if found:
        return found
    return APP if os.path.exists(APP) else None


def parse(output: str) -> list[str]:
    """The `engine:gameid` of each detected-game line, in order (notice, header and rule lines have none)."""
    return [m.group(1) for line in output.splitlines() if (m := _LINE.match(line))]


def detect(path: str, exe: str) -> list[str]:
    try:
        done = subprocess.run([exe, "--detect", f"--path={path}"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=TIMEOUT)
    except (subprocess.TimeoutExpired, OSError):
        return []
    return parse(done.stdout) if done.returncode == 0 else []


def choose(detected: list[str], exo: str | None) -> tuple[str | None, str]:
    """`(id, how)`: the detected id (the one eXo names when several), else eXo's own id if it has an engine."""
    detected = list(dict.fromkeys(detected))
    if len(detected) == 1:
        return detected[0], "detected"
    if detected:
        want = exo.partition(":")[2] or exo if exo else None
        for found in detected:
            if want and (found.partition(":")[2] == want or found == exo):
                return found, "detected"
        return detected[0], "ambiguous"
    if exo and ":" in exo:
        return exo, "exo"
    return None, "none"
