#!/usr/bin/env python3
"""Draw the Art Book Next collection art in src/sync_roms/data/themes/art-book-next/art/ (needs Pillow).

Each image is the theme's slanted colour band (452x1080) with a hand-drawn outline in the style of the theme's
artwork-outline set: off-white strokes about 6px wide with slightly rough edges, 250-300px across, low on the band.
Lines are steady and meet exactly: a line that stops at a shape is cut at its outline (Pen.inside), and a shape in
front of another hides it (opaque).

    python tools/gen_theme_art.py [id ...]     # all of them, or just the ids given
"""
import contextlib
import html
import json
import math
import os
import random
import sys
import zlib

from PIL import Image, ImageChops, ImageDraw, ImageFilter

OUT = os.path.join(os.path.dirname(__file__), "..", "src", "sync_roms", "data", "themes", "art-book-next", "art")
W, H = 452, 1080
BAND = (112.424, 452.245, 0.10409)  # the theme's system-art mask: left and right edge at the top, and their slant
INK = (230, 230, 231)
SS = 4            # supersampling
STROKE = 5.8      # px, before the edge texture
CENTER = (243, 825)
UNIT = 3.3        # px per drawing unit; drawings are made in a box of about -50..50, y down


def spline(pts, closed=False, n=14):
    """Points along a Catmull-Rom spline through pts."""
    k = len(pts)
    out = []
    for i in range(k if closed else k - 1):
        p0 = pts[(i - 1) % k] if closed or i > 0 else pts[0]
        p1, p2 = pts[i], pts[(i + 1) % k]
        p3 = pts[(i + 2) % k] if closed or i + 2 < k else pts[-1]
        for j in range(n):
            t = j / n
            out.append(tuple(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                                    + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(p0, p1, p2, p3)))
    if not closed:
        out.append(pts[-1])
    return out


def rounded(pts, r, closed=True):
    """pts as a polyline with its corners rounded by r."""
    if r <= 0:
        return list(pts)
    k = len(pts)
    out = []
    for i in range(k):
        b = pts[i]
        if not closed and i in (0, k - 1):
            out.append(b)
            continue
        a, c = pts[i - 1], pts[(i + 1) % k]
        la, lc = math.dist(a, b), math.dist(b, c)
        ra, rc = min(r, la / 2), min(r, lc / 2)
        s = (b[0] + (a[0] - b[0]) * ra / la, b[1] + (a[1] - b[1]) * ra / la)
        e = (b[0] + (c[0] - b[0]) * rc / lc, b[1] + (c[1] - b[1]) * rc / lc)
        for j in range(7):
            t = j / 6
            out.append(((1 - t) ** 2 * s[0] + 2 * t * (1 - t) * b[0] + t * t * e[0],
                        (1 - t) ** 2 * s[1] + 2 * t * (1 - t) * b[1] + t * t * e[1]))
    return out


def arc(cx, cy, rx, ry, a0, a1, rot=0):
    """Points on an ellipse from angle a0 to a1 (degrees; 0 is right, 90 is down)."""
    n = max(4, int(abs(a1 - a0) / 6))
    cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
    return out


def turn(pts, deg, cx=0, cy=0):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in pts]


def mirror(pts):
    return [(-x, y) for x, y in pts]


def star(cx, cy, R, r, n=5, rot=-90):
    return [(cx + (R if i % 2 == 0 else r) * math.cos(math.radians(rot + i * 180 / n)),
             cy + (R if i % 2 == 0 else r) * math.sin(math.radians(rot + i * 180 / n))) for i in range(2 * n)]


class Pen:
    """Collects strokes: (points, closed, opaque, clip) in drawing units. An opaque shape hides what was drawn before
    it; clip is the shape the stroke is cut off at, if any."""

    def __init__(self):
        self.strokes = []
        self.clip = None

    def path(self, pts, closed=False, opaque=False):
        self.strokes.append((list(pts), closed, opaque, self.clip))

    def fill(self, pts):
        """A solid shape, for the rare mark that is not a line."""
        self.strokes.append((list(pts), True, "ink", self.clip))

    @contextlib.contextmanager
    def inside(self, shape):
        """Strokes drawn in this block stop at shape's outline."""
        self.clip = list(shape)
        yield
        self.clip = None

    def l(self, pts, r=2.5):
        self.path(rounded(pts, r, closed=False))

    def pg(self, pts, r=2.5, opaque=False):
        self.path(rounded(pts, r), True, opaque)

    def c(self, pts):
        self.path(spline(pts))

    def cc(self, pts):
        self.path(spline(pts, closed=True), True)

    def o(self, cx, cy, rx, ry=None, rot=0, opaque=False):
        self.path(arc(cx, cy, rx, ry or rx, 0, 354, rot), True, opaque)

    def rr(self, x0, y0, x1, y1, r=3, rot=0, opaque=False):
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        self.pg(turn(pts, rot, (x0 + x1) / 2, (y0 + y1) / 2) if rot else pts, r, opaque)

    def sparkle(self, cx, cy, r):
        self.pg(star(cx, cy, r, r * 0.3, 4), 0.8)

    def dash(self, pts, on=7, off=6):
        pts = spline(pts, n=24)
        run, dist, drawing = [pts[0]], 0, True
        for a, b in zip(pts, pts[1:]):
            dist += math.dist(a, b)
            if drawing:
                run.append(b)
            if dist >= (on if drawing else off):
                if drawing:
                    self.path(run)
                run, dist, drawing = [b], 0, not drawing
        if drawing and len(run) > 1:
            self.path(run)

    def runs(self, pts, keep):
        """The parts of pts where keep(x, y) holds, as separate strokes."""
        run = []
        for q in pts:
            if keep(*q):
                run.append(q)
            else:
                if len(run) > 1:
                    self.path(run)
                run = []
        if len(run) > 1:
            self.path(run)


# ---------------------------------------------------------------- drawings

def action_classics(p):  # sword
    p.pg([(0, -50), (6.5, -40), (6.5, 18), (-6.5, 18), (-6.5, -40)], 1.5)
    p.l([(0, -36), (0, 12)])
    p.rr(-21, 18, 21, 26)
    p.rr(-4.5, 26, 4.5, 41, 1.5)
    p.o(0, 46.5, 5.5)


def adventure(p):  # compass
    p.o(0, 6, 39)
    p.o(0, 6, 31)
    p.o(0, -39.5, 6)
    p.pg(turn([(0, -20), (8, 6), (0, 32), (-8, 6)], 28, 0, 6), 1)
    p.l(turn([(-8, 6), (8, 6)], 28, 0, 6))
    for a in range(0, 360, 90):
        p.l(turn([(0, -24), (0, -19)], a, 0, 6))


def fighting(p):  # versus
    p.pg(star(0, 0, 48, 37, 12), 1)
    p.l([(-27, -15), (-15, 15), (-3, -15)], 1)
    p.path(arc(15, -7.5, 9.5, 7.5, 325, 90) + arc(15, 7.5, 9.5, 7.5, 270, 505)[1:])


def horror(p):  # ghost
    p.cc([(-31, 38), (-32, 0), (-27, -26), (-11, -44), (9, -46), (26, -32), (32, -4), (32, 38), (24, 31), (16, 39),
          (8, 31), (0, 39), (-8, 31), (-16, 39), (-24, 31)])
    p.o(-10, -15, 4.5, 7.5)
    p.o(10, -15, 4.5, 7.5)
    p.o(0, 6, 5.5, 7.5)


def platformers(p):  # platforms, a jump and a coin
    p.rr(-48, 26, -12, 38)
    p.rr(-4, -2, 34, 10)
    p.rr(-40, -36, -6, -24)
    p.dash([(-30, 18), (-26, -2), (-12, -15), (8, -10)])
    p.o(26, -30, 10)
    p.l([(26, -35), (26, -25)])


def puzzle(p):  # jigsaw piece
    p.path(rounded([(-36, -20), (-12, -20)], 0, False) + arc(-6, -30, 10, 10, 127, 413)
           + [(0, -20), (24, -20), (24, 4)] + arc(34, 10, 11.7, 11.7, 217, 503)
           + [(24, 16), (24, 40), (0, 40)] + arc(-6, 30, 10, 10, 53, -233)
           + [(-12, 40), (-36, 40), (-36, 16)] + arc(-26, 10, 11.7, 11.7, 149, -149) + [(-36, 4)], True)


def racing(p):  # chequered flag
    p.l([(-32, -44), (-22, 48)])
    p.o(-32.5, -47.5, 3.2)
    top = [(-31, -38), (-10, -45), (12, -35), (38, -42)]
    bottom = [(-27, 4), (-6, -3), (16, 7), (42, 0)]
    p.c(top)
    p.c(bottom)
    p.l([top[-1], bottom[-1]])
    mid = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(top, bottom)]
    p.c(mid)
    st, sb = spline(top), spline(bottom)
    for f in (1 / 3, 2 / 3):
        i = int(f * (len(st) - 1))
        p.l([st[i], sb[i]])


def rhythm(p):  # beamed notes
    p.o(-22, 34, 11.5, 8.5, -20)
    p.o(25, 24, 11.5, 8.5, -20)
    p.l([(-11.5, 31), (-11.5, -30)])
    p.l([(35.5, 21), (35.5, -40)])
    p.pg([(-11.5, -31), (35.5, -41), (35.5, -28), (-11.5, -18)], 1)


def rpg(p):  # potion
    p.rr(-10, -47, 10, -37, 3)
    p.path([(6.5, -37)] + arc(0, 14, 32, 32, 281.5, 618.5) + [(-6.5, -37)])
    with p.inside(arc(0, 14, 32, 32, 0, 354)):
        p.c([(-36, 7), (-12, 1), (8, 10), (36, 3)])
    p.o(-10, 25, 4.5)
    p.o(10, 21, 3.2)
    p.o(4, 35, 3.2)


def sports(p):  # football
    p.o(0, 0, 40)
    pent = star(0, 0, 14, 14 * math.cos(math.radians(36)), 5)[::2]
    p.pg(pent, 1)
    for i, (x, y) in enumerate(pent):
        a = -90 + i * 72
        j = (26 * math.cos(math.radians(a)), 26 * math.sin(math.radians(a)))
        p.l([(x, y), j])
        for d in (-21, 21):
            p.l([j, (40 * math.cos(math.radians(a + d)), 40 * math.sin(math.radians(a + d)))])


def strategy_tactics(p):  # rook
    p.pg([(-23, -46), (-13, -46), (-13, -38), (-5, -38), (-5, -46), (5, -46), (5, -38), (13, -38), (13, -46),
          (23, -46), (23, -24), (-23, -24)], 1.5)
    p.l([(-16, -24), (-20, 30)])
    p.l([(16, -24), (20, 30)])
    p.l([(-17, -12), (17, -12)])
    p.l([(-19.5, 18), (19.5, 18)])
    p.rr(-30, 30, 30, 45, 3)


def surprise(p):  # gift
    p.rr(-32, -2, 32, 45, 2.5)
    p.rr(-38, -17, 38, -2, 2.5)
    p.l([(-6, -17), (-6, 45)])
    p.l([(6, -17), (6, 45)])
    p.cc([(-2, -19), (-12, -36), (-30, -38), (-32, -27), (-18, -19)])
    p.cc([(2, -19), (12, -36), (30, -38), (32, -27), (18, -19)])
    p.l([(-16, -50), (-20, -58)])
    p.l([(0, -46), (0, -56)])
    p.l([(16, -50), (20, -58)])


def backlog(p):  # pile of games
    for x, y in ((-3, -33), (4, -11), (-2, 11)):
        p.rr(x - 33, y, x + 33, y + 22, 3)
        p.rr(x - 20, y + 6, x + 8, y + 16, 2)


def benchmarks(p):  # gauge
    dial = arc(0, 14, 42, 42, 180, 360) + rounded([(42, 14), (42, 28), (-42, 28), (-42, 14)], 4, False)[1:-1]
    p.path(dial, True)
    with p.inside(dial):
        for a in range(210, 331, 30):
            p.l(turn([(34, 14), (50, 14)], a, 0, 14))
    p.l(turn([(0, 14), (28, 14)], 315, 0, 14))
    p.o(0, 14, 5, opaque=True)


def completed(p):  # trophy
    p.o(-24, -26, 12, 11)
    p.o(24, -26, 12, 11)
    p.l([(-4, 0), (-4, 20)])
    p.l([(4, 0), (4, 20)])
    p.path(rounded([(-22, -20), (-22, -44), (22, -44), (22, -20)], 3, False) + arc(0, -20, 22, 26, 0, 180)[1:-1],
           True, opaque=True)
    p.pg(star(0, -22, 10, 4.3), 0.8)
    p.rr(-12, 20, 12, 28, 2.5)
    p.rr(-22, 28, 22, 42, 3)


def decades(p):  # calendar
    p.rr(-36, -34, 36, 42, 5)
    p.l([(-36, -15), (36, -15)])
    for x in (-18, 18):
        p.rr(x - 3.5, -44, x + 3.5, -26, 3.5, opaque=True)
    for y in (2, 24):
        for x in (-21, 0, 21):
            p.rr(x - 5, y - 5, x + 5, y + 5, 2)


def favorites(p):  # hearts
    lobe = math.degrees(math.atan2(-math.sqrt(21 ** 2 - 19 ** 2), 19)) + 360  # where the two lobes meet
    side = math.degrees(math.atan2(56, 19) + math.acos(21 / math.hypot(19, 56)))  # where a lobe turns to the point
    half = arc(-19, -12, 21, 21, lobe, side) + [(0, 44)]
    heart = half + mirror(half)[-2:0:-1]
    p.path([(x - 4, y + 4) for x, y in heart], True)
    p.path(turn([(40 + x * 0.3, -40 + y * 0.3) for x, y in heart], 14, 40, -40), True)


def hacks_homebrew(p):  # spanner
    handle, jaw = math.degrees(math.asin(8 / 18)), math.degrees(math.asin(6.5 / 18))
    right = arc(0, -28, 18, 18, 90 - handle, jaw - 90)
    top = right[-1][1]
    p.path(right + rounded([(6.5, top), (6.5, -31), (-6.5, -31), (-6.5, top)], 2.5, False)[1:-1] + mirror(right)[::-1]
           + arc(0, 39, 8, 8, 180, 0), True)
    p.o(0, 38, 2.6)


def hard_mode(p):  # skull
    skull = arc(0, -8, 32, 30, 150, 390) + rounded([(27.7, 7), (18, 20), (18, 40), (-18, 40), (-18, 20), (-27.7, 7)],
                                                   4, False)[1:-1]
    p.path(skull, True)
    p.o(-12, -6, 8, 9)
    p.o(12, -6, 8, 9)
    p.pg([(0, 7), (5, 17), (-5, 17)], 1.5)
    with p.inside(skull):
        p.l([(-40, 27), (40, 27)])
    for x in (-9, 0, 9):
        p.l([(x, 27), (x, 40)])


def holiday(p):  # snowflake
    for a in range(0, 360, 60):
        p.l(turn([(0, 0), (0, -44)], a))
        p.l(turn([(-9, -37), (0, -27), (9, -37)], a), 1)
        p.l(turn([(-5, -19), (0, -13), (5, -19)], a), 1)


def imports(p):  # globe on a stand
    cx, cy, tilt = -2, -8, 20
    p.path(arc(cx, cy, 38, 38, 290, 470))
    for a in (290, 110):
        p.l(turn([(cx, cy), (cx + 38, cy)], a, cx, cy))
    globe = arc(cx, cy, 30, 30, 0, 354)
    p.path(globe, True, opaque=True)
    with p.inside(globe):
        for y in (-16, 0, 16):
            p.l(turn([(cx - 40, cy + y), (cx + 40, cy + y)], tilt, cx, cy))
    p.o(cx, cy, 13, 30, tilt)
    p.l([(cx, cy + 38), (cx, cy + 46)])
    p.rr(cx - 18, cy + 46, cx + 18, cy + 54, 3)


def kids(p):  # teddy bear
    p.o(-25, -22, 11)
    p.o(25, -22, 11)
    p.o(0, 6, 32, 28, opaque=True)
    for x in (-12, 12):
        p.o(x, -4, 2.2)
        p.o(x, -4, 0.8)
    p.o(0, 16, 14, 11)
    p.o(0, 12, 2.2)
    p.o(0, 12, 0.8)
    p.l([(0, 14.2), (0, 19)])
    p.c([(-5, 18), (-2.5, 21), (0, 19), (2.5, 21), (5, 18)])


def late_night(p):  # crescent moon and stars
    a, b = math.degrees(math.acos(20 / 36)), math.degrees(math.acos(2 / 30))  # where the two circles cross
    moon = turn(arc(0, 0, 36, 36, a, 360 - a) + arc(18, 0, 30, 30, 360 - b, b)[1:-1], -32)
    p.path([(x - 6, y + 4) for x, y in moon], True)
    p.sparkle(10, -4, 9)
    p.sparkle(30, -8, 5)
    p.sparkle(16, -30, 4.5)


def now_playing(p):  # gamepad
    p.pg([(-24, -24), (24, -24), (38, -17), (45, 18), (37, 32), (26, 28), (16, 10), (-16, 10), (-26, 28), (-37, 32),
          (-45, 18), (-38, -17)], 7)
    p.pg([(-25, -15), (-19, -15), (-19, -9), (-13, -9), (-13, -3), (-19, -3), (-19, 3), (-25, 3), (-25, -3),
          (-31, -3), (-31, -9), (-25, -9)], 1)
    p.o(15, 0, 4.5)
    p.o(26, -9, 4.5)
    p.l([(-6, -6), (-2, -6)])
    p.l([(2, -6), (6, -6)])


def soundtracks(p):  # headphones
    p.path(arc(0, 0, 37, 40, 180, 360))
    p.path(arc(0, 0, 31, 34, 180, 360))
    for x in (-1, 1):
        p.rr(x * 18, 2, x * 28, 26, 3)
        p.rr(x * 26, -4, x * 42, 32, 5, opaque=True)


def wishlist(p):  # bookmark
    p.pg([(-22, -46), (22, -46), (22, 46), (0, 27), (-22, 46)], 2.5)
    p.pg(star(0, -16, 11, 4.7), 0.8)


def recently_added(p):  # tray and a down arrow
    p.pg([(-8, -46), (8, -46), (8, -12), (20, -12), (0, 14), (-20, -12), (-8, -12)], 1.5)
    p.pg([(-36, 10), (-22, 10), (-15, 22), (15, 22), (22, 10), (36, 10), (36, 40), (-36, 40)], 2.5)


def all_time_best(p):  # crown
    p.pg([(-25, 30), (-34, -12), (-17, 6), (0, -26), (17, 6), (34, -12), (25, 30)], 1.5)
    for x, y in ((-34, -12), (0, -26), (34, -12)):
        p.o(x, y, 5, opaque=True)
    p.rr(-33, 22, 33, 38, 3, opaque=True)
    p.o(0, 30, 3)


def replay(p):  # looping arrow
    ro, ri, tail, head = 40, 27, -30, 250
    rm = (ro + ri) / 2
    at = lambda r, a: (r * math.cos(math.radians(a)), r * math.sin(math.radians(a)))
    tip = turn([(rm, 24)], head)[0]  # straight on from the middle of the arrowhead's base
    p.path(arc(0, 0, ro, ro, tail, head) + [at(ro + 6.5, head), tip, at(ri - 6.5, head)]
           + arc(0, 0, ri, ri, head, tail), True)


def on_hold(p):  # pause symbol
    p.o(0, 0, 40)
    p.rr(-18, -20, -6, 20, 3.5)
    p.rr(6, -20, 18, 20, 3.5)


def party(p):  # dice
    def die(cx, cy, h, rot, pips, opaque=False):
        p.rr(cx - h, cy - h, cx + h, cy + h, 6, rot=rot, opaque=opaque)
        for x, y in turn([(cx + dx, cy + dy) for dx, dy in pips], rot, cx, cy):
            p.o(x, y, 2.2)
            p.o(x, y, 0.8)

    die(15, -13, 19, 12, [(-9.5, -9.5), (0, 0), (9.5, 9.5)])
    die(-13, 13, 21, -10, [(-10.5, -10.5), (10.5, -10.5), (0, 0), (-10.5, 10.5), (10.5, 10.5)], opaque=True)


