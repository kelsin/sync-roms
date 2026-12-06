"""Arcade systems and engines, and rare consoles."""
import math

from .common import arc, dpad, mirror, pill, rounded, spline


def capsule(x0, y0, r0, x1, y1, r1):
    """The outline round two circles and the lines tangent to both (a tapered flipper)."""
    d = math.dist((x0, y0), (x1, y1))
    a = math.degrees(math.atan2(y1 - y0, x1 - x0))
    t = math.degrees(math.acos((r0 - r1) / d))
    return arc(x0, y0, r0, r0, a + t, a + 360 - t) + arc(x1, y1, r1, r1, a - t, a + t)


def coin_door(p, cx, y0, y1):
    p.rr(cx - 10, y0, cx + 10, y1, 2)
    for dx in (-4.5, 4.5):
        p.l([(cx + dx, y0 + 5), (cx + dx, y1 - 5)], 0)  # coin slot


def joystick(p, x, y):
    """A bat-top stick on a control panel, seen from the front: base, shaft, ball."""
    p.o(x, y, 4.5, 1.8)
    p.l([(x, y - 1.8), (x, y - 6)])
    p.o(x, y - 8.5, 3, opaque=True)


def arcade(p):  # upright arcade cabinet, front
    p.rr(-24, -50, 24, 50, 3)
    p.l([(-24, -38), (24, -38)])  # marquee
    p.rr(-17, -34, 17, -15, 3)  # screen
    p.pg([(-24, -5), (24, -5), (30, 5), (30, 11), (-30, 11), (-30, 5)], 1.5, opaque=True)  # control panel
    p.l([(-30, 5), (30, 5)])
    joystick(p, -14, 1)
    for x in (2, 11, 20):
        p.o(x, 0, 2.2)
    coin_door(p, 0, 18, 38)
    p.l([(-24, 44), (24, 44)])  # kick plate


def cps(p):  # Capcom cabinet with the six-button Street Fighter II panel
    p.rr(-28, -50, 28, 50, 3)
    p.l([(-28, -38), (28, -38)])  # marquee
    for s in (-1, 1):
        p.o(s * 20, -44, 2.2)  # marquee bolts
    p.rr(-20, -33, 20, -13, 3)  # screen
    p.pg([(-28, -8), (28, -8), (35, 10), (35, 16), (-35, 16), (-35, 10)], 1.5, opaque=True)  # control panel
    p.l([(-35, 10), (35, 10)])
    joystick(p, -20, 2)
    for row, y in enumerate((-2, 5)):
        for x in (-4, 5, 14):
            p.o(x + row * 2, y, 2)  # light, medium, fierce punch and kick
    coin_door(p, 0, 22, 41)
    p.l([(-28, 45), (28, 45)])  # kick plate


def fbneo(p):  # anvil (FinalBurn), side
    horn = spline([(-8, -4), (-22, -6), (-36, -10), (-50, -16)])
    body = horn + [(-42, -16), (30, -16), (30, -4), (14, -4), (12, 10), (24, 18), (24, 26), (-20, 26),
                   (-20, 18), (-8, 10)]
    p.path(rounded(body, 1.5), True)
    with p.inside(body):
        p.l([(-60, -10), (40, -10)], 0)  # face plate
    for a in (-155, -125, -90, -55, -25):  # sparks off the face
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        p.l([(6 + 8 * c, -20 + 8 * s), (6 + 17 * c, -20 + 17 * s)], 0)


def daphne(p):  # Dirk the Daring of Dragon's Lair, the face under his helmet
    half = [(0, -50), (-8, -45), (-16, -36), (-21, -26), (-24, -16)]
    dome = spline(half)[::-1] + spline(mirror(half))
    p.path(dome, False)
    with p.inside(dome + [(24, -12), (-24, -12)]):
        for s in (-1, 1):  # seams
            p.c([(0, -51), (s * 7, -40), (s * 10, -28), (s * 11, -14)])
    face = [(-22, -6), (-22, 10), (-19, 24), (-11, 34), (0, 37)]
    p.path(spline(face) + spline(mirror(face))[::-1], False)
    p.rr(-25, -16, 25, -6, 2, opaque=True)  # brow band
    for s in (-1, 1):
        p.o(s * 17, -11, 2)  # rivets
        p.l([(s * 18, -1), (s * 5, 3)], 0)  # scowling brows
        p.path(arc(s * 11, 9, 4.5, 2.2, 180, 360), True)  # eyes
    p.c([(-1, 8), (-4, 17), (-1, 20), (4, 18)])  # nose
    p.path(arc(0, 31, 8, 4, 200, 340))  # frown


