"""Sony PlayStation controllers and handhelds."""
from .common import dpad, mirror, pill, spline, turn


def _body(p, half, top=-22):
    """A symmetric pad outline: half is its right side, from the top middle round to the bottom middle."""
    p.path(spline([(0, top)] + half + mirror(half[:-1])[::-1], closed=True), True)


def _arrows(p, cx, cy, inner=4.5, outer=11.5, w=3.2):
    """The PlayStation D-pad: four separate arrow keys pointing at the centre."""
    up = [(-w, -outer), (w, -outer), (w, -inner - w), (0, -inner), (-w, -inner - w)]
    for a in (0, 90, 180, 270):
        p.pg([(cx + x, cy + y) for x, y in turn(up, a)], 1)


def _faces(p, cx, cy, d=9, r=4.2):
    """Triangle, circle, cross and square buttons in a diamond."""
    for dx, dy in ((0, -d), (d, 0), (0, d), (-d, 0)):
        p.o(cx + dx, cy + dy, r)


def _stick(p, cx, cy):
    p.o(cx, cy, 7.5, opaque=True)  # in front of the D-pad recess
    p.o(cx, cy, 3.5)


# the right half of a DualShock, top middle to bottom middle
DUALSHOCK = [(14, -22), (22, -26), (34, -28), (45, -23), (50, -12), (51, 2), (53, 18), (55, 34), (53, 46), (45, 52),
             (36, 47), (30, 34), (24, 25), (14, 23), (0, 23)]


def psx(p):  # original PlayStation controller
    _body(p, [(14, -22), (22, -26), (34, -28), (45, -23), (50, -12), (51, 2), (53, 17), (54, 31), (52, 42), (44, 47),
              (35, 42), (29, 28), (22, 13), (12, 9), (0, 9)])
    p.o(-31, -7, 15)  # D-pad recess
    _arrows(p, -31, -7)
    _faces(p, 32, -7)
    pill(p, -8, -7, 7, 3.2)  # Select
    pill(p, 8, -7, 7, 3.2)  # Start


def ps2(p):  # DualShock 2
    _body(p, DUALSHOCK)
    p.o(-31, -7, 15)
    _arrows(p, -31, -7)
    _faces(p, 32, -7)
    pill(p, -8, -12, 7, 3.2)  # Select
    pill(p, 8, -12, 7, 3.2)  # Start
    p.o(0, 4, 2.8)  # Analog
    p.o(0, -4, 0.8)  # its light
    _stick(p, -16, 11)
    _stick(p, 16, 11)


def ps3(p):  # DualShock 3
    _body(p, DUALSHOCK)
    p.o(-31, -7, 15)
    _arrows(p, -31, -7)
    _faces(p, 32, -7)
    pill(p, -8, -10, 7, 3.2)  # Select
    pill(p, 8, -10, 7, 3.2)  # Start
    p.o(0, 2, 3.6)  # PS button
    _stick(p, -16, 11)
    _stick(p, 16, 11)


def ps4(p):  # DualShock 4
    _body(p, [(14, -24), (22, -26), (36, -28), (46, -22), (50, -10), (51, 6), (53, 22), (52, 34), (46, 42), (37, 41),
              (30, 30), (22, 23), (0, 23)], top=-24)
    p.rr(-14, -24, 14, -4, 3)  # touch pad
    _arrows(p, -33, -6)
    _faces(p, 33, -6)
    pill(p, -20, -18, 2.6, 6, -20)  # Share
    pill(p, 20, -18, 2.6, 6, 20)  # Options
    p.o(0, 4, 3)  # PS button
    _stick(p, -15, 13)
    _stick(p, 15, 13)


def psp(p):  # PSP-1000
    p.rr(-50, -23, 50, 23, 15)
    with p.inside(p.strokes[-1][0]):
        for s in (1, -1):  # L and R shoulders
            p.c([(s * -56, -8), (s * -46, -16), (s * -36, -30)])
    p.rr(-26, -18, 26, 12, 1.5)  # screen
    _arrows(p, -39, -5, 2.5, 8.5, 2.3)
    p.o(-40, 11, 3.2)  # analog nub
    _faces(p, 39, -5, 6, 2.5)
    pill(p, -18, 17.5, 7, 2.6)  # HOME
    pill(p, 17, 17.5, 5, 2.6)  # Select
    pill(p, 27, 17.5, 5, 2.6)  # Start


def psvita(p):  # PlayStation Vita
    p.rr(-50, -23, 50, 23, 16)
    p.rr(-28, -18, 28, 16, 3)  # screen
    dpad(p, -38.5, -9, 6.5, 2.4)
    p.o(-38.5, 6, 4.2)  # left stick
    p.o(-38, 15.5, 1.6)  # PS button
    _faces(p, 38.5, -9, 5.5, 2.3)
    p.o(38.5, 6, 4.2)  # right stick
    pill(p, 33, 14.5, 4.4, 2.2)  # Start
    pill(p, 41, 14.5, 4.4, 2.2)  # Select


DRAWINGS = {"psx": psx, "ps2": ps2, "ps3": ps3, "ps4": ps4, "psp": psp, "psvita": psvita}
