"""Art Book Next artwork for custom collections (Surprise and the ones given art) on ES-DE, Knulli, EmuDeck,
muOS, ROCKNIX and Spruce cards."""
import contextlib
import functools
import json
import unicodedata
import http.client
import os
import shutil
import tarfile
import tempfile
import time
from xml.sax import saxutils
import zlib
from collections import namedtuple

from . import cardfs, downloads, esde_pixel, esde_zelda, frontend, github, rocknix_collections, runtime, s3, store, ui
from .custom_themes.esde import systems as pixel_systems

THEME_DATA = os.path.join(store.REPO_DATA, "themes", "art-book-next")
SURPRISE_ART = "surprise"
DEFAULT_EMOJI = "💖"  # a collection with no art
# The Outline-style artwork a collection can use, by id: art/<id>.png; art.json has the labels the editor shows.
# Logos are drawn from the outlines of the theme's logo font (logo-font.json, from Changa One: see OFL.txt).

# ES-DE on Android keeps downloaded themes off the card, so the card gets its own copy of the theme with the Surprise
# files added, under a folder name of its own (ES-DE prefers a downloaded theme of the same name). The copy comes from
# a GitHub archive of the theme kept in storage, which `sync-roms themes update` refreshes.
ESDE_THEME = "art-book-next-es-de"
ESDE_COPY = "art-book-next-sync-roms"
ESDE_REPO = "anthonycaccese/art-book-next-es-de"
ESDE_ARCHIVE = runtime.ESDE_THEMES_PREFIX + "art-book-next-es-de.tar.gz"
ESDE_COMMIT = runtime.ESDE_THEMES_PREFIX + "art-book-next-es-de.commit"  # the commit the archive was made from
ESDE_MARKER = ".sync-roms-commit"  # the same, in the card's copy
ESDE_OWNED = ".sync-roms-collections"  # the collection folders sync-roms gave art in the card's copy
ESDE_INCLUDE = b"<theme><include>./../theme.xml</include></theme>\n"  # a collection's <folder>/theme.xml
ARCHIVE_ERRORS = (tarfile.TarError, EOFError, zlib.error)  # what a damaged .tar.gz raises

# Knulli's Art Book Next is read-only, but takes artwork and logos from theme-customizations/ on the card for systems
# whose "System Artwork" and "System Logos" options are Custom; those options can be set for one system alone.
KNULLI_DIR = os.path.join("theme-customizations", "art-book-next")
# In Knulli's and ROCKNIX's customizations and muOS's collection catalogue: the collection names sync-roms gave art
CUSTOM_OWNED = ".sync-roms-art"
CUSTOM_FILES = (("artwork", ".png"), ("logos", ".svg"))  # a name's art in the customizations: (folder, extension)


def _write_settings(path, layout_name, values, only_if_unset=()):
    """Set the <string> entries in a frontend settings file; names in only_if_unset are left alone when present."""
    old = cardfs.text(path)
    new = old
    for name, value in values.items():
        if name in only_if_unset and frontend.get_string(new, name):
            continue
        new = frontend.set_string(new, layout_name, name, value)
    cardfs.write_text(path, new)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def art_choices():
    """{art id: label} of the artwork a collection can pick, in the order the editor lists it."""
    with open(os.path.join(THEME_DATA, "art.json"), encoding="utf-8") as f:
        return json.load(f)


@functools.cache
def _emoji():
    """emoji.json, read once per run: it is repo data, and the size recount looks it up once per collection game."""
    with open(os.path.join(THEME_DATA, "emoji.json"), encoding="utf-8") as f:
        return json.load(f)


def art_emoji(art_id, default=DEFAULT_EMOJI):
    """The emoji that stands for a piece of art in the editors: its own, or default when it has no art."""
    return _emoji().get(art_id, default) if art_id else default


def collection_emoji(collection):
    """A collection's art emoji, or DEFAULT_EMOJI. Display only, never stored."""
    return art_emoji(collection.get("art"))


def art_png(art_id, folder="art"):
    """The artwork file for art_id (in art/, or art-box/<size> for Spruce's box pictures), or None when there is
    none."""
    if art_id != SURPRISE_ART and art_id not in art_choices():
        return None
    return os.path.join(THEME_DATA, *folder.split("/"), f"{art_id}.png")


