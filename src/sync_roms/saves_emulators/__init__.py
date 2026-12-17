"""Standalone Android emulators whose saves `saves stash/apply` handle. Each module has `ID`, `NAME`, `PACKAGE`,
`SYSTEMS`, `root(volume)` (the emulator's folder on the device), `PULL` (sub-paths of it to pull, `""` = all),
`scan(local_root)` (a pulled copy: a `Found` per game) and `place(rel, found_ids, local_root)` (where a stashed relative
path goes on the target)."""
from dataclasses import dataclass, field

from . import armsx2, azahar, dolphin, duckstation, m64plus, ppsspp, watermelonds


@dataclass
class Found:
    """One game's files in an emulator's folder. `systems` are candidates (the first is the fallback), `ids` the game's
    ids as the emulator stores them (upper case, no spaces or dashes), `stem` a ROM name the files are named after,
    `files` are `(rel, kind)` with rel `/`-separated and relative to the module's `root(volume)` and kind `save` or `state`."""
    emulator: str
    systems: tuple
    ids: tuple = ()
    title: str | None = None
    stem: str | None = None
    files: list = field(default_factory=list)


EMULATORS = {m.ID: m for m in (dolphin, ppsspp, armsx2, azahar, watermelonds, duckstation, m64plus)}
