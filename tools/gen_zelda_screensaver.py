"""Make the Zelda spruce theme's screensaver backgrounds.

One picture per size of zelda.SCREENSAVER_SIZES: Zonai ring clusters like the theme's cards (gen_zelda_art.swirls),
drawn natively at the size and darkened, with a gold Triforce just above the centre of the analog clock the theme's
screensaver block draws (x 0.5, y 0.40, radius 144 at 640x480, scaled with the screen). Writes
src/sync_roms/data/themes/zelda/screensaver/screensaver-<W>x<H>.png; with --sheet, also a contact sheet to the cache
(never the repo) and prints its path.

uv run python tools/gen_zelda_screensaver.py [--sheet]
"""

import argparse
import os
import random
import sys
import zlib

from PIL import Image, ImageDraw

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TOOLS, "..", "src"))
sys.path.insert(0, TOOLS)
import gen_zelda_art as z  # noqa: E402
from sync_roms import store  # noqa: E402
from sync_roms.custom_themes.zelda import SCREENSAVER_SIZES  # noqa: E402

OUT = os.path.join(store.REPO_DATA, "themes", "zelda", "screensaver")
SS = 2  # supersampling
BRIGHT, DIM, GROUND = (95, 95, 95), (45, 45, 45), (8, 8, 8)
DARKEN = 0.6  # share of black blended over the swirls
CLOCK_Y = 0.40  # the clock's centre, as a share of the height
RINGS = 30  # ring clusters at 640x480, scaled by area


def render(w, h):
    k = min(w / 640, h / 480)
    rng = random.Random(zlib.crc32(f"{w}x{h}".encode()))
    img = Image.new("RGB", (w * SS, h * SS), GROUND)
    d = ImageDraw.Draw(img)
    for _ in range(max(1, round(RINGS * w * h / (640 * 480)))):
        x, y = rng.uniform(-60, w * SS + 60), rng.uniform(-60, h * SS + 60)
        r = rng.uniform(50, 150)
        while r > 6:
            d.ellipse((x - r, y - r, x + r, y + r), fill=GROUND, outline=BRIGHT if rng.random() < 0.5 else DIM, width=4)
            r -= 15
    img = img.resize((w, h), Image.LANCZOS)
    img = Image.blend(img, Image.new("RGB", (w, h), (0, 0, 0)), DARKEN)
    radius = 144 * k
    z.triforce(ImageDraw.Draw(img), w / 2, CLOCK_Y * h - 0.45 * radius, 18 * k, z.GOLD)
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet", action="store_true")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    pics = []
    for w, h in SCREENSAVER_SIZES:
        img = render(w, h)
        img.save(os.path.join(OUT, f"screensaver-{w}x{h}.png"))
        pics.append(img)
    if args.sheet:
        cell = 320
        sheet = Image.new("RGB", (4 * (cell + 10) + 10, 2 * (cell + 10) + 10), (48, 48, 52))
        for i, img in enumerate(pics):
            t = img.copy()
            t.thumbnail((cell, cell))
            sheet.paste(t, (10 + (i % 4) * (cell + 10), 10 + (i // 4) * (cell + 10)))
        path = os.path.join(store.data_dir(), "cache", "zelda-screensaver-sheet.png")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        sheet.save(path)
        print(path)


if __name__ == "__main__":
    main()