def cards(p):  # hand of cards
    card = [(-16, -30), (16, -30), (16, 18), (-16, 18)]
    for a in (-22, 22):
        p.pg(turn(card, a, 0, 38), 4, opaque=True)
    p.pg([(x, y + 13) for x, y in card], 4, opaque=True)
    p.pg([(0, -7), (8, 7), (0, 21), (-8, 7)], 1)


def mystery(p):  # magnifying glass
    p.rr(-2.6, 14.9, 43.4, 25.9, 5, rot=45)
    p.o(-10, -10, 30, opaque=True)
    p.path(arc(-10, -10, 20, 20, 195, 255))


def ninja(p):  # shuriken
    p.pg(star(0, 0, 42, 12.5, 4), 1)
    p.o(0, 0, 5)
    for a in (45, 225):
        p.path(arc(0, 0, 30, 30, a - 22, a + 22))


def mecha(p):  # robot head
    p.rr(21, 0, 33, 11, 2)
    p.rr(-33, 0, -21, 11, 2)
    half = [(0, -18), (18, -12), (26, -4), (26, 16), (19, 26), (12, 36)]
    p.pg(half + mirror(half)[:0:-1], 2, opaque=True)
    blade = [(0, -32), (0, -20), (34, -40), (38, -52)]
    p.pg(blade, 1, opaque=True)
    p.pg(mirror(blade), 1, opaque=True)
    p.pg([(-6, -41), (6, -41), (6, -12), (0, -5), (-6, -12)], 1.5, opaque=True)
    eye = [(5, 3), (20, -2), (20, 6), (5, 9)]
    p.pg(eye, 1)
    p.pg(mirror(eye), 1)
    chin = rounded([(-8, 24), (8, 24), (5, 42), (-5, 42)], 1.5)
    p.path(chin, True, opaque=True)
    with p.inside(chin):
        p.l([(-12, 33), (12, 33)])


def sci_fi(p):  # flying saucer
    p.path([(-11, -10), (11, -10)] + arc(0, 40, 26, 7, 0, 180), True)
    p.path(arc(0, -20, 16, 16, 180, 360), True)
    p.o(0, -14, 38, 10.5, opaque=True)
    for x, y in ((-21, -14), (0, -12.5), (21, -14)):
        p.o(x, y, 2.6)


def halloween(p):  # jack-o'-lantern
    p.pg([(-5, -20), (-7, -38), (4, -41), (5, -20)], 2)
    p.o(-24, 8, 19, 29)
    p.o(24, 8, 19, 29)
    p.o(0, 8, 27, 33, opaque=True)
    eye = [(13, -13), (22, 2), (4, 2)]
    p.pg(eye, 1)
    p.pg(mirror(eye), 1)
    p.pg([(-21, 12), (-11, 21), (0, 12), (11, 21), (21, 12), (11, 31), (0, 22), (-11, 31)], 1)


def prototypes(p):  # traffic cone
    cone = rounded([(-26, 34), (-7, -44), (7, -44), (26, 34)], 4, False)
    p.path(cone)
    with p.inside(cone):
        for y in (-20, -8, 8, 20):
            p.l([(-40, y), (40, y)])
    p.rr(-37, 34, 37, 44, 3)


def tony_hawk(p):  # skateboard
    mid = rounded([(-46, -11), (-31, 0), (31, 0), (46, -11)], 9, False)

    def side(d):
        out = []
        for i, (x, y) in enumerate(mid):
            a, b = mid[max(i - 1, 0)], mid[min(i + 1, len(mid) - 1)]
            n = math.dist(a, b)
            out.append((x - (b[1] - a[1]) / n * d, y + (b[0] - a[0]) / n * d))
        return out

    tip = math.degrees(math.atan2(11, 15))
    for x in (-19, 19):
        p.l([(x - 6, -2), (x - 6, 3), (x - 3, 13), (x + 3, 13), (x + 6, 3), (x + 6, -2)], 1)
    p.path(side(-3) + arc(46, -11, 3, 3, -tip - 90, -tip + 90)[1:-1] + side(3)[::-1]
           + arc(-46, -11, 3, 3, tip + 90, tip + 270)[1:-1], True, opaque=True)
    for x in (-19, 19):
        p.o(x, 16.5, 7.5, opaque=True)
        p.o(x, 16.5, 2.2)
        p.o(x, 16.5, 0.8)


def wrestling(p):  # championship belt
    p.pg([(-50, -6), (-24, -10), (24, -10), (50, -6), (50, 6), (24, 10), (-24, 10), (-50, 6)], 3)
    for x in (-33.5, 33.5):
        p.rr(x - 6.5, -14, x + 6.5, 14, 3, opaque=True)
    p.o(0, 0, 22, opaque=True)
    p.o(0, 0, 15)
    p.pg(star(0, 0, 9, 3.9), 0.8)


def donkey_kong(p):  # barrel
    rx, ry, h = 36, 60.5, 40
    a = math.degrees(math.asin(h / ry))
    body = arc(0, 0, rx, ry, -a, a) + arc(0, 0, rx, ry, 180 - a, 180 + a)
    p.path(body, True)
    with p.inside(body):
        for r in (-12, 12):
            p.path(arc(0, 0, r, ry, -80, 80))
    for y in (-27, 20):
        w0, w1 = (rx * math.sqrt(1 - (v / ry) ** 2) for v in (y, y + 7))
        p.path([(-w0, y), (w0, y), (w1, y + 7), (-w1, y + 7)], True, opaque=True)


def yoshi(p):  # spotted egg
    egg = arc(0, 8, 33, 32, 0, 180) + arc(0, 8, 33, 48, 180, 360)[1:-1]
    p.path(egg, True)
    p.o(-3, 8, 10)
    p.o(4, -27, 7.5)
    with p.inside(egg):
        p.o(31, -6, 11)
        p.o(-26, -22, 10)
        p.o(6, 39, 10)
        p.o(-28, 24, 9)


def wario(p):  # cap with the W emblem, big nose and zigzag mustache
    half = [(0, 17), (-16, 14), (-30, 13), (-40, 8), (-36, 19), (-30, 27), (-26, 21), (-19, 34), (-13, 25), (-6, 35), (0, 29)]
    p.pg(half + mirror(half[::-1])[1:-1], 1.2)
    cap = (spline([(-41, -4), (-37, -30), (-17, -47), (17, -47), (37, -30), (41, -4)])
           + spline([(41, -4), (21, 4), (0, 6), (-21, 4), (-41, -4)])[1:])
    p.path(cap, True, opaque=True)
    with p.inside(cap):
        p.c([(-46, -14), (-20, -5), (0, -3), (20, -5), (46, -14)])
    p.o(0, -25, 13)
    p.l([(-8, -30), (-4, -18), (0, -26), (4, -18), (8, -30)], 1)
    p.o(0, 15, 10, opaque=True)


def king_of_fighters(p):  # mai's folding fan with its tassel
    px, py, R, r = 0, 30, 52, 20
    fan = [(px, py)] + arc(px, py, R, R, 212, 328) + [(px, py)]
    p.pg(fan[:-1], 1.5)
    with p.inside(fan):
        p.path(arc(px, py, r, r, 200, 340))
        for a in range(232, 328, 19):
            q = turn([(px + r, py), (px + R + 5, py)], a, px, py)
            p.l(q)
    p.o(px, py, 4.5, opaque=True)
    p.c([(px, py + 4.5), (px - 3, py + 12), (px + 2, py + 18)])
    p.pg([(px + 2, py + 18), (px + 8, py + 22), (px + 6, py + 34), (px - 3, py + 34), (px - 4, py + 22)], 1.5)


def capcom_vs(p):  # character select grid and the player cursor
    s, g = 12, 11
    x0, y0 = -2 * s - 1.5 * g, -1.5 * s - g - 6
    for row in range(3):
        for col in range(4):
            x, y = x0 + col * (s + g), y0 + row * (s + g)
            p.rr(x, y, x + s, y + s, 3)
    x, y = x0 + 2 * (s + g), y0 + 2 * (s + g)
    p.rr(x - 5, y - 5, x + s + 5, y + s + 5, 5, opaque=True)
    p.rr(x, y, x + s, y + s, 3)
    p.pg([(x + s / 2 - 7, y + s + 17), (x + s / 2, y + s + 9), (x + s / 2 + 7, y + s + 17)], 1.2)


def metal_gear(p):  # the bipedal metal gear walker, side on
    leg = [(8, -6), (20, -4), (7, 15), (19, 33), (11, 38), (-5, 17)]
    p.pg([(x + 22, y) for x, y in leg], 2)
    p.rr(26, 36, 48, 44, 3, opaque=True)
    p.rr(6, -42, 46, -31, 3)
    p.pg(leg, 2, opaque=True)
    p.rr(-6, 36, 20, 44, 3, opaque=True)
    p.pg([(-4, -30), (22, -36), (36, -26), (32, -6), (-2, -4)], 3, opaque=True)
    p.pg([(-44, -12), (-34, -26), (-6, -30), (2, -20), (0, -4), (-22, -2)], 2.5, opaque=True)
    p.l([(-30, -16), (-12, -18)])


def pac_man(p):  # pac-man eating a row of dots
    p.path(arc(-22, 0, 31, 31, 35, 325) + [(-22, 0)], True)
    for x in (13, 27, 41, 55):
        p.o(x, 0, 2.2)
        p.o(x, 0, 0.8)


def tetris(p):  # falling blocks
    p.pg([(-35, 18), (-21, 18), (-21, 32), (7, 32), (7, 46), (-35, 46)], 0)
    p.pg([(7, 18), (35, 18), (35, 46), (7, 46)], 0)
    p.pg([(-21, 18), (-7, 18), (-7, 4), (21, 4), (21, 18), (7, 18), (7, 32), (-21, 32)], 0)
    p.pg([(-21, -36), (21, -36), (21, -22), (7, -22), (7, -8), (-7, -8), (-7, -22), (-21, -22)], 0)


def dragon_quest(p):  # slime
    body = arc(0, 12, 41, 27, -25, 205)
    neck = spline([(0, -44), (4, -33), (10, -23), (18, -15), (28, -8), body[0], (41, 12)])[:71]
    p.path(neck + body[1:-1] + mirror(neck)[:0:-1], True)
    for x in (-14, 14):
        p.o(x, 6, 7.5)
        p.o(x, 6, 2.2)
        p.o(x, 6, 0.8)
    p.path(spline([(-21, 19), (-11, 22), (0, 23), (11, 22), (21, 19)])
           + spline([(21, 19), (12, 27), (0, 30), (-12, 27), (-21, 19)])[1:-1], True)


def platformers_3d(p):  # cube
    p.pg([(0, -38), (35, -19), (35, 21), (0, 42), (-35, 21), (-35, -19)], 2)
    p.l([(-35, -19), (0, 1), (35, -19)], 1.5)
    p.l([(0, 1), (0, 42)])
    p.sparkle(34, -40, 9)
    p.sparkle(-36, -38, 5)


def arcade_brawlers(p):  # fist
    tops = [q for x in (-22.5, -7.5, 7.5, 22.5) for q in arc(x, -15, 7.5, 9, 180, 360)]
    p.path(tops + rounded([(30, -15), (30, 27), (-30, 27), (-30, -15)], 10, False)[1:-1], True)
    for x in (-15, 0, 15):
        p.l([(x, -15), (x, 5)])
    p.l([(0, 5), (30, 5)])
    p.rr(-36, 5, 8, 20, 7.5, opaque=True)
    p.l([(-16, 27), (-16, 35)])
    p.l([(16, 27), (16, 35)])
    p.rr(-22, 35, 22, 47)
    p.l([(0, -32), (0, -42)])
    p.l([(-19, -31), (-26, -39)])
    p.l([(19, -31), (26, -39)])


def arcade_classics(p):  # cabinet
    p.rr(-28, -47, 28, -33, 3)
    p.l([(-24, -33), (-24, -3)])
    p.l([(24, -33), (24, -3)])
    p.rr(-17, -27, 17, -8, 3)
    p.pg([(-24, -3), (24, -3), (31, 10), (-31, 10)], 2)
    p.o(-12, 3.5, 2.8)
    p.o(6, 3.5, 2.4)
    p.o(15, 3.5, 2.4)
    p.l([(-28, 10), (-28, 47), (28, 47), (28, 10)])
    p.rr(-8, 21, 8, 37, 2)


def best_of_16_bit(p):  # cartridge
    p.pg([(-34, -38), (34, -38), (34, 38), (23, 38), (23, 46), (-23, 46), (-23, 38), (-34, 38)], 3)
    p.rr(-25, -29, 25, 13, 3)
    p.pg(star(0, -7, 14, 6), 1)
    p.l([(-13, 24), (13, 24)])
    p.l([(-13, 32), (13, 32)])


def castlevania(p):  # bat
    half = (spline([(9, -10), (26, -20), (50, -22)]) + spline([(50, -22), (42, -8), (40, 10)])
            + spline([(40, 10), (30, 2), (23, 15)]) + spline([(23, 15), (14, 8), (7, 22)])
            + spline([(7, 22), (4, 29), (0, 31)]))
    head = [(0, -15), (3, -17), (9, -29), (9, -10)]
    right = head + half
    p.path(right + mirror(right)[::-1], True)
    p.o(-3.5, -4, 1.6)
    p.o(3.5, -4, 1.6)


def co_op(p):  # two players
    p.o(20, -30, 12)
    p.path(arc(20, 16, 24, 24, 180, 360) + [(44, 44), (-4, 44)], True)
    p.o(-14, -14, 13)
    p.path(arc(-14, 32, 27, 24, 180, 360) + [(13, 44), (-41, 44)], True, opaque=True)


def dungeon_crawlers(p):  # key
    p.o(0, -30, 17)
    p.o(0, -30, 7)
    p.l([(-3.5, -13), (-3.5, 46), (3.5, 46), (3.5, -13)], 1.5)
    p.l([(3.5, 20), (16, 20), (16, 28), (3.5, 28)], 1.5)
    p.l([(3.5, 35), (12, 35), (12, 43), (3.5, 43)], 1.5)


def fan_translations(p):  # speech bubbles
    p.pg([(-8, -12), (46, -12), (46, 30), (36, 30), (38, 45), (23, 30), (-8, 30)], 5)
    p.l([(20, 1), (38, 1)])
    p.l([(0, 10), (38, 10)])
    p.l([(0, 19), (28, 19)])
    p.pg([(-45, -38), (12, -38), (12, 6), (-18, 6), (-32, 21), (-30, 6), (-45, 6)], 5, opaque=True)
    p.l([(-28, -4), (-16.5, -29), (-5, -4)], 1)
    p.l([(-23.5, -13), (-9.5, -13)])


def final_fantasy(p):  # crystal
    p.pg([(4, -50), (24, -24), (24, 22), (4, 48), (-16, 22), (-16, -24)], 1.5)
    p.l([(-16, -24), (0, -16), (24, -24)], 1)
    p.l([(-16, 22), (0, 28), (24, 22)], 1)
    p.l([(4, -50), (0, -16), (0, 28), (4, 48)], 1)
    p.pg([(-32, 8), (-24, 20), (-24, 38), (-32, 48), (-40, 38), (-40, 20)], 1.5)
    p.l([(-40, 20), (-33, 23), (-24, 20)], 1)
    p.l([(-33, 23), (-32, 48)])
    p.sparkle(-34, -30, 8)


def fps(p):  # crosshair
    p.o(0, 0, 33)
    p.o(0, 0, 4)
    for a in range(0, 360, 90):
        p.l(turn([(0, -47), (0, -19)], a))


def handheld_greatest_hits(p):  # handheld
    p.rr(-27, -47, 27, 47, 8)
    p.rr(-19, -39, 19, -7, 3)
    p.pg(star(0, -23, 10, 4.3), 0.8)
    p.pg([(-15, 6), (-9, 6), (-9, 12), (-3, 12), (-3, 18), (-9, 18), (-9, 24), (-15, 24), (-15, 18), (-21, 18),
          (-21, 12), (-15, 12)], 1)
    p.o(17, 10, 4.5)
    p.o(8, 19, 4.5)
    p.l([(6, 36), (12, 32)])
    p.l([(13, 38), (19, 34)])


def hidden_gems(p):  # gem
    p.pg([(-22, -26), (22, -26), (41, -6), (0, 44), (-41, -6)], 1.5)
    p.l([(-41, -6), (41, -6)])
    p.l([(-22, -26), (-13, -6), (0, -26), (13, -6), (22, -26)], 1)
    p.l([(-13, -6), (0, 44), (13, -6)], 1)
    p.sparkle(36, -40, 9)
    p.sparkle(-38, -36, 5.5)


def jrpg_essentials(p):  # treasure chest
    p.rr(-38, -2, 38, 41, 3)
    p.path([(-38, -2)] + spline([(-38, -18), (-33, -32), (-19, -38), (19, -38), (33, -32), (38, -18)]) + [(38, -2)])
    p.l([(-21, -37), (-21, -2)])
    p.l([(21, -37), (21, -2)])
    p.l([(-21, -2), (-21, 41)])
    p.l([(21, -2), (21, 41)])
    p.rr(-7, -9, 7, 9, 2.5)
    p.l([(0, -2), (0, 3)], 0)


def kart_racers(p):  # kart
    p.rr(-44, -15, -24, -9.5, 2.7, rot=20)  # exhaust pipes
    p.rr(-44, -10, -24, -4.5, 2.7, rot=20, opaque=True)
    p.pg([(-30, -19), (-20, -19), (-13, 8), (-27, 8)], 4, opaque=True)  # seat
    p.l([(9, -4), (15, 9)])  # steering column
    p.pg([(-28, 13), (1, 13), (8, 5), (17, 5), (38, 11), (44, 20), (42, 30), (-28, 30)], 4, opaque=True)
    p.rr(2, -7, 16, -1, 3, rot=-25, opaque=True)  # steering wheel
    p.o(-22, 20, 17, opaque=True)
    p.o(-22, 20, 7)
    p.o(25, 25, 12, opaque=True)
    p.o(25, 25, 4.5)


def kirby(p):  # shooting star
    p.pg(turn(star(8, -6, 36, 17), 14, 8, -6), 4)
    p.c([(-46, 20), (-36, 22), (-24, 18)])
    p.c([(-40, 36), (-26, 38), (-10, 30)])
    p.c([(-22, 48), (-10, 48), (2, 42)])
    p.sparkle(-34, -34, 7)


def licensed_classics(p):  # clapperboard
    p.rr(-38, -8, 38, 42, 3)
    p.l([(-38, 6), (38, 6)])
    for x in (-22, -3, 16, 35):
        p.l([(x, -8), (x - 8, 6)])
    bar = lambda pts: turn(pts, -13, -38, -10)
    p.pg(bar([(-38, -24), (38, -24), (38, -10), (-38, -10)]), 2)
    for x in (-24, -5, 14, 33):
        p.l(bar([(x - 8, -24), (x, -10)]))
    p.l([(-27, 19), (2, 19)])
    p.l([(-27, 30), (16, 30)])


def life_sim(p):  # house and tree
    p.l([(-46, 40), (52, 40)])
    p.pg([(-42, -4), (-8, -36), (26, -4)], 2)
    p.l([(-34, -4), (-34, 40)])
    p.l([(18, -4), (18, 40)])
    p.l([(8, -20.9), (8, -34), (16, -34), (16, -13.4)], 1.5)
    p.path([(x * 1.3 - 8, y * 1.3 - 15) for x, y in
            arc(-2.6, -2, 2.6, 2.6, 180, 360) + arc(2.6, -2, 2.6, 2.6, 180, 360) + [(0, 5.5)]], True)
    p.l([(-27, 40), (-27, 17), (-15, 17), (-15, 40)], 2)
    p.rr(-4, 12, 10, 26, 1.5)
    p.l([(3, 12), (3, 26)])
    p.l([(-4, 19), (10, 19)])
    p.o(35, 8, 13)
    p.l([(32.5, 20.76), (32.5, 40)])
    p.l([(37.5, 20.76), (37.5, 40)])