def logo_svg(text):
    """An SVG logo (200x40, white, like the theme's own) spelling text in capitals with the theme's logo font, or None
    when the font can't draw it (the frontend then shows the name as text)."""
    with open(os.path.join(THEME_DATA, "logo-font.json"), encoding="utf-8") as f:
        font = json.load(f)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).upper()
    if not text.strip() or any(c not in font["glyphs"] for c in text):
        return None
    glyphs = [font["glyphs"][c] for c in text]
    width = sum(g["advance"] for g in glyphs) or 1
    scale = min(18.7 / font["cap_height"], 190 / width)  # capitals as tall as the theme's logos, never wider than 190
    # the capitals are centred on the middle line (the theme's own logos run from 11.15 to 29.85)
    paths, x = [], 0
    for g in glyphs:
        if g["path"]:
            paths.append(f'<path transform="translate({x} 0)" d="{g["path"]}"/>')
        x += g["advance"]
    left = (200 - width * scale) / 2
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<svg viewBox="0 0 200 40" xmlns="http://www.w3.org/2000/svg">\n'
            f'  <g fill="#fff" transform="translate({left:.2f} {20 + scale * font["cap_height"] / 2:.2f}) '
            f'scale({scale:.5f} {-scale:.5f})">{"".join(paths)}</g>\n</svg>\n')


def _reserved(layout_name):
    """Lowercase theme names a collection can't take art for: the systems' own, and the theme's built-in collections
    (giving them art would replace the system's)."""
    names = {s["folders"].get(layout_name) or "" for s in store.repo_json("systems")} - {""}
    return {n.lower() for n in names} | {"custom-collections", "now-playing", "completed", "all", "favorites",
                                         "lastplayed", "recent", "2players", "4players", "neverplayed",
                                         "retroachievements", "arcade", "vertical", "lightgun", "wheel", "trackball",
                                         "spinner"}


ZELDA_FOLDER = "Zelda"  # the spruce theme whose folder under Collections/ holds the Zelda-style collection art
ZELDA_ART = os.path.join(os.path.dirname(THEME_DATA), "zelda", "collections")


def card_art_png(art_id, layout_name):
    """The art file for art_id that a card with layout_name gets (Spruce: the box art; else the outline art), or None
    when there is none."""
    return art_png(art_id, "art-box/Imgs" if layout_name == "spruce" else "art")


def usable(layout_name, arts):
    """The {collection name: art png} of arts ({name: art id}) that can be installed, warning about the rest."""
    out, taken = {}, set()
    for name, art_id in sorted(arts.items()):
        png = card_art_png(art_id, layout_name)
        if not png:
            ui.warn(f"{name}: there is no theme art called {art_id!r}; skipped")
        elif layout_name != "spruce" and (name.lower() in _reserved(layout_name) or name.lower().startswith("auto-")):
            ui.warn(f"{name}: a collection named like a system or a built-in collection can't have its own theme art")
        elif name.lower() in taken:  # cards ignore case, and ES-DE themes a collection by its name in lower case
            ui.warn(f"{name}: another collection with this name in other capitals already has theme art; skipped")
        else:
            out[name] = png
            taken.add(name.lower())
    return out


# --- ES-DE ---------------------------------------------------------------------------------------------------------

def _esde_theme(layout_name, base):
    return frontend.get_string(cardfs.text(frontend.settings_path(layout_name, base)), "Theme")


def esde_wanted(layout_name, base):
    """Whether the card's ES-DE uses Art Book Next (the downloaded theme or the card's copy of it), Pixel or Zelda, or
    hasn't picked a theme yet, so a new card has Art Book Next before ES-DE is first set up."""
    theme = _esde_theme(layout_name, base)
    return not theme or theme in (ESDE_THEME, ESDE_COPY, *BUILT)


def _box_art(png):
    """The box art (336x480) of an outline art png."""
    return os.path.join(THEME_DATA, "art-box", "Imgs", os.path.basename(png))


def _zelda_art(png):
    """The Zelda collection art (336x480) of an outline art png, else its box art."""
    path = os.path.join(ZELDA_ART, "Imgs", os.path.basename(png))
    return path if os.path.isfile(path) else _box_art(png)


# An ES-DE theme sync-roms builds (esde_theme.py) that collections get art in: module (dest, shown, OWNED,
# ART_FOLDERS), title (in messages) and art(outline png) -> the picture's path.
Built = namedtuple("Built", "module title art")
BUILT = {esde_pixel.THEME: Built(esde_pixel, "Pixel", _box_art), esde_zelda.THEME: Built(esde_zelda, "Zelda", _zelda_art)}


