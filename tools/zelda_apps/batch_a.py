"""Zelda app drawings, batch A (see common.py for the convention)."""
import math

from .common import arc, circ, line, rpoly, rr, star, sym


def ssh(a):
    """A terminal window with a prompt chevron and a cursor."""
    a.out(rr(-32, -26, 32, 26, 5))
    a.det(line((-32, -14), (32, -14)), line((-21, -2), (-11, 5), (-21, 12)), line((-3, 12), (13, 12)))
    a.dot(-25, -20, 1.4)
    a.dot(-18, -20, 1.4)


def _head(cx, cy, r, ang, size=7, cw=True):
    """Two barbs of an arrowhead at the end of a circular arc (angle in degrees, travelling clockwise on screen if cw)."""
    t = ang + (90 if cw else -90)
    x, y = cx + r * math.cos(math.radians(ang)), cy + r * math.sin(math.radians(ang))
    out = []
    for d in (150, -150):
        b = math.radians(t + d)
        out.append((x + size * math.cos(b), y + size * math.sin(b)))
    return line(out[0], (x, y), out[1])


def backup(a):
    """A floppy disk: shutter, label."""
    a.out(rpoly([(-30, -30), (20, -30), (30, -20), (30, 30), (-30, 30)], [4, 0, 3, 4, 4]))
    a.det(rr(-16, -30, 14, -12, 1), line((6, -26), (6, -16)), line((-20, 30), (-20, 4), (20, 4), (20, 30)),
          line((-12, 12), (12, 12)), line((-12, 20), (6, 20)))


def bootlogo(a):
    """A monitor showing a power sign."""
    a.out(rr(-34, -30, 34, 14, 4), rr(-18, 26, 18, 33, 2))
    a.det(line((-6, 14), (-6, 26)), line((6, 14), (6, 26)), arc(0, -8, 12, -55, 235), line((0, -22), (0, -8)))


def cheevos(a):
    """A trophy with a star."""
    a.out(sym([(0, -32), (24, -32), (22, -12), (12, 2), (0, 6)], 3), rr(-14, 26, 14, 33, 2))
    a.det(line((23, -27), (31, -27), (31, -13), (22, -13)), line((-23, -27), (-31, -27), (-31, -13), (-22, -13)), line((-4, 6), (-4, 26)), line((4, 6), (4, 26)))
    a.det(rpoly(star(0, -15, 9, 4, 5), 0.5))


def emufresh(a):
    """A game pad inside a refresh loop."""
    a.out(rr(-14, -9, 14, 9, 5))
    a.det(line((-8, 0), (-3, 0)), line((-5.5, -2.5), (-5.5, 2.5)))
    a.dot(5, -2, 1.6)
    a.dot(9, 2, 1.6)
    a.out(arc(0, 0, 29, -165, -15), _head(0, 0, 29, -15), arc(0, 0, 29, 15, 165), _head(0, 0, 29, 165))


def ereader(a):
    """An open book with lines of text and a ribbon."""
    a.out(rr(-34, -26, 34, 24, 3))
    a.det(line((0, -26), (0, 24)))
    for y in (-14, -6, 2, 10):
        a.det(line((-26, y), (-8, y)), line((8, y), (26, y)))
    a.det(line((12, 24), (12, 34)), line((20, 24), (20, 34)), line((12, 34), (16, 30), (20, 34)))


def expertappswitch(a):
    """Two block arrows swapping places."""
    r = [(-30, -24), (8, -24), (8, -32), (30, -18), (8, -4), (8, -12), (-30, -12)]
    a.out(rpoly(r, 1.5), rpoly([(-x, -y) for x, y in r], 1.5))


def file(a):
    """A folder with a magnifier."""
    a.out(rpoly([(-34, -24), (-10, -24), (-4, -16), (34, -16), (34, 26), (-34, 26)], 3))
    a.det(circ(-2, 2, 9), line((5, 9), (16, 20)))


def firmwareupdate(a):
    """A chip with an arrow rising from it."""
    a.out(rr(-22, 2, 22, 34, 4), rpoly([(0, -36), (14, -20), (6, -20), (6, -8), (-6, -8), (-6, -20), (-14, -20)], 1))
    a.det(rr(-10, 11, 10, 25, 1))
    for y in (11, 25):
        a.det(line((-30, y), (-22, y)), line((22, y), (30, y)))


def fnkey(a):
    """A keycap marked Fn."""
    a.out(rr(-32, -26, 32, 26, 6))
    a.det(rr(-25, -19, 25, 19, 4))
    a.out(line((-18, 10), (-18, -10), (-8, -10)), line((-18, 0), (-10, 0)))
    a.out(line((2, 10), (2, -4)), arc(9, 3, 7, 180, 360), line((16, 3), (16, 10)))


def gallery(a):
    """A framed picture of a sun over hills."""
    a.out(rr(-32, -26, 32, 26, 4))
    a.det(rr(-26, -20, 26, 20, 2), line((-26, 20), (-12, -2), (-2, 10), (8, 2), (26, 20)), circ(12, -10, 4.5, 32))


DRAWINGS = {"ssh": ssh, "backup": backup, "bootlogo": bootlogo, "cheevos": cheevos, "emufresh": emufresh, "ereader": ereader,
            "expertappswitch": expertappswitch, "file": file, "firmwareupdate": firmwareupdate, "fnkey": fnkey, "gallery": gallery}