def light_gun(p):  # light gun
    p.rr(-50, -20, 0, -9, 2)
    p.rr(-50, -22.5, -41, -6.5, 2.5, opaque=True)
    grip = rounded([(10, -4), (34, -4), (42, 38), (22, 38)], 4)
    p.path(grip, True)
    with p.inside(grip):
        for y in (22, 29):
            p.l([(0, y), (60, y)])
    p.pg([(-6, -24), (28, -24), (39, -13), (39, 0), (-6, 0)], 3, opaque=True)
    p.l([(16, -24), (16, -28), (23, -28), (23, -24)], 1)
    p.l([(2, -12), (18, -12)])
    p.o(28, -12, 2.6)
    p.c([(-2, 0), (-3, 10), (5, 16), (15.1, 14)])
    p.c([(6, 0), (4, 5), (7, 10)])
    p.c([(32, 38), (32, 47), (40, 53), (52, 50), (66, 54)])


def mario(p):  # question block
    p.rr(-38, -38, 38, 38, 8)
    for x in (-1, 1):
        for y in (-1, 1):
            p.o(31 * x, 31 * y, 2.2)
            p.o(31 * x, 31 * y, 0.8)
    hook = arc(0, -12, 10, 10, 170, 395)
    p.path(hook + spline([hook[-1], (3, -1), (0, 3), (0, 8)])[1:])
    p.o(0, 20, 2.2)
    p.o(0, 20, 0.8)


def mega_man(p):  # the helmet
    head = arc(0, 0, 40, 38, 0, 360)
    p.path(head, True)
    for x in (-1, 1):
        p.o(40 * x, 12, 6, 10, opaque=True)
    p.rr(-8, -47, 8, -31, 3, opaque=True)
    p.rr(-8, -26, 8, -10, 3, opaque=True)
    p.path(spline([(-29, 26.2), (-30, 10), (-22, -6), (-12, -3), (0, 14), (12, -3), (22, -6), (30, 10), (29, 26.2),
                   (15, 35.1), (0, 38), (-15, 35.1)], closed=True), True, opaque=True)


def metroid(p):  # ringed planet
    planet = arc(0, 2, 27, 27, 0, 354)
    p.path(planet, True)
    ring = turn(arc(0, 2, 47, 13, 0, 360), -20, 0, 2)
    p.runs(ring, lambda x, y: math.hypot(x, y - 2) > 27 or (y - 2) > -0.36 * x)
    with p.inside(planet):
        p.c([(-34, -6), (-6, -16), (22, -28)])
    p.sparkle(34, -38, 8)
    p.sparkle(-36, -32, 5)
    p.sparkle(-30, 40, 5)


def metroidvanias(p):  # map
    p.pg([(-42, -30), (-14, -38), (14, -30), (42, -38), (42, 30), (14, 38), (-14, 30), (-42, 38)], 2)
    p.l([(-14, -38), (-14, 30)])
    p.l([(14, -30), (14, 38)])
    p.o(-30, 20, 3.5)
    p.dash([(-24, 16), (-14, 2), (0, 8), (12, 2), (22, -8)])
    p.l([(23, -22), (35, -10)])
    p.l([(35, -22), (23, -10)])


def pinball(p):  # flippers, bumpers and a ball
    def flipper(flip):
        a = math.degrees(math.atan2(20, 28))
        pts = arc(-38, 18, 8, 8, a + 90, a + 270) + arc(-10, 38, 3.5, 3.5, a - 90, a + 90)
        p.path(mirror(pts) if flip else pts, True)
        p.o(38 if flip else -38, 18, 2)
    flipper(False)
    flipper(True)
    p.o(-20, -28, 14)
    p.o(-20, -28, 6.5)
    p.o(24, -34, 11)
    p.o(24, -34, 4.5)
    p.o(8, 4, 8.5)


def pokemon(p):  # poke ball
    ball = arc(0, 0, 40, 40, 0, 360)
    p.path(ball, True)
    with p.inside(ball):
        p.l([(-48, 0), (48, 0)], 0)
    p.o(0, 0, 12.5, opaque=True)
    p.o(0, 0, 5.5)


def pokemon_spin_offs(p):  # the snap camera, its lens a poke ball
    p.rr(-38, -30, -16, -12, 3)
    p.rr(22, -26, 34, -12, 2)
    p.rr(-46, -18, 46, 30, 6, opaque=True)
    p.rr(-39, -10, -26, 0, 2.5)
    p.o(12, 6, 27, opaque=True)
    ball = arc(12, 6, 19, 19, 0, 360)
    p.path(ball, True)
    with p.inside(ball):
        p.l([(-20, 6), (44, 6)], 0)
    p.o(12, 6, 6.5, opaque=True)
    p.o(12, 6, 2.2)
    p.o(12, 6, 0.8)
    p.sparkle(-30, -42, 6)


def resident_evil(p):  # umbrella
    scallops = []
    for x in (44, 22, 0, -22):
        scallops += spline([(x, -2), (x - 11, -9), (x - 22, -2)])[1:]
    p.path(spline([(-44, -2), (-36, -28), (0, -44), (36, -28), (44, -2)]) + scallops, True)
    p.c([(0, -44), (-15, -28), (-22, -2)])
    p.c([(0, -44), (15, -28), (22, -2)])
    p.l([(0, -44), (0, -51)])
    p.path([(0, -9), (0, 34)] + arc(-6, 36, 6, 8, 0, 180))


def retro_oddities(p):  # television
    p.rr(-41, -22, 41, 38, 7)
    p.rr(-33, -14, 14, 30, 8)
    p.o(28, -5, 5)
    p.o(28, 10, 5)
    p.l([(22, 22), (33, 22)])
    p.l([(22, 28), (33, 28)])
    p.l([(-5, -22), (-22, -47)])
    p.l([(5, -22), (24, -45)])
    p.l([(-26, 38), (-30, 46)])
    p.l([(26, 38), (30, 46)])


def rpg_series(p):  # spellbook
    p.rr(-29, -42, 30, 40, 3.5)
    p.l([(-19, -42), (-19, 40)])
    p.pg(star(6, -6, 14, 6), 1)
    p.l([(-4, 20), (16, 20)])
    p.l([(12, 40), (12, 51), (17, 46), (22, 51), (22, 40)], 1)


def run_and_gun(p):  # grenade
    body = arc(0, 16, 25, 29, 0, 354)
    p.path(body, True)
    with p.inside(body):
        p.c([(-30, 3), (0, 8), (30, 3)])
        p.c([(-30, 24), (0, 29), (30, 24)])
        p.c([(-8, -16), (-10, 16), (-8, 48)])
        p.c([(8, -16), (10, 16), (8, 48)])
    p.rr(-10, -27, 10, -11, 2.5, opaque=True)
    p.path(spline([(10, -23), (26, -21), (35, -8), (37, 8)]) + spline([(31.5, 8), (30, -6), (23, -15), (10, -17)]),
           True)
    p.o(-21, -19, 8)
    p.l([(-13, -19), (-10, -19)])


def shmups(p):  # fighter, seen from above
    p.pg([(0, -46), (7, -24), (10, -4), (41, 18), (41, 28), (12, 24), (8, 36), (-8, 36), (-12, 24), (-41, 28),
          (-41, 18), (-10, -4), (-7, -24)], 2)
    p.o(0, -14, 4, 8.5)
    p.c([(-5, 40), (0, 49), (5, 40)])
    p.l([(-26, -22), (-26, -34)])
    p.l([(26, -22), (26, -34)])
    p.l([(-26, 0), (-26, -8)])
    p.l([(26, 0), (26, -8)])


def short_sessions(p):  # hourglass
    p.rr(-27, -47, 27, -38, 2.5)
    p.rr(-27, 38, 27, 47, 2.5)
    side = spline([(-20, -38), (-19, -22), (-4, -3), (-4, 3), (-19, 22), (-20, 38)])
    p.path(side)
    p.path(mirror(side))
    with p.inside(side + mirror(side)[::-1]):
        p.c([(-26, -24), (0, -19), (26, -24)])
    p.l([(0, -2), (0, 22)])
    p.c([(-14, 38), (-7, 30), (0, 26), (7, 30), (14, 38)])


def sonic(p):  # sonic's head, looking down
    def outline(*runs):  # smooth runs joined at sharp corners
        pts = []
        for run in runs:
            pts += spline(run)[1 if pts else 0:]
        return pts[:-1]

    top, mid, low = (-20.5, -35), (-46, -5.1), (-40.4, 31.6)
    n1, n2 = (-11, -19.4), (-23.4, 3.6)
    ear, snout, chin, nape = (46, 5.3), (22.5, 29.1), (18.8, 31.5), (-6, 23.6)
    p.path(outline(
        [top, (-9.3, -33.7), (-3.1, -32.6), (6.5, -29.4), (13.6, -25.7), (22.2, -19.1), (27.5, -13.1), (31.7, -5.6),
         (34.5, 3.1)],
        [(34.5, 3.1), (38.2, 3.7), (44.1, 4), ear],
        [ear, (44.5, 9), (40.6, 13.3), (36.5, 17.2), (32, 21.6), (27.2, 25.8), snout],
        [snout, (26.2, 30.2), (27.6, 32.4), (25.6, 34.4), (22, 34), chin],
        [chin, (15, 32.3), (10.9, 32.3), (6.6, 31.4), (1.2, 28.9), (-4.4, 25), nape],
        [nape, (-9.3, 23.2), (-14.9, 23), (-20.8, 23.7), (-28.7, 26), low],
        [low, (-40.1, 28.7), (-38.7, 23.6), (-36.4, 17.5), (-34.5, 14), (-29.2, 7.7), n2],
        [n2, (-27.8, 0.1), (-32.3, -2), (-38, -3.7), mid],
        [mid, (-43.6, -8.3), (-38.8, -12.9), (-35.4, -15.4), (-30.8, -17.7), (-27.2, -18.9), (-22, -20),
         (-16.3, -20.1), n1],
        [n1, (-14, -26.1), top]), True)
    eye = outline(
        [(4.7, 1.3), (8, 0.4), (10.8, 1.2), (13.6, 4), (14.7, 6.5), (15.2, 9.2), (15.3, 19.1), (15.7, 22), (16.6, 23.6),
         (19, 24.7)],
        [(19, 24.7), (15.9, 24.2), (8.6, 23), (5.3, 21.2), (3.8, 19.3)],
        [(3.8, 19.3), (6.1, 17.8), (9.2, 14.5), (10.4, 11.9), (10.8, 8.6)],
        [(10.8, 8.6), (9.2, 8.4), (7.1, 10), (4.2, 13.6), (2, 17.3)],
        [(2, 17.3), (0.6, 14.2), (0.3, 12.4), (0.4, 9.2), (1.2, 6), (2.6, 3.2), (4.7, 1.3)])
    p.fill(eye)


def star_wars(p):  # laser sword
    p.l([(-5.5, 8), (-5.5, -50), (5.5, -50), (5.5, 8)], 5.5)
    p.rr(-7.5, 8, 7.5, 15, 1.5)
    p.rr(-5.5, 15, 5.5, 47, 2)
    p.l([(-5.5, 23), (5.5, 23)])
    p.l([(-5.5, 39), (5.5, 39)])
    p.o(0, 31, 2.2)
    p.l([(-14, -38), (-21, -42)])
    p.l([(-15, -20), (-23, -20)])
    p.l([(14, -30), (21, -34)])
    p.l([(15, -10), (23, -10)])


def stealth(p):  # cardboard box and an alert
    p.rr(-34, -2, 34, 42, 2.5)
    p.l([(-34, -2), (-45, -15), (-11, -15), (0, -2)], 1.5)
    p.l([(34, -2), (45, -15), (11, -15), (0, -2)], 1.5)
    p.l([(0, -2), (0, 10)])
    p.rr(-13, 16, 13, 25, 4.5)
    p.pg([(-4.5, -52), (4.5, -52), (2.5, -32), (-2.5, -32)], 1.5)
    p.o(0, -24, 2.8)


def street_fighter(p):  # fireball
    p.o(-14, 8, 22)
    p.o(-14, 8, 10)
    p.path(spline([(-19.7, -13.3), (2, -22), (22, -36), (46, -34)]) + spline([(46, -34), (33, -24), (29, -13)])[1:]
           + spline([(29, -13), (39, -11), (48, -3)])[1:] + spline([(48, -3), (34, 3), (28, 12)])[1:]
           + spline([(28, 12), (36, 16), (42, 24)])[1:] + spline([(42, 24), (14, 34), (-10.2, 29.7)])[1:])


def survival_horror(p):  # torch
    p.rr(-46, -8, -4, 8, 3)
    p.pg([(-4, -8), (9, -19), (17, -19), (17, 19), (9, 19), (-4, 8)], 2)
    p.rr(-30, -3.5, -18, 3.5, 3)
    p.l([(24, -14), (46, -30)])
    p.l([(26, 0), (49, 0)])
    p.l([(24, 14), (46, 30)])


def system_essentials(p):  # checklist
    p.rr(-30, -39, 30, 47, 4)
    p.rr(-12, -47, 12, -32, 3)
    for y in (-13, 7, 27):
        p.l([(-22, y), (-17.5, y + 5), (-10, y - 6)], 1)
        p.l([(-1, y), (20, y)])


def zelda(p):  # shield
    p.path(spline([(-34, -38), (-17, -34), (0, -43), (17, -34), (34, -38)])
           + spline([(34, -38), (35, -2), (23, 26), (0, 47)])[1:]
           + spline([(0, 47), (-23, 26), (-35, -2), (-34, -38)])[1:-1], True)
    p.pg([(0, -24), (13, -5), (0, 14), (-13, -5)], 1.5)
    p.c([(-17, 14), (0, 30), (17, 14)])


def fire_emblem(p):  # the binding shield: five gem sockets around a flame
    p.o(0, 0, 42)
    for a in range(-90, 270, 72):
        p.o(32 * math.cos(math.radians(a)), 32 * math.sin(math.radians(a)), 4.5)
    p.o(0, 0, 21)
    p.cc([(0, 15), (-9, 10), (-10, 1), (-6, -6), (-4, -16), (1, -8), (5, -12), (9, -2), (10, 8), (7, 13)])
    p.cc([(0, 9), (-4, 5), (-3, 0), (0, -4), (3, 1), (4, 5)])


def farming(p):  # harvest moon turnip
    leaf = rounded([(0, -6), (-11, -20), (-12, -34), (-6, -44), (0, -48), (6, -44), (12, -34), (11, -20)], 4)
    for a in (-42, 42):
        p.path(turn(leaf, a, 0, -6), True)
    p.path(leaf, True, opaque=True)
    p.l([(0, -10), (0, -48)], 0)
    half = spline([(0, -10), (17, -8), (28, 2), (27, 16), (18, 28), (7, 36), (0, 50)])
    bulb = half + mirror(half[::-1])[1:-1]
    p.path(bulb, True, opaque=True)
    with p.inside(bulb):
        p.c([(-32, 10), (-15, 4), (0, 9), (15, 4), (32, 10)])


def phantasy_star(p):  # rappy
    wing = [(20, -4), (38, -16), (48, -12), (44, -2), (50, 4), (44, 12), (46, 18), (26, 18)]
    p.pg(wing, 2)
    p.pg(mirror(wing), 2)
    p.o(0, -30, 5, 13)
    for s in (-1, 1):
        p.o(s * 15, -26, 4.5, 11, rot=s * 30)
    for x in (-11, 11):
        p.pg([(x - 7, 50), (x, 38), (x + 7, 50)], 2)
    p.o(0, 10, 32, 31, opaque=True)
    for x in (-12, 12):
        p.o(x, 0, 7)
        p.o(x, 0, 2.2)
        p.o(x, 0, 0.8)
    p.pg([(0, 9), (7, 15), (0, 22), (-7, 15)], 1.5)
    p.l([(-7, 15), (7, 15)], 0)


def ys(p):  # wings around the black pearl
    wing = (spline([(4, -6), (9, -26), (22, -42), (40, -50), (54, -48)])
            + rounded([(54, -48), (55, -32), (47, -34), (51, -16), (42, -20), (42, -2), (33, -8), (28, 9), (20, 0),
                       (12, 12), (4, 6)], 4, False)[1:])
    vein = [(4, -12), (16, -26), (32, -34), (56, -38)]
    shaft = spline(vein)
    for side in (1, -1):
        p.path([(x * side, y) for x, y in wing], True)
        with p.inside([(x * side, y) for x, y in wing]):
            p.c([(x * side, y) for x, y in vein])
        for nx, ny in ((42, -20), (33, -8), (20, 0)):
            top = min(shaft, key=lambda q: abs(q[0] - (nx - 6)))
            p.l([(nx * side, ny), (top[0] * side, top[1])], 0)
    p.o(0, 0, 13, opaque=True)
    p.o(0, 0, 6)


def horses(p):  # a horse's head
    p.pg([(10, -40), (26, -36), (30, -26), (40, -24), (38, -12), (48, -6), (44, 6), (52, 14), (46, 26), (52, 36),
          (44, 46), (20, 46)], 3)
    head = spline([(14, 46), (8, 24), (0, 14), (-16, 22), (-30, 28), (-40, 20), (-38, 6), (-28, -14), (-14, -30),
                   (-2, -36), (6, -50), (14, -38), (24, -22), (34, 10), (40, 46)])
    p.path(head, True, opaque=True)
    p.o(-12, -16, 2.2)
    p.o(-12, -16, 0.8)
    p.o(-33, 17, 3)


def professor_layton(p):  # the professor's top hat
    p.o(0, 24, 50, 13)
    crown = (arc(0, -40, 24, 6, 180, 360) + [(20, 24)] + arc(0, 24, 20, 6, 0, 180)[1:-1] + [(-20, 24)])
    p.path(crown, True, opaque=True)
    p.path(arc(0, -40, 24, 6, 0, 180))
    with p.inside(crown):
        for y in (2, 13):
            p.path(arc(0, y, 30, 6, 0, 180))


def mortal_kombat(p):  # the dragon logo: a dragon facing right inside a ring, its body running into the ring
    ring = arc(0, 0, 40, 40, 0, 354)
    p.o(0, 0, 46)
    p.path(ring, True)
    back = [(-15, -44), (-14, -38), (-17, -36), (-20, -34), (-20, -32), (-14, -31), (-24, -29), (-28, -26), (-32, -22),
            (-34, -18), (-35, -13), (-35, -5), (-36, 2), (-38, 4), (-44, 7), (-34, 6), (-30, 11), (-27, 15), (-28, 22),
            (-32, 23), (-26, 25), (-24, 20), (-21, 20), (-20, 25), (-20, 28), (-17, 24), (-13, 25), (-8, 28), (-8, 31),
            (-13, 33), (-20, 32), (-26, 30), (-34, 30)]
    front = [(-4, -44), (-4, -37), (-6, -34), (-3, -33), (-1, -34), (0, -32), (8, -32), (9, -29), (13, -29), (16, -26),
             (17, -23), (14, -22), (16, -20), (20, -18), (25, -16), (29, -16), (31, -13), (30, -10), (29, -8), (27, -6),
             (24, -7), (21, -8), (17, -10), (13, -13), (5, -17), (0, -15), (8, -12), (14, -7), (21, -4), (26, -2),
             (22, 1), (16, 1), (12, -1), (5, -7), (-3, -11), (-8, -8), (-13, -9), (-15, -6), (-14, -3), (-11, 2),
             (-2, 3), (13, 3), (21, 5), (27, 12), (29, 20), (30, 28), (32, 36)]
    k = 0.88  # the dragon sits a little inside the ring; its ends still run out to it
    with p.inside(ring):
        for line in (back, front):
            p.path(rounded([line[0]] + [(x * k, y * k) for x, y in line[1:-1]] + [line[-1]], 2, False))
    p.c([(x * k, y * k) for x, y in [(25, 0), (27, 4), (30, 8), (34, 9), (36, 6), (35, 2), (32, 2)]])
    p.pg([(x * k, y * k) for x, y in [(0, -21), (4, -23), (9, -20), (5, -19)]], 1.5)
    p.o(21 * k, -13 * k, 1.6)