def _built_stale(theme, dest, keep):
    """The names on the theme's collection list at dest that aren't in keep (lower-case names): their art is removed."""
    return [n for n in _read(os.path.join(dest, theme.module.OWNED)).splitlines()
            if n not in keep and n and frontend.safe_name(n) == n]


def _built_cards():
    """The lower-case names the built themes draw a system picture for (both build every ES-DE system and special
    entry)."""
    return {n.lower() for n in pixel_systems.theme_names()}


def _built_usable(theme, arts):
    """arts without the names the theme draws a system picture for (EmuDeck's folder names aren't all ES-DE's), warning
    about them."""
    cards = _built_cards()
    for name in [n for n in arts if n.lower() in cards]:
        ui.warn(f"{name}: {theme.title} already has art of its own for that name; skipped")
    return {n: png for n, png in arts.items() if n.lower() not in cards}


def install_built(theme, layout_name, base, arts, keep=False):
    """Give each collection in arts ({name: outline art png}) the theme's picture of it in the theme's art folders and
    its theme folder, under the name ES-DE themes it by (lower case), list the names in the theme's own collection list,
    and (unless keep) remove the art of names on the list no longer in arts. ES-DE's Theme is never changed. Returns
    whether anything changed."""
    module = theme.module
    arts = _built_usable(theme, arts)
    dest = module.dest(layout_name, base)
    keep_names = {n.lower() for n in arts}
    owned = _read(os.path.join(dest, module.OWNED)).splitlines()
    changed = False
    if not keep:
        cards = _built_cards()
        for name in _built_stale(theme, dest, keep_names):
            for folder in () if name in cards else module.ART_FOLDERS:  # the build's own picture now
                with contextlib.suppress(FileNotFoundError):
                    os.remove(os.path.join(dest, "systems", folder, f"{name}.png"))
                    changed = True
            with contextlib.suppress(FileNotFoundError):
                os.remove(os.path.join(dest, name, "theme.xml"))
                changed = True
            with contextlib.suppress(OSError):
                os.rmdir(os.path.join(dest, name))  # only when that emptied it
        owned = [n for n in owned if n in keep_names]
    names = sorted(set(n for n in owned if n) | keep_names)
    if names or os.path.exists(os.path.join(dest, module.OWNED)):
        changed |= cardfs.write_bytes(os.path.join(dest, module.OWNED), "".join(f"{n}\n" for n in names).encode())
    for name, png in arts.items():
        with open(theme.art(png), "rb") as f:
            data = f.read()
        for folder in module.ART_FOLDERS:
            changed |= cardfs.write_bytes(os.path.join(dest, "systems", folder, f"{name.lower()}.png"), data)
        # ES-DE shows a custom collection as a system of its own only when the theme has a folder for it
        changed |= cardfs.write_bytes(os.path.join(dest, name.lower(), "theme.xml"), ESDE_INCLUDE)
    if changed:
        cardfs.clear()  # the card changed: later steps list it afresh
    return changed


def _built_targets(layout_name, base):
    """The built themes collections get art in, whatever theme ES-DE uses: those with a copy sync installed (its build
    marker), so picking one on the device shows the art without another sync, and the one ES-DE uses."""
    current = _esde_theme(layout_name, base)
    return [theme for name, theme in BUILT.items()
            if name == current or os.path.exists(os.path.join(theme.module.dest(layout_name, base), theme.module.MARKER))]


def describe_built(theme, layout_name, base, arts, keep=False):
    module = theme.module
    arts = _built_usable(theme, arts)
    where = module.shown(layout_name, base)
    stale = [] if keep else _built_stale(theme, module.dest(layout_name, base), {n.lower() for n in arts})
    if stale:
        print(ui.dim(f"🎨 would remove the art for {', '.join(stale)} from {where}"))
    if arts:
        print(ui.dim(f"🎨 would add art for {', '.join(arts)} to {where}"))


def _esde_dir(layout_name, base):
    return os.path.join(frontend.esde_dir(layout_name, base), "themes", ESDE_COPY)


def _shown(layout_name, base):
    """The theme copy's path from ES-DE's data folder's parent, for messages."""
    return os.path.relpath(_esde_dir(layout_name, base), os.path.dirname(os.path.normpath(frontend.esde_dir(layout_name, base))))


def _card_commit(layout_name, base):
    return _read(os.path.join(_esde_dir(layout_name, base), ESDE_MARKER)).strip()


