"""Make the Zelda-style system icons of the Zelda spruce theme.

Each icon is a 132x143 card like the collection cards of gen_zelda_art.py: a dark Zonai-swirl background with a cream
frame, the system as a gold glowing line drawing (hand-drawn here, from clean shapes), a divider with a small Triforce
and the system's name in the ToTK theme's HYLIA font. `sel/` holds the selected look: a gold frame and a brighter glow.
Reads the icon names and the font from the base theme (never writes to it) and writes
src/sync_roms/data/themes/zelda/icons/<id>.png and icons/sel/<id>.png.
With --sheet, also writes contact sheets to the cache (never the repo) and prints their paths.

uv run python tools/gen_zelda_icons.py [--base DIR] [--sheet] [id ...]
"""

import argparse
import json
import math
import os
import sys
import zlib

from PIL import Image, ImageDraw, ImageFilter, ImageFont

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TOOLS, "..", "src"))
sys.path.insert(0, TOOLS)
import gen_zelda_art as z  # noqa: E402
from sync_roms.custom_themes.zelda import EXTRA_ICONS  # noqa: E402
from sync_roms import store  # noqa: E402

BASE = z.BASE
OUT = os.path.join(store.REPO_DATA, "themes", "zelda", "icons")
W, H = 132, 143
SS = 4  # supersampling of the drawing
CX, CY = W / 2, 55  # where the drawing's (0, 0) goes: centred between the frame's top and the divider
DIVIDER_Y = H - 37
TITLE_Y = H - 27
TITLE_SIZE, MIN_TITLE = 14, 10
TITLE_WIDTH = W - 20
FRAME_R = 12
GOLD, CREAM = z.GOLD, z.CREAM
LINE = {"n": ((255, 229, 153), 2.4, (225, 198, 128), 1.4, 0.8, 4), "s": ((255, 244, 205), 2.8, (240, 218, 150), 1.6, 1.25, 5)}
# the colours, line widths and glow of the drawing: (outline, outline width, detail, detail width, glow strength, glow radius)

LABELS = {  # names where systems.json's short name is missing or too long for the card
    "32x": "32X", "5200": "Atari 5200", "7800": "Atari 7800", "amiga": "Amiga", "arcade": "Arcade", "atari800": "Atari 800",
    "c64": "C64", "col": "ColecoVision", "cpc": "Amstrad CPC", "dos": "DOS", "ffplay": "FFplay",
    "gw": "Game & Watch", "itv": "Intellivision", "mame": "MAME", "msu1": "MSU-1", "msumd": "MSU-MD",
    "ody": "Odyssey 2", "jaguar": "Jaguar", "pc98": "PC-98", "pico": "PICO-8", "satella": "Satellaview", "search": "Search", "vdp": "Videopac",
    "wolf": "Wolf 3D", "x68000": "X68000", "zxs": "ZX Spectrum", "ports": "Ports",
    "gba": "GBA", "gbc": "GB Color", "fds": "FDS", "ngp": "NGP", "ngpc": "NGP Color", "wsc": "WS Color",
    "pce": "TG-16", "pcecd": "TG-CD", "sgb": "Super GB", "sufami": "SuFami", "poke": "Pokemon Mini",
    "fairchild": "Channel F", "sgfx": "SuperGrafx", "supervision": "Supervision", "ws": "WonderSwan",
    "3ds": "3DS", "coco": "CoCo", "dsi": "DSi", "fake08": "Fake-08", "fbneo": "FBNeo", "gamate": "Gamate", "gametank": "GameTank",
    "j2me": "J2ME", "loopy": "Loopy", "mkxp-z": "MKXP-Z", "pcfx": "PC-FX", "vic20": "VIC-20",
}


# ---- shapes: (points, closed), in px around the drawing's centre, y down ----

def circ(cx, cy, r, n=64):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)], True


def ell(cx, cy, rx, ry, n=64):
    return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)], True


def arc(cx, cy, r, a0, a1, n=24):
    """An open arc, angles in degrees (0 = right, 90 = down)."""
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)], False


def line(*pts):
    return list(pts), False


def rpoly(pts, r=3):
    """A closed polygon with every corner rounded; r is one radius or one per vertex."""
    n = len(pts)
    radii = r if isinstance(r, (list, tuple)) else [r] * n
    out = []
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % n]
        d1 = (a[0] - p[0], a[1] - p[1])
        d2 = (b[0] - p[0], b[1] - p[1])
        l1, l2 = math.hypot(*d1), math.hypot(*d2)
        if radii[i] <= 0:
            out.append(p)
            continue
        u1, u2 = (d1[0] / l1, d1[1] / l1), (d2[0] / l2, d2[1] / l2)
        cos = max(-1, min(1, u1[0] * u2[0] + u1[1] * u2[1]))
        half = math.acos(cos) / 2
        t = min(radii[i] / math.tan(half) if half > 1e-6 else 0, l1 / 2, l2 / 2)
        t1 = (p[0] + u1[0] * t, p[1] + u1[1] * t)
        t2 = (p[0] + u2[0] * t, p[1] + u2[1] * t)
        for k in range(9):
            s = k / 8
            out.append(((1 - s) ** 2 * t1[0] + 2 * s * (1 - s) * p[0] + s * s * t2[0],
                        (1 - s) ** 2 * t1[1] + 2 * s * (1 - s) * p[1] + s * s * t2[1]))
    return out, True


def rr(x0, y0, x1, y1, r=3):
    return rpoly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], r)