def tekken(p):  # the logo's italic, knife-cut t
    lean = 0.55  # x per unit of y, leaning right
    p.pg([(-44, -40), (52, -40), (52 - 12 * lean, -28), (26, -28), (26 - 68 * lean, 40), (4 - 74 * lean, 46), (4, -28),
          (-44 - 12 * lean, -28)], 0)


def samurai_shodown(p):  # a katana and a falling sakura blossom
    blade = spline([(-12, -6), (14, -7), (36, -11), (54, -20)]) + spline([(54, -20), (40, -4), (14, 3), (-12, 3)])[1:]
    p.path(blade, True)
    with p.inside(blade):
        p.c([(-14, -2), (14, -3), (36, -8), (56, -18)])
    p.rr(-18, -14, -12, 11, 2)
    grip = [(-18, -6), (-52, -4), (-52, 5), (-18, 3)]
    p.pg(grip, 2)
    with p.inside(grip):
        for x in range(-47, -18, 9):
            p.l([(x - 5, -8), (x + 5, 8)], 0)
            p.l([(x + 5, -8), (x - 5, 8)], 0)
    petal = [(0, -3), (-6, -8), (-8, -15), (-4, -21), (0, -15), (4, -21), (8, -15), (6, -8)]
    for a in range(0, 360, 72):
        p.pg([(x + 4, y - 34) for x, y in turn(petal, a)], 1.5)
    p.o(4, -34, 5, opaque=True)
    p.o(4, -34, 0.8)
    p.pg([(x + 16, y + 28) for x, y in turn(petal, 150, 0, -10)], 1.5)


def fatal_fury(p):  # the hungry wolf
    half = [(0, -22), (9, -26), (26, -50), (32, -22), (44, -6), (38, 2), (44, 14), (30, 20), (16, 36), (0, 46)]
    head = half + mirror(half[::-1])[1:-1]
    p.pg(head, 2.5)
    for s in (1, -1):
        p.pg([(14 * s, -27), (24 * s, -42), (27 * s, -25)], 1.5)
        p.pg([(6 * s, -6), (20 * s, -12), (18 * s, -4)], 1.2)
        p.c([(6 * s, -6), (8 * s, 10), (7 * s, 26)])
    p.pg([(-7, 26), (7, 26), (0, 34)], 2)


def r_type(p):  # the r-9 arrowhead side on, with the force pod at its nose
    hull = rounded([(16, -2), (4, -10), (-26, -10), (-38, -26), (-48, -26), (-44, -10), (-52, -6), (-52, 8), (-34, 12),
                    (-4, 12), (14, 6)], 2.5)
    p.path(hull, True)
    p.path(arc(-12, -10, 10, 7, 180, 360))
    with p.inside(hull):
        p.l([(-60, 2), (30, 2)], 0)
    for y in (-4, 4):
        p.l([(-57, y), (-63, y)])
    for s in (1, -1):
        p.pg([(34, -9 * s), (50, -18 * s), (44, -4 * s)], 1.5)
    p.o(30, 0, 13, opaque=True)
    p.o(30, 0, 6)
    p.o(30, 0, 2.2)
    p.o(30, 0, 0.8)


def star_fox(p):  # arwing, seen from the front
    for s in (1, -1):
        p.pg([(s * x, y) for x, y in [(6, 4), (48, 14), (48, 20), (6, 18)]], 2)
    for s in (1, -1):
        root = [(24, 4 + 18 * 10 / 42), (36, 4 + 30 * 10 / 42)]
        p.pg([(s * x, y) for x, y in [root[0], (34, -44), (40, -46), root[1]]], 1.5, opaque=True)
    body = [(0, -22), (13, -6), (11, 26), (-11, 26), (-13, -6)]
    p.pg(body, 4, opaque=True)
    p.pg([(0, -14), (7, -4), (0, 6), (-7, -4)], 1.5)
    p.o(0, 17, 4)


def contra(p):  # the flame c: a swoosh of fire from a flaring head at upper right round to a thin tail at lower right
    a0, a1, r = -36, -312, 33       # angles (0 right, 90 down): from the head over the top, down the left, to the tail

    def at(a, rad):
        return (rad * math.cos(math.radians(a)), rad * math.sin(math.radians(a)))

    def lick(i, period):
        """A flame tongue's profile: rising slowly from its root to a sharp tip, then dropping back."""
        f = (i % period) / period
        return f * f

    outer, inner = [], []
    n = 276
    for i in range(n + 1):
        t = i / n
        a = a0 + (a1 - a0) * t
        w = (3 + 27 * (1 - t) ** 1.3) / 2
        fade = min(1, (n - i) / 40)
        outer.append(at(a, r + w + (3 + 7 * (1 - t)) * fade * lick(n - i, 23)))
        inner.append(at(a, r - w - 5 * fade * lick(n - i + 20, 46)))
    head = [at(a0 + 3, r - 10), at(a0 + 16, r - 6), at(a0 + 5, r - 1), at(a0 + 20, r + 7), at(a0 + 5, r + 9),
            at(a0 + 14, r + 22)]
    p.pg(outer + inner[::-1] + head, 1.2)


def ninja_gaiden(p):  # katana and a shuriken
    a = 38
    p.pg(turn([(-4, 8), (-4, -40), (4, -54), (4, 8)], a), 1)
    p.l(turn([(0, 4), (0, -38)], a), 0)
    p.pg(turn([(-13, 8), (13, 8), (13, 15), (-13, 15)], a), 2, opaque=True)
    grip = turn([(-4.5, 15), (4.5, 15), (4.5, 46), (-4.5, 46)], a)
    p.pg(grip, 1.5)
    with p.inside(rounded(grip, 1.5)):
        p.l(turn([(-6, 18), (6, 26), (-6, 34), (6, 42)], a), 0)
    p.pg(star(14, 36, 14, 5, 4, -70), 0.8)
    p.o(14, 36, 2.2)


def gradius(p):  # vic viper, nose to the right, with two options behind
    half = [(26, 0), (28, -3), (52, -3), (50, -10), (18, -10), (-12, -40), (-20, -40), (-12, -12), (-32, -12),
            (-46, -24), (-51, -21), (-42, -5)]
    p.pg(half + [(x, -y) for x, y in half[:0:-1]], 1.5)
    p.o(6, 0, 9, 4.5)
    for y in (-44, 44):
        p.o(-44, y, 7)
        p.o(-44, y, 2.2)
        p.o(-44, y, 0.8)


def metal_slug(p):  # the slug tank, side on
    p.rr(14, -14, 52, -7, 2)
    p.pg([(-36, 18), (-31, 2), (28, 2), (38, 18)], 2)
    p.path(arc(-4, 2, 22, 18, 180, 360), True, opaque=True)
    p.rr(-12, -22, 0, -16, 2, opaque=True)
    p.path(rounded([(-40, 18), (38, 18), (38, 40), (-40, 40)], 10), True, opaque=True)
    for x in (-26, -9, 8, 25):
        p.o(x, 29, 6)
def shin_megami_tensei(p):  # the demon summoning circle: a pentagram in a double ring
    p.o(0, 0, 46)
    p.o(0, 0, 38)
    tips = [(38 * math.cos(math.radians(-90 + 72 * i)), 38 * math.sin(math.radians(-90 + 72 * i))) for i in range(5)]
    p.path([tips[i * 2 % 5] for i in range(5)], True)
    for i in range(5):
        a = math.radians(-54 + 72 * i)
        p.l([(38 * math.cos(a), 38 * math.sin(a)), (46 * math.cos(a), 46 * math.sin(a))], 0)
    p.o(0, 0, 4)


def kingdom_hearts(p):  # the kingdom key with its crown teeth and keychain
    p.pg([(-38, -18), (-18, -18), (-18, 18), (-38, 18)], 8)
    p.pg([(-22, -3), (44, -3), (44, 22), (38, 14), (32, 22), (26, 14), (20, 22), (20, 3), (-22, 3)], 1.2)
    p.rr(-42, -5, -14, 5, 3, opaque=True)
    for x in (-52, -36):
        p.o(x, 28, 4)
    p.o(-44, 35, 7, opaque=True)
    p.dash([(-42, 5), (-46, 14), (-44, 28)], 4, 4)


def mana(p):  # the mana tree
    p.l([(-34, 48), (34, 48)], 0)
    for s in (-1, 1):
        p.c([(s * 7, 0), (s * 7, 26), (s * 10, 40), (s * 22, 48)])
    base = arc(0, -16, 40, 30, 120, 420)
    canopy = []
    for a, b in zip(base[::8], base[8::8]):
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        n = math.hypot(mx, my + 16)
        cx, cy = mx + mx / n * 14, my + (my + 16) / n * 14
        canopy += [((1 - t) ** 2 * a[0] + 2 * t * (1 - t) * cx + t * t * b[0],
                    (1 - t) ** 2 * a[1] + 2 * t * (1 - t) * cy + t * t * b[1]) for t in (i / 10 for i in range(10))]
    p.path(canopy, True, opaque=True)
    p.sparkle(-46, 30, 6)
    p.sparkle(48, 22, 5)


def lunar(p):  # the blue star rising over the silver star's horizon
    planet = arc(4, 2, 32, 32, 0, 360)
    p.path(planet, True)
    with p.inside(planet):
        p.c([(-30, -20), (-14, -16), (-6, -24), (8, -18), (12, -34)])
        p.c([(40, -4), (24, 0), (18, 14), (28, 22), (42, 20)])
        p.c([(-34, 8), (-18, 12), (-8, 26), (-2, 44)])
    ground = arc(0, 112, 80, 80, 230, 310)
    p.path(ground, True, opaque=True)
    p.o(-22, 46, 6, 2.4)
    p.o(18, 44, 8, 2.8)
    p.sparkle(-38, -26, 6)
    p.sparkle(42, -34, 5)


def ace_attorney(p):  # the attorney's badge: scales on a sunflower
    p.pg(star(0, 0, 47, 37, 16), 1.5)
    p.o(0, 0, 30)
    p.o(0, -17, 3)
    p.l([(0, -14), (0, 17)], 0)
    p.pg([(-9, 22), (-5, 17), (5, 17), (9, 22)], 1)
    p.l([(-16, -8), (16, -8)], 0)
    for s in (-1, 1):
        p.path(arc(s * 16, 5, 6, 5, 0, 180), True)
        p.l([(s * 10, 5), (s * 16, -8), (s * 22, 5)], 0)


def golden_axe(p):  # gilius's double-bit battle axe: two crescent blades on a socket, a top spike and a wrapped haft
    p.rr(-4, -16, 4, 42, 2)
    blade = (arc(12, -27, 34, 31, -62, 62) + spline([(28, 0), (20, -12), (4, -19)])[1:]
             + [(4, -35)] + spline([(4, -35), (20, -42), (28, -54)])[1:-1])
    for s in (1, -1):
        shape = blade if s == 1 else mirror(blade)
        p.path(shape, True)
        with p.inside(shape):
            p.path([(s * x, y) for x, y in arc(12, -27, 26, 24, -66, 66)])
    p.pg([(-5, -40), (0, -55), (5, -40)], 1.2)
    p.rr(-8, -42, 8, -12, 2.5, opaque=True)
    p.o(0, -27, 3.4)
    p.rr(-7, 12, 7, 18, 2, opaque=True)
    grip = [(-4, 18), (4, 18), (4, 42), (-4, 42)]
    with p.inside(grip):
        p.l([(-6, 20), (6, 26), (-6, 32), (6, 38), (-6, 44)], 0)
    p.o(0, 47, 5.5, opaque=True)


def streets_of_rage(p):  # the police cruiser called in for the special attack, its roof light flashing
    body = rounded([(-45, -1), (-42, -7), (-25, -8), (-16, -24), (7, -24), (19, -8), (41, -5), (45, 1), (45, 10),
                    (-45, 10)], 3)
    p.path(body, True)
    p.pg([(-18, -11), (-12, -19), (-6.5, -19), (-6.5, -11)], 2)
    p.l([(-1.5, -19), (-1.5, 10)], 0)  # the door seam, and the front window's back edge
    p.l([(-1.5, -19), (3, -19), (10, -11), (-1.5, -11)], 2)
    p.pg(star(9, 1, 5.5, 2.4), 0.6)
    p.path(arc(-5, -24, 8, 6, 180, 360))
    for a in (-160, -125, -90, -55, -20):
        p.l(turn([(-5 + 12, -24), (-5 + 18, -24)], a, -5, -24), 0)
    for x in (-27, 27):
        p.o(x, 12, 10, opaque=True)
        p.o(x, 12, 4)


def dusty_game_society(p):  # a dusty cartridge with a sword crossed behind it, dust puffing off its top corner
    blade = [(0, -72), (6, -62), (6, 46), (-6, 46), (-6, -62)]
    p.pg(turn(blade, 42), 1.5)
    p.l(turn([(0, -58), (0, 40)], 42))
    p.pg(turn([(-20, 46), (20, 46), (20, 54), (-20, 54)], 42), 3, opaque=True)
    p.pg(turn([(-4.5, 54), (4.5, 54), (4.5, 67), (-4.5, 67)], 42), 1.5)
    p.o(*turn([(0, 72.5)], 42)[0], 5.5)
    cart = [(-28, -34), (28, -34), (28, 30), (19, 30), (19, 38), (-19, 38), (-19, 30), (-28, 30)]
    p.pg(cart, 3, opaque=True)
    p.rr(-20, -25, 20, 10, 3)
    p.o(-3, -14, 5.5)  # a joystick on the label: a ball on a stick in a box base, with a fire button
    p.l([(-3, -8.5), (-3, -1)])
    p.pg([(-12, -1), (12, -1), (15, 6), (-15, 6)], 1.5)
    p.o(9, -7, 2.2)
    p.o(9, -7, 0.8)
    p.l([(-11, 18), (11, 18)])
    p.l([(-11, 25), (11, 25)])

    def puff(cx, cy, s):
        p.path(arc(cx - 6 * s, cy, 6 * s, 5.5 * s, 90, 250)[:-1] + arc(cx + 1 * s, cy - 4 * s, 7 * s, 6.5 * s, 200, 345)[1:-1]
               + arc(cx + 7 * s, cy, 5.5 * s, 5 * s, 280, 450)[1:], True, opaque=True)
    puff(-32, -42, 1.15)
    puff(-46, -22, 0.85)
    p.o(-20, -57, 2.2)
    p.o(-38, -60, 1.6)
    p.o(-54, -40, 1.6)


def dragon_ball(p):  # the four-star dragon ball, glowing
    p.o(0, 0, 33)
    for x, y in [(0, -14), (-14, 0), (14, 0), (0, 14)]:
        p.pg(star(x, y, 8, 3.6), 0.8)
    p.o(-19, -19, 5.5, 2.8, -45)
    for a in range(0, 360, 30):
        r = 48 if a % 60 == 0 else 44
        p.l(turn([(39, 0), (r, 0)], a))


def disney(p):  # the fairy-tale castle: a tall spire between two turrets, a pennant and a sparkle
    p.l([(-11, 10), (-11, -16), (11, -16), (11, 10)], 0)
    p.pg([(-15, -16), (0, -46), (15, -16)], 1.5, opaque=True)
    p.l([(0, -46), (0, -56)], 0)
    p.pg([(0, -56), (12, -52.5), (0, -49)], 1)
    p.path(arc(0, -3, 4, 4, 180, 360) + [(4, 4), (-4, 4)], True)
    p.l([(-26, 10), (26, 10)], 0)
    p.l([(-26, 44), (26, 44)], 0)
    p.path([(-8, 44)] + arc(0, 30, 8, 8, 180, 360) + [(8, 44)])
    for s in (1, -1):
        p.l([(s * 26, -6), (s * 26, 44), (s * 42, 44), (s * 42, -6)], 0)
        p.pg([(s * 23, -6), (s * 34, -32), (s * 45, -6)], 1.5, opaque=True)
        p.path(arc(s * 34, 10, 3.5, 3.5, 180, 360) + [(s * 34 + 3.5, 18), (s * 34 - 3.5, 18)], True)
    p.sparkle(30, -46, 7)


def namco(p):  # galaga's fighter from above, its red-tipped cannons pointing up
    half = [(0, -48), (4, -38), (5, -18), (11, -6), (31, 10), (31, -18), (35, -26), (39, -18), (39, 30), (35, 35),
            (31, 28), (12, 20), (8, 32)]
    p.pg(half + mirror(half[::-1])[:-1], 1.5)
    p.o(0, 2, 4, 7)
    for s in (1, -1):
        p.l([(31 * s, -12), (39 * s, -12)], 0)


def teenage_mutant_ninja_turtles(p):  # a turtle's head in the bandana mask, its knot tails flying out behind
    p.pg([(37, -16), (63, 6), (57, 13), (33, -10)], 2)
    p.pg([(33, -17), (58, -38), (64, -29), (37, -10)], 2, opaque=True)
    half = [(0, -42), (16, -39), (28, -30), (34, -16), (36, 0), (35, 14), (30, 27), (18, 36), (0, 39)]
    head = spline(half + mirror(half[::-1])[1:-1], closed=True)
    p.path(head, True, opaque=True)
    with p.inside(head):
        p.c([(-40, -27), (0, -20), (40, -27)])
        p.c([(-40, -1), (0, 6), (40, -1)])
    eye = [(5, -11), (24, -17), (23, -6), (8, -4)]
    p.pg(eye, 2.5)
    p.pg(mirror(eye), 2.5)
    p.c([(-28, 11), (-15, 20), (0, 23), (15, 20), (28, 11)])
    p.o(36, -13, 6, opaque=True)


def bomberman(p):  # the series' round bomb with its fuse lit
    cx, cy, r, a = -4, 8, 32, -50
    p.o(cx, cy, r)
    ux, uy = math.cos(math.radians(a)), math.sin(math.radians(a))
    p.rr(cx + 28.5 * ux - 9, cy + 28.5 * uy - 11, cx + 28.5 * ux + 9, cy + 28.5 * uy, 2.5, rot=a + 90, opaque=True)
    p.path(arc(cx, cy, 21, 21, 196, 244))
    top = (cx + 39 * ux, cy + 39 * uy)
    p.c([top, (top[0] + 2, top[1] - 9), (top[0] + 9, top[1] - 15), (top[0] + 18, top[1] - 14)])
    p.pg(star(top[0] + 19, top[1] - 14, 9, 4, 6), 0.8, opaque=True)


# id: (drawing, band colour, rotation in degrees, scale, offset in px)


def atelier(p):  # an alchemy cauldron, bubbles rising and a ladle leaning in it
    for s in (-1, 1):
        p.pg([(s * 14, 34), (s * 22, 46), (s * 30, 46), (s * 28, 30)], 2)
    body = arc(0, -6, 38, 44, 6, 174)
    p.path(body, True, opaque=True)
    p.l([(6, -6), (38, -52)], 0)
    p.rr(34, -57, 42, -47, 2, rot=34, opaque=True)
    p.o(0, -8, 44, 10, opaque=True)
    p.o(0, -8, 35, 5)
    p.o(-12, -30, 4.5)
    p.o(-1, -41, 3.2)
    p.o(-15, -52, 5.5)


def batman(p):  # a batarang spinning through the air
    half = ([(0, -7), (4, -7), (6.5, -19), (9.5, -6)]
            + spline([(9.5, -6), (20, -7), (33, -11), (43, -17), (50, -26)])
            + spline([(50, -26), (47, -11), (42, 2)])
            + spline([(42, 2), (37, 10), (30, 6)]) + spline([(30, 6), (24, 15), (17, 11)])
            + spline([(17, 11), (8, 17), (0, 30)]))
    p.path(half + mirror(half[::-1])[1:-1], True)
    p.o(0, 6, 3.5)
    for r, a0, a1 in ((55, 160, 200), (62, 167, 193)):
        p.path(arc(0, 2, r, r * 0.55, a0, a1))


