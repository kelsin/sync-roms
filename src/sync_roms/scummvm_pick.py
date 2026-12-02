"""eXoScummVM zips: eXo's id index (`scummvm.txt`) and the version folder to unpack.

A zip holds `<Stem>/<Version>/<game files>`; a version folder may be a `menu.txt` menu of further folders.
"""

import re

ORDER = ("DOS CD", "Windows CD", "Windows DVD", "CD Windows", "DOS VGA", "DOS Enhanced", "DOS", "DOS EGA",
         "DOS CGA", "DOS Floppy", "Windows", "Macintosh CD", "Mac CD", "Macintosh", "Mac", "FM Towns CD",
         "FM Towns", "FM-Towns", "Amiga", "Atari ST")
FOREIGN = {"german", "french", "spanish", "italian", "japanese", "russian", "polish", "czech", "hungarian",
           "portuguese", "dutch", "korean", "chinese", "swedish", "norwegian", "danish", "finnish", "hebrew",
           "greek", "turkish", "catalan"}
# eXo's launcher files in a version folder; never unpacked
SIDE_FILES = frozenset({"platform.txt", "sound.txt", "audio.txt", "video.txt", "menu.txt", "note.txt",
                        "subtitle.txt", "mt32_audio.txt", "sb_audio.txt"})
OTHER_LANGUAGES = "Other Languages"


def parse_index(text: str) -> list[tuple[str, str]]:
    """`(name, id)` per `name;id;exe` line of eXo's scummvm.txt, in file order."""
    out = []
    for line in text.splitlines():
        parts = line.strip().split(";")
        if len(parts) >= 3 and parts[0] and parts[1]:
            out.append((parts[0], parts[1]))
    return out


def exo_id(index, folder_name: str, stem: str) -> str | None:
    """The id of the first line starting with the folder name, else with the zip stem (eXo's `findstr /b`)."""
    for prefix in (folder_name, stem):
        for name, game_id in index:
            if name.startswith(prefix):
                return game_id
    return None


def _rank(path: str) -> tuple:
    name = path.rsplit("/", 1)[-1]
    m = re.search(r"\(([^()]*)\)\s*$", name)
    label = (m.group(1) if m else name).lower()
    foreign = any(w in FOREIGN for w in re.findall(r"[a-z]+", label))
    rank = next((i for i, e in enumerate(ORDER) if label == e.lower() or label.endswith(" " + e.lower())), len(ORDER))
    return (foreign, rank, name)


def pick_version(folders: dict[str, set[str]]) -> str | None:
    """The folder path (under the zip's top folder) to unpack, following `menu.txt` folders into their sub-folders."""

    def choose(parent: str) -> str | None:
        found = []
        for path, files in folders.items():
            if path.rpartition("/")[0] != parent or path.rsplit("/", 1)[-1] == OTHER_LANGUAGES:
                continue
            if any(f.lower() == "menu.txt" for f in files):
                path = choose(path)
            elif not any(fs and (p == path or p.startswith(path + "/")) for p, fs in folders.items()):
                continue  # no game files in it or below it
            if path is not None:
                found.append(path)
        return min(found, key=_rank) if found else None

    return choose("")


def version_entries(names: list[str], version: str) -> list[str]:
    """The zip members under `<top>/<version>/` that are files, side files left out."""
    out = []
    for name in names:
        rest = name.partition("/")[2]
        if name.endswith("/") or not rest.startswith(version + "/"):
            continue
        if name.rsplit("/", 1)[-1].lower() not in SIDE_FILES:
            out.append(name)
    return out