def sym(half, r=4):
    """A closed outline from its right half, listed top to bottom from the centre line back to it, mirrored."""
    full = list(half) + [(-x, y) for x, y in reversed(half[1:-1])]
    return rpoly(full, r)


def dpad(cx, cy, a, t=None):
    t = t or a * 0.62
    h = t / 2
    pts = [(-h, -a), (h, -a), (h, -h), (a, -h), (a, h), (h, h), (h, a), (-h, a), (-h, h), (-a, h), (-a, -h), (-h, -h)]
    return rpoly([(cx + x, cy + y) for x, y in pts], 0.7)


def rot(pts, deg, cx=0, cy=0):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in pts]


def star(cx, cy, r_out, r_in, n, start=-90):
    pts = []
    for i in range(2 * n):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(start + 180 * i / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


class Art:
    """One drawing: its outline (bright), its details (dim) and its solid dots."""

    def __init__(self):
        self.outer, self.detail, self.dots = [], [], []

    def out(self, *shapes):
        self.outer += shapes

    def det(self, *shapes):
        self.detail += shapes

    def btn(self, x, y, r=3):
        self.detail.append(circ(x, y, r, 32))

    def dot(self, x, y, r=1.4):
        self.dots.append((x, y, r))

    def keys(self, x0, x1, y, rows, kw=4.4, kh=3.4, gap=1.4):
        """rows of small keys filling x0..x1, the first row's top at y."""
        n = int((x1 - x0 + gap) // (kw + gap))
        used = n * (kw + gap) - gap
        sx = (x0 + x1 - used) / 2
        for r in range(rows):
            for i in range(n):
                kx = sx + i * (kw + gap)
                ky = y + r * (kh + gap)
                self.detail.append(rr(kx, ky, kx + kw, ky + kh, 0.6))


# ---- the drawings, one per icon id ----

def d_gb(a):
    a.out(rpoly([(-17, -33), (17, -33), (17, 33), (-17, 33)], [3, 3, 14, 3]))
    a.det(rr(-13, -29, 13, -3, 2), rr(-10, -26, 10, -6, 1), dpad(-8, 13, 5), circ(6, 18, 3.2), circ(13, 12, 3.2),
          line((-6, 26.5), (-1, 27.5)), line((1, 26.5), (6, 27.5)))


def d_gbc(a):
    a.out(rpoly([(-17, -33), (17, -33), (17, 33), (-17, 33)], [3, 3, 12, 5]))
    a.det(rr(-14, -29, 14, -5, 2), rr(-10, -26, 10, -8, 1), dpad(-8, 12, 5), circ(6, 17, 3.2), circ(13, 11, 3.2),
          line((-6, 26.5), (-1, 27.5)), line((1, 26.5), (6, 27.5)))
    a.dot(-11.5, -2, 1.1)


def d_gba(a):
    a.out(rr(-35, -17, 35, 17, 9))
    a.det(rr(-21, -13, 21, 13, 3), rr(-17, -10, 17, 10, 1.5), dpad(-28, -1, 4.2), circ(25, 3, 2.8), circ(29.5, -3, 2.8))


def d_sgb(a):
    a.out(rpoly([(-24, -30), (24, -30), (24, 30), (-24, 30)], [4, 4, 3, 3]))
    a.det(rr(-17, -22, 17, 4, 2), rr(-10, -18, 10, -4, 1), line((-24, 12), (24, 12)), line((-14, 12), (-14, 22)),
          line((-10, 12), (-10, 22)), line((10, 12), (10, 22)), line((14, 12), (14, 22)), line((-24, 22), (24, 22)))


def d_gg(a):
    a.out(rr(-34, -18, 34, 18, 8))
    a.det(rr(-20, -14, 20, 14, 2.5), rr(-16, -11, 16, 11, 1), dpad(-27, -3, 4.4), circ(27, -1, 3), circ(27, 7.5, 3))
    a.dot(-27, 10.5, 1.2)


def d_gw(a):
    a.out(rr(-33, -22, 33, 22, 4))
    a.det(rr(-22, -17, 22, 3, 1.5), circ(-25, 13, 3.2), circ(-15, 13, 3.2), circ(15, 13, 3.2), circ(25, 13, 3.2))


def d_lynx(a):
    a.out(rpoly([(-35, -6), (-28, -18), (28, -18), (35, -6), (35, 17), (-35, 17)], [3, 5, 5, 3, 6, 6]))
    a.det(rr(-19, -13, 19, 11, 2), rr(-15, -10, 15, 8, 1), dpad(-27, 0, 4.5), circ(26, -3, 2.8), circ(31, 3, 2.8))


def d_megaduck(a):
    a.out(rr(-19, -31, 19, 31, 5))
    a.det(rr(-15, -27, 15, -3, 2), rr(-11, -24, 11, -6, 1), dpad(-8, 11, 5), circ(8, 16, 3.2), circ(14, 10, 3.2),
          line((-12, 26), (12, 26)), line((-12, 23), (12, 23)))


def d_supervision(a):
    a.out(rr(-18, -33, 18, 33, 6))
    a.det(rr(-14, -29, 14, 1, 2), rr(-11, -26, 11, -2, 1), dpad(-8, 14, 5), circ(9, 18, 3), circ(14, 12, 3),
          line((-8, 27), (8, 27)))


def d_poke(a):
    a.out(rr(-17, -31, 17, 31, 14))
    a.det(rr(-11, -24, 11, -8, 2), dpad(-7, 11, 4.2), circ(8, 15, 2.8), circ(13, 8, 2.8))
    a.dot(0, 24, 1.3)


def d_arduboy(a):
    a.out(rr(-16, -31, 16, 31, 3))
    a.det(rr(-12, -26, 12, -6, 1.5), dpad(-7, 12, 4.4), circ(8, 16, 3), circ(13, 10, 3), line((-12, 25), (12, 25)))
    a.dot(-12, -29, 1)
    a.dot(12, -29, 1)


def d_ws(a, color=False):
    a.out(rr(-34, -18, 34, 18, 8))
    a.det(rr(-16, -12, 16, 12, 2), dpad(-26, -3, 4.4), circ(26, -3, 3), circ(26, 8, 3))
    a.dot(-26, 10, 1.2)
    a.dot(26, -12, 1.2)
    if color:
        a.dot(-26, -12, 1.2)


def d_wsc(a):
    d_ws(a, True)


def d_ngp(a, color=False):
    a.out(rr(-33, -19, 33, 19, 11))
    a.det(rr(-17, -14, 17, 12, 2), rr(-13, -11, 13, 9, 1), circ(-26, 0, 5.5), circ(-26, 0, 2.5), circ(23.5, 5, 2.7), circ(28.5, -1, 2.7))
    if color:
        a.dot(0, 15, 1.3)
    else:
        a.det(line((-4, 15.5), (4, 15.5)))


def d_ngpc(a):
    d_ngp(a, True)


def d_nds(a):
    a.out(rr(-31, -32, 31, 32, 5))
    a.det(line((-31, 0), (31, 0)), line((-31, 2.5), (31, 2.5)), rr(-17, -27, 17, -6, 1.5), rr(-14, 7, 14, 27, 1.5),
          dpad(-23, 17, 4.2), circ(23, 14, 2.8), circ(23, 21, 2.8))
    a.dot(-25, -16, 1.3)
    a.dot(25, -16, 1.3)


def d_psp(a):
    a.out(rr(-35, -18, 35, 18, 10))
    a.det(rr(-22, -14, 22, 14, 2), dpad(-29, -2, 4), circ(-29, 10, 2.6), circ(27, -5.5, 1.6), circ(27, 1.5, 1.6),
          circ(23.5, -2, 1.6), circ(30.5, -2, 1.6))


def d_vb(a):
    a.out(rr(-29, -30, 29, -6, 6), rpoly([(-9, -6), (9, -6), (27, 31), (-27, 31)], [0, 0, 3, 3]))
    a.det(ell(-11, -18, 7, 5), ell(11, -18, 7, 5), line((-20.7, 12), (20.7, 12)))


def d_n64(a):
    half = [(0, -24), (20, -24), (33, -14), (35, 8), (31, 30), (22, 32), (17, 14), (8, 10), (7, 28), (0, 33)]
    a.out(sym(half, 5))
    a.det(dpad(-22, -6, 5), circ(0, -3, 4.5), circ(19, -1, 3), circ(25, -8, 3), line((-3, -13), (3, -13)))
    a.dot(0, -3, 1.3)


def d_dc(a):
    half = [(0, -27), (18, -27), (31, -18), (34, 0), (32, 18), (27, 30), (20, 29), (15, 18), (8, 16), (0, 17)]
    a.out(sym(half, 5))
    a.det(rr(-8, -20, 8, -5, 2), dpad(-21, -3, 4.5), circ(-12, 10, 3.2), circ(22, -10, 2.5), circ(28, -3.5, 2.5),
          circ(22, 3, 2.5), circ(16, -3.5, 2.5))


def d_ps(a):
    half = [(0, -18), (16, -19), (28, -17), (34, -8), (35, 6), (33, 22), (28, 28), (21, 26), (16, 14), (10, 10), (0, 10)]
    a.out(sym(half, 5))
    a.det(dpad(-22, -6, 5), circ(23, -12, 2.8), circ(29, -6, 2.8), circ(23, 0, 2.8), circ(17, -6, 2.8), circ(-8, 3, 3.5),
          circ(8, 3, 3.5), line((-4, -9), (-1, -9)), line((1, -9), (4, -9)))


def d_sfc(a):
    a.out(rr(-35, -16, 35, 16, 12))
    a.det(dpad(-21, 0, 5.5), circ(23, -6, 3), circ(29, 0, 3), circ(23, 6, 3), circ(17, 0, 3),
          line((-8, 5), (-2, 6.5)), line((2, 5), (8, 6.5)))


def d_fc(a):
    a.out(rr(-34, -15, 34, 15, 3))
    a.det(rr(-31, -12, 31, 12, 1.5), dpad(-21, 0, 6), rr(-9, 3, -2, 6.5, 1.5), rr(2, 3, 9, 6.5, 1.5), circ(19, 4, 3.5), circ(27, 4, 3.5),
          line((-9, -8), (9, -8)), line((-9, -4.5), (9, -4.5)))


def d_md(a, six=False):
    half = [(0, -17), (18, -18), (30, -14), (35, 0), (34, 16), (29, 25), (22, 24), (17, 12), (10, 9), (0, 9)]
    a.out(sym(half, 5))
    a.det(dpad(-22, -3, 5), circ(14, 2, 3.2), circ(22, -2, 3.2), circ(30, -6, 3.2), line((-3, -9), (3, -9)))
    if six:
        a.det(circ(14, -9, 2), circ(22, -13, 2))


def d_32x(a):
    d_md(a, True)


def d_ms(a):
    a.out(rr(-34, -17, 34, 17, 3))
    a.det(rr(-31, -14, 31, 14, 1.5), dpad(-22, 0, 6), circ(20, 2, 3.6), circ(29, 2, 3.6), line((-10, -8), (10, -8)),
          line((-10, 6), (10, 6)))


def d_segasgone(a):
    a.out(rr(-34, -16, 34, 16, 3))
    a.det(circ(-21, 0, 7.5), circ(-21, 0, 3), circ(2, 3, 3), circ(11, 3, 3), circ(20, 3, 3), circ(29, 3, 3),
          line((-4, -9), (32, -9)))


def d_5200(a):
    a.out(rr(-14, -33, 14, 33, 6))
    a.det(circ(0, -19, 7), circ(0, -19, 2.8))
    for r in range(4):
        for c in range(3):
            a.btn(-7 + c * 7, -3 + r * 8, 2.2)


def d_7800(a):
    a.out(rpoly([(-34, -10), (34, -10), (34, 16), (-34, 16)], [3, 3, 3, 3]))
    a.det(rr(-28, -6, 4, -1, 1), circ(15, 6, 3.2), circ(25, 6, 3.2), circ(-20, 8, 4.5), circ(-20, 8, 1.8),
          line((-34, 1.5), (34, 1.5)))


def d_atari(a):
    a.out(rr(-27, -27, 27, 27, 7))
    a.det(circ(0, 2, 15), circ(0, 2, 7), circ(-20, -20, 3.4))


def d_col(a):
    a.out(rr(-17, -33, 17, 33, 6))
    a.det(circ(0, -22, 5.5), circ(0, -22, 2.2))
    for r in range(4):
        for c in range(3):
            a.det(rr(-11 + c * 8, -9 + r * 8, -5 + c * 8, -4 + r * 8, 1))


def d_itv(a):
    a.out(rr(-17, -33, 17, 33, 6))
    a.det(circ(0, 19, 9), circ(0, 19, 3.5))
    for r in range(4):
        for c in range(3):
            a.det(rr(-11 + c * 8, -27 + r * 7, -5 + c * 8, -23 + r * 7, 1))


def d_fairchild(a):
    a.out(rpoly([(-34, -14), (34, -14), (34, 24), (-34, 24)], 4))
    a.det(rr(-14, -14, 14, -6, 1), circ(-22, 6, 4), circ(-8, 6, 4), circ(8, 6, 4), circ(22, 6, 4), line((-26, 17), (26, 17)))


def d_vectrex(a):
    a.out(rr(-27, -32, 27, 32, 8))
    a.det(rr(-20, -26, 20, 6, 6), line((-27, 11), (27, 11)), circ(-14, 21, 5), circ(-14, 21, 2), circ(2, 21, 2.3), circ(9, 21, 2.3),
          circ(16, 21, 2.3), circ(23, 21, 2.3))


def cab(a, bars=0, letter=None):
    """An upright arcade cabinet from the front."""
    half = [(0, -33), (19, -33), (19, -12), (25, -4), (25, 3), (21, 6), (21, 33), (0, 33)]
    a.out(sym(half, 2.5))
    a.det(line((-19, -26), (19, -26)), rr(-15, -23, 15, -7, 2), line((-25, 3), (25, 3)), circ(-10, -0.5, 1.8), circ(2, -0.5, 1.5),
          circ(8, -0.5, 1.5), circ(14, -0.5, 1.5), rr(-6, 17, 6, 27, 1.5))
    for i in range(bars):
        x = (i - (bars - 1) / 2) * 4.5
        a.det(line((x, -19), (x, -11)))
    if letter == "M":
        a.det(line((-8, -11), (-8, -19), (0, -14), (8, -19), (8, -11)))


def d_arcade(a):
    cab(a)


def d_cps1(a):
    cab(a, 1)


def d_cps2(a):
    cab(a, 2)


def d_cps3(a):
    cab(a, 3)


def d_mame(a):
    cab(a, letter="M")


def d_naomi(a):
    a.out(rr(-34, -17, 34, 17, 3))
    a.det(rr(-28, -12, 0, 12, 2), line((-14, -12), (-14, 12)), circ(14, -5, 3), circ(24, -5, 3), rr(8, 4, 28, 10, 1.5))


def d_neogeo(a):
    a.out(rr(-34, -17, 34, 17, 4))
    a.det(circ(-21, 0, 7), circ(-21, 0, 3.2), circ(2, 5, 3), circ(10, 1, 3), circ(18, -3, 3), circ(26, -7, 3))


def disc(a, hole=7, ring=17, arcs=False):
    a.out(circ(0, 0, 31, 96))
    a.det(circ(0, 0, hole), circ(0, 0, ring))
    if arcs:
        a.det(arc(0, 0, 25, -70, -20), arc(0, 0, 25, 110, 160))


def d_pcecd(a):
    disc(a, 7, 15, True)


def d_neocd(a):
    disc(a, 6, 21)


def d_segacd(a):
    a.out(rr(-34, -10, 34, 28, 4))
    a.det(circ(0, 9, 14), circ(0, 9, 3), line((-34, -3), (34, -3)))
    a.dot(26, 21, 1.3)


def cart(a, w=24, h=30, label=True, disc_mark=False):
    a.out(rpoly([(-w, -h), (w, -h), (w, h), (-w, h)], [4, 4, 3, 3]))
    a.det(line((-w, h - 9), (w, h - 9)))
    for x in range(-w + 6, w - 3, 6):
        a.det(line((x, h - 9), (x, h - 2)))
    if label:
        a.det(rr(-w + 7, -h + 8, w - 7, 4, 2))
    if disc_mark:
        a.det(circ(0, -h + 17, 5), circ(0, -h + 17, 1.5))


def d_msu1(a):
    cart(a, 26, 28, disc_mark=True)


def d_msumd(a):
    cart(a, 22, 31, disc_mark=True)


def d_satella(a):
    cart(a, 26, 28, label=False)
    a.det(rr(-19, -20, 19, 4, 2), arc(0, 2, 8, 200, 340), arc(0, 2, 13, 200, 340))


def d_pce(a):
    a.out(rpoly([(-22, -30), (14, -30), (22, -22), (22, 30), (-22, 30)], [3, 3, 3, 3, 3]))
    a.det(rr(-16, -23, 16, 5, 2), line((-22, 14), (22, 14)))
    for x in range(-16, 17, 8):
        a.det(line((x, 14), (x, 25)))


def d_sgfx(a):
    a.out(rr(-34, -14, 34, 20, 5))
    a.det(rr(-20, -9, 20, -3, 1), circ(-24, 10, 3.3), circ(24, 10, 3.3), line((-12, 10), (12, 10)))


def d_sufami(a):
    a.out(rr(-27, -16, 27, 30, 4))
    a.det(rr(-21, -11, -3, 2, 1.5), rr(3, -11, 21, 2, 1.5), line((-27, 9), (27, 9)), circ(-14, 20, 3), circ(14, 20, 3))


def d_fds(a):
    a.out(rpoly([(-25, -31), (25, -31), (25, 31), (-25, 31)], [3, 3, 3, 3]))
    a.det(rr(-15, -31, 15, -16, 1), rr(-19, -8, 19, 18, 1.5), ell(0, 25, 5, 3), line((-3, -27), (-3, -20)))


def kb_body(a, w=34, h=15, r=3):
    a.out(rr(-w, -h, w, h, r))


def d_c64(a):
    kb_body(a, 34, 16)
    a.det(line((-34, -8), (34, -8)))
    a.keys(-30, 30, -4, 3)


def d_amiga(a):
    kb_body(a, 34, 15)
    a.keys(-31, 8, -9, 3)
    a.det(rr(14, -9, 30, 7, 1.5), line((22, -9), (22, 7)), line((14, -1), (30, -1)))


def d_atari800(a):
    a.out(rr(-34, -22, 34, 24, 3))
    a.det(line((-30, -17), (30, -17)), line((-30, -13.5), (30, -13.5)), line((-30, -10), (30, -10)))
    a.keys(-30, 30, -3, 3, 5, 3.6)
    a.det(rr(-14, 14, 14, 19, 1))


def d_atarist(a):
    kb_body(a, 34, 15)
    a.keys(-31, 10, -10, 3)
    a.det(rr(16, -10, 30, 4, 1.5), line((18, 9), (28, 9)))


def d_msx(a):
    kb_body(a, 34, 16)
    a.det(rr(-30, -12, -8, -7, 1), rr(-4, -12, 18, -7, 1))
    a.keys(-31, 31, -2, 3)


def d_zxs(a):
    kb_body(a, 34, 15)
    a.keys(-31, 31, -10, 3, 5, 3.6)
    for i in range(4):
        a.det(line((22 + i * 2.4, 14.5), (27 + i * 2.4, 9)))
    a.det(line((-34, 8), (-20, 8)))


def d_cpc(a):
    kb_body(a, 34, 15)
    a.keys(-31, 8, -9, 3)
    a.det(rr(14, -9, 30, 7, 1.5), dpad(22, 0, 4.5))


def d_ody(a):
    a.out(rr(-34, -17, 34, 17, 4))
    a.det(rr(-29, -13, 29, 13, 2))
    a.keys(-26, 26, -9, 3, 5.4, 4, 1.6)


def d_vdp(a):
    a.out(rr(-34, -17, 34, 17, 4))
    a.det(rr(-20, -15, 20, -9, 1), line((-34, -4), (34, -4)))
    a.keys(-26, 26, 0, 2, 5.4, 4, 1.6)


def d_x68000(a):
    a.out(rr(-26, -33, -2, 33, 3), rr(2, -33, 26, 33, 3))
    a.det(line((-22, -22), (-6, -22)), line((-22, -17), (-6, -17)), line((6, -22), (22, -22)), line((6, -17), (22, -17)),
          circ(-14, 22, 3), circ(14, 22, 3))


def d_pc98(a):
    kb_body(a, 36, 17)
    a.det(line((-32, -9), (8, -9)), line((12, -9), (32, -9)))
    a.keys(-32, 8, -5, 3)
    a.det(dpad(21, 3, 4.5))
    a.det(rr(-32, 8, 8, 12, 1))


def d_saturn(a):
    half = [(0, -16), (20, -17), (30, -14), (35, -4), (36, 12), (32, 22), (26, 24), (21, 14), (14, 10), (0, 10)]
    a.out(sym(half, 5))
    a.det(dpad(-22, -3, 5), circ(15, -7, 2.6), circ(23, -7, 2.6), circ(31, -7, 2.6), circ(15, 1, 2.6), circ(23, 1, 2.6),
          circ(31, 1, 2.6), line((-4, -5), (4, -5)))


def d_atomiswave(a):
    cart(a, 32, 24, label=False)
    a.det(rr(-26, -17, 26, 4, 2), ell(0, -6.5, 14, 4.5))
    a.dot(0, -6.5, 1.4)


def d_jaguar(a):
    half = [(0, -17), (18, -18), (32, -15), (37, -4), (36, 14), (31, 24), (24, 24), (19, 13), (0, 13)]
    a.out(sym(half, 5))
    a.det(dpad(-25, -3, 5), circ(18, 3, 2.8), circ(24, -1.5, 2.8), circ(30, -6, 2.8))
    a.keys(-9, 9, -11, 4, 4.6, 3.2, 1.4)


def d_dos(a):
    a.out(rr(-30, -27, 30, 19, 5), rr(-13, 19, 13, 29, 2))
    a.det(rr(-24, -21, 24, 13, 2.5), line((-17, -12), (-11, -8), (-17, -4)), line((-6, -4), (4, -4)))


def d_tic(a):
    a.out(rr(-27, -27, 27, 27, 4))
    a.det(rr(-12, -10, -6, 0, 0.6), rr(6, -10, 12, 0, 0.6), line((-13, 9), (-13, 13), (13, 13), (13, 9)))


def d_pico(a):
    a.out(rr(-27, -27, 27, 27, 4))
    a.det(dpad(0, 0, 15, 10))


def d_ffplay(a):
    a.out(rr(-27, -27, 27, 27, 7))
    a.det(rpoly([(-9, -14), (-9, 14), (15, 0)], 2.5))


def d_search(a):
    handle = rot([(20, -3.5), (38, -3.5), (38, 3.5), (20, 3.5)], 45)
    a.out(circ(-7, -7, 20), rpoly([(x - 7, y - 7) for x, y in handle], 2))
    a.det(arc(-7, -7, 14, 195, 260))


def d_ports(a):
    a.out(rr(-6, -29, 29, 29, 5), line((-33, 0), (7, 0)), line((-3, -9), (7, 0), (-3, 9)))
    a.det(line((15, -20), (15, 20)))


def d_doom(a):
    a.out(circ(0, 0, 31, 96))
    pts = [(25 * math.cos(math.radians(-90 + 144 * i)), 25 * math.sin(math.radians(-90 + 144 * i))) for i in range(5)]
    a.det((pts, True))


def d_wolf(a):
    a.out(rr(-34, -30, 34, 30, 3))
    a.det(rr(-14, -11, 14, 11, 1))
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        a.det(line((sx * 14, sy * 11), (sx * 34, sy * 30)))


def d_quake(a):
    a.out(circ(0, -4, 25, 96))
    a.out(rpoly([(-5, 20.5), (5, 20.5), (0, 35)], 1))
    a.det(circ(0, -4, 11))


def d_openbor(a):
    a.out(rpoly(star(0, 0, 33, 20, 8), 2))
    a.det(circ(0, 0, 7))


def d_chai(a):
    pts = []
    for i in range(72):
        t = 2 * math.pi * i / 72
        pts.append((2 * 16 * math.sin(t) ** 3 * 1.05, -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) * 2.0 + 3))
    a.out((pts, True))


def d_easyrpg(a):
    top = [(26 * math.cos(math.radians(180 + 180 * i / 20)), -2 + 18 * math.sin(math.radians(180 + 180 * i / 20))) for i in range(21)]
    a.out(rr(-26, -2, 26, 28, 3), (top, True))
    a.det(rr(-4, -5, 4, 8, 1.5), line((-26, 8), (26, 8)))


def d_scummvm(a):
    a.out(rpoly([(-30, -26), (30, -26), (30, 14), (8, 14), (-10, 30), (-8, 14), (-30, 14)], [6, 6, 6, 1, 1, 1, 6]))
    a.det(circ(-12, -6, 2.6), circ(0, -6, 2.6), circ(12, -6, 2.6))


def abxy(a, x, y, d=3.8, r=1.7):
    """Four face buttons in a diamond around (x, y)."""
    for dx, dy in ((0, -d), (d, 0), (0, d), (-d, 0)):
        a.btn(x + dx, y + dy, r)


def draw_3ds(a):
    a.out(rr(-34, -32, 34, 32, 5))
    a.det(line((-34, 0), (34, 0)), line((-34, 2.5), (34, 2.5)), rr(-19, -27, 19, -5, 1.5), rr(-14, 7, 14, 28, 1.5),
          circ(-24, 11, 4.5), circ(-24, 11, 2), dpad(-24, 23, 3.8))
    abxy(a, 24, 15)


def d_dsi(a):
    a.out(rr(-31, -32, 31, 32, 2.5))
    a.det(line((-31, 0), (-3.2, 0)), line((3.2, 0), (31, 0)), circ(0, 0, 3.2), rr(-17, -28, 17, -7, 1.5), rr(-14, 7, 14, 28, 1.5),
          dpad(-23, 15, 4.2), circ(-23, 26, 2.2))
    abxy(a, 23, 16)
    a.dot(0, 0, 1)
    a.dot(-25, -17, 1.3)
    a.dot(25, -17, 1.3)


def d_fbneo(a):
    cab(a)
    a.det(line((-2, -19), (-7, -19), (-7, -11)), line((-7, -15), (-3, -15)), line((2, -19), (2, -11)),
          line((2, -19), *arc(5, -17, 2, -90, 90, 12)[0], (2, -15)), line((2, -15), *arc(5.5, -13, 2, -90, 90, 12)[0], (2, -11)))


def d_gamate(a):
    """Landscape: the screen in the middle, the D-pad left of it under a speaker grille, B and A on a diagonal right of
    it, Start and Select below it."""
    a.out(rr(-35, -22, 35, 22, 8))
    a.det(rr(-13, -18, 13, 8, 2), rr(-9.5, -14.5, 9.5, 4.5, 1), dpad(-24, 9, 5), circ(20.5, 8.5, 3), circ(27.5, 1, 3),
          rr(-8, 13, -2, 16, 1.4), rr(2, 13, 8, 16, 1.4))
    for y in (-14, -9, -4):
        a.det(line((-28, y), (-20, y)))


def d_gametank(a):
    """A tall, hard-edged box: a cartridge standing in the top slot, vents down both sides, two controller ports at the
    front bottom."""
    a.out(rr(-26, -12, 26, 30, 1), rpoly([(-12, -12), (-12, -33), (12, -33), (12, -12)], [0, 1, 1, 0]))
    a.det(line((-12, -29), (12, -29)), rr(-8, -25.5, 8, -15.5, 1))
    for y in range(-6, 10, 5):
        a.det(line((-22, y), (-16, y)), line((16, y), (22, y)))
    for x in (-10, 10):
        a.det(rpoly([(x - 6, 18), (x + 6, 18), (x + 4.5, 24), (x - 4.5, 24)], 1.2))


def d_j2me(a):
    a.out(rr(-17, -33, 17, 33, 6))
    a.det(line((-4, -29), (4, -29)), rr(-12, -25, 12, -8, 1.5), rr(-14, -3.5, -8.5, -0.5, 1), rr(8.5, -3.5, 14, -0.5, 1),
          circ(0, -2, 2.8))
    for row in range(4):
        for col in range(3):
            x, y = -9 + col * 9, 4 + row * 6
            a.det(rr(x - 3, y, x + 3, y + 4, 1))


def d_loopy(a):
    """From the front: a cartridge standing in the top slot, the eject button, the seal lid with its window and the long
    sticker slot."""
    a.out(rr(-34, -6, 34, 24, 7), rpoly([(-22, -6), (-22, -25), (0, -25), (0, -6)], [0, 2.5, 2.5, 0]))
    a.det(rr(-18, -21, -4, -12, 1.5), circ(-24, 6, 3.6), rr(-15, 4, -10, 8, 1), rr(6, -1, 28, 12, 2),
          ell(17, 5.5, 5.5, 3.5), rr(-22, 16, 22, 19.5, 1.5))


def draw_mkxp_z(a):
    """A round shield with two crossed swords behind it, the swords' parts drawn only outside the shield."""
    R, w = 20, 3.4
    t0 = math.sqrt(R * R - w * w)  # where a blade's edges meet the shield
    grip = -36 + math.sqrt(2.8 ** 2 - 2 ** 2)  # where a grip's sides meet its pommel
    for side in (1, -1):  # tip at the top right, then its mirror at the top left

        def p(t, s):
            return (side * (t + s) * math.sqrt(0.5), (s - t) * math.sqrt(0.5))

        a.out(line(p(t0, -w), p(32, -w), p(38, 0), p(32, w), p(t0, w)),
              line(p(-t0, -w), p(-26, -w)), line(p(-t0, w), p(-26, w)),
              rpoly([p(-26, -9), p(-26, 9), p(-29.5, 9), p(-29.5, -9)], 1.2), circ(*p(-36, 0), 2.8),
              line(p(-29.5, -2), p(grip, -2)), line(p(-29.5, 2), p(grip, 2)))
    a.out(circ(0, 0, R, 96))
    a.det(circ(0, 0, 15.5, 96), circ(0, 0, 4.5))
    a.dot(0, 0, 1.4)
    for x, y in ((11, 0), (-11, 0), (0, 11), (0, -11)):
        a.dot(x, y, 1.1)


def d_pcfx(a):
    a.out(rr(-17, -33, 17, 33, 3))
    a.det(line((-17, -19), (17, -19)), rpoly([(-4, -19), (-4, -25), (4, -25), (4, -19)], [0, 1, 1, 0]), line((-7, -19), (-7, 33)),
          line((7, -19), (7, 33)), rr(-4, -15, 4, -9, 1), rr(-4, 12, 4, 15, 1), rr(-4, 19, 4, 22, 1))
    a.btn(0, -3, 2)
    a.btn(0, 4, 2)


def d_coco(a):
    kb_body(a, 34, 18)
    a.det(line((-22, -14), (22, -14)), line((-22, -10.5), (22, -10.5)), rr(-30, -6, 30, 15, 1.5))
    a.keys(-27, 27, -3.5, 2, 7, 4, 2)
    a.det(rr(-26, 8.5, -19, 12.5, 0.6), rr(-17, 8.5, 17, 12.5, 0.6), rr(19, 8.5, 26, 12.5, 0.6))  # a key, the space bar, a key


def d_vic20(a):
    kb_body(a, 34, 16)
    a.det(line((-34, -8), (34, -8)))
    a.keys(-31, 15, -4, 3)
    for i in range(4):
        a.det(rr(20, -4 + i * 4.5, 30, -1 + i * 4.5, 0.6))


DRAW = {name[2:]: fn for name, fn in list(globals().items()) if name.startswith("d_")}
DRAW.update({"3ds": draw_3ds, "fake08": d_pico, "mkxp-z": draw_mkxp_z})  # ids that aren't Python names, and a reused drawing


# ---- rendering ----

def mask_of(shapes, width, dots=()):
    m = Image.new("L", (W * SS, H * SS), 0)
    d = ImageDraw.Draw(m)
    w = max(1, round(width * SS))
    for pts, closed in shapes:
        p = [((CX + x) * SS, (CY + y) * SS) for x, y in pts]
        if closed:
            p = p + [p[0]]
        if len(p) < 2 or all(q == p[0] for q in p):
            continue
        d.line(p, fill=255, width=w, joint="curve")
        for q in (p[0], p[-1]):
            d.ellipse((q[0] - w / 2, q[1] - w / 2, q[0] + w / 2, q[1] + w / 2), fill=255)
    for x, y, r in dots:
        d.ellipse(((CX + x - r) * SS, (CY + y - r) * SS, (CX + x + r) * SS, (CY + y + r) * SS), fill=255)
    return m.resize((W, H), Image.LANCZOS)


def swirls(seed):
    import random
    rng = random.Random(seed)
    img = Image.new("RGB", (W * 3, H * 3), (8, 8, 8))
    d = ImageDraw.Draw(img)
    for _ in range(8):
        x, y, R = rng.uniform(0, W * 3), rng.uniform(0, H * 3), rng.uniform(40, 110)
        r = R
        while r > 6:
            d.ellipse((x - r, y - r, x + r, y + r), fill=(8, 8, 8), outline=(44, 44, 40) if rng.random() < 0.5 else (28, 28, 26), width=4)
            r -= 14
    return img.resize((W, H), Image.LANCZOS)


def corner_mask():
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, W - 1, H - 1), FRAME_R, fill=255)
    return m


