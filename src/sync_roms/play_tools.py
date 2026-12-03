"""Find the emulators `play` launches and say how to install a missing one."""
import os
import shutil
import sys

SYSTEMS = ("dos", "windows3x", "scummvm", "apple2gs", "if", "dreamm")

TOOL_OF = {
    "dos": "dosbox",
    "windows3x": "dosbox",
    "scummvm": "scummvm",
    "apple2gs": "mame",
    "if": "gargoyle",
    "dreamm": "dreamm",
}

# Per tool: PATH names, macOS binaries, Windows binaries under %ProgramFiles%
# (relative), and the install hint for each OS.
TOOLS = {
    "dosbox": {
        "names": ("dosbox",),
        "darwin": ("/Applications/DOSBox Staging.app/Contents/MacOS/dosbox",),
        "win32": (r"DOSBox Staging\dosbox.exe",),  # unverified on Windows
        "hint_darwin": "brew install --cask dosbox-staging",
        "hint_win32": "winget install DOSBoxStaging.DOSBoxStaging",
    },
    "scummvm": {
        "names": ("scummvm",),
        "darwin": ("/Applications/ScummVM.app/Contents/MacOS/scummvm",),
        "win32": (r"ScummVM\scummvm.exe",),  # unverified on Windows
        "hint_darwin": "brew install --cask scummvm-app",
        "hint_win32": "winget install ScummVM.ScummVM",
    },
    "mame": {
        "names": ("mame",),
        "darwin": ("/opt/homebrew/bin/mame",),
        "win32": (r"MAME\mame.exe",),  # unverified on Windows
        "hint_darwin": "brew install mame",
        "hint_win32": "winget install MAMEdev.MAME (the package doesn't add MAME to PATH)",
    },
    "gargoyle": {
        "names": ("gargoyle",),
        "darwin": ("/Applications/Gargoyle.app/Contents/MacOS/Gargoyle",),
        "win32": (r"Gargoyle\gargoyle.exe",),  # unverified on Windows
        "hint_darwin": "brew install --cask gargoyle",
        "hint_win32": "download https://github.com/garglk/garglk/releases",
    },
    "dreamm": {
        "names": ("dreamm",),
        "darwin": ("~/Applications/dreamm.app/Contents/MacOS/dreamm",
                   "/Applications/dreamm.app/Contents/MacOS/dreamm"),
        "win32": (r"DREAMM\dreamm.exe",),  # unverified on Windows
        "hint_darwin": "download the DMG from https://dreamm.aarongiles.com/",
        "hint_win32": "download https://dreamm.aarongiles.com/",
    },
}


def find(tool, platform=None):
    platform = platform or sys.platform
    info = TOOLS[tool]
    for name in info["names"]:
        found = shutil.which(name)
        if found:
            return found
    if platform == "darwin":
        paths = [os.path.expanduser(p) for p in info["darwin"]]
    elif platform == "win32":
        base = os.environ.get("ProgramFiles", r"C:\Program Files")
        paths = [os.path.join(base, p) for p in info["win32"]]
    else:
        paths = []
    for path in paths:
        if os.path.isfile(path):
            return path
    return None


def hint(tool, platform=None):
    platform = platform or sys.platform
    return TOOLS[tool]["hint_win32" if platform == "win32" else "hint_darwin"]


def check_command(args):
    missing = False
    for tool in dict.fromkeys(TOOL_OF[s] for s in SYSTEMS):
        path = find(tool)
        if path:
            print(f"{tool}: ok {path}")
        else:
            missing = True
            print(f"{tool}: missing, {hint(tool)}")
    return 1 if missing else 0