def _stored_commit():
    """The commit of the theme archive in storage, or None when storage has none."""
    try:
        return s3.get_text(ESDE_COMMIT).strip() or None
    except s3.ERRORS:
        return None


def _sync_written(dest):
    """Paths (relative, with "/") under dest that sync-roms wrote itself and an update keeps: the collection list and,
    for each collection folder in it (and Surprise), the files `_esde_files` gives it."""
    keep = {ESDE_MARKER, ESDE_OWNED}
    for folder in set(_read(os.path.join(dest, ESDE_OWNED)).splitlines()) | {SURPRISE_ART}:
        keep |= _esde_paths(folder)
    return keep


def _esde_paths(folder):
    """The paths in the theme (relative, with "/") of the files that give a collection folder its art."""
    return {f"_inc/systems/artwork-outline/{folder}.png", f"_inc/systems/logos/{folder}.svg",
            f"_inc/systems/_metadata-global/{folder}.xml", f"{folder}/theme.xml"}


def _extract(archive_path, dest, commit):
    """Bring dest to the archive's files, writing only the ones that are missing or differ (each through a temp name and
    a rename), deleting the ones the archive lacks except sync-roms's own, and writing the commit marker last, so a
    stopped sync leaves the old marker and the next one finishes. A collection folder on sync-roms's list that the
    archive has metadata for is the theme's own from then on: it leaves the list."""
    shutil.rmtree(dest + "-disabled", ignore_errors=True)  # from the days the copy was staged there
    wanted = set()
    with tarfile.open(archive_path, mode="r:gz") as archive:
        for member in archive:
            rel = member.name.split("/", 1)[1] if "/" in member.name else ""
            if not member.isfile() or not rel:
                continue
            path = s3.safe_join(dest, rel)
            wanted.add(downloads.name_key(path))
            cardfs.write_bytes(path, archive.extractfile(member).read())
    owned = _read(os.path.join(dest, ESDE_OWNED)).splitlines()
    ours = [n for n in owned
            if downloads.name_key(os.path.join(dest, "_inc", "systems", "_metadata-global", f"{n}.xml")) not in wanted]
    if ours != owned:
        cardfs.write_bytes(os.path.join(dest, ESDE_OWNED), "".join(f"{n}\n" for n in ours).encode())
    kept = {downloads.name_key(os.path.join(dest, *k.split("/"))) for k in _sync_written(dest)}
    for folder, _, names in os.walk(dest, topdown=False):
        for name in names:
            path = os.path.join(folder, name)
            if downloads.name_key(path) not in wanted | kept:  # cards ignore case
                os.remove(path)
        if folder != dest and not os.listdir(folder):
            os.rmdir(folder)
    store.replace_file(os.path.join(dest, ESDE_MARKER), commit + "\n")


def _metadata(name):
    """The theme's metadata for a custom collection (as the theme has for its own custom-collections)."""
    return ("<theme>\n    <variables>\n"
            f"        <systemName>{saxutils.escape(name)}</systemName>\n"
            "        <systemDescription>A custom collection.</systemDescription>\n"
            "        <systemManufacturer>Various</systemManufacturer>\n"
            "        <systemReleaseYear>Various</systemReleaseYear>\n"
            "        <systemReleaseDate>Various</systemReleaseDate>\n"
            "        <systemReleaseDateFormated>Various</systemReleaseDateFormated>\n"
            "        <systemHardwareType>Collection</systemHardwareType>\n"
            "        <systemCoverSize>1-1</systemCoverSize>\n"
            "        <systemCoverSizeType>square</systemCoverSizeType>\n"
            "        <systemCartSize>1-1</systemCartSize>\n"
            "    </variables>\n</theme>\n").encode()


def _esde_files(arts):
    """{path in the theme: bytes} giving each collection in arts ({name: art png}) its art. ES-DE themes a custom
    collection by its name in lower case."""
    files = {}
    for name, png in arts.items():
        folder = name.lower()
        with open(png, "rb") as f:
            files[f"_inc/systems/artwork-outline/{folder}.png"] = f.read()
        logo = logo_svg(name)
        if logo:
            files[f"_inc/systems/logos/{folder}.svg"] = logo.encode()
        files[f"_inc/systems/_metadata-global/{folder}.xml"] = _metadata(name)
        files[f"{folder}/theme.xml"] = ESDE_INCLUDE
    return files


