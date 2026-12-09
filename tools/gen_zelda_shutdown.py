"""Make the Zelda spruce theme's power-off picture.

spruceOS PyUI draws skin/shutdown.png at the top centre of the screen while the device powers off. This one is a
Triforce in gold line art with only its top triangle lit and the rest dimmed (the power draining out), 180x156 for the
640x480 base skin folder; zelda.build resizes it for the other skin folders. Writes
src/sync_roms/data/themes/zelda/shutdown.png.

uv run python tools/gen_zelda_shutdown.py
"""

import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from sync_roms import store  # noqa: E402

OUT = os.path.join(store.REPO_DATA, "themes", "zelda", "shutdown.png")
W, H = 180, 156
GOLD = (255, 229, 153)  # #FFE599
SS = 4  # supersampling
STROKE = 4  # px at 180 wide
DIM, FAINT = 0.35, 0.18  # opacity of the outer and lower triangles, of the inner one

SIDE = 170
LEFT = (W - SIDE) / 2
BASE = H - 4  # the bottom edge's y
TOP = BASE - SIDE * math.sqrt(3) / 2
APEX, BL, BR = (W / 2, TOP), (LEFT, BASE), (LEFT + SIDE, BASE)


def mid(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


ML, MR, MB = mid(APEX, BL), mid(APEX, BR), mid(BL, BR)


def outline(points, opacity):
    """A closed outline as an L mask: round joins, so every corner is joined."""
    mask = Image.new("L", (W * SS, H * SS), 0)
    d = ImageDraw.Draw(mask)
    pts = [(x * SS, y * SS) for x, y in points]
    d.line(pts + [pts[0], pts[1]], fill=round(255 * opacity), width=STROKE * SS, joint="curve")
    for x, y in pts:
        r = STROKE * SS / 2
        d.ellipse((x - r, y - r, x + r, y + r), fill=round(255 * opacity))
    return mask


def render():
    alpha = Image.new("L", (W * SS, H * SS), 0)
    for points, opacity in (((APEX, BR, BL), DIM), ((BL, MB, ML), DIM), ((MB, BR, MR), DIM), ((ML, MR, MB), FAINT),
                            ((APEX, ML, MR), 1)):
        alpha = ImageChops.lighter(alpha, outline(points, opacity)) if opacity < 1 else Image.composite(
            outline(points, 1), alpha, outline(points, 1))
    alpha = alpha.resize((W, H), Image.LANCZOS)
    img = Image.new("RGBA", (W, H), GOLD + (0,))
    img.putalpha(alpha)
    return img


if __name__ == "__main__":
    render().save(OUT)
    print(OUT)
