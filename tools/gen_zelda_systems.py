"""Make the Zelda-style system cards: one per system icon of the theme, drawn whole in the collection art's style.

Each system's drawing (tools/zelda_systems/) is a gold glowing line drawing on the same card as the Zelda collection art
(gen_zelda_art.py), with the system's title (zelda_systems/names.py) at the bottom. Writes
src/sync_roms/data/themes/zelda/systems/<icon id>.png (336x480), named like the icon in icons/ so the theme's vertical
system list can show the card in its place. With no ids, writes every card (ICON_SYSTEMS) and removes the others there;
with ids, only those.
With --sheet, also writes a contact sheet to the cache; with --ref, a sheet of each system's Art Book Next outline next
to its card (the outline read from the theme archive in storage). Prints the sheets' paths.

With --esde, makes the cards of the systems only ES-DE has (ESDE_SYSTEMS) instead, into
src/sync_roms/data/themes/zelda/esde-systems/<ES-DE name>.png, removing the others there when no names are given; and
the templates of the special entries' character cards (zelda_esde.systems.CHARACTERS: the card without its drawing) into
src/sync_roms/data/themes/zelda/esde-characters/<ES-DE name>.png, all of them (removing the others there) when no names
are given, else the named ones that have one.

uv run python tools/gen_zelda_systems.py [--base DIR] [--esde] [--sheet] [--ref] [system ...]
"""

import argparse
import os
import random
import sys
import tarfile
import unicodedata
import zlib

from PIL import Image, ImageChops

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TOOLS, "..", "src"))
sys.path.insert(0, TOOLS)
import gen_theme_art as g  # noqa: E402
import gen_zelda_art as z  # noqa: E402
import zelda_systems  # noqa: E402
from sync_roms import store  # noqa: E402
from sync_roms.custom_themes.zelda_esde.systems import CHARACTERS, TEMPLATES  # noqa: E402
from zelda_systems.names import ESDE_SYSTEMS, ICON_SYSTEMS, NAMES  # noqa: E402

OUT = os.path.join(store.REPO_DATA, "themes", "zelda", "systems")
ARCHIVE = "/Volumes/roms/os/esde/themes/art-book-next-es-de.tar.gz"
BOX = (268, 280)  # px the drawing is fitted in
CENTRE_Y = 200
ESDE_OUT = os.path.join(store.REPO_DATA, "themes", "zelda", "esde-systems")
STROKE = 7.0


def lines(draw, seed):
    """The drawing as an L mask (W x H), fitted in BOX and centred at (W / 2, CENTRE_Y)."""
    pen = g.Pen()
    draw(pen)
    pts = [q for stroke, *_ in pen.strokes for q in stroke]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    mx, my = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    u = min(BOX[0] / max(max(xs) - min(xs), 1), BOX[1] / max(max(ys) - min(ys), 1))

    def place(stroke):
        return [(z.W / 2 + (x - mx) * u, CENTRE_Y + (y - my) * u) for x, y in stroke]

    strokes = [(place(s), closed, opaque, clip and place(clip)) for s, closed, opaque, clip in pen.strokes]
    g.W, g.H, g.STROKE = z.W, z.H, STROKE
    return g._ink(strokes, random.Random(seed))


def plain(name):
    """name without accents and with ² as 2: HYLIA has only plain letters."""
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))


def render(system, draw, font_path):
    """The card of system, RGBA W x H."""
    seed = zlib.crc32(system.encode())
    img = z.swirls(seed, (44, 44, 40), (28, 28, 26))
    ink = lines(draw, seed)
    layer, blur = z.glow(ink, (255, 200, 90), 9, 0.9)
    img.paste(layer, mask=blur)
    img.paste(Image.new("RGB", (z.W, z.H), z.GOLD), mask=ink)
    z.frame(img, z.CREAM)
    z.divider(img, 370, z.GOLD)
    if NAMES[system]:
        z.title(img, plain(NAMES[system]), z.CREAM, 392, font_path)
    img.putalpha(z.corner_mask())
    return img


def template(name, font_path):
    """The character card template of the ES-DE special entry name: render() without the drawing, RGBA W x H."""
    img = z.swirls(zlib.crc32(name.encode()), (44, 44, 40), (28, 28, 26))
    z.frame(img, z.CREAM)
    z.divider(img, 370, z.GOLD)
    z.title(img, plain(NAMES[name]), z.CREAM, 392, font_path)
    img.putalpha(z.corner_mask())
    return img


def write_templates(names, font_path):
    """Write the templates of names (all of CHARACTERS when empty, removing the others in TEMPLATES)."""
    if not names:
        for file in sorted(os.listdir(TEMPLATES)) if os.path.isdir(TEMPLATES) else []:
            if file.endswith(".png") and file[:-4] not in CHARACTERS:
                os.remove(os.path.join(TEMPLATES, file))
    os.makedirs(TEMPLATES, exist_ok=True)
    for name in [n for n in names if n in CHARACTERS] if names else sorted(CHARACTERS):
        z.sizes(template(name, font_path))["Imgs"].save(os.path.join(TEMPLATES, f"{name}.png"), optimize=True)