def title_font(text, font_path):
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    for size in range(TITLE_SIZE, MIN_TITLE - 1, -1):
        font = ImageFont.truetype(font_path, size)
        if d.textlength(text, font=font) <= TITLE_WIDTH:
            return font
    raise ValueError(f"{text!r} is too wide for the card even at {MIN_TITLE}px")


def render(name, label, font_path, look="n"):
    """The icon of drawing `name` with the title `label`, RGBA W x H; look is "n" (normal) or "s" (selected)."""
    ink, ink_w, det, det_w, k, radius = LINE[look]
    art = Art()
    DRAW[name.lower()](art)
    img = swirls(zlib.crc32(name.encode()))
    outer = mask_of(art.outer, ink_w)
    detail = mask_of(art.detail, det_w, art.dots)
    blur = outer.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * k)))
    img.paste(Image.new("RGB", (W, H), (255, 200, 90)), mask=blur)
    img.paste(Image.new("RGB", (W, H), det), mask=detail)
    img.paste(Image.new("RGB", (W, H), ink), mask=outer)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 4, W - 5, H - 5), 9, outline=GOLD if look == "s" else CREAM, width=3 if look == "s" else 2)
    d.line((14, DIVIDER_Y, W / 2 - 8, DIVIDER_Y), fill=GOLD, width=1)
    d.line((W / 2 + 8, DIVIDER_Y, W - 14, DIVIDER_Y), fill=GOLD, width=1)
    z.triforce(d, W / 2, DIVIDER_Y, 6, GOLD)
    font = title_font(label, font_path)
    tw = d.textlength(label, font=font)
    ty = TITLE_Y + (TITLE_SIZE - font.size) // 2
    d.text(((W - tw) / 2 + 1, ty + 1), label, font=font, fill=(0, 0, 0))
    d.text(((W - tw) / 2, ty), label, font=font, fill=CREAM)
    img = img.convert("RGBA")
    img.putalpha(corner_mask())
    return img


