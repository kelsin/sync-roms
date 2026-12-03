"""Windows removable volumes (SD cards, USB sticks) through PowerShell."""
import json
import os
import subprocess
import time

from . import flash

DISKS = ("$ErrorActionPreference='SilentlyContinue'; Get-Disk | Where-Object { $_.BusType -in 'USB','SD','MMC' -and -not $_.IsSystem -and -not $_.IsBoot } | "
         "ForEach-Object { $d=$_; [pscustomobject]@{Number=$d.Number;Size=$d.Size;Name=$d.FriendlyName;"
         "Volumes=@(Get-Partition -DiskNumber $d.Number | Where-Object { $_.DriveLetter -match '^[A-Za-z]$' } | ForEach-Object { "
         "$v=Get-Volume -DriveLetter $_.DriveLetter; [pscustomobject]@{Letter=[string]$_.DriveLetter;"
         "Label=$v.FileSystemLabel} })} } | ConvertTo-Json -Depth 4 -Compress")


def _quote(text):
    return text.replace("'", "''")


def _powershell(script):
    command = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
               "[Console]::OutputEncoding=[Text.UTF8Encoding]::new();" + script]
    try:
        r = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=30)
        if r.returncode != 0:
            return None
        return json.loads(r.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _is_letter(value):
    return isinstance(value, str) and len(value) == 1 and value.isalpha()


def _disks():
    """Removable physical disks with at least one lettered volume."""
    disks = []
    for disk in _as_list(_powershell(DISKS)):
        vols = [v for v in _as_list(disk.get("Volumes")) if _is_letter(v.get("Letter"))]
        if vols:
            disks.append({**disk, "Volumes": vols})
    return disks


def drive_of(path):
    """The upper-case drive letter of a path like E:\\x, else None."""
    return path[0].upper() if len(path) > 1 and path[1] == ":" and path[0].isalpha() else None


def label(letter):
    """The volume label of drive LETTER, None when it has none or can't be read."""
    value = _powershell(f"Get-Volume -DriveLetter '{_quote(letter)}' | Select-Object -ExpandProperty FileSystemLabel | ConvertTo-Json -Compress")
    return value if isinstance(value, str) and value else None


def volumes(exclude_drives=()):
    excluded = {d.rstrip(":\\").upper() for d in exclude_drives}
    result = []
    for disk in _disks():
        vols = disk["Volumes"]
        if any(v["Letter"].upper() in excluded for v in vols):
            continue
        result.append(flash.Disk(f"Disk{disk['Number']}", disk.get("Size"), disk.get("Name") or "",
                                 tuple(v.get("Label") or "" for v in vols),
                                 tuple(f"{v['Letter'].upper()}:\\" for v in vols)))
    return result


def folder_for_label(label):
    wanted = label.casefold()
    return [f"{v['Letter'].upper()}:\\" for disk in _disks() for v in disk["Volumes"]
            if (v.get("Label") or "").casefold() == wanted]


def is_removable(path):
    letter = drive_of(path)
    if letter is None:
        return False
    return any(v["Letter"].upper() == letter for disk in _disks() for v in disk["Volumes"])


def eject(path):
    letter = drive_of(path)
    if letter is None:
        return False
    letters = [letter]
    for disk in _disks():
        mine = [v["Letter"].upper() for v in disk["Volumes"]]
        if letter in mine:
            letters = [letter] + [x for x in mine if x != letter]
    _powershell(f"Write-VolumeCache -DriveLetter '{_quote(letter)}'")
    for one in letters:
        _powershell("(New-Object -ComObject Shell.Application).Namespace(17)"
                    f".ParseName('{_quote(one)}:').InvokeVerb('Eject')")
    deadline = time.monotonic() + 5
    while True:
        if not any(os.path.exists(f"{one}:\\") for one in letters):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.2)