def outline(system, archive=ARCHIVE):
    """The Art Book Next outline of system, its lines light on dark and cropped, or None."""
    cache = os.path.join(store.cache_dir(), "theme-art", "outline")
    path = os.path.join(cache, f"{system}.png")
    if not os.path.isfile(path):
        os.makedirs(cache, exist_ok=True)
        with tarfile.open(archive) as tar:
            for member in tar.getmembers():
                if "/_inc/systems/artwork-outline/" in member.name and member.name.endswith(".png"):
                    with open(os.path.join(cache, os.path.basename(member.name)), "wb") as f:
                        f.write(tar.extractfile(member).read())
    if not os.path.isfile(path):
        return None
    with Image.open(path) as im:
        im = im.convert("RGBA")
    band = max(c for c in im.getcolors(1 << 20) if c[1][3] == 255)[1]
    ink = ImageChops.subtract(im.convert("L"), Image.new("L", im.size, int(sum(band[:3]) / 3)))
    ink = ImageChops.multiply(ink.point(lambda v: min(255, v * 3)), im.getchannel("A"))
    box = ink.point(lambda v: 255 if v > 80 else 0).getbbox()
    return ink.crop(box) if box else ink


def ref_sheet(systems, found, font_path, path, ids=ICON_SYSTEMS):
    """Rows of (outline, card) per icon id."""
    pad, cw = 12, 300
    rows = []
    for system in systems:
        drawing = ids[system]
        card = render(drawing, zelda_systems.draw_for(drawing, found), font_path)
        ref = outline(drawing) or Image.new("L", (10, 10))
        ref = ref.resize((cw, round(ref.height * cw / ref.width))) if ref.width > cw else ref
        rows.append((ref, card))
    w = pad * 3 + cw + z.W
    sheet = Image.new("RGB", (w * 2, pad + sum(max(r.height, c.height) + pad for r, c in rows[::2])), (60, 60, 60))
    y = pad
    for i in range(0, len(rows), 2):
        for j, (ref, card) in enumerate(rows[i:i + 2]):
            x = j * w
            sheet.paste(Image.new("RGB", ref.size, (20, 20, 20)), (x + pad, y))
            sheet.paste((230, 230, 230), (x + pad, y), ref)
            sheet.paste(card, (x + pad * 2 + cw, y), card)
        y += max(max(r.height, c.height) for r, c in rows[i:i + 2]) + pad
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sheet.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=z.BASE, help="the ToTK base theme folder, for its font (read only)")
    ap.add_argument("--esde", action="store_true", help="the cards of the systems only ES-DE has (ESDE_SYSTEMS)")
    ap.add_argument("--sheet", action="store_true", help="also write a contact sheet to the cache")
    ap.add_argument("--ref", action="store_true", help="also write the outline-and-card review sheet to the cache")
    ap.add_argument("systems", nargs="*", help="icon ids, or with --esde ES-DE names (default: all of them)")
    args = ap.parse_args()
    font_path = os.path.join(args.base, "HYLIA.TTF")
    found = zelda_systems.drawings()
    out, ids = (ESDE_OUT, ESDE_SYSTEMS) if args.esde else (OUT, ICON_SYSTEMS)
    unknown = [s for s in args.systems if s not in ids]
    if unknown:
        ap.error(f"not {'an ES-DE system' if args.esde else 'an icon'} with a card: {', '.join(unknown)}")
    systems = args.systems or sorted(ids)
    if not args.systems:
        for name in sorted(os.listdir(out)) if os.path.isdir(out) else []:
            if name.endswith(".png") and name[:-4] not in ids:
                os.remove(os.path.join(out, name))
    if args.esde:
        write_templates(args.systems, font_path)
    cards = []
    for system in systems:
        drawing = ids[system]
        draw = zelda_systems.draw_for(drawing, found)
        if draw is None:
            print(f"{system}: no drawing yet", file=sys.stderr)
            continue
        card = render(drawing, draw, font_path)
        os.makedirs(out, exist_ok=True)
        z.sizes(card)["Imgs"].save(os.path.join(out, f"{system}.png"), optimize=True)
        cards.append((system, card))
    tag = "-".join(args.systems) if 0 < len(args.systems) <= 3 else f"{zlib.crc32(' '.join(systems).encode()):08x}"
    if args.sheet and cards:
        path = os.path.join(store.cache_dir(), "theme-art", "zelda-systems", f"sheet-{tag}.png")
        z.contact_sheet([c for _, c in cards], path)
        print(path)
    if args.ref and cards:
        path = os.path.join(store.cache_dir(), "theme-art", "zelda-systems", f"ref-{tag}.png")
        ref_sheet([s for s, _ in cards], found, font_path, path, ids)
        print(path)


if __name__ == "__main__":
    main()