def _theme_has(dest, folder):
    """Whether the theme copy at dest themes folder itself (it has metadata for it that sync-roms didn't write)."""
    owned = set(_read(os.path.join(dest, ESDE_OWNED)).splitlines()) | {SURPRISE_ART}
    return folder not in owned and os.path.exists(os.path.join(dest, "_inc", "systems", "_metadata-global", f"{folder}.xml"))


def _esde_stale(dest, keep):
    """The collection folders on the list in the theme copy at dest that aren't in keep: their art is removed. A line
    that isn't a name sync-roms writes is left out."""
    return [n for n in _read(os.path.join(dest, ESDE_OWNED)).splitlines()
            if n not in keep and n and frontend.safe_name(n) == n]


def _esde_remove(dest, keep):
    """Remove from the theme copy at dest the files sync-roms wrote for the collection folders on its list that aren't
    in keep, and take them off the list. Returns whether anything changed."""
    owned = _read(os.path.join(dest, ESDE_OWNED)).splitlines()
    stale = [n for n in owned if n not in keep]
    for folder in _esde_stale(dest, keep):
        for rel in _esde_paths(folder):
            with contextlib.suppress(FileNotFoundError):
                os.remove(s3.safe_join(dest, rel))
        try:
            os.rmdir(os.path.join(dest, folder))  # only when that emptied it
        except OSError:
            pass
    return bool(stale) and cardfs.write_bytes(os.path.join(dest, ESDE_OWNED), "".join(f"{n}\n" for n in owned if n in keep).encode())


def install_esde(layout_name, base, arts, keep=False):
    """Give the installed Pixel and Zelda copies the collections' art (`install_built`, `_built_targets`); then, unless
    ES-DE uses one of them or another theme, put Art Book Next with the art in the card's ES-DE and select it, and remove
    the art sync-roms gave collections no longer in arts. Returns whether anything changed."""
    built = False
    for theme in _built_targets(layout_name, base):
        built |= install_built(theme, layout_name, base, arts, keep)
    if not esde_wanted(layout_name, base) or _esde_theme(layout_name, base) in BUILT:
        return built
    dest = _esde_dir(layout_name, base)
    if not arts:  # nothing to add, so the theme is neither copied nor selected
        return built if keep else _esde_remove(dest, ()) or built
    commit = _stored_commit()
    changed = built
    if not commit:
        if not os.path.exists(os.path.join(dest, ESDE_MARKER)):
            ui.warn("Storage has no copy of Art Book Next for ES-DE, so collections have no art; "
                    "run `sync-roms themes update` to add one")
            return built
    elif commit != _card_commit(layout_name, base):
        print(f"🎨 Copying Art Book Next for ES-DE ({commit[:7]}) into {_shown(layout_name, base)}...")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "theme.tar.gz")
                s3.download((ESDE_ARCHIVE, path, None))
                _extract(path, dest, commit)
        except (*s3.ERRORS, *ARCHIVE_ERRORS, ValueError) as e:
            ui.warn(f"Couldn't install Art Book Next for the collections' art: {e}")
            return built
        changed = True
    for name in [n for n in arts if _theme_has(dest, n.lower())]:
        ui.warn(f"{name}: Art Book Next already has art of its own for that name; skipped")
        del arts[name]
    changed |= False if keep else _esde_remove(dest, {n.lower() for n in arts})
    owned = set(_read(os.path.join(dest, ESDE_OWNED)).splitlines()) | {n.lower() for n in arts}
    changed |= cardfs.write_bytes(os.path.join(dest, ESDE_OWNED), "".join(f"{n}\n" for n in sorted(owned)).encode())
    for rel, data in _esde_files(arts).items():
        changed |= cardfs.write_bytes(s3.safe_join(dest, rel), data)
    _write_settings(frontend.settings_path(layout_name, base), layout_name, {"Theme": ESDE_COPY})
    return changed