def mugen(p):  # upright arcade cabinet, side
    body = [(-20, -50), (24, -50), (24, 50), (-22, 50), (-22, 4), (-31, 2), (-32, -4), (-27, -8), (-10, -12),
            (-12, -38), (-20, -41)]
    p.l([(-23, -9), (-24, -16)])  # stick
    p.o(-24.5, -18.5, 3, opaque=True)
    p.pg(body, 2, opaque=True)
    p.l([(-12, -38), (24, -38)])  # marquee
    p.l([(-10, -12), (24, -12)])  # screen shelf
    p.l([(-22, 40), (24, 40)])  # kick plate


def vpinball(p):  # pinball flippers and ball
    left = capsule(-32, 12, 6.5, -7, 28, 3)
    for shape in (left, mirror(left)):
        p.path(shape, True)
    for s in (-1, 1):
        p.o(s * 32, 12, 1.8)  # pivot
    p.o(4, -18, 9)  # ball
    p.path(arc(4, -18, 5, 5, 200, 260))  # shine
    for i in range(3):  # roll trail
        p.l([(16 + i * 6, -34 - i * 5), (19 + i * 6, -38 - i * 5)], 0)


def pv1000(p):  # Casio PV-1000 joystick
    p.pg([(-34, 6), (34, 6), (28, -6), (-28, -6)], 2)  # top face
    p.rr(-34, 6, 34, 26, 2)  # front
    p.l([(-34, 16), (34, 16)], 0)  # trim stripe
    p.o(-10, 0, 11, 3.6)  # stick boot
    p.rr(-14.5, -48, -5.5, 0, 4, opaque=True)  # shaft
    for y in (-38, -32):
        p.l([(-14.5, y), (-5.5, y)], 0)  # grip rings
    p.o(16, 0, 6, 2.2)  # fire button


def scv(p):  # Epoch Super Cassette Vision controller
    body = rounded([(-26, -40), (26, -40), (26, 42), (-26, 42)], 6)
    p.c([(0, -40), (2, -48), (10, -52), (22, -52)])  # cable
    for s in (-1, 1):
        p.rr(s * 17 - 7, -45, s * 17 + 7, -38, 2)  # fire buttons on the top edge
    p.path(body, True, True)
    with p.inside(body):
        for y in (-31, -24):
            p.l([(-30, y), (30, y)], 0)  # stripes
    p.o(0, 18, 17)  # stick base
    p.o(0, 18, 7, 3)  # boot
    p.l([(0, 15), (0, 4)])  # stick
    p.o(0, 0, 5.5, opaque=True)  # ball


def crvision(p):  # VTech CreatiVision controller: joystick disc over half a keyboard
    pts = []
    for i in range(100):  # a coil running up and to the right: loops round an axis
        t = i / 99 * 3.5 * 2 * math.pi
        ax, ay = 8 + 0.9 * t, -42 - 1.7 * t
        pts.append((ax + 4.5 * math.sin(t), ay - 4.5 * (1 - math.cos(t)) * 0.6))
    p.path(pts)  # coiled cable
    p.rr(-24, -42, 24, 48, 4, opaque=True)
    p.o(0, -24, 12)  # joystick disc
    p.o(0, -24, 5)
    for row in range(5):
        for col in range(4):
            x, y = -16.5 + col * 11, -2 + row * 10
            p.rr(x - 3.3, y, x + 3.3, y + 5.5, 1.2)


def arcadia(p):  # Emerson Arcadia 2001 controller
    for s in (-1, 1):
        p.rr(s * 22 - 3.5, -4, s * 22 + 3.5, 8, 1.5)  # side fire buttons
    p.rr(-19, -46, 19, 46, 5, opaque=True)
    for row in range(4):
        for col in range(3):
            x, y = (col - 1) * 11.5, -40 + row * 9.5
            p.rr(x - 3.3, y, x + 3.3, y + 5.5, 1.2)
    p.o(0, 22, 14)  # disc
    p.o(0, 22, 4)