def labels():
    """{icon id: title}: systems.json's short name for the system whose spruce ROM folder is the id, else LABELS."""
    with open(os.path.join(store.REPO_DATA, "systems.json"), encoding="utf-8") as f:
        systems = json.load(f)
    out = {}
    for system in systems:
        folder = (system.get("folders") or {}).get("spruce")
        if folder:
            out.setdefault(folder.lower(), system["short"])
    return {**out, **LABELS}


def icon_names(base):
    """The icon file names (without .png) of the base theme's icons/."""
    return sorted({f[:-4] for f in os.listdir(os.path.join(base, "icons")) if f.endswith(".png")} | set(EXTRA_ICONS))


def contact_sheet(icons, path, cols=9, pad=10):
    rows = math.ceil(len(icons) / cols)
    sheet = Image.new("RGB", (pad + cols * (W + pad), pad + rows * (H + pad)), (60, 60, 60))
    for i, im in enumerate(icons):
        sheet.paste(im, (pad + i % cols * (W + pad), pad + i // cols * (H + pad)), im)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sheet.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default=BASE, help="the ToTK base theme folder (read only)")
    ap.add_argument("--sheet", action="store_true", help="also write contact sheets to the cache")
    ap.add_argument("ids", nargs="*", help="icon ids (default: every icon of the base theme)")
    args = ap.parse_args()
    font_path = os.path.join(args.base, "HYLIA.TTF")
    names = icon_names(args.base)
    missing = [n for n in names if n.lower() not in DRAW]
    if missing:
        sys.exit(f"no drawing for: {', '.join(missing)}")
    titles = labels()
    chosen = args.ids or names
    normal, selected = [], []
    for name in chosen:
        if name not in names:
            sys.exit(f"{name}: not an icon of the base theme")
        label = titles.get(name.lower()) or sys.exit(f"{name}: no title")
        for look, folder, bucket in (("n", OUT, normal), ("s", os.path.join(OUT, "sel"), selected)):
            im = render(name, label, font_path, look)
            os.makedirs(folder, exist_ok=True)
            z.palette_image(im).save(os.path.join(folder, f"{name}.png"), optimize=True)
            bucket.append(im)
    if args.sheet:
        cache = os.path.join(store.cache_dir(), "theme-art", "zelda-icons")
        contact_sheet(normal, os.path.join(cache, "sheet.png"))
        contact_sheet(selected, os.path.join(cache, "sheet-sel.png"))
        print(os.path.join(cache, "sheet.png"))
        print(os.path.join(cache, "sheet-sel.png"))


if __name__ == "__main__":
    main()