def describe_esde(layout_name, base, arts, keep=False):
    for theme in _built_targets(layout_name, base):
        describe_built(theme, layout_name, base, arts, keep)
    if not esde_wanted(layout_name, base) or _esde_theme(layout_name, base) in BUILT:
        return
    stale = [] if keep else _esde_stale(_esde_dir(layout_name, base), {n.lower() for n in arts})
    if stale:
        print(ui.dim(f"🎨 would remove the art for {', '.join(stale)} from {_shown(layout_name, base).replace(os.sep, '/')}"))
    if not arts:
        return
    commit = _stored_commit()
    if not commit and not os.path.exists(os.path.join(_esde_dir(layout_name, base), ESDE_MARKER)):
        print(ui.dim("🎨 storage has no copy of Art Book Next for ES-DE (`sync-roms themes update` adds one)"))
        return
    if commit and commit != _card_commit(layout_name, base):
        print(ui.dim(f"🎨 would copy Art Book Next ({commit[:7]}) into {_shown(layout_name, base).replace(os.sep, '/')}"))
    print(ui.dim(f"🎨 would add art for {', '.join(arts)} to it and select it as the ES-DE theme"))


def update_storage(dry_run=False):
    """Replace storage's Art Book Next archive with one of the theme's latest commit. Returns an exit code."""
    if problem := s3.root_problem():
        ui.warn(problem)
        return 1
    try:
        with github.get(f"https://api.github.com/repos/{ESDE_REPO}/commits/HEAD", "application/vnd.github.sha") as r:
            latest = r.read().decode().strip()
    except (OSError, http.client.HTTPException) as e:
        ui.warn(f"Couldn't ask GitHub for the latest Art Book Next commit: {e}")
        return 1
    stored = _stored_commit()
    if stored == latest:
        print(ui.green(f"✅ Art Book Next for ES-DE in storage is already the latest ({latest[:7]})"))
        return 0
    print(f"🎨 Art Book Next for ES-DE: {stored[:7] if stored else 'none in storage'} → {latest[:7]}")
    if dry_run:
        print(ui.dim(f"🧪 Dry run: would upload {ESDE_ARCHIVE} and {ESDE_COMMIT}"))
        return 0
    from . import upload  # upload imports this module back, through previews
    url = f"https://codeload.github.com/{ESDE_REPO}/tar.gz/{latest}"
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "theme.tar.gz")
        try:
            with github.get(url) as r:
                size = github.length(r)
                if size:
                    moved = ui.ByteProgress([size])
                    bar = ui.ProgressBar(1, moved.fraction, moved.total, active=lambda: moved.active(["Art Book Next"]))
                    print(ui.bold("⬇️  Downloading Art Book Next") + ui.dim(f"  {ui.human_size(size)}"))
                    last = 0.0

                    def progress(n):  # in this thread, so ^C interrupts the read itself
                        nonlocal last
                        moved.add(0, n)
                        if time.monotonic() - last >= ui.POLL:
                            last = time.monotonic()
                            bar.draw(0)
                    try:
                        github.save(r, path, progress)
                    finally:
                        bar.clear()
                else:
                    print("⬇️  Downloading Art Book Next…")
                    github.save(r, path)
            with tarfile.open(path, mode="r:gz") as archive:  # a whole, readable archive before it replaces the old one
                count = sum(1 for m in archive if m.isfile())
        except (OSError, http.client.HTTPException, *ARCHIVE_ERRORS) as e:
            ui.warn(f"Couldn't download Art Book Next: {e}")
            return 1
        try:
            if upload.run_uploads([(ESDE_ARCHIVE, path, os.path.getsize(path))], quiet=True):
                raise OSError("the upload failed")
            s3.put_text(ESDE_COMMIT, latest + "\n")
        except (OSError, *s3.ERRORS) as e:
            ui.warn(f"Couldn't upload Art Book Next to {s3.location()}: {e}")
            return 1
    print(ui.green(f"✅ Uploaded Art Book Next {latest[:7]} ({count} files) to {s3.location()}"))
    return 0


# --- Knulli --------------------------------------------------------------------------------------------------------

def knulli_wanted(base):
    """Whether the card's Knulli uses Art Book Next (or hasn't picked a theme yet)."""
    theme = frontend.get_string(cardfs.text(frontend.settings_path("knulli", base)), "ThemeSet")
    return not theme or "art-book-next" in theme


def knulli_settings(name):
    """The es_settings.cfg entries that show the collection name with its custom art and keep it on its own."""
    return {f"subset.{name}.system-view-artwork": "custom", f"subset.{name}.system-logos": "custom",
            "UseCustomCollectionsSystemEx": "false"}


def _custom_stale(root, arts):
    """The names on the list in the customizations folder root (the collections sync-roms gave art there) that aren't in
    arts: their art is removed."""
    return [n for n in _read(os.path.join(root, CUSTOM_OWNED)).splitlines()
            if n and frontend.safe_name(n) == n and n not in arts]


