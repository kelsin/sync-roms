"""Zelda app drawings, batch b (see common.py for the convention)."""
import math

from .common import arc, circ, dpad, line, rot, rpoly, rr, star


def _move(pts, dx, dy):
    return [(x + dx, y + dy) for x, y in pts]


def _low(cx, cy, rx, ry, n=24):
    """The lower half of an ellipse, left to right."""
    return line(*[(cx - rx * math.cos(math.pi * i / n), cy + ry * math.sin(math.pi * i / n)) for i in range(n + 1)])


def gamelist(a):
    """A list page with bullets and lines, and a pencil writing beside it."""
    a.out(rr(-38, -32, 6, 32, 5))
    for y in (-18, -4, 10):
        a.det(rr(-31, y - 3, -25, y + 3, 1), line((-18, y), (-1, y)))
    pen = rot([(-22, 0), (-14, -5), (22, -5), (22, 5), (-14, 5)], -55)
    a.out(rpoly(_move(pen, 26, 2), [0.8, 0.8, 1.5, 1.5, 0.8]))
    t = rot([(-14, -5), (-14, 5)], -55)
    a.det(line(*_move(t, 26, 2)))
    a.det(line(*_move(rot([(10, -5), (10, 5)], -55), 26, 2)))


def iconfresh(a):
    """Two refresh arrows round four small tiles."""
    r = 27
    for a0, a1 in ((-150, -15), (30, 165)):
        a.out(arc(0, 0, r, a0, a1))
        t = math.radians(a1)
        px, py = r * math.cos(t), r * math.sin(t)
        tx, ty = -math.sin(t), math.cos(t)
        rx, ry = math.cos(t), math.sin(t)
        a.out(line((px - tx * 9 + rx * 7, py - ty * 9 + ry * 7), (px, py), (px - tx * 9 - rx * 7, py - ty * 9 - ry * 7)))
    for x in (-15, 3):
        for y in (-15, 3):
            a.det(rr(x, y, x + 12, y + 12, 2))


def led(a):
    """A light bulb with its filament and rays."""
    arcpts = arc(0, -8, 17, 120, 420, 40)[0]
    a.out((arcpts + [(7, 16), (-7, 16)], True))
    a.out(rr(-7, 16, 7, 32, 2))
    a.det(line((-7, 24), (7, 24)), line((-4, 16), (-4, 2), (0, -4), (4, 2), (4, 16)))
    for ang in (180, 225, 270, 315, 360):
        t = math.radians(ang)
        a.det(line((26 * math.cos(t), -8 + 26 * math.sin(t)), (34 * math.cos(t), -8 + 34 * math.sin(t))))


def menuswitch(a):
    """A menu list above an on switch."""
    for y in (-28, -16, -4):
        a.out(rr(-32, y - 3, -26, y + 3, 1))
        a.det(line((-17, y), (30, y)))
    a.out(rr(-32, 8, 32, 34, 13))
    a.out(circ(19, 21, 8, 32))
    a.det(line((-20, 21), (-6, 21)))


def moonlight(a):
    """A crescent moon with a sparkle."""
    cx0, r0, cx1, cy1, r1 = -6, 28, 8, -6, 22
    # intersection of the two circles
    dx, dy = cx1 - cx0, cy1
    d = math.hypot(dx, dy)
    aa = (r0 * r0 - r1 * r1 + d * d) / (2 * d)
    h = math.sqrt(r0 * r0 - aa * aa)
    mx, my = cx0 + aa * dx / d, aa * dy / d
    p1 = (mx + h * dy / d, my - h * dx / d)
    p2 = (mx - h * dy / d, my + h * dx / d)

    def ang(p, cx, cy):
        return math.degrees(math.atan2(p[1] - cy, p[0] - cx))
    best = None
    for s0, s1 in ((p1, p2), (p2, p1)):
        o0, o1 = ang(s0, cx0, 0), ang(s1, cx0, 0)
        if o1 < o0:
            o1 += 360
        outer = arc(cx0, 0, r0, o0, o1, 48)[0]
        mid = outer[len(outer) // 2]
        if best is None or mid[0] < best[0][0]:
            best = (mid, outer, s1)
    outer = best[1]
    q0, q1 = ang(best[2], cx1, cy1), ang(outer[0], cx1, cy1)
    if q1 < q0:
        q1 += 360
    # inner circle from the outer's end back to its start, through the side nearer the moon's centre
    cand = [arc(cx1, cy1, r1, q0, q1, 40)[0], arc(cx1, cy1, r1, q1, q0 + 360, 40)[0][::-1]]
    inner = min(cand, key=lambda c: (c[len(c) // 2][0] - cx0) ** 2 + c[len(c) // 2][1] ** 2)
    a.out((outer + inner[1:-1], True))
    a.out(rpoly(star(24, 16, 10, 3, 4), 0.5))
    a.dot(8, 24, 1.6)


def pico8(a):
    """A PICO-8 palette: a frame round 16 small tiles."""
    a.out(rr(-37, -37, 37, 37, 7))
    for i in range(4):
        for j in range(4):
            x, y = -29 + i * 15.5, -29 + j * 15.5
            a.det(rr(x, y, x + 11, y + 11, 1.5))


def portmaster(a):
    """A cargo ship with a crane mast and containers."""
    a.out(rpoly([(-36, 8), (36, 8), (24, 26), (-24, 26)], [1, 1, 3, 3]))
    a.out(rr(-30, -6, -14, 8, 1), rr(-14, -6, 2, 8, 1), rr(-22, -20, -6, -6, 1))
    a.out(rr(12, -10, 28, 8, 1))
    a.det(line((20, -10), (20, -32), (-8, -32), (-8, -24)))
    for cx in (-28, -14, 0, 14, 28):
        a.det(arc(cx, 38, 7, 180, 360, 12))


def ppsspp(a):
    """A PSP handheld."""
    a.out(rr(-40, -20, 40, 20, 10))
    a.out(rr(-17, -13, 17, 13, 1.5))
    a.det(dpad(-30, 0, 5))
    for x, y in ((30, -5), (30, 5), (25, 0), (35, 0)):
        a.dot(x, y, 1.6)


def random(a):
    """A die showing five."""
    a.out(rr(-31, -31, 31, 31, 9))
    for x, y in ((-15, -15), (15, -15), (0, 0), (-15, 15), (15, 15)):
        a.dot(x, y, 3.2)


def recents(a):
    """A rewind: two arrows pointing back, in a frame."""
    a.out(rr(-34, -26, 34, 26, 7))
    for tip in (-21.5, 2.5):
        a.out(rpoly([(tip, 0), (tip + 18, -14), (tip + 18, 14)], 1.5))


def restore(a):
    """An arrow up out of a stack of discs."""
    a.out(rpoly([(0, -35), (15, -19), (6, -19), (6, -9), (-6, -9), (-6, -19), (-15, -19)], 1.2))
    top = [(20 * math.cos(math.radians(t)), 6 + 6 * math.sin(math.radians(t))) for t in range(0, 360, 8)]
    a.out((top, True))
    a.out(line((-20, 6), (-20, 26)), line((20, 6), (20, 26)), _low(0, 26, 20, 6))
    a.det(_low(0, 16, 20, 6))


DRAWINGS = {f.__name__: f for f in (gamelist, iconfresh, led, menuswitch, moonlight, pico8, portmaster, ppsspp, random, recents, restore)}