def bubble_bobble(p):  # bub the bubble dragon inside a big bubble, two small bubbles rising
    p.o(0, 6, 38)
    p.path(arc(0, 6, 31, 31, 200, 248))
    for x in (-6, 8):
        p.o(x, 33, 6, 3.5, opaque=True)
    for y in (-14, -4, 6):
        p.pg([(-10, y - 5), (-20, y), (-10, y + 5)], 1)
    p.o(0, 18, 13, 13, opaque=True)
    head = spline([(-1, -24), (9, -22), (16, -15), (19, -9), (25, -7), (27, -1), (24, 3), (14, 5), (4, 6),
                   (-7, 3), (-13, -5), (-14, -14), (-9, -21)], closed=True)
    p.path(head, True, opaque=True)
    p.o(6, -12, 4.5, 6)
    p.o(7.5, -11, 2.2)
    p.o(7.5, -11, 0.8)
    p.o(36, -40, 5.5)
    p.o(45, -52, 3.5)


def crash_spyro(p):  # a carved tribal mask under a fan of five feathers
    for a in (-56, -28, 0, 28, 56):
        feather = turn(arc(0, -42, 6.5, 18, 0, 360), a, 0, -6)
        p.path(feather, True, opaque=True)
        with p.inside(feather):
            p.l(turn([(0, -6), (0, -70)], a, 0, -6))
    half = [(0, -24), (14, -23), (23, -16), (25, -2), (23, 14), (16, 28), (7, 37), (0, 39)]
    mask = spline(half + mirror(half[::-1])[1:-1], closed=True)
    p.path(mask, True, opaque=True)
    with p.inside(mask):
        p.c([(-40, -8), (-20, -13), (0, -10), (20, -13), (40, -8)])
    for s in (-1, 1):
        p.o(s * 10, 1, 6.5, 4)
    p.pg([(0, 6), (5, 17), (-5, 17)], 1.5)
    p.rr(-9, 22, 9, 29, 2)
    for x in (-3, 3):
        p.l([(x, 22), (x, 29)], 0)


def darius(p):  # a mechanical coelacanth battleship, nose to the right: lobed fins, armour seams and a cockpit eye
    p.pg([(-30, -6), (-54, -24), (-49, -3), (-58, 0), (-49, 3), (-54, 24), (-30, 6)], 1.5)
    p.pg([(-8, -22), (-12, -42), (4, -42), (14, -21)], 3)
    p.pg([(0, 20), (-4, 40), (10, 40), (16, 19)], 3)
    body = rounded([(50, 2), (42, -10), (26, -20), (0, -24), (-22, -18), (-34, -8), (-44, -5), (-44, 5), (-34, 9),
                    (-22, 17), (0, 22), (24, 18), (40, 12)], 5)
    p.path(body, True, opaque=True)
    with p.inside(body):
        for x in (-22, -6, 10):
            p.l([(x, -30), (x, 30)], 0)
        p.l([(30, -30), (30, 30)], 0)
    p.pg([(14, 6), (6, 26), (18, 28), (28, 9)], 3, opaque=True)
    p.o(38, -5, 4.5, opaque=True)
    p.o(38, -5, 1.4)


def digimon(p):  # the digivice: a handheld with a round screen, side grips, three buttons and a lanyard loop
    p.rr(-22, -50, -6, -30, 7)
    for s in (-1, 1):
        p.o(s * 28, 2, 8, 14)
    body = rounded([(-28, -36), (28, -36), (24, 40), (-24, 40)], 14)
    p.path(body, True, opaque=True)
    p.o(0, -8, 20)
    p.o(0, -8, 13)
    for x in (-12, 0, 12):
        p.o(x, 26, 3.6)


def doom_id_tech(p):  # a cacodemon: a round floating one-eyed demon with horns, spikes and a toothy maw
    for s in (1, -1):
        horn = (spline([(s * 22, -22), (s * 33, -34), (s * 34, -54)], n=10)
                + spline([(s * 34, -54), (s * 24, -40), (s * 11, -30)], n=10)[1:])
        p.path(horn, True)
        p.pg([(s * 2, -30), (s * 8, -44), (s * 14, -30)], 1.2)
    p.path(arc(0, 0, 34, 33, 0, 360), True, opaque=True)
    p.path(arc(0, -11, 15, 11, 0, 360), True)
    p.o(0, -11, 6.5)
    p.o(0, -11, 2.2)
    p.o(0, -11, 0.8)
    mouth = arc(0, 8, 25, 20, 0, 180)
    p.path(mouth, True)
    with p.inside(mouth):
        p.l([(-30, 8), (-24, 8), (-18, 17), (-12, 8), (-6, 17), (0, 8), (6, 17), (12, 8), (18, 17), (24, 8), (30, 8)], 0.6)
        p.l([(-18, 36), (-12, 21), (-6, 36), (0, 21), (6, 36), (12, 21), (18, 36)], 0.6)


def doraemon(p):  # the cat bell hanging from its collar
    strap = arc(0, -78, 60, 60, 45, 135) + arc(0, -78, 50, 50, 135, 45)
    p.path(strap, True)
    p.o(0, -17, 5.5, 5.5, opaque=True)
    bell = arc(0, 14, 26, 26, 0, 360)
    p.path(bell, True, opaque=True)
    with p.inside(bell):
        for y in (10, 16):
            p.path(arc(0, y - 14, 34, 14, 20, 160))
        p.l([(0, 29), (0, 44)], 0)
    p.o(0, 25, 4)
    p.path(arc(0, 14, 19, 19, 215, 255))


def double_dragon(p):  # two eastern dragon heads facing each other, mirrored: jaws open, fang, horn, mane, curving neck
    def outline(*runs):  # smooth runs joined at sharp corners
        pts = []
        for run in runs:
            pts += spline(run)[1 if pts else 0:]
        return pts[:-1]

    jaw, hinge, lip, nose, brow, nape = (-5, 3), (-26, -6), (-3, -14), (-8, -25), (-26, -31), (-43, -23)
    notches = [nape, (-46, -13), (-49, -2), (-51, 9), (-52, 21), (-51, 33)]
    tips = [(-62, -25), (-63, -10), (-63, 3), (-61, 16), (-59, 29)]
    spikes = []
    for a, t, b in zip(notches, tips, notches[1:]):  # each spike swept back, its top edge bowed out like a flame
        spikes += [[a, ((a[0] + t[0]) / 2, (a[1] + t[1]) / 2 - 2.5), t],
                   [t, ((t[0] + b[0]) / 2 + 1, (t[1] + b[1]) / 2 - 1), b]]
    head = outline([(-22, 50), (-27, 38), (-31, 26), (-29, 15), (-22, 9), (-13, 7), jaw],
                   [jaw, (-12, 1), (-20, -3), hinge],
                   [hinge, (-18, -9), (-10, -12), lip],
                   [lip, (-2, -19), (-4, -24), nose],
                   [nose, (-13, -24), (-19, -25), brow],
                   [brow, (-33, -31), (-39, -28), nape],
                   *spikes,
                   [(-51, 33), (-50, 42), (-46, 50)],
                   [(-46, 50), (-22, 50)])
    horn = spline([(-28, -28), (-44, -40), (-64, -46)])[:-1] + spline([(-64, -46), (-50, -36), (-40, -26)])
    fang = [(-15, -10), (-11, -2), (-8, -13)]
    eye = [(-34, -17), (-26, -24), (-17, -20), (-26, -14)]

    def apart(q):  # a little space between the two snouts
        return [(x - 2, y) for x, y in q]

    for side in (apart, lambda q: mirror(apart(q))):
        p.path(side(horn), True)
        p.pg(side(fang), 1)
        p.path(side(head), True, opaque=True)
        p.pg(side(eye), 2)
        p.l(side([(-25.5, -22.5), (-25.5, -15)]), 0)
        p.path(side(arc(-9, -20, 2.2, 2.2, 150, 330)))


def dynasty_warriors(p):  # a guan dao: a long polearm with a curved crescent blade, its tassel and a war banner
    p.l([(-2.5, -18), (-2.5, 52), (0, 60), (2.5, 52), (2.5, -18)], 1)
    blade = ([(-3, -22), (-3, -34), (-10, -39), (-3, -42), (-3, -50)]
             + spline([(-3, -50), (-5, -62), (-12, -73)])[1:]
             + spline([(-12, -73), (6, -66), (18, -54), (21, -40), (14, -28), (3, -22)])[1:-1])
    p.pg(blade, 1.5)
    p.o(8, -42, 3.4)
    p.rr(-6, -24, 6, -17, 2, opaque=True)
    p.l([(6, -20), (11, -8)], 0)
    p.pg([(9, -8), (13, -8), (16, 6), (6, 6)], 1.5)
    p.l([(-2.5, -12), (-34, -8), (-27, 4), (-36, 16), (-2.5, 20)], 1.5)
    p.o(-16, 4, 5)


def ganbare_goemon(p):  # goemon's kiseru pipe crossed behind a koban, the oval gold coin
    a = -35
    p.pg(turn([(-42, -2), (40, -2), (40, 2), (-42, 2)], a), 1)
    p.pg(turn([(34, -3.5), (50, -2.5), (50, 2.5), (34, 3.5)], a), 1.5, opaque=True)
    bowl = [(-40, -3.5), (-51, -3.5), (-53, -8), (-50, -14), (-63, -14), (-60, -8), (-60, -1), (-56, 3.5),
            (-40, 3.5)]
    p.pg(turn(bowl, a), 2, opaque=True)
    t = 12
    p.path(arc(-2, 6, 25, 34, 0, 360, t), True, opaque=True)
    rim = arc(-2, 6, 19, 28, 0, 360, t)
    p.path(rim, True)
    with p.inside(rim):
        for y in range(-22, 40, 8):
            p.l(turn([(-30, y), (26, y)], t, -2, 6), 0)
    p.pg(turn([(-7, -18), (3, -18), (3, -7), (-7, -7)], t, -2, 6), 1.5, opaque=True)
    p.pg(turn([(-6, 19), (2, 19), (2, 27), (-6, 27)], t, -2, 6), 1.5, opaque=True)
    p.sparkle(30, -36, 7)


def ghosts_n_goblins(p):  # arthur's knight helmet, its plume and eye slits, over a crossed lance with a pennant
    a = -50
    p.pg(turn([(-64, -3), (60, -3), (60, 3), (-64, 3)], a), 1)
    p.pg(turn([(58, -7), (84, 0), (58, 7)], a), 1.5, opaque=True)
    p.pg(turn([(50, 3), (50, 15), (32, 3)], a), 1.5, opaque=True)
    p.pg([(-5, -32), (-9, -46), (5, -50), (11, -44), (5, -32)], 2)
    half = [(0, -36), (16, -32), (26, -18), (28, 4), (26, 24), (18, 36)]
    helm = rounded(half + mirror(half)[:0:-1], 6)
    p.path(helm, True, opaque=True)
    p.pg([(-22, -6), (-5, -6), (-5, 3), (-22, 3)], 1.5)
    p.pg([(22, -6), (5, -6), (5, 3), (22, 3)], 1.5)
    with p.inside(helm):
        p.l([(0, 3), (0, 40)], 0)
        for y in (16, 24):
            p.l([(-14, y), (-4, y)], 0)
            p.l([(14, y), (4, y)], 0)


def grand_theft_auto(p):  # a neon palm tree on an islet against a striped setting sun, its glow on the water
    sun = arc(14, 22, 34, 34, 180, 360)
    p.path(sun, True)
    with p.inside(sun):
        for y in (6, 14):
            p.l([(-30, y), (60, y)], 0)
    p.l([(-30, 22), (58, 22)], 0)
    for y, x0, x1 in ((30, -2, 34), (37, 6, 24)):
        p.l([(x0, y), (x1, y)], 0)
    trunk = spline([(-24, 24), (-25, 4), (-22, -16), (-15, -32)], n=10)
    shape = [(x - 3.2, y) for x, y in trunk] + [(x + 3.2, y) for x, y in trunk][::-1]
    p.path(shape, True, opaque=True)
    with p.inside(shape):
        for y in (12, 1, -10, -21):
            p.l([(-40, y + 2), (-20, y - 2), (0, y + 2)], 0)
    p.path(arc(-24, 28, 20, 9, 180, 360), True, opaque=True)
    crown = (-15, -33)

    def frond(mid, tip, w=5):
        pts = spline([crown, mid, tip], n=12)
        up, dn = [], []
        for i, (x, y) in enumerate(pts):
            a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
            d = math.dist(a, b)
            nx, ny = -(b[1] - a[1]) / d, (b[0] - a[0]) / d
            k = math.sin(math.pi * i / (len(pts) - 1)) ** 0.8
            up.append((x + w * k * nx, y + w * k * ny))
            dn.append((x - w * k * nx, y - w * k * ny))
        p.path(up + dn[::-1][1:-1], True, opaque=True)

    frond((-30, -44), (-46, -26))
    frond((4, -46), (20, -30))
    frond((-26, -40), (-44, -12), 4.5)
    frond((-2, -40), (14, -14), 4.5)


def gundam(p):  # a beam saber crossed behind the mobile suit's shield with its v-fin crest
    def saber(pts):
        return [(x - 2, y + 12) for x, y in turn(pts, 42)]
    p.l(saber([(-5, 20), (-5, -80), (5, -80), (5, 20)]), 5)
    p.l(saber([(0, 14), (0, -74)]), 0)
    p.pg(saber([(-7, 20), (7, 20), (7, 26), (-7, 26)]), 1.5, opaque=True)
    grip = saber([(-4.5, 26), (4.5, 26), (4.5, 50), (-4.5, 50)])
    p.pg(grip, 1.5, opaque=True)
    with p.inside(grip):
        for y in (32, 38, 44):
            p.l(saber([(-6, y), (6, y)]), 0)
    half = [(0, -40), (20, -40), (22, 12), (0, 42)]
    shield = rounded(half + mirror(half[::-1])[1:-1], 4)
    p.path(shield, True, opaque=True)
    p.pg([(-14, -29), (-8, -29), (0, -16), (8, -29), (14, -29), (0, -5)], 1)
    p.o(0, 12, 5)


def harry_potter(p):  # round glasses with a lightning-bolt scar above them
    for s in (1, -1):
        p.o(s * 21, 10, 16)
        p.l([(s * 37, 10), (s * 50, 5)], 0)
    p.path(arc(0, 10, 5, 6, 180, 360))
    p.pg([(4, -44), (-7, -25), (-1, -25), (-6, -10), (8, -31), (1, -31), (6, -44)], 0.8)


def hello_kitty_sanrio(p):  # hello kitty's ribbon bow: two loops with a fold in each, a centre knot and two tails with
    # notched ends
    for side in (lambda q: q, mirror):
        p.pg(side([(3, 6), (12, 4), (31, 40), (22, 36), (15, 45)]), 1.5)
    for side in (lambda q: q, mirror):
        loop = spline(side([(4, -6), (16, -20), (32, -29), (45, -27), (51, -15), (50, 0), (44, 12), (32, 16),
                            (16, 11), (4, 5)]), closed=True)
        p.path(loop, True, opaque=True)
        with p.inside(loop):
            p.c(side([(0, -1), (20, -8), (38, -16), (56, -22)]))
            p.c(side([(0, 2), (20, 4), (38, 4), (56, 4)]))
    p.rr(-9, -11, 9, 11, 4, opaque=True)


def indiana_jones(p):  # the fedora with its band, resting on a coiled bullwhip whose lash trails out
    cx, cy = -10, 16
    for rx, ry in ((32, 14), (25.5, 10.5), (19, 7)):
        p.o(cx, cy, rx, ry)
    p.c([(cx + 31, cy + 4), (34, 30), (48, 24), (60, 34), (78, 28)])
    p.rr(-56, 24, -36, 32, 2.5, rot=-28, opaque=True)
    p.o(-58.6, 34.6, 3.4, opaque=True)
    brim = arc(4, 0, 42, 11, 0, 360)
    p.path(brim, True, opaque=True)
    top = spline([(-14, -26), (-7, -31), (4, -27), (15, -31), (22, -26)])
    crown = rounded([(-18, 0)] + top + [(26, 0)] + arc(4, 0, 22, 6, 0, 180)[1:-1], 3)
    p.path(crown, True, opaque=True)
    with p.inside(crown):
        for y in (-11, -5):
            p.path(arc(4, y, 30, 6, 0, 180))
        p.c([(4, -30), (3, -23), (4, -16)])


def james_bond_007(p):  # the gun-barrel view: rifling spiralling in to the bore, 007 inside it
    p.o(0, 0, 44)
    with p.inside(arc(0, 0, 44, 44, 0, 360)):
        for k in range(8):
            p.path([(r * math.cos(math.radians(45 * k + (48 - r) * 2.2)), r * math.sin(math.radians(45 * k + (48 - r) * 2.2)))
                    for r in [48 - i * 0.5 for i in range(60)]])
    p.o(0, 0, 22, opaque=True)
    for x in (-12, -1):
        p.o(x, 0, 3.4, 6.5)
    p.l([(7, -6.5), (15, -6.5), (9, 6.5)], 0.8)


def koei_historical(p):  # a nobori war banner flying from a spear: a tall flag hung from a crossbar along the shaft,
    # a crest of four diamonds in a ring on it, a band at its foot and a leaf-bladed spearhead on top
    flag = [(-20, -37), (26, -37), (26, 38), (-20, 38)]
    p.pg(flag, 1.5)
    p.l([(-20, 26), (26, 26)], 0)
    p.o(3, -8, 15)
    for dx, dy in ((0, -6.5), (6.5, 0), (0, 6.5), (-6.5, 0)):
        x, y = 3 + dx, -8 + dy
        p.pg([(x, y - 3.8), (x + 3.8, y), (x, y + 3.8), (x - 3.8, y)], 0.8)
    p.o(28.6, -37, 2.6, opaque=True)
    p.pg([(-22.5, -42), (-17.5, -42), (-17.5, 56), (-22.5, 56)], 1.5, opaque=True)
    p.rr(-24.5, -48, -15.5, -42, 1.5, opaque=True)
    p.pg([(-20, -74), (-15.5, -62), (-17, -48), (-23, -48), (-24.5, -62)], 1.5)
    p.l([(-20, -68), (-20, -52)], 0)


def kunio_kun(p):  # kunio's face front on: spiky short hair, a headband, angry brows, a set mouth
    for s in (1, -1):
        p.o(s * 31, 4, 6, 9)
    half = [(0, -32), (18, -30), (29, -20), (31, -4), (29, 14), (22, 28), (11, 36), (0, 38)]
    head = spline(half + mirror(half[::-1])[1:-1], closed=True)
    p.path(head, True, opaque=True)
    hhalf = [(0, -50), (8, -41), (17, -51), (22, -39), (32, -43), (29, -32), (35, -28), (29.5, -20)]
    p.pg(hhalf + mirror(hhalf[::-1])[1:-1], 1.2, opaque=True)
    with p.inside(head):
        p.l([(-40, -10), (40, -10)], 0)
    for s in (1, -1):
        p.pg([(s * 5, -2), (s * 22, -7), (s * 21, -3), (s * 6, 1)], 1)
        p.o(s * 13, 7, 2.2)
        p.o(s * 13, 7, 0.8)
    p.l([(-11, 26), (-4, 23.5), (4, 23.5), (11, 26)], 3)


def lego(p):  # a 2x4 brick in three-quarter view, its eight studs on top
    s, ox, oy = 1.5, -22, -4
    ax, ay = math.cos(math.radians(20)), math.sin(math.radians(20))
    bx, by = 0.8 * math.cos(math.radians(140)), 0.8 * math.sin(math.radians(140))

    def pt(a, b, h):
        return (ox + (a * ax + b * bx) * s, oy + (a * ay + b * by - h) * s)

    def hull(pts):
        pts = sorted(set(pts))
        def half(seq):
            out = []
            for q in seq:
                while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (q[1] - out[-2][1])
                                        - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0])) <= 0:
                    out.pop()
                out.append(q)
            return out
        return half(pts)[:-1] + half(pts[::-1])[:-1]

    L, D, T = 40, 20, 12
    p.pg([pt(0, 0, T), pt(L, 0, T), pt(L, 0, 0), pt(L, D, 0), pt(0, D, 0), pt(0, D, T)], 1.5)
    p.l([pt(0, D, T), pt(L, D, T), pt(L, 0, T)], 0)
    p.l([pt(L, D, T), pt(L, D, 0)], 0)
    r, hs = 3.1, 3.6
    for a, b in sorted(((a, b) for a in (5, 15, 25, 35) for b in (5, 15)), key=lambda q: pt(*q, 0)[1]):
        ring = [(a + r * math.cos(math.radians(t)), b + r * math.sin(math.radians(t))) for t in range(0, 360, 6)]
        top = [pt(x, y, T + hs) for x, y in ring]
        p.path(hull(top + [pt(x, y, T) for x, y in ring]), True, opaque=True)
        p.path(top, True)