def _custom_remove(root, arts, files=CUSTOM_FILES, keep=False):
    """Remove from the customizations folder root the art sync-roms put there (the names on its list, each name's files
    being <folder>/<name><extension> for files) for collections no longer in arts, and list the ones in arts instead.
    Returns the names it removed. With keep (--no-delete) it removes nothing and the names stay on the list."""
    stale = [] if keep else _custom_stale(root, arts)
    for name in stale:
        for folder, ext in files:
            with contextlib.suppress(FileNotFoundError):
                os.remove(os.path.join(root, folder, name + ext))
    listed = {*arts, *_custom_stale(root, arts)} if keep else set(arts)
    if listed:
        cardfs.write_bytes(os.path.join(root, CUSTOM_OWNED), "".join(f"{n}\n" for n in sorted(listed)).encode())
    else:
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(root, CUSTOM_OWNED))
    return stale


def _custom_describe(base, rel_dir, arts, what="art", keep=False):
    """Print what installing arts in the customizations folder rel_dir of the card at base would do."""
    shown = rel_dir.replace(os.sep, "/")
    stale = [] if keep else _custom_stale(os.path.join(base, rel_dir), arts)
    if stale:
        print(ui.dim(f"🎨 would remove the {what} for {', '.join(stale)} from {shown}/"))
    if arts:
        print(ui.dim(f"🎨 would add art for {', '.join(arts)} to {shown}/"))


def install_knulli(base, arts, keep=False):
    """Put the collections' art ({name: art png}) in Knulli's theme customizations, and remove the art and settings
    sync-roms gave collections no longer in arts. Returns whether files changed."""
    if not knulli_wanted(base):
        return False
    root = os.path.join(base, KNULLI_DIR)
    path = frontend.settings_path("knulli", base)
    stale = _custom_remove(root, arts, keep=keep)  # before the art is written: a card that ignores case has one file for Favs and favs
    text = cardfs.text(path)
    for name in stale:
        for option in ("system-view-artwork", "system-logos"):
            text = frontend.remove_string(text, f"subset.{name}.{option}")
    cardfs.write_text(path, text)
    changed, settings = bool(stale), {}
    for name, png in arts.items():
        with open(png, "rb") as f:
            changed |= cardfs.write_bytes(os.path.join(root, "artwork", f"{name}.png"), f.read())
        logo = logo_svg(name)
        if logo:
            changed |= cardfs.write_bytes(os.path.join(root, "logos", f"{name}.svg"), logo.encode())
        settings.update(knulli_settings(name))
        if not logo:  # the theme shows the name as text
            del settings[f"subset.{name}.system-logos"]
    _write_settings(path, "knulli", settings, only_if_unset={"UseCustomCollectionsSystemEx"})
    return changed


def describe_knulli(base, arts, keep=False):
    if knulli_wanted(base):
        _custom_describe(base, KNULLI_DIR, arts, "art and settings", keep)


# --- ROCKNIX -------------------------------------------------------------------------------------------------------

def install_rocknix(base, arts, keep=False):
    """Put the collections' art ({name: art png}) in Art Book Next's ROCKNIX customizations on the card, and remove the
    art sync-roms gave collections no longer in arts. Its settings are on internal storage: the collections' install
    script turns the art on and off. Returns whether files changed."""
    root = os.path.join(base, rocknix_collections.ART_DIR)
    changed = bool(_custom_remove(root, arts, keep=keep))
    for name, png in arts.items():
        with open(png, "rb") as f:
            changed |= cardfs.write_bytes(os.path.join(root, "artwork", f"{name}.png"), f.read())
        logo = logo_svg(name)
        if logo:
            changed |= cardfs.write_bytes(os.path.join(root, "logos", f"{name}.svg"), logo.encode())
    return changed


# --- muOS ----------------------------------------------------------------------------------------------------------

MUOS_DIR = os.path.join("MUOS", "info", "catalogue", "Collection")
MUOS_FILES = (("box", ".png"), ("grid", ".png"))  # muOS shows <collection folder>.png of both


def install_muos(base, arts, keep=False):
    """Put the collections' art ({name: art png}) in muOS's catalogue as box and grid pictures, and remove what
    sync-roms put there for collections no longer in arts. Returns whether files changed."""
    root = os.path.join(base, MUOS_DIR)
    changed = bool(_custom_remove(root, arts, MUOS_FILES, keep))  # before the art is written, as in install_knulli
    for name, png in arts.items():
        with open(png, "rb") as f:
            data = f.read()
        for folder, ext in MUOS_FILES:
            changed |= cardfs.write_bytes(os.path.join(root, folder, name + ext), data)
    return changed


