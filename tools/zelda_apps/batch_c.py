"""Zelda app drawings, batch c (see common.py for the convention)."""
import math

from .common import arc, circ, ell, line, rpoly, rr


def _between(p, q, rp, rq):
    """A line from circle p (radius rp) to circle q (radius rq), ending on both circles."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    d = math.hypot(dx, dy)
    ux, uy = dx / d, dy / d
    return line((p[0] + ux * rp, p[1] + uy * rp), (q[0] - ux * rq, q[1] - uy * rq))


def retroarch(a):
    """An arcade joystick: ball, shaft and a base with two buttons."""
    a.out(circ(0, -20, 12), rr(-30, 8, 30, 32, 5))
    a.det(line((-3, -8), (-3, 8)), line((3, -8), (3, 8)), arc(0, -20, 7, 200, 260))
    a.det(circ(-17, 20, 4), circ(17, 20, 4))


def retroexpert(a):
    """A Sheikah eye: the expert mode."""
    a.out(arc(0, 36, 44, 234.9, 305.1, 20), arc(0, -36, 44, 54.9, 125.1, 20))
    a.det(circ(0, 0, 6.5), line((0, 8), (0, 30)), line((-22, -22), (-28, -30)), line((22, -22), (28, -30)))
    a.dot(0, 0, 4)


def rtc(a):
    """An alarm clock: two bells, hands and a tick for each hour at the quarters."""
    a.out(circ(0, 6, 24), circ(-21, -24, 6), circ(21, -24, 6))
    a.det(line((0, 6), (0, -10)), line((0, 6), (11, 6)), line((0, -16), (0, -18)),
          line((0, 28), (0, 26)), line((-18, 6), (-20, 6)), line((18, 6), (20, 6)))
    a.dot(0, 6, 2)


def scraper(a):
    """A cloud with a download arrow."""
    cs = [(-18, 6, 12), (-4, -6, 16), (16, 5, 13)]
    pts = []
    for cx, cy, r in cs:
        for i in range(240):
            t = 2 * math.pi * i / 240
            x, y = cx + r * math.cos(t), cy + r * math.sin(t)
            if y <= (6 if cy < 0 else 18.01) and not (y > 6 and (x > -17.99 if cx < -10 else x < 15.99)) and all(math.hypot(x - ox, y - oy) >= orr - 1e-6 for ox, oy, orr in cs if (ox, oy) != (cx, cy)):
                pts.append((x, y))
    pts.sort(key=lambda p: math.atan2(p[1] - 6, p[0]))
    a.out((pts, True))
    a.det(line((0, -4), (0, 12)), line((-7, 5), (0, 12), (7, 5)))


def songo(a):
    """Two beamed eighth notes."""
    a.out(ell(-14, 22, 8, 6), ell(18, 16, 8, 6), rpoly([(-6, -22), (26, -28), (26, -18), (-6, -12)], 1))
    a.det(line((-6, 22), (-6, -12)), line((26, 16), (26, -18)))


def sftpgo(a):
    """Three stacked servers."""
    for y in (-32, -8, 16):
        a.out(rr(-30, y, 30, y + 16, 4))
        a.det(line((-4, y + 8), (22, y + 8)))
        a.dot(-22, y + 8, 1.4)
        a.dot(-14, y + 8, 1.4)


def syncthing(a):
    """Three nodes joined in a ring."""
    n = [(0, -20), (-22, 16), (22, 16)]
    r = 7
    a.out(*[circ(x, y, r) for x, y in n])
    a.det(_between(n[0], n[1], r, r), _between(n[1], n[2], r, r), _between(n[2], n[0], r, r))
    for x, y in n:
        a.dot(x, y, 1.4)


def themegallery(a):
    """A painter's palette with four dabs of colour and a thumb hole."""
    a.out(ell(0, 0, 34, 28), circ(14, 12, 5))
    for x, y in ((-22, 2), (-14, -12), (2, -17), (20, -7)):
        a.det(circ(x, y, 4))
        a.dot(x, y, 1.2)


def accentcolor(a):
    """A colour wheel: a ring cut into six wedges round a hub."""
    a.out(circ(0, 0, 34), circ(0, 0, 11))
    a.det(*(line((11 * math.cos(math.radians(k * 60)), 11 * math.sin(math.radians(k * 60))),
                 (34 * math.cos(math.radians(k * 60)), 34 * math.sin(math.radians(k * 60)))) for k in range(6)))
    a.dot(0, 0, 2.2)


def quests(a):
    """A quest scroll: parchment between two rollers, an exclamation mark on it."""
    a.out(rr(-30, -32, 30, -22, 5), rr(-30, 22, 30, 32, 5), line((-24, -22), (-24, 22)), line((24, -22), (24, 22)))
    a.out(rpoly([(-4, -15), (4, -15), (2, 5), (-2, 5)], 1))
    a.dot(0, 12, 3.2)


def updater(a):
    """An up arrow in a ring."""
    a.out(circ(0, 0, 34), rpoly([(0, -22), (-14, -6), (-6, -6), (-6, 20), (6, 20), (6, -6), (14, -6)], 1.5))


def usb(a):
    """A USB stick: plug, body and a light."""
    a.out(rr(-12, -34, 12, -8, 3), rr(-18, -8, 18, 34, 5))
    a.det(rr(-6, -29, -2, -19, 1), rr(2, -29, 6, -19, 1), line((-10, 8), (10, 8)))
    a.dot(0, 22, 2.2)


def zitch(a):
    """A handheld with a Joy-Con on each side."""
    a.out(rr(-24, -20, 24, 20, 3), rr(-37, -20, -28, 20, 3), rr(28, -20, 37, 20, 3))
    a.det(rr(-18, -14, 18, 14, 2))
    a.dot(-32.5, -10, 2.2)
    a.dot(32.5, -4, 1.4)
    a.dot(32.5, 4, 1.4)


def buttonreader(a):
    """A game pad: d-pad, four face buttons, one lit."""
    a.out(rr(-34, -14, 34, 24, 10))
    a.det(line((-22, 2), (-10, 2)), line((-16, -4), (-16, 8)))
    for x, y in ((18, -6), (11, 2), (25, 2), (18, 10)):
        a.det(circ(x, y, 3.5))
    a.dot(18, -6, 1.4)


def netplay(a):
    """Two handhelds joined by a link, signal arcs above it."""
    a.out(rr(-34, -12, -12, 28, 4), rr(12, -12, 34, 28, 4))
    a.det(rr(-29, -7, -17, 8, 1), rr(17, -7, 29, 8, 1), line((-12, 10), (12, 10)))
    a.dot(-23, 18, 2.2)
    a.dot(23, 18, 2.2)
    a.det(arc(0, 10, 9, 200, 340), arc(0, 10, 15, 210, 330), arc(0, 10, 21, 220, 320))


DRAWINGS = {f.__name__: f for f in (accentcolor, buttonreader, netplay, quests, retroarch, retroexpert, rtc, scraper, songo, sftpgo, syncthing, themegallery,
                                    updater, usb, zitch)}