def looney_tunes(p):  # the acme anvil falling, motion dashes trailing above it
    horn = spline([(-14, -28), (-31, -27), (-48, -21)]) + spline([(-48, -21), (-32, -17), (-18, -12), (-12, -4)])[1:]
    left = [(-12, 8)] + arc(-22, 8, 10, 10, 0, 90)[1:] + rounded([(-22, 18), (-29, 18), (-29, 30), (-8, 30)], 2.5, False)[1:]
    right = (rounded([(8, 30), (29, 30), (29, 18), (22, 18)], 2.5, False)[1:] + arc(22, 8, 10, 10, 90, 180)[1:]
             + [(12, -4)] + rounded([(12, -4), (18, -12), (37, -13), (37, -28), (-14, -28)], 2.5, False)[1:-1])
    p.path(horn + left + arc(0, 30, 8, 7, 180, 360)[1:] + right, True)
    p.l([(-22, 18), (22, 18)], 0)
    p.o(2, 47, 26, 3.6, 6)  # level on the ground once ENTRY turns the picture
    for x, y0, y1 in ((-6, -54, -38), (10, -60, -38), (26, -52, -38)):
        p.l([(x, y0), (x, y1)], 0)


def marvel(p):  # the infinity gauntlet: a stone on each finger's knuckle and a big one on the back of the hand
    thumb = [(x - 31, y + 2) for x, y in turn([(-6.5, -20), (6.5, -20), (6.5, 18), (-6.5, 18)], -40)]
    p.pg(thumb, 6.5)
    tx, ty = turn([(0, -9)], -40)[0]
    p.o(tx - 31, ty + 2, 3, 3.6, -40)
    xs, tops = [-26, -13, 0, 13, 26], [-44, -50, -47, -40]
    hand = [(-26, 26)]
    for i, top in enumerate(tops):
        hand += arc(xs[i] + 6.5, top + 6.5, 6.5, 6.5, 180, 360)
    p.path(hand + [(26, 26)], True, opaque=True)
    for i in (1, 2, 3):
        p.l([(xs[i], max(tops[i - 1], tops[i]) + 6.5), (xs[i], -12)])
    p.l([(-26, -12), (26, -12)])
    for i in range(4):
        p.l([(xs[i], -29), (xs[i + 1], -29)])
        p.o(xs[i] + 6.5, -20.5, 3, 3.6)
    p.o(0, 7, 12, 13)
    p.o(0, 7, 5.5, 6.5)
    p.l([(-26, 26), (-31, 48), (31, 48), (26, 26)], 2)
    p.l([(-28, 35), (28, 35)])


def medarot(p):  # metabee's head, front on: a forked rhinoceros-beetle horn, a visor with two round eyes, a vented
    # mouthplate and the two antenna cannons on its crown
    for s in (1, -1):
        p.rr(s * 26 - 4, -51, s * 26 + 4, -21, 2, s * 33.7, opaque=True)
        p.o(s * 34.3, -48.5, 5.5, opaque=True)
        p.o(s * 34.3, -48.5, 2.2)
    half = [(0, -58), (7, -66), (15, -74), (24, -79), (22, -71), (15, -60), (12, -46), (14, -32), (17, -22)]
    p.pg(half + mirror(half)[:0:-1], 3, opaque=True)
    p.l([(0, -58), (0, -30)], 0)
    half = [(0, -30), (24, -28), (36, -14), (36, 10), (24, 26), (12, 38), (0, 38)]
    head = rounded(half + mirror(half)[-2:0:-1], 6)
    p.path(head, True, opaque=True)
    visor = rounded([(30, -18), (32, 4), (8, 8), (0, 12), (-8, 8), (-32, 4), (-30, -18)], 4)
    p.path(visor, True)
    for s in (1, -1):
        p.o(s * 16, -5, 7)
        p.o(s * 16, -5, 2.2)
    mouth = rounded([(-11, 18), (11, 18), (9, 30), (-9, 30)], 2.5)
    p.path(mouth, True)
    for x in (-4, 4):
        p.l([(x, 21), (x, 27)], 0)


def mega_man_battle_network(p):  # the PET: a handheld terminal with mega man's helmet on its screen, a d-pad, two buttons, a battle chip in its slot and an antenna
    p.rr(-18, -54, 2, -30, 2)
    p.rr(-12, -50, -4, -42, 1)
    p.l([(16, -50), (16, -34)], 0)
    p.o(16, -53, 3.4, opaque=True)
    p.o(16, -53, 1.2)
    body = rounded([(-28, -38), (28, -38), (28, 46), (-28, 46)], 12)
    p.path(body, True, opaque=True)
    p.rr(-20, -29, 20, 8, 5)
    p.o(0, -10, 11.5)
    for x in (-1, 1):
        p.o(11.5 * x, -6, 2.6, 4.2, opaque=True)
    p.path(spline([(-8.4, -1.3), (-8.7, -6.4), (-6.2, -11.4), (-3.4, -10.5), (0, -5.2), (3.4, -10.5), (6.2, -11.4),
                   (8.7, -6.4), (8.4, -1.3), (4.4, 1.6), (0, 2.5), (-4.4, 1.6)], closed=True), True)
    p.pg([(-14, 19), (-9, 19), (-9, 14), (-4, 14), (-4, 19), (1, 19), (1, 24), (-4, 24), (-4, 29), (-9, 29), (-9, 24),
          (-14, 24)], 1)
    for x, y in ((10, 30), (18, 20)):
        p.o(x, y, 3.6)


def monster_hunter(p):  # a hunting horn: a big curved horn with a mouthpiece, side ports and a carry strap
    cx, cy, R = 34, 40, 66

    def at(a):  # centre line point and its outward normal at angle a
        ux, uy = math.cos(math.radians(a)), math.sin(math.radians(a))
        return (cx + R * ux, cy + R * uy), (ux, uy)

    def width(a):
        t = (a - 182) / (262 - 182)
        return 4.5 + 7 * t + 9 * t ** 6

    angles = [182 + i * 2 for i in range(41)]
    outer, inner = [], []
    for a in angles:
        (x, y), (ux, uy) = at(a)
        w = width(a)
        outer.append((x + w * ux, y + w * uy))
        inner.append((x - w * ux, y - w * uy))
    body = outer + inner[::-1]
    # the carry strap, slung between two rings and hidden where it runs behind the horn
    p.c([(-22, 8), (-14, 30), (2, 38), (16, 28), (16, -20)])
    p.c([(-27, 11), (-19, 35), (2, 44), (21, 32), (21, -19)])
    p.path(body, True, opaque=True)
    with p.inside(body):
        for a in (204, 210, 236, 242):
            (x, y), (ux, uy) = at(a)
            p.l([(x - 20 * ux, y - 20 * uy), (x + 20 * ux, y + 20 * uy)], 0)
    for a in (219, 227):
        (x, y), _ = at(a)
        p.o(x, y, 2.2)
    (ex, ey), (ux, uy) = at(262)
    w = width(262)
    rot = math.degrees(math.atan2(uy, ux))
    p.path(arc(ex, ey, w + 1, 6, 0, 360, rot), True, opaque=True)
    p.path(arc(ex - 1.5 * uy, ey + 1.5 * ux, w - 6, 2.6, 0, 360, rot), True)
    (sx, sy), _ = at(182)
    p.rr(sx - 2.6, sy + 2, sx + 2.6, sy + 12, 1, opaque=True)
    p.o(sx, sy + 14, 5.5, 2.6, opaque=True)


def mystery_dungeon(p):  # a tiled dungeon floor seen from above, a staircase going down through it
    def at(x, y, z=0):  # z is depth below the floor; the eye is above the front of the floor
        f = 40 / (40 + z)
        return (x * f, 46 + (y - 46) * f)

    p.rr(-42, -42, 42, 42, 3)
    for t in (-21, 0, 21):
        p.l([(t, -42), (t, 42)], 0)
        p.l([(-42, t), (42, t)], 0)
    hole = [at(-21, -21), at(21, -21), at(21, 21), at(-21, 21)]
    p.path(hole, True, opaque=True)
    run, rise = 16, 10  # the second tread runs on out of sight under the front edge
    with p.inside(hole):
        for i in range(2):
            y = -21 + i * run
            p.l([at(-21, y, i * rise), at(21, y, i * rise)], 0)
            p.l([at(-21, y, (i + 1) * rise), at(21, y, (i + 1) * rise)], 0)
        for s in (1, -1):
            prof = [at(s * 21, -21)]
            for i in range(2):
                y = -21 + i * run
                prof += [at(s * 21, y, (i + 1) * rise), at(s * 21, y + run, (i + 1) * rise)]
            p.path(prof)


def naruto(p):  # the shinobi forehead protector: a metal plate with a leaf-swirl mark on its cloth band
    band = (spline([(-50, -4), (-42, -10), (-22, -14), (0, -15), (22, -14), (42, -10), (50, -4)])
            + spline([(50, 8), (42, 13), (22, 16), (0, 17), (-22, 16), (-42, 13), (-50, 8)]))
    p.pg(band, 2.5)
    plate = [(-30, -19), (30, -19), (30, 19), (-30, 19)]
    p.rr(-30, -19, 30, 19, 4, opaque=True)
    for x in (-24, 24):
        for y in (-13, 13):
            p.o(x, y, 2.2)
            p.o(x, y, 0.8)
    leaf = arc(2, 2, 12, 12, -100, 190) + [(-15, -12)]
    p.pg(leaf, 1.2)
    with p.inside(leaf):
        p.path([(2 + (1 + 11.5 * t / 1.8) * math.cos(math.radians(-100 - 360 * t)),
                 2 + (1 + 11.5 * t / 1.8) * math.sin(math.radians(-100 - 360 * t))) for t in [i / 90 * 2 for i in range(91)]])


def nickelodeon(p):  # a slime splat: a blob flung out in round-tipped fingers, drips hanging off it, droplets around
    R, cy, f = 30, -6, 3.5
    fingers = [(-164, 38, 5.5), (-122, 42, 6.5), (-80, 37, 5), (-36, 42, 6.5)]

    def reach(t, a, d, w):  # how far a ray from the centre at angle t runs inside a round-tipped finger
        s, c = math.sin(math.radians(t - a)), math.cos(math.radians(t - a))
        if d * abs(s) <= w:
            return d * c + math.sqrt(w * w - d * d * s * s)
        return w / abs(s) if c > 0 else 0

    def r(t):  # a smooth union of the body and the fingers, so each finger meets the body in a fillet
        k = 2.2
        return k * math.log(math.exp(R / k) + sum(math.exp(reach(t, *g) / k) for g in fingers))

    def bottom(x):
        return cy + (R ** 3 - abs(x) ** 3) ** (1 / 3)

    def bend(s, c, e):
        return [((1 - u) ** 2 * s[0] + 2 * u * (1 - u) * c[0] + u * u * e[0],
                 (1 - u) ** 2 * s[1] + 2 * u * (1 - u) * c[1] + u * u * e[1]) for u in (i / 8 for i in range(9))]

    drips = [(15, 3.5, 36), (0, 4.5, 52), (-15, 3.5, 43)]
    top = [(r(t) * math.cos(math.radians(t)), cy + r(t) * math.sin(math.radians(t))) for t in range(-180, 0, 2)]
    outline, x = [], r(0)
    for cx, w, yb in drips:
        while x > cx + w + f:
            outline.append((x, bottom(min(x, R))))
            x -= 1
        cr, cl = (cx + w, bottom(cx + w)), (cx - w, bottom(cx - w))
        outline += bend((cx + w + f, bottom(cx + w + f)), cr, (cx + w, cr[1] + f))
        outline += arc(cx, yb - w, w, w, 0, 180)
        outline += bend((cx - w, cl[1] + f), cl, (cx - w - f, bottom(cx - w - f)))
        x = cx - w - f - 1
    while x > -R:
        outline.append((x, bottom(x)))
        x -= 1
    p.path(outline + top, True)
    p.path(arc(-2, cy, 19, 19, 200, 245))
    for a, d, rr in ((-160, 52, 3.6), (-98, 50, 0), (-74, 52, 3.6), (-140, 54, 0), (-8, 43, 0)):
        x, y = d * math.cos(math.radians(a)), cy + d * math.sin(math.radians(a))
        if rr:
            p.o(x, y, rr)
        else:
            p.o(x, y, 2.2)
            p.o(x, y, 0.8)


def nintendo_wars(p):  # the medium tank, three-quarter front: track block, hull, turret and a long gun to the right
    R, F, O = (0.78, -0.3), (0.66, 0.36), (-14, 12)

    def at(x, y, z):
        return (O[0] + x * R[0] + z * F[0], O[1] - y + x * R[1] + z * F[1])

    def hull(pts):
        pts = sorted(set(pts))
        def side(seq):
            out = []
            for q in seq:
                while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (q[1] - out[-2][1])
                                        - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0])) <= 0:
                    out.pop()
                out.append(q)
            return out
        return side(pts)[:-1] + side(pts[::-1])[:-1]

    def block(w, prof, r=1.5):
        pts = [at(s * w, y, z) for s in (-1, 1) for z, y in prof]
        shape = rounded(hull(pts), r)
        p.path(shape, True, opaque=True)
        return shape

    def long(a, b, e=6):  # a to b, run on past b so it is cut at the outline
        n = math.dist(a, b)
        return [a, (b[0] + (b[0] - a[0]) * e / n, b[1] + (b[1] - a[1]) * e / n)]

    # track block: wheels on the near side, the two track ends at the front
    track = [(-31, 18), (31, 18), (31, 10), (23, 0), (-23, 0), (-31, 10)]
    shape = block(24, track)
    with p.inside(shape):
        p.path([at(-24, 18, -40), at(-24, 18, 31), at(-24, 10, 31)] + long(at(-24, 10, 31), at(-24, 0, 23)))
        for y in (18, 10):
            p.path(long(at(-24, y, 31), at(30, y, 31)))
        for x in (-12, 12):
            p.path([at(x, 18, 31), at(x, 10, 31)] + long(at(x, 10, 31), at(x, 0, 23)))
    for z in (-18, 0, 18):
        p.path([at(-24, 9 + 5.2 * math.sin(math.radians(a)), z + 5.2 * math.cos(math.radians(a)))
                for a in range(0, 360, 10)], True)
    # hull with its sloped front
    shape = block(18, [(-26, 18), (26, 18), (19, 29), (-26, 29)])
    with p.inside(shape):
        p.path([at(-18, 29, -40), at(-18, 29, 19)] + long(at(-18, 29, 19), at(-18, 18, 26)))
        p.path(long(at(-18, 29, 19), at(24, 29, 19)))
    # turret, hatch on top
    tz = (-17, 5)
    shape = block(12, [(tz[0], 29), (tz[1], 29), (tz[1], 39), (tz[0], 39)], 3)
    with p.inside(shape):
        p.path([at(-12, 39, -30), at(-12, 39, tz[1])] + long(at(-12, 39, tz[1]), at(-12, 29, tz[1])))
        p.path(long(at(-12, 39, tz[1]), at(20, 39, tz[1])))
    p.path([at(-1 + 4.5 * math.cos(math.radians(a)), 39, -7 + 4.5 * math.sin(math.radians(a)))
            for a in range(0, 360, 10)], True)
    # gun: barrel, muzzle brake, mantlet over its root
    root = at(1, 34, tz[1])
    d = (0.99, 0.14)
    n = (-d[1], d[0])

    def bar(s0, s1, h, r):
        return rounded([(root[0] + d[0] * s + n[0] * t, root[1] + d[1] * s + n[1] * t)
                        for s, t in ((s0, -h), (s1, -h), (s1, h), (s0, h))], r)
    p.path(bar(0, 48, 3, 1), True, opaque=True)
    p.path(bar(42, 54, 4.8, 1.5), True, opaque=True)
    p.path(rounded([at(-6, 30.5, tz[1] + 1.5), at(7, 30.5, tz[1] + 1.5), at(7, 37.5, tz[1] + 1.5),
                    at(-6, 37.5, tz[1] + 1.5)], 1.5), True, opaque=True)


def one_piece(p):  # the straw hat with its ribbon band
    crown = arc(0, 12, 26, 40, 180, 360) + arc(0, 12, 26, 7, 0, 180)[1:-1]
    p.o(0, 14, 48, 15)
    p.o(0, 14, 40, 10)
    p.path(crown, True, opaque=True)
    with p.inside(crown):
        p.path(arc(0, 3, 30, 7, 0, 180))