def astrocade(p):  # Bally Astrocade pistol-grip controller
    p.pg([(-12, -6), (-21, -5), (-22, 3), (-12, 6)], 1.5)  # trigger
    p.rr(-9, -44, 6, -30, 1.5)  # knob
    for x in (-4, 1):
        p.l([(x, -44), (x, -30)], 0)
    body = [(-16, -31), (9, -31), (14, -24), (14, 46), (-12, 46), (-12, -8), (-18, -12)]
    p.pg(body, 3, opaque=True)
    p.o(-1, -19, 4)  # screw
    p.l([(-12, 38), (14, 38)], 0)
    p.c([(1, 46), (2, 52), (8, 56), (16, 56)])  # cable


def multivision(p):  # Tsukuda Original Othello Multivision
    p.rr(-15, -21, 15, -10, 2)  # cartridge
    p.rr(-46, -16, 46, 16, 7, opaque=True)
    p.o(-26, 1, 11)  # direction disc
    p.o(-26, 1, 3)
    for a in (0, 90, 180, 270):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        p.l([(-26 + 3 * c, 1 + 3 * s), (-26 + 11 * c, 1 + 11 * s)], 0)
    p.o(19, 5, 5)  # 1
    p.o(35, 5, 5)  # 2
    pill(p, 27, -8, 22, 4.5)  # Start


def supracan(p):  # Funtech Super A'can controller
    r, c, y = 23, 27, 16
    t = math.degrees(math.asin(y / r))
    bottom = [(-8, y + 2.5), (0, y + 3.2), (8, y + 2.5)]
    body = arc(-c, 0, r, r, -t, -360 + t) + bottom + arc(c, 0, r, r, 180 - t, -180 + t)
    for s, (a0, a1) in ((-1, (-150, -85)), (1, (-95, -30))):  # L, R
        p.path(arc(s * c, 0, r + 4.5, r + 4.5, a0, a1) + arc(s * c, 0, r, r, a1, a0), True)
    p.path(body, True)
    p.o(-c, 1, 13)
    dpad(p, -c, 1, 9.5, 3.2)
    for dx, dy in ((0, -9.5), (9.5, 0), (0, 9.5), (-9.5, 0)):
        p.o(c + dx, 1 + dy, 4.4)
    pill(p, -6, 6, 8, 3.8, -30)  # Select
    pill(p, 6, 6, 8, 3.8, -30)  # Start
    p.c([(0, -y), (1, -26), (-3, -37), (-1, -46)])  # cable


def vsmile(p):  # VTech V.Smile Baby playboard
    p.c([(0, 46), (2, 53), (12, 57), (24, 56)])  # cable
    p.o(0, 8, 40, 38)
    for a in (-150, -120, -90, -60, -30):
        x, y = 37 * math.cos(math.radians(a)), 8 + 35 * math.sin(math.radians(a))
        p.o(x, y, 7, opaque=True)  # shape buttons
    pill(p, 0, -13, 12, 4.5)  # Fun button
    p.rr(-24, -4, 24, 32, 6)  # bezel
    p.rr(-17, 2, 17, 26, 2)  # screen


def loopy(p):  # Casio Loopy, front: cartridge standing left of centre, seal lid with its window, sticker slot
    p.l([(-38, -12), (-38, -40), (-10, -40), (-10, -12)])  # cartridge
    p.rr(-33, -35, -15, -20, 1.5)  # label
    p.rr(-50, -12, 50, 28, 10)  # case
    p.o(-38, 3, 4.2)  # power
    p.rr(-28, 0, -20, 6, 1.5)  # reset
    p.rr(6, -5, 36, 13, 3)  # seal lid
    p.o(21, 4, 8, 4.5)  # its window
    p.rr(-30, 17, 30, 21, 2)  # sticker slot


DRAWINGS = {"arcade": arcade, "cps": cps, "fbneo": fbneo, "daphne": daphne, "mugen": mugen, "vpinball": vpinball,
            "pv1000": pv1000, "scv": scv, "crvision": crvision, "arcadia": arcadia, "astrocade": astrocade,
            "multivision": multivision, "supracan": supracan, "vsmile": vsmile, "loopy": loopy}
