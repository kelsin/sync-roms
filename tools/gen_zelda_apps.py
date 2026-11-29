"""Make the Zelda-style app icons of the Zelda spruce theme.

Each icon is a 70x70 card like the system icons of gen_zelda_icons.py (dark Zonai-swirl background, cream frame, gold
glowing line drawing, no text), the drawing made at half the size of the system icons'. Drawings are in tools/zelda_apps/.
Writes src/sync_roms/data/themes/zelda/apps/<name>.png; with --sheet, also contact sheets (1x and 2x) to the cache
(never the repo) and prints their path.

uv run python tools/gen_zelda_apps.py [--sheet] [name ...]
"""

import argparse
import math
import os
import random
import sys
import zlib

from PIL import Image, ImageDraw, ImageFilter

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TOOLS, "..", "src"))
sys.path.insert(0, TOOLS)
import gen_zelda_art as z  # noqa: E402
from sync_roms import store  # noqa: E402
from sync_roms.custom_themes.zelda import APPS  # noqa: E402
from zelda_apps import DRAWINGS  # noqa: E402
from zelda_apps.common import Art  # noqa: E402

OUT = os.path.join(store.REPO_DATA, "themes", "zelda", "apps")
S = 70
SS = 6  # supersampling of the drawing
SCALE = 0.72  # drawing units to pixels
FRAME_R = 6
LINE = {"n": ((255, 229, 153), 1.3, (225, 198, 128), 0.8, 0.8, 2), "s": ((255, 244, 205), 1.5, (240, 218, 150), 0.9, 1.25, 2.5)}
# the colours, line widths and glow of the drawing: (outline, outline width, detail, detail width, glow strength, glow radius)


def mask_of(shapes, width, dots=()):
    m = Image.new("L", (S * SS, S * SS), 0)
    d = ImageDraw.Draw(m)
    w = max(1, round(width * SS))
    c = S / 2
    for pts, closed in shapes:
        p = [((c + x * SCALE) * SS, (c + y * SCALE) * SS) for x, y in pts]
        if closed:
            p = p + [p[0]]
        if len(p) < 2 or all(q == p[0] for q in p):
            continue
        d.line(p, fill=255, width=w, joint="curve")
        for q in (p[0], p[-1]):
            d.ellipse((q[0] - w / 2, q[1] - w / 2, q[0] + w / 2, q[1] + w / 2), fill=255)
    for x, y, r in dots:
        r *= SCALE
        d.ellipse(((c + x * SCALE - r) * SS, (c + y * SCALE - r) * SS, (c + x * SCALE + r) * SS, (c + y * SCALE + r) * SS), fill=255)
    return m.resize((S, S), Image.LANCZOS)


def swirls(seed):
    rng = random.Random(seed)
    img = Image.new("RGB", (S * 3, S * 3), (8, 8, 8))
    d = ImageDraw.Draw(img)
    for _ in range(6):
        x, y, R = rng.uniform(0, S * 3), rng.uniform(0, S * 3), rng.uniform(25, 60)
        r = R
        while r > 4:
            d.ellipse((x - r, y - r, x + r, y + r), fill=(8, 8, 8), outline=(44, 44, 40) if rng.random() < 0.5 else (28, 28, 26), width=3)
            r -= 9
    return img.resize((S, S), Image.LANCZOS)


def render(name, look="n"):
    """The icon of app `name`, RGBA 70x70; look is "n" (normal) or "s" (selected)."""
    ink, ink_w, det, det_w, k, radius = LINE[look]
    art = Art()
    DRAWINGS[name.lower()](art)
    img = swirls(zlib.crc32(name.encode()))
    outer = mask_of(art.outer, ink_w)
    detail = mask_of(art.detail, det_w, art.dots)
    blur = outer.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * k)))
    img.paste(Image.new("RGB", (S, S), (255, 200, 90)), mask=blur)
    img.paste(Image.new("RGB", (S, S), det), mask=detail)
    img.paste(Image.new("RGB", (S, S), ink), mask=outer)
    ImageDraw.Draw(img).rounded_rectangle((2, 2, S - 3, S - 3), 5, outline=z.GOLD if look == "s" else z.CREAM, width=1)
    img = img.convert("RGBA")
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), FRAME_R, fill=255)
    img.putalpha(mask)
    return img


def contact_sheet(icons, path, zoom=1, cols=9, pad=8):
    size = S * zoom
    rows = math.ceil(len(icons) / cols)
    sheet = Image.new("RGB", (pad + cols * (size + pad), pad + rows * (size + pad)), (60, 60, 60))
    for i, im in enumerate(icons):
        im = im.resize((size, size), Image.NEAREST) if zoom != 1 else im
        sheet.paste(im, (pad + i % cols * (size + pad), pad + i // cols * (size + pad)), im)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sheet.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet", action="store_true", help="also write contact sheets (1x and 2x) to the cache")
    ap.add_argument("names", nargs="*", help="app names (default: every app drawn)")
    args = ap.parse_args()
    by_lower = {n.lower(): n for n in APPS}
    chosen = args.names or [by_lower[k] for k in by_lower if k in DRAWINGS]
    os.makedirs(OUT, exist_ok=True)
    icons = []
    for name in chosen:
        if name.lower() not in DRAWINGS:
            sys.exit(f"{name}: no drawing")
        name = by_lower.get(name.lower(), name)
        im = render(name)
        z.palette_image(im).save(os.path.join(OUT, f"{name}.png"), optimize=True)
        icons.append(im)
    if args.sheet:
        cache = os.path.join(store.cache_dir(), "theme-art", "zelda-apps")
        for zoom in (1, 2):
            path = os.path.join(cache, f"sheet-{zoom}x.png")
            contact_sheet(icons, path, zoom)
            print(path)


if __name__ == "__main__":
    main()