# --- Spruce --------------------------------------------------------------------------------------------------------

SPRUCE_SIZES = ("Imgs", "Imgs_med", "Imgs_small")  # PyUI shows <size>/<collection name>.png, PNG only
SPRUCE_DIR = os.path.join("Collections", SPRUCE_SIZES[0])


SPRUCE_FOLDERS = ("Collections", os.path.join("Collections", ZELDA_FOLDER))  # the base folder, then the Zelda theme's


def _spruce_stale(base, arts, owned, keep=False):
    """The pictures, in every size and folder, of the collections sync-roms owns (owned) that have no art in arts any more."""
    if keep:
        return []
    paths = [os.path.join(base, folder, size, f"{name}.png") for folder in SPRUCE_FOLDERS
             for name in dict.fromkeys(owned) if name not in arts for size in SPRUCE_SIZES]
    return [p for p in paths if os.path.exists(p)]


def _spruce_source(png, size, folder):
    """The picture of the Imgs-size art png in size: the box art's, or the Zelda art of the same id."""
    art_dir = ZELDA_ART if folder != SPRUCE_FOLDERS[0] else os.path.dirname(os.path.dirname(png))
    return os.path.join(art_dir, size, os.path.basename(png))


def install_spruce(base, arts, owned, keep=False):
    """Put the collections' art ({name: art png of the Imgs size}) in Collections/Imgs/, Imgs_med/ and Imgs_small/
    and the Zelda art in Collections/Zelda/ the same way (PyUI looks there first while the Zelda theme is in use),
    and remove the pictures of each collection in owned that has none now. Other files there are left alone.
    Returns whether files changed."""
    changed = False
    for path in _spruce_stale(base, arts, owned, keep):  # before the art is written: a card that ignores case has one file for Favs and favs
        os.remove(path)
        changed = True
    for folder in SPRUCE_FOLDERS:
        for name, png in arts.items():
            for size in SPRUCE_SIZES:
                with open(_spruce_source(png, size, folder), "rb") as f:
                    changed |= cardfs.write_bytes(os.path.join(base, folder, size, f"{name}.png"), f.read())
    return changed


def describe_spruce(base, arts, owned, keep=False):
    where = SPRUCE_DIR.replace(os.sep, "/")
    if arts:
        print(ui.dim(f"🎨 would add the art for {', '.join(arts)} to {where}/ and Collections/{ZELDA_FOLDER}/Imgs/ (and Imgs_med/, Imgs_small/)"))
    stale = list(dict.fromkeys(os.path.basename(p)[:-4] for p in _spruce_stale(base, arts, owned, keep)))
    if stale:
        print(ui.dim(f"🎨 would remove the art for {', '.join(stale)} from {where}/ and Collections/{ZELDA_FOLDER}/Imgs/ (and Imgs_med/, Imgs_small/)"))


def install(layout_name, base, arts, owned=(), keep=False):
    """Give the custom collections in arts ({name: art id}) their art in the frontend's theme. Returns whether files
    changed. NextUI has no theme to put it in. owned (Spruce only): the collections sync-roms writes, whose art is
    removed when they have none. keep (--no-delete): no art is removed."""
    if layout_name == "nextui":
        return False
    arts = usable(layout_name, arts)
    if layout_name == "spruce":
        return install_spruce(base, arts, owned, keep)
    if layout_name == "muos":
        return install_muos(base, arts, keep)
    if layout_name == "rocknix":
        return install_rocknix(base, arts, keep)
    return install_esde(layout_name, base, arts, keep) if layout_name in frontend.ESDE_LAYOUTS else install_knulli(base, arts, keep)


def describe(layout_name, base, arts, owned=(), keep=False):
    if layout_name == "nextui":
        return
    arts = usable(layout_name, arts)
    if layout_name == "spruce":
        return describe_spruce(base, arts, owned, keep)
    if layout_name == "muos":
        return _custom_describe(base, MUOS_DIR, arts, keep=keep)
    if layout_name == "rocknix":
        return _custom_describe(base, rocknix_collections.ART_DIR, arts, keep=keep)
    describe_esde(layout_name, base, arts, keep) if layout_name in frontend.ESDE_LAYOUTS else describe_knulli(base, arts, keep)
