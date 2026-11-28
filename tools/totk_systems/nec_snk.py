"""NEC and SNK consoles and handhelds."""
import math

from .common import arc, dpad, pill, rounded, spline


def _pce_pad(p, guard=False):
    """The PC Engine pad: body, D-pad, Select, Run, II and I, and with guard the ribbed thumb guard by the D-pad."""
    p.rr(-46, -22, 46, 22, 8)
    p.o(-26, 0, 11.5)  # D-pad recess
    dpad(p, -26, 0, 8.5, 2.8)
    if guard:
        p.path(arc(-26, 0, 18, 18, -65, 65) + arc(-26, 0, 11.5, 11.5, 65, -65), True)
        for a in (-33, 0, 33):  # its ribs
            c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
            p.l([(-26 + 11.5 * c, 11.5 * s), (-26 + 18 * c, 18 * s)], 0)
    x, y = (1, 10) if guard else (-2, 7)
    pill(p, x, y, 7, 3.4)  # Select
    pill(p, x + 11, y, 7, 3.4)  # Run
    p.o(25, 6, 5)  # II
    p.o(38, 6, 5)  # I
    p.c([(-10, -22), (-9, -31), (-13, -40), (-11, -50)])  # cable


def _turbo_switches(p):
    for x in (25, 38):  # turbo switches over II and I
        pill(p, x, -10, 11, 5.6)
        p.o(x - 2.6, -10, 0.7)


def pcengine(p):  # PC Engine pad
    _pce_pad(p)


def tg16(p):  # TurboGrafx-16 TurboPad
    _pce_pad(p)
    _turbo_switches(p)


def supergrafx(p):  # SuperGrafx-era pad with a ribbed thumb guard, as the outline shows
    _pce_pad(p, guard=True)
    _turbo_switches(p)


def pcfx(p):  # PC-FX pad
    body = spline([(-30, -22), (-8, -19), (16, -18), (38, -18), (50, -9), (51, 6), (43, 16), (18, 16), (-6, 18),
                   (-30, 23), (-46, 14), (-51, 0), (-46, -14)], closed=True)
    p.path(body, True)
    p.o(-30, 0, 13)  # D-pad recess
    dpad(p, -30, 0, 9, 3)
    pill(p, -8, 3, 7, 3.2)  # Select
    pill(p, 3, 3, 7, 3.2)  # Run
    for i in range(3):  # III II I below, IV V VI above
        p.o(19 + i * 10, 8 - i * 2, 3.6)
        p.o(19 + i * 10, -4 - i * 2, 3.6)
    p.c([(16, -18), (17, -26), (13, -34), (15, -42)])  # cable


def neogeo(p):  # Neo Geo AES controller
    p.rr(-50, -26, 50, 26, 6)
    p.l([(-50, 14), (50, 14)], 0)  # front edge of the top
    p.o(-26, -4, 13)  # stick base
    p.o(-26, -4, 7)  # ball top
    for x, y in ((4, 3), (15, -1), (26, -4), (37, -5)):  # A, B, C, D
        p.o(x, y, 4.2)
    pill(p, 22, -17, 7, 3.2)  # Select
    pill(p, 34, -17, 7, 3.2)  # Start
    p.c([(-26, -26), (-25, -34), (-29, -42), (-27, -50)])  # cable


def neogeocd(p):  # Neo Geo CD pad
    body = spline([(-30, -22), (-10, -19), (10, -17), (36, -17), (48, -9), (49, 5), (42, 14), (14, 15), (-8, 19),
                   (-30, 22), (-46, 13), (-51, 0), (-46, -13)], closed=True)
    p.path(body, True)
    p.o(-28, 0, 15.5)  # thumb pad
    p.o(-28, 0, 6)
    for a in range(0, 360, 45):  # the eight arrows
        rad = [math.radians(a + d) for d in (0, -13, 13)]
        p.fill([(-28 + r * math.cos(t), r * math.sin(t)) for r, t in zip((13, 9.5, 9.5), rad)])
    for i in range(4):  # A, B, C, D
        p.o(2 + i * 11, 7 - i * 3, 4.4, 3, rot=-20)
    pill(p, 14, -10, 7, 3.2)  # Select
    pill(p, 25, -10, 7, 3.2)  # Start
    p.c([(36, -17), (37, -25), (33, -33), (35, -41)])  # cable


def ngpc(p):  # Neo Geo Pocket Color
    body = rounded([(-40, -26), (42, -26), (50, -16), (50, 16), (42, 26), (-40, 26), (-50, 14), (-50, -14)], 9)
    p.path(body, True)
    p.rr(-20, -21, 30, 21, 4)  # bezel
    p.rr(-13, -15, 23, 13, 1)  # screen
    p.o(-35, 3, 10)  # stick gate
    p.o(-35, 3, 5)  # thumb stick
    pill(p, -35, -15, 9, 3.4)  # power switch
    p.o(37, 6, 3.8)  # A
    p.o(44, -2, 3.8)  # B
    p.o(40, -17, 1.8)  # Option


DRAWINGS = {
    "pcengine": pcengine,
    "supergrafx": supergrafx,
    "tg16": tg16,
    "pcfx": pcfx,
    "neogeo": neogeo,
    "neogeocd": neogeocd,
    "ngpc": ngpc,
}