def persona(p):  # philemon's butterfly, wings open: big forewings, smaller hindwings, each with an inner band, a slim
    # body and clubbed antennae
    hind = [(-2, 5), (-22, 5), (-40, 14), (-44, 30), (-34, 44), (-18, 42), (-6, 28), (-2, 12)]
    fore = [(-2, -8), (-14, -30), (-32, -46), (-50, -46), (-56, -34), (-48, -16), (-28, -4), (-2, 0)]

    def toward(q, cx, cy, k):
        return [(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in q]

    for side in (lambda q: q, mirror):
        p.path(spline(side(hind), closed=True), True)
        p.path(spline(side(toward(hind, -4, 6, 0.6)), closed=True), True)
        p.path(spline(side(fore), closed=True), True, opaque=True)
        p.path(spline(side(toward(fore, -4, -4, 0.62)), closed=True), True)
        for c in ((-44, -36), (-38, 32)):
            p.o(*side([c])[0], 2.2)
            p.o(*side([c])[0], 0.8)
        p.l(side([(-2, -26), (-8, -40), (-16, -48)]), 6)
        p.o(*side([(-17.5, -50)])[0], 2.6, opaque=True)
        p.o(*side([(-17.5, -50)])[0], 0.8)
    p.o(0, 8, 3.8, 22, opaque=True)
    p.o(0, -20, 4.6, opaque=True)


def pixar(p):  # the luxo desk lamp, side on, bending its head down to look at the star ball
    p.pg([(-48, 44), (-14, 44), (-18, 37), (-44, 37)], 2)
    base, elbow, joint = (-31, 32), (-22, -14), (6, -32)

    def rod(a, b, w=2.8):
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        p.pg([(a[0] + x, a[1] + y) for x, y in turn([(0, -w), (math.dist(a, b), -w), (math.dist(a, b), w), (0, w)], ang)], 2)

    rod(base, elbow)
    rod(elbow, joint)
    p.o(*base, 4.5, opaque=True)
    p.o(*elbow, 4.5, opaque=True)
    d, length, mouth = 78, 26, 15
    ux, uy = math.cos(math.radians(d)), math.sin(math.radians(d))

    def head(pts):
        return [(joint[0] + x * ux - y * uy, joint[1] + x * uy + y * ux) for x, y in pts]

    p.path(head([(length, -mouth), (8, -5), (0, -5), (0, 5), (8, 5), (length, mouth)]), True, opaque=True)
    p.o(*head([(length, 0)])[0], mouth, 3.6, d + 90, opaque=True)
    p.o(*joint, 4.5, opaque=True)
    p.o(19, 35, 10)
    p.pg(star(19, 35, 5, 2.2), 0.6)


def puyo_puyo(p):  # a puyo blob with big eyes and a shine, a smaller puyo linked to it as a falling pair
    def blob(cx, cy, s):
        half = [(0, -26), (12, -24.5), (21, -19), (27, -9), (28, 3), (25, 13), (17, 20), (8, 22.5), (0, 23)]
        return spline([(cx + x * s, cy + y * s) for x, y in half + mirror(half[::-1])[1:-1]], closed=True)

    p.path(blob(12, -24, 0.68), True)
    for x in (6, 18):
        p.o(x, -27, 3.4, 4.4)
        p.o(x + 0.8, -26, 0.8)
    big = blob(-6, 14, 1.15)
    p.path(big, True, opaque=True)
    for x in (-16, 6):
        p.o(x, 14, 7.5, 9)
        p.o(x + 2, 17, 2.2)
        p.o(x + 2, 17, 0.8)
    p.path(arc(-6, 14, 23, 21, 218, 250))


def rayman(p):  # Rayman's big puffy white glove giving the peace sign: two fat tapered fingers in a V, a bulky fist
    for s, rot in ((-1, -17), (1, 17)):
        bx, by = s * 8, 8
        p.pg(turn([(bx - 7.5, by - 33), (bx + 7.5, by - 33), (bx + 8.5, by), (bx - 8.5, by)], rot, bx, by), 7)
    p.pg([(-20, 3), (20, 3), (22, 35), (-22, 35)], 13, opaque=True)
    p.rr(4, 10, 21, 19, 4.5, opaque=True)
    p.rr(5, 16, 21, 28, 4.5, opaque=True)
    p.rr(-25, 12, -1, 28, 8, rot=14, opaque=True)


def sailor_moon(p):  # the moon stick: a heart-and-crescent-topped wand with small wings
    top = spline([(16, -36), (24, -44), (34, -49), (44, -50)])
    feathers = []
    for a, b in [((44, -50), (40, -41)), ((40, -41), (32, -34)), ((32, -34), (22, -29))]:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        r = math.dist(a, b) / 2
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        feathers += arc(mx, my, r, r, ang - 180, ang)[1:]
    wing = top + feathers
    for s in (1, -1):
        p.path([(s * x, y) for x, y in wing], True)
    p.rr(-3, -6, 3, 46, 2, opaque=True)
    p.o(0, 50, 5, opaque=True)
    p.rr(-6, 4, 6, 10, 2, opaque=True)
    moon = arc(0, -30, 25, 25, 15, 165) + arc(0, -38, 22, 22, 160, 20)
    p.path(moon, True, opaque=True)
    p.o(0, -4, 5, opaque=True)
    lobe = math.degrees(math.atan2(-math.sqrt(21 ** 2 - 19 ** 2), 19)) + 360
    side = math.degrees(math.atan2(56, 19) + math.acos(21 / math.hypot(19, 56)))
    half = arc(-19, -12, 21, 21, lobe, side) + [(0, 44)]
    heart = half + mirror(half)[-2:0:-1]
    p.path([(x * 0.36, y * 0.36 - 34) for x, y in heart], True, opaque=True)
    p.sparkle(36, -64, 5.5)


def sakura_wars(p):  # a cherry blossom with a katana behind it: five notched petals, stamens with dot heads, and the
    # sword's grip and tsuba below the flower, its blade tip above
    def sword(q):
        return [(x - 34, y + 34) for x, y in turn(q, -45)]

    blade = sword(spline([(5, -3.5), (50, -4), (92, -6), (116, -11)])
                  + spline([(116, -11), (96, 0), (50, 3), (5, 3)])[1:])
    p.path(blade, True)
    with p.inside(blade):
        p.path(sword(spline([(3, -0.5), (50, -1), (92, -3), (118, -9)])))
    grip = sword([(-3, -4.5), (-32, -4.5), (-32, 4.5), (-3, 4.5)])
    p.pg(grip, 1.5)
    with p.inside(rounded(grip, 1.5)):
        for x in range(-27, -5, 9):
            p.l(sword([(x - 5, -7), (x + 5, 7)]), 0)
            p.l(sword([(x + 5, -7), (x - 5, 7)]), 0)
    p.pg(sword([(-3, -11), (5, -11), (5, 11), (-3, 11)]), 2, opaque=True)
    cx, cy = 10, -8
    half = [(0, -5), (7, -12), (14, -22), (15, -31), (10, -37), (4, -36), (0, -30)]
    petal = half + mirror(half)[-2:0:-1]
    for a in range(0, 360, 72):
        p.path([(x + cx, y + cy) for x, y in turn(spline(petal, closed=True), a)], True, opaque=True)
    for a in range(0, 360, 72):
        x, y = turn([(0, -18)], a)[0]
        p.l([(cx + x * 0.36, cy + y * 0.36), (cx + x * 0.86, cy + y * 0.86)], 0)
        p.o(cx + x, cy + y, 2.2)
    p.o(cx, cy, 6.5, opaque=True)
    p.o(cx, cy, 0.8)


def sega_arcade(p):  # opa-opa, fantasy zone's round ship, side on and flying right: a big front window, feathered
    # wings on top, two little feet, a jet nozzle at the back and its exhaust trail
    def wing(dx, dy):  # a bird's wing pointing up and back: a smooth leading edge, three round feathers behind
        flat = (spline([(0, 7), (10, 13), (24, 12), (38, 0)])[:-1] + arc(32, 0, 6, 6, 0, -180)[:-1]
                + arc(19, 0, 7, 7, 0, -180)[:-1] + arc(5, 0, 7, 7, 0, -180)[:-1])
        return [(x + dx, y + dy) for x, y in turn(flat, -118)]
    p.path(wing(20, -20), True)
    for x in (8, -14):
        p.l([(x, 18), (x, 34)], 0)
        p.pg([(x - 7, 34), (x + 6, 34), (x + 8, 40), (x - 7, 40)], 2.5, opaque=True)
    p.rr(-40, -6, -26, 6, 2)
    for y in (-8, 8):
        p.l([(-48, y), (-60, y)], 0)
    p.l([(-46, 0), (-66, 0)], 0)
    body = arc(0, 0, 32, 27, 0, 360)
    p.path(body, True, opaque=True)
    with p.inside(body):
        p.path(arc(-4, -4, 40, 20, 20, 160))
    p.path(wing(-4, -14), True, opaque=True)
    p.o(15, -2, 10.5, 11.5)
    p.path(arc(15, -2, 6, 7, 200, 260))


def shining_force(p):  # a cavalry lance with a swallowtail pennant, crossed behind a round shield with a star boss
    lance = lambda pts: turn([(x, y) for x, y in pts], 40)
    p.pg(lance([(-2.5, -34), (-30, -30), (-20, -25), (-30, -18), (-2.5, -22)]), 1.5)
    p.pg(lance([(-2.5, -40), (2.5, -40), (2.5, 52), (-2.5, 52)]), 1, opaque=True)
    p.pg(lance([(-5.5, -38), (0, -66), (5.5, -38)]), 1.5, opaque=True)
    p.o(-8, 14, 30, opaque=True)
    p.o(-8, 14, 23)
    p.pg(star(-8, 14, 13, 5.5), 1)


def spider_man(p):  # spider-man's mask from the front: the web over it and the big angled eyes
    half = [(0, -46), (18, -42), (30, -30), (35, -12), (33, 6), (27, 26), (15, 40), (0, 47)]
    head = spline(half + mirror(half[::-1])[1:-1], closed=True)
    p.path(head, True)

    def at(a, f):  # the point f of the way from the web's centre to the head's outline
        dx, dy = math.cos(math.radians(a)), math.sin(math.radians(a))
        reach = min(t for (x0, y0), (x1, y1) in zip(head, head[1:] + head[:1])
                    for d in [dx * (y1 - y0) - dy * (x1 - x0)] if d
                    for t, s in [((x0 * (y1 - y0) - y0 * (x1 - x0)) / d, (x0 * dy - y0 * dx) / d)]
                    if t > 0 and 0 <= s <= 1)
        return f * reach * dx, f * reach * dy

    angles = [90 + 45 * k for k in range(8)]
    with p.inside(head):
        for a in angles:
            p.l([(0, 0), at(a, 1.2)], 0)
        for f in (0.3, 0.57, 0.84):
            for a in angles:
                p.c([at(a, f), at(a + 22.5, f * 0.86), at(a + 45, f)])
    eye = [(4, -5), (8, -18), (15, -26), (25, -27), (26.5, -16), (22, -8), (13, -4)]
    p.pg(eye, 5, opaque=True)
    p.pg(mirror(eye), 5, opaque=True)


def star_trek(p):  # the arrowhead delta badge in front of an orbit ring, a star on it
    p.o(0, 6, 48, 14, -18)
    p.pg([(0, -46), (30, 40), (0, 24), (-30, 40)], 2.5, opaque=True)
    p.pg(star(0, 6, 10, 4.2), 0.8)
    p.sparkle(-36, -30, 6)
    p.sparkle(34, -38, 5)


def suikoden(p):  # a true rune's seal: the five-point star of destiny inside a double ring, rune letters written
    # around it between the rings
    p.o(0, 0, 47)
    p.o(0, 0, 35)
    p.pg(star(0, 0, 35, 14), 0.8)
    p.o(0, 0, 2.2)
    p.o(0, 0, 0.8)
    runes = [  # letters about 7 units tall, upright toward the rim
        [[(0, 3.5), (0, -3.5)], [(-3, -3.5), (0, 0), (3, -3.5)]],
        [[(-2.5, -3.5), (2.5, -1.2), (-2.5, 1.2), (2.5, 3.5)]],
        [[(-3, -3.5), (3, 3.5)], [(3, -3.5), (-3, 3.5)]],
        [[(0, -3.5), (3, 0), (0, 3.5), (-3, 0), (0, -3.5)]],
        [[(-2, 3.5), (-2, -3.5), (2.5, -1.5), (-2, 0.5)]],
    ]
    for i in range(10):
        a = -90 + 18 + 36 * i
        for g in runes[i % 5]:
            p.l(turn([(x, y - 41) for x, y in g], a + 90), 0)


def super_robot_wars(p):  # the rocket punch: a robot forearm and gauntlet launched forward, exhaust rings behind it
    for y in (-8, 8):
        p.l([(-56, y), (-48, y)], 0)
    p.l([(-54, 0), (-44, 0)], 0)
    for x, ry in ((-40, 9), (-31, 13)):
        p.o(x, 0, 3, ry)
    arm = [(-24, -11), (12, -15), (12, 15), (-24, 11)]
    p.pg(arm, 2)
    with p.inside(rounded(arm, 2)):
        for x in (-12, 0):
            p.l([(x, -20), (x, 20)], 0)
    p.pg([(-24, -8), (-28, -11), (-28, 11), (-24, 8)], 1, opaque=True)
    p.rr(9, -19, 17, 19, 2, opaque=True)
    fist = rounded([(17, -18), (48, -18), (48, 18), (17, 18)], 7)
    p.path(fist, True, opaque=True)
    with p.inside(fist):
        p.l([(38, -30), (38, 30)], 0)
        for y in (-9, 0, 9):
            p.l([(38, y), (60, y)], 0)
    p.rr(20, -11, 33, -2, 4.5, opaque=True)


def tales_of(p):  # an exsphere: a faceted gem in an ornate hexagonal setting, a key-crest below and a short chain above
    cy = 6
    hexa = lambda r: [(r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in range(-90, 270, 60)]
    for y in (-44, -34):
        p.o(0, y, 4, 7, opaque=True)
    p.pg(hexa(36), 3, opaque=True)
    p.pg(hexa(28), 2.5)
    gem = arc(0, cy, 18, 18, 0, 360)
    p.path(gem, True)
    table = hexa(8)
    p.pg(table, 0)
    with p.inside(gem):
        for x, y in table:
            p.l([(x, y), (x + (x - 0) * 3, cy + (y - cy) * 3)], 0)
    p.pg([(0, 34), (9, 44), (0, 54), (-9, 44)], 2, opaque=True)
    p.o(0, 44, 2.2)
    p.o(0, 44, 0.8)


def tokusatsu(p):  # a sentai hero's helmet, front on: a glinting t-shaped visor, a crest gem on the brow, ear
    # disks, the rim of its faceplate and two antennae
    for side in (lambda q: q, mirror):
        p.pg(side([(-6, -43), (-25, -70), (-11, -42)]), 1)
    half = [(0, -46), (24, -43), (35, -28), (37, 0), (35, 24), (28, 40), (14, 46), (0, 46)]
    helm = rounded(half + mirror(half)[-2:0:-1], 9)
    p.path(helm, True, opaque=True)
    half = [(0, -20), (28, -20), (30, -10), (23, -2), (7, -2), (7, 24), (0, 26)]
    visor = rounded(half + mirror(half)[-2:0:-1], 2)
    p.path(visor, True)
    with p.inside(visor):
        for x in (-22, -14):
            p.l([(x - 8, 0), (x + 8, -24)], 0)
    p.pg([(0, -38), (6, -31), (0, -24), (-6, -31)], 1)
    with p.inside(helm):
        p.path(arc(0, 4, 46, 30, 10, 170))
    for x in (-1, 1):
        p.o(37 * x, 6, 6, 9, opaque=True)
        p.o(37 * x, 6, 2.2, 4)


def tomb_raider(p):  # a stepped temple: stairs up its front to a shrine doorway, lit by two braziers
    half = [(-50, 44), (-45, 32), (-39, 32), (-35, 20), (-29, 20), (-25, 8)]
    p.pg(half + mirror(half[::-1]), 1.2)
    for y, hw in ((32, 39), (20, 29)):
        p.l([(-hw, y), (hw, y)], 0)
    for s in (1, -1):
        p.l([(s * 6, 44), (s * 6, 8)], 0)
    for y in (38, 26, 14):
        p.l([(-6, y), (6, y)], 0)
    p.rr(-8, -12, 8, 8, 1.2, opaque=True)
    p.rr(-11, -18, 11, -12, 1.5, opaque=True)
    p.path([(-4, 8)] + arc(0, -1, 4, 4, 180, 360) + [(4, 8)])
    for s in (1, -1):
        p.cc([(s * (18 + x), y) for x, y in [(0, 4), (-4.5, 0), (-5, -5), (-2.5, -9), (-1, -15), (1.5, -9), (3.5, -11),
                                           (5, -5), (4.5, 0)]])
        p.pg([(s * 14.5, 2), (s * 21.5, 2), (s * 20, 8), (s * 16, 8)], 0.8, opaque=True)




def transformers(p):  # a semi-truck cab from the front: grille, twin exhaust stacks, windscreen and headlights
    for s in (1, -1):
        p.rr(s * 30, 32, s * 42, 50, 2.5)
        p.rr(s * 35, -52, s * 41, 22, 2.5)
        p.l([(s * 30, -20), (s * 35, -20)], 0)
        p.l([(s * 30, 10), (s * 35, 10)], 0)
    for x in (-12, 0, 12):
        p.rr(x - 3.5, -49, x + 3.5, -45, 2)
    p.l([(-30, 28), (-30, -36), (-26, -42), (26, -42), (30, -36), (30, 28)], 3)
    p.rr(-24, -35, -2.5, -15, 2.5)
    p.rr(2.5, -35, 24, -15, 2.5)
    grille = rounded([(-12, -8), (12, -8), (12, 26), (-12, 26)], 2.5)
    p.path(grille, True)
    with p.inside(grille):
        for y in (1, 9, 17):
            p.l([(-14, y), (14, y)], 0)
    for s in (1, -1):
        p.o(s * 22, 4, 4)
    p.rr(-44, 28, 44, 37, 3, opaque=True)


def wild_arms(p):  # a revolver's cylinder from the front: a hammer spur above, six chambers, a loaded one with a primer
    cy = 8
    p.pg([(-9, -26), (-5, -48), (14, -48), (9, -26)], 3, opaque=True)
    p.o(0, cy, 36, opaque=True)
    for k, a in enumerate(range(-90, 270, 60)):
        x, y = 21 * math.cos(math.radians(a)), cy + 21 * math.sin(math.radians(a))
        p.o(x, y, 7.5)
        if k == 1:
            p.o(x, y, 2.2)
    p.o(0, cy, 5)
    p.sparkle(-36, -38, 6)
    p.sparkle(40, -30, 5)


def wizardry(p):  # a tall wizard's hat: its tip curled over, a buckled band and stars
    p.o(0, 30, 50, 12)
    cone = (spline([(-26, 28), (-19, 4), (-11, -22), (-1, -40), (12, -50), (26, -50), (36, -42), (38, -32)])
            + spline([(38, -32), (30, -36), (20, -38), (12, -30), (10, -10), (16, 10), (26, 28)])[1:]
            + arc(0, 28, 26, 6, 0, 180)[1:-1])
    p.path(cone, True, opaque=True)
    with p.inside(cone):
        for y in (12, 22):
            p.path(arc(0, y - 6, 40, 6, 0, 180))
    p.rr(-8, 7, 8, 26, 2, opaque=True)
    p.rr(-3, 12, 3, 21, 1)
    p.pg(star(-3, -8, 6, 2.6), 0.8)
    p.pg(star(4, -32, 4.5, 2), 0.6)
    p.sparkle(-34, -26, 6)
    p.sparkle(30, -4, 5)


def worms(p):  # an ornate holy grenade: an orb with a jewelled band, a cross on top and rays of light
    cx, cy, r = 0, 14, 28
    orb = arc(cx, cy, r, r, 0, 360)
    p.path(orb, True)
    with p.inside(orb):
        p.l([(-40, cy - 5), (40, cy - 5)], 0)
        p.l([(-40, cy + 5), (40, cy + 5)], 0)
        p.l([(-4, -20), (-4, cy - 5)], 0)
        p.l([(4, -20), (4, cy - 5)], 0)
    p.rr(-9, -21, 9, -13, 2.5, opaque=True)
    p.pg([(-4, -49), (4, -49), (4, -41), (12, -41), (12, -33), (4, -33), (4, -21), (-4, -21), (-4, -33), (-12, -33),
          (-12, -41), (-4, -41)], 1.2)
    for a in (-140, -40, 40, 140):
        p.l(turn([(cx + r + 8, cy), (cx + r + 15, cy)], a, cx, cy), 0)


def wwe(p):  # a wrestling ring corner: the turnbuckle post with its three padded ropes and the ring bell on the post
    for y in (-34, -16, 2):
        p.l([(-24, y), (70, y + 10)], 0)
    p.l([(-24, 13), (-38, 13), (-38, 20)], 2)
    p.path(arc(-38, 33, 11, 11, 180, 360) + [(-27, 33), (-49, 33)], True, opaque=True)
    p.rr(-53, 33, -23, 38, 2, opaque=True)
    p.o(-38, 20, 2.2, opaque=True)
    p.rr(-26, -48, -16, 46, 2.5, opaque=True)
    p.rr(-30, -52, -12, -48, 1.5, opaque=True)
    for y in (-34, -16, 2):
        p.rr(-30, y - 5.5, -12, y + 5.5, 4, opaque=True)


def x_men(p):  # the X-Men badge: a double ring, and a heavy X across it that splits the field into four wedges
    inner = arc(0, 0, 40, 40, 0, 360)
    c, t = 14.1, 60
    x = [(0, -c), (t, -c - t), (t + c, -t), (c, 0), (c + t, t), (t, t + c), (0, c), (-t, c + t), (-t - c, t),
         (-c, 0), (-c - t, -t), (-t, -t - c)]
    p.path(arc(0, 0, 47, 47, 0, 360), True)
    p.path(inner, True)
    with p.inside(inner):
        p.path(x, True)


def yu_gi_oh(p):  # the millennium puzzle: an upside-down golden pyramid on its cord, the eye on its face
    p.path(arc(0, -42, 13, 15, 105, 435))
    top = [(-36, -18), (-27, -28), (27, -28), (36, -18)]
    p.pg(top, 1.5, opaque=True)
    p.pg([(-36, -18), (36, -18), (0, 46)], 1.5, opaque=True)
    p.o(0, -23, 4.2, opaque=True)
    eye = arc(0, 12, 17, 15, 213, 327) + arc(0, -4, 17, 15, 33, 147)[1:-1]
    p.path(eye, True)
    p.o(0, 4, 2.2)
    p.o(0, 4, 0.8)


ART = {
    "adventure": (adventure, (44, 146, 118), -6, 1.0, (0, 0)),
    "fighting": (fighting, (232, 112, 42), -8, 0.92, (-22, 0)),
    "horror": (horror, (72, 52, 96), 4, 1.0, (0, 0)),
    "puzzle": (puzzle, (228, 186, 42), -6, 1.0, (0, 0)),
    "racing": (racing, (96, 104, 116), -4, 1.0, (0, 0)),
    "rhythm": (rhythm, (236, 118, 108), -4, 1.0, (0, 0)),
    "rpg": (rpg, (122, 84, 184), 8, 1.0, (0, 0)),
    "sports": (sports, (72, 160, 74), 10, 1.0, (0, 0)),
    "surprise": (surprise, (201, 62, 110), -6, 1.0, (0, 10)),
    "backlog": (backlog, (100, 116, 160), -6, 1.0, (6, 0)),
    "benchmarks": (benchmarks, (104, 64, 214), -6, 0.95, (-10, 0)),
    "completed": (completed, (212, 160, 40), 6, 1.0, (-6, 0)),
    "decades": (decades, (164, 84, 116), -7, 1.0, (-6, 0)),
    "favorites": (favorites, (228, 70, 100), -8, 1.0, (-4, 0)),
    "hacks-homebrew": (hacks_homebrew, (170, 150, 44), 38, 1.0, (0, 0)),
    "hard-mode": (hard_mode, (44, 40, 52), -6, 1.0, (0, 0)),
    "holiday": (holiday, (100, 168, 222), 10, 1.0, (0, 0)),
    "imports": (imports, (24, 116, 150), 0, 1.0, (-4, 0)),
    "kids": (kids, (104, 196, 188), -6, 1.0, (0, 0)),
    "late-night": (late_night, (58, 48, 120), 0, 1.0, (0, 0)),
    "now-playing": (now_playing, (76, 100, 236), -8, 0.95, (-12, 0)),
    "soundtracks": (soundtracks, (230, 70, 160), -8, 1.0, (-22, 0)),
    "wishlist": (wishlist, (222, 96, 78), -8, 1.0, (-8, 0)),
    "recently-added": (recently_added, (52, 152, 110), -6, 1.0, (-30, 0)),
    "all-time-best": (all_time_best, (110, 62, 160), -6, 1.0, (-20, 0)),
    "replay": (replay, (48, 130, 190), -45, 1.0, (0, 0)),
    "on-hold": (on_hold, (112, 118, 130), -6, 1.0, (3, 0)),
    "party": (party, (232, 92, 150), -4, 1.04, (-10, 0)),
    "cards": (cards, (30, 110, 84), -6, 1.08, (0, 0)),
    "mystery": (mystery, (126, 92, 70), 14, 1.0, (-6, 0)),
    "ninja": (ninja, (50, 54, 78), 18, 1.0, (0, 0)),
    "mecha": (mecha, (92, 112, 140), -5, 1.0, (-6, 10)),
    "sci-fi": (sci_fi, (20, 90, 110), -8, 1.0, (-6, 0)),
    "halloween": (halloween, (98, 50, 130), -5, 1.0, (-4, 0)),
    "prototypes": (prototypes, (40, 92, 170), -6, 1.0, (-8, 0)),
    "wrestling": (wrestling, (160, 40, 56), -8, 0.9, (-14, 0)),
    "donkey-kong": (donkey_kong, (134, 84, 48), 10, 1.0, (-12, 0)),
    "yoshi": (yoshi, (90, 180, 70), 12, 1.0, (0, 0)),
    "wario": (wario, (214, 168, 28), -6, 1.0, (2, 0)),
    "king-of-fighters": (king_of_fighters, (196, 40, 52), -6, 1.0, (-8, 0)),
    "capcom-vs": (capcom_vs, (40, 96, 200), -6, 1.0, (-30, 0)),
    "metal-gear": (metal_gear, (70, 84, 72), -4, 1.0, (-40, 0)),
    "fire-emblem": (fire_emblem, (182, 48, 44), -6, 1.0, (-10, 0)),
    "farming": (farming, (148, 170, 60), 6, 1.0, (0, 0)),
    "phantasy-star": (phantasy_star, (64, 88, 176), -5, 0.92, (-12, 0)),
    "ys": (ys, (38, 112, 124), -6, 0.9, (-14, 0)),
    "horses": (horses, (150, 96, 60), -5, 0.95, (-34, 0)),
    "professor-layton": (professor_layton, (150, 78, 44), -6, 1.0, (-10, 0)),
    "mortal-kombat": (mortal_kombat, (140, 32, 28), 0, 0.95, (-12, 0)),
    "tekken": (tekken, (96, 52, 150), 0, 0.9, (-28, 0)),
    "samurai-shodown": (samurai_shodown, (120, 40, 50), -30, 1.12, (-14, 14)),
    "fatal-fury": (fatal_fury, (60, 100, 150), -4, 1.0, (-16, 0)),
    "r-type": (r_type, (108, 58, 88), -6, 0.85, (-30, 22)),
    "star-fox": (star_fox, (46, 92, 168), -6, 1.0, (-10, 0)),
    "contra": (contra, (44, 52, 104), 0, 0.9, (-28, 0)),
    "ninja-gaiden": (ninja_gaiden, (92, 40, 110), 0, 1.0, (-6, 0)),
    "gradius": (gradius, (34, 74, 120), -6, 0.9, (-22, 0)),
    "metal-slug": (metal_slug, (120, 110, 56), -4, 1.0, (-14, 0)),
    "shin-megami-tensei": (shin_megami_tensei, (150, 36, 48), -6, 1.0, (-10, 0)),
    "kingdom-hearts": (kingdom_hearts, (60, 84, 170), -32, 0.88, (-30, -6)),
    "mana": (mana, (60, 150, 96), -5, 1.0, (-8, 0)),
    "lunar": (lunar, (70, 92, 160), -6, 0.95, (-18, 0)),
    "ace-attorney": (ace_attorney, (34, 52, 110), -6, 1.0, (-16, 0)),
    "pac-man": (pac_man, (28, 36, 96), -6, 1.0, (-12, 0)),
    "tetris": (tetris, (40, 170, 200), -5, 1.0, (-36, 0)),
    "dragon-quest": (dragon_quest, (60, 130, 220), -5, 1.0, (-6, 0)),
    "3d-platformers": (platformers_3d, (240, 150, 40), -4, 1.0, (0, 0)),
    "action-classics": (action_classics, (198, 66, 58), 32, 1.0, (0, 0)),
    "arcade-brawlers": (arcade_brawlers, (206, 84, 44), -8, 1.0, (0, 0)),
    "arcade-classics": (arcade_classics, (70, 78, 170), 6, 1.0, (0, 0)),
    "best-of-16-bit": (best_of_16_bit, (112, 96, 176), -8, 1.0, (6, 0)),
    "castlevania": (castlevania, (120, 36, 60), -6, 0.88, (-12, 0)),
    "co-op": (co_op, (36, 150, 160), -4, 1.0, (-24, 0)),
    "dungeon-crawlers": (dungeon_crawlers, (104, 92, 80), 28, 1.0, (0, 0)),
    "fan-translations": (fan_translations, (214, 92, 124), -5, 1.0, (-26, 0)),
    "final-fantasy": (final_fantasy, (64, 132, 206), 10, 1.0, (0, 0)),
    "fps": (fps, (156, 60, 48), 8, 1.0, (0, 0)),
    "handheld-greatest-hits": (handheld_greatest_hits, (120, 170, 60), -8, 1.0, (0, 0)),
    "hidden-gems": (hidden_gems, (40, 160, 150), -6, 1.0, (0, 0)),
    "jrpg-essentials": (jrpg_essentials, (176, 124, 44), -6, 1.0, (0, 0)),
    "kart-racers": (kart_racers, (224, 76, 64), -8, 0.9, (-32, 0)),
    "kirby": (kirby, (238, 132, 166), 0, 1.0, (-10, 0)),
    "licensed-classics": (licensed_classics, (60, 68, 84), -6, 1.0, (-6, 0)),
    "life-sim": (life_sim, (104, 172, 84), -5, 0.92, (-34, 0)),
    "light-gun": (light_gun, (228, 120, 52), -10, 0.95, (-36, 0)),
    "mario": (mario, (216, 56, 56), -6, 1.0, (0, 0)),
    "mega-man": (mega_man, (48, 136, 216), 10, 1.0, (-8, 0)),
    "metroid": (metroid, (224, 104, 36), 0, 1.0, (-6, 0)),
    "metroidvanias": (metroidvanias, (84, 76, 150), -6, 1.0, (0, 0)),
    "pinball": (pinball, (170, 70, 170), -6, 1.0, (-14, 0)),
    "platformers": (platformers, (68, 148, 220), -5, 1.0, (0, 0)),
    "pokemon": (pokemon, (236, 180, 30), -4, 1.0, (-14, 0)),
    "resident-evil": (resident_evil, (140, 40, 44), 16, 1.0, (0, 0)),
    "retro-oddities": (retro_oddities, (176, 112, 52), -6, 1.0, (6, 0)),
    "rpg-series": (rpg_series, (132, 72, 148), -10, 1.0, (0, 0)),
    "run-and-gun": (run_and_gun, (96, 124, 68), 12, 1.0, (0, 0)),
    "shmups": (shmups, (44, 60, 120), 16, 1.0, (0, 0)),
    "short-sessions": (short_sessions, (60, 150, 190), 8, 1.0, (0, 0)),
    "sonic": (sonic, (36, 96, 200), -4, 1.0, (-20, 0)),
    "star-wars": (star_wars, (40, 44, 60), -32, 1.0, (0, 0)),
    "stealth": (stealth, (86, 110, 100), -5, 1.0, (0, 6)),
    "strategy-tactics": (strategy_tactics, (150, 102, 62), 5, 1.0, (0, 0)),
    "street-fighter": (street_fighter, (226, 88, 40), -14, 1.0, (-22, 0)),
    "survival-horror": (survival_horror, (58, 62, 70), -24, 1.0, (-24, 0)),
    "system-essentials": (system_essentials, (72, 128, 180), -7, 1.0, (0, 0)),
    "zelda": (zelda, (52, 140, 84), -6, 1.0, (0, 0)),
    "golden-axe": (golden_axe, (176, 128, 36), 18, 0.9, (-14, 0)),
    "streets-of-rage": (streets_of_rage, (36, 70, 150), -6, 1.0, (-16, 10)),
    "dragon-ball": (dragon_ball, (232, 128, 30), 0, 1.0, (-24, 0)),
    "disney": (disney, (56, 82, 176), -6, 1.0, (-26, 0)),
    "namco": (namco, (166, 52, 74), -6, 1.0, (-10, 0)),
    "teenage-mutant-ninja-turtles": (teenage_mutant_ninja_turtles, (128, 56, 112), -6, 0.9, (-36, 0)),
    "bomberman": (bomberman, (70, 64, 176), -6, 1.0, (-26, 0)),
    "pokemon-spin-offs": (pokemon_spin_offs, (60, 128, 196), -6, 0.9, (-6, 0)),
    "atelier": (atelier, (196, 120, 60), -6, 1.0, (-26, 0)),
    "batman": (batman, (70, 80, 110), -8, 0.95, (-4, 0)),
    "bubble-bobble": (bubble_bobble, (110, 140, 200), -6, 1.0, (-14, 12)),
    "crash-spyro": (crash_spyro, (90, 70, 40), -6, 1.0, (-10, 0)),
    "darius": (darius, (34, 96, 150), -4, 0.9, (-30, 0)),
    "digimon": (digimon, (28, 120, 170), -6, 1.0, (-14, 0)),
    "doom-id-tech": (doom_id_tech, (90, 32, 40), -6, 1.0, (-10, 0)),
    "dusty-game-society": (dusty_game_society, (232, 112, 32), -6, 1.0, (-8, 0)),
    "doraemon": (doraemon, (20, 150, 240), -6, 1.0, (-12, 0)),
    "double-dragon": (double_dragon, (196, 60, 40), 0, 0.7, (-32, 0)),
    "dynasty-warriors": (dynasty_warriors, (168, 44, 40), 20, 1.0, (-12, 6)),
    "ganbare-goemon": (ganbare_goemon, (120, 30, 170), 0, 1.0, (-4, 0)),
    "ghosts-n-goblins": (ghosts_n_goblins, (70, 60, 100), 0, 0.78, (-14, 6)),
    "grand-theft-auto": (grand_theft_auto, (214, 64, 200), -6, 1.0, (-10, 0)),
    "gundam": (gundam, (52, 96, 132), -4, 0.95, (-30, 10)),
    "harry-potter": (harry_potter, (90, 20, 30), -6, 1.0, (-14, 0)),
    "hello-kitty-sanrio": (hello_kitty_sanrio, (232, 112, 160), -6, 0.95, (-20, 0)),
    "indiana-jones": (indiana_jones, (70, 50, 20), -6, 1.0, (-10, 0)),
    "james-bond-007": (james_bond_007, (18, 18, 22), -6, 1.0, (-14, 0)),
    "koei-historical": (koei_historical, (150, 40, 36), -6, 0.9, (-6, 0)),
    "kunio-kun": (kunio_kun, (180, 40, 150), -6, 1.0, (-10, 0)),
    "lego": (lego, (250, 200, 10), -4, 1.1, (-10, 8)),
    "looney-tunes": (looney_tunes, (214, 150, 96), -6, 1.0, (-14, 0)),
    "marvel": (marvel, (226, 32, 40), -6, 1.0, (-16, 0)),
    "medarot": (medarot, (46, 120, 96), -6, 0.95, (-10, 22)),
    "mega-man-battle-network": (mega_man_battle_network, (40, 110, 200), -6, 1.0, (-12, 0)),
    "monster-hunter": (monster_hunter, (110, 140, 40), -6, 1.0, (0, -45)),
    "mystery-dungeon": (mystery_dungeon, (130, 160, 110), -6, 1.0, (-2, 0)),
    "naruto": (naruto, (240, 136, 44), -6, 1.0, (-24, 0)),
    "nickelodeon": (nickelodeon, (150, 206, 20), -6, 1.0, (-20, 0)),
    "nintendo-wars": (nintendo_wars, (176, 56, 48), -4, 1.0, (4, 0)),
    "one-piece": (one_piece, (196, 60, 40), -8, 1.0, (-24, 0)),
    "persona": (persona, (30, 60, 150), -6, 0.88, (-22, 0)),
    "pixar": (pixar, (26, 62, 80), -4, 1.0, (-14, 0)),
    "puyo-puyo": (puyo_puyo, (20, 180, 90), -6, 1.0, (-14, 14)),
    "rayman": (rayman, (150, 80, 200), -8, 1.3, (-8, 0)),
    "sailor-moon": (sailor_moon, (150, 120, 210), -10, 0.92, (-14, 18)),
    "sakura-wars": (sakura_wars, (64, 52, 128), -6, 0.92, (-12, -4)),
    "sega-arcade": (sega_arcade, (240, 130, 60), -6, 1.08, (-6, 6)),
    "shining-force": (shining_force, (200, 150, 50), -6, 1.0, (-6, 0)),
    "spider-man": (spider_man, (16, 40, 120), -6, 1.0, (-10, 0)),
    "star-trek": (star_trek, (40, 56, 140), -6, 1.0, (-14, 0)),
    "suikoden": (suikoden, (30, 110, 140), -6, 0.95, (-24, 0)),
    "super-robot-wars": (super_robot_wars, (196, 70, 36), -6, 0.88, (-34, 0)),
    "tales-of": (tales_of, (188, 70, 92), -6, 1.0, (-6, -8)),
    "tokusatsu": (tokusatsu, (40, 70, 160), -6, 0.95, (-22, 6)),
    "tomb-raider": (tomb_raider, (196, 150, 90), -6, 1.0, (-16, -34)),
    "tony-hawk": (tony_hawk, (226, 140, 36), -20, 1.08, (0, 0)),
    "transformers": (transformers, (178, 52, 64), -5, 0.95, (-30, 0)),
    "wild-arms": (wild_arms, (190, 130, 70), -6, 1.0, (-14, 0)),
    "wizardry": (wizardry, (78, 62, 150), -6, 1.0, (-10, 0)),
    "worms": (worms, (100, 150, 40), -6, 1.0, (-22, 0)),
    "wwe": (wwe, (210, 50, 20), -4, 1.0, (-6, 0)),
    "x-men": (x_men, (70, 20, 110), 0, 1.0, (-20, 0)),
    "yu-gi-oh": (yu_gi_oh, (150, 118, 32), -6, 1.0, (-12, 0)),
}


# ---------------------------------------------------------------- rendering

def _resample(pts, closed, step):
    if closed:
        pts = pts + [pts[0]]
    out, carry = [pts[0]], 0.0
    for a, b in zip(pts, pts[1:]):
        d = math.dist(a, b)
        t = step - carry
        while t <= d:
            out.append((a[0] + (b[0] - a[0]) * t / d, a[1] + (b[1] - a[1]) * t / d))
            t += step
        carry = (carry + d) % step
    return out


def _ink(strokes, rng):
    """The strokes (in px) as an L mask at SS scale."""
    size = (W * SS, H * SS)
    img = Image.new("L", size, 0)
    r = STROKE / 2 * SS
    for pts, closed, opaque, clip in strokes:
        if opaque:
            ImageDraw.Draw(img).polygon([(x * SS, y * SS) for x, y in pts], fill=255 if opaque == "ink" else 0)
        if opaque == "ink":
            continue
        layer = Image.new("L", size, 0) if clip else img
        draw = ImageDraw.Draw(layer)
        for x, y in _resample(pts, closed, 0.5):
            draw.ellipse((x * SS - r, y * SS - r, x * SS + r, y * SS + r), fill=255)
        if clip:
            mask = Image.new("L", size, 0)
            ImageDraw.Draw(mask).polygon([(x * SS, y * SS) for x, y in clip], fill=255)
            img.paste(255, mask=ImageChops.multiply(layer, mask))
    # rough edges, like the theme's brush
    noise = Image.frombytes("L", img.size, rng.randbytes(img.width * img.height))
    noise = noise.filter(ImageFilter.GaussianBlur(SS * 0.45))
    soft = img.filter(ImageFilter.GaussianBlur(SS * 0.55))
    rough = ImageChops.add(soft, noise, 1, -128).point(lambda v: 255 if v > 127 else 0)
    return rough.resize((W, H), Image.LANCZOS)


def render(art_id):
    draw, colour, rot, scale, (dx, dy) = ART[art_id]
    pen = Pen()
    draw(pen)
    rng = random.Random(zlib.crc32(art_id.encode()))

    def place(pts):
        return [(CENTER[0] + dx + x * UNIT * scale, CENTER[1] + dy + y * UNIT * scale) for x, y in turn(pts, rot)]

    strokes = [(place(pts), closed, opaque, clip and place(clip)) for pts, closed, opaque, clip in pen.strokes]
    band = Image.new("L", (W, H), 0)
    for y in range(H):
        left, right = (edge - BAND[2] * (y + 0.5) for edge in BAND[:2])
        for x in range(int(left), min(W, int(right) + 1)):
            band.putpixel((x, y), round(255 * (min(x + 1, right) - max(x, left))))
    img = Image.new("RGB", (W, H), colour)
    img.paste(Image.new("RGB", (W, H), INK), mask=_ink(strokes, rng))
    img.putalpha(band)
    return img


def write_readme():
    """Write art/README.md, a gallery of every picture so they can be browsed on GitHub. Sync never copies it."""
    with open(os.path.join(OUT, "..", "art.json")) as f:
        names = {"surprise": "Surprise", **json.load(f)}
    ids = sorted(f[:-4] for f in os.listdir(OUT) if f.endswith(".png"))
    cell = '<td align="center" valign="top"><img src="{0}.png" width="120" alt="{1}"><br><sub>{1}<br><code>{0}</code></sub></td>'
    rows = ["<tr>" + "".join(cell.format(i, html.escape(names.get(i, i))) for i in ids[n:n + 6]) + "</tr>" for n in range(0, len(ids), 6)]
    with open(os.path.join(OUT, "README.md"), "w") as f:
        f.write("# Art Book Next collection art\n\n"
                "Collection art for the [Art Book Next](https://github.com/anthonycaccese/art-book-next-es-de) theme by "
                "Anthony Caccese. These pictures are not part of that theme: they are LLM-generated, for my own personal use.\n\n"
                "Generated by `tools/gen_theme_art.py`; don't edit by hand.\n\n"
                "<table>\n" + "\n".join(rows) + "\n</table>\n")


def main(ids):
    for art_id in ids or ART:
        render(art_id).save(os.path.join(OUT, f"{art_id}.png"), optimize=True)
        print(art_id)
    write_readme()


if __name__ == "__main__":
    main(sys.argv[1:])
