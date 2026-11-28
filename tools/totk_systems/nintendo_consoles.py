"""Nintendo home consoles."""
import math

from .common import arc, dpad, mirror, pill, spline


def snes(p):  # Super Nintendo controller
    r, c, y = 21, 28, 15
    t = math.degrees(math.asin(y / r))
    p.path(arc(-c, 0, r, r, -t, -360 + t) + arc(c, 0, r, r, 180 - t, -180 + t), True)
    for s, (a0, a1) in ((-1, (-150, -80)), (1, (-100, -30))):  # L, R
        p.path(arc(s * c, 0, r + 4, r + 4, a0, a1) + arc(s * c, 0, r, r, a1, a0), True)
    p.o(-c, 0, 12.5)  # D-pad recess
    dpad(p, -c, 0, 9, 3)
    for dx, dy in ((0, -9), (9, 0), (0, 9), (-9, 0)):  # X, A, B, Y
        p.o(c + dx, dy, 4.2)
    pill(p, -7, 5.8, 7.6, 3.6, -35)  # Select
    pill(p, 5, 5.8, 7.6, 3.6, -35)  # Start
    p.c([(0, -y), (1, -25), (-3, -36), (-1, -44)])  # cable




def famicom(p):  # Famicom controller I
    p.rr(-50, -22, 50, 22, 4)
    p.rr(-46, -18, 46, 18, 2)  # faceplate
    p.rr(-42.5, -14, -31.5, -2, 2)  # the "I" badge
    p.l([(-37, -10), (-37, -6)])
    dpad(p, -30, 8, 6, 2.4)
    for y in (-10, -4):  # stripes
        p.l([(-15, y), (15, y)])
    pill(p, -6, 7, 8, 3.6)  # Select
    pill(p, 6, 7, 8, 3.6)  # Start
    p.o(25, 4, 5)  # B
    p.o(38, 4, 5)  # A


def nes(p):  # NES controller
    p.rr(-50, -20, 50, 20, 2.5)
    p.rr(-46, -11, 46, 16, 1.5)  # black panel
    dpad(p, -31, 3, 7, 2.6)
    for y in (-6, 0):  # grey stripes
        p.l([(-15, y), (13, y)])
    pill(p, -6, 8.5, 7.6, 3.4)  # Select
    pill(p, 5, 8.5, 7.6, 3.4)  # Start
    p.o(24, 4, 5)  # B
    p.o(37, 4, 5)  # A
    p.c([(12, -20), (13, -28), (20, -35), (31, -38), (44, -38)])  # cable


def n64(p):  # Nintendo 64 controller
    half = [(14, -25), (24, -30), (36, -30), (46, -22), (50, -10), (49, 4), (45, 22), (39, 34), (32, 36), (27, 30),
            (23, 16), (14, 10), (9, 20), (7, 36), (0, 42)]
    p.path(spline([(0, -24)] + half + mirror(half[:-1])[::-1], closed=True), True)
    dpad(p, -31, -12, 7, 2.6)
    p.o(0, 6, 7.5)  # stick housing
    p.o(0, 6, 3.6)  # stick
    p.o(0, -14, 2.6)  # Start
    p.o(17, -11, 4)  # B
    p.o(24, -1, 4.6)  # A
    for dx, dy in ((0, -6), (6, 0), (0, 6), (-6, 0)):  # C buttons
        p.o(36 + dx, -15 + dy, 2.6)
    p.c([(0, -24), (0, -33), (3, -41), (1, -48)])  # cable


def gc(p):  # GameCube controller
    half = [(12, -22), (22, -29), (34, -31), (45, -26), (51, -14), (53, 2), (51, 18), (47, 32), (39, 42), (30, 40),
            (25, 30), (14, 22)]
    p.path(spline([(0, -20)] + half + [(0, 20)] + mirror(half)[::-1], closed=True), True)
    p.pg([(-28 + 9.5 * math.cos(math.radians(22.5 + 45 * i)), -12 + 9.5 * math.sin(math.radians(22.5 + 45 * i)))
          for i in range(8)], 1.5)  # stick gate
    p.o(-28, -12, 5)  # stick
    dpad(p, -14, 9, 5.5, 2.2)
    p.o(16, 11, 5.5)  # C stick
    p.o(16, 11, 2.2)
    p.o(28, -10, 6.5)  # A
    p.o(15, -2, 3.5)  # B
    p.path(arc(28, -10, 10.5, 10.5, -55, 40) + arc(28, -10, 14.5, 14.5, 40, -55), True)  # X
    p.path(arc(28, -10, 10.5, 10.5, -160, -85) + arc(28, -10, 14.5, 14.5, -85, -160), True)  # Y
    p.o(0, -7, 2.6)  # Start
    p.c([(0, -20), (0, -30), (3, -39), (1, -47)])  # cable


def wii(p):  # Wii Remote and Nunchuk
    p.rr(6, -50, 28, 50, 7)  # remote
    p.o(17, -43, 1.8)  # power
    dpad(p, 17, -29, 6.5, 2.3)
    p.o(17, -13, 4.5)  # A
    p.l([(9, 3), (12, 3)])  # -
    p.o(17, 3, 2.4)  # HOME
    p.l([(22, 3), (25, 3)])  # +
    p.l([(23.5, 1.5), (23.5, 4.5)])
    p.o(17, 20, 3.4)  # 1
    p.o(17, 31, 3.4)  # 2
    for x in (11, 15, 19, 23):  # player lights
        p.o(x, 43, 0.6)
    p.cc([(-25, -15), (-16, -12), (-13, -2), (-15, 10), (-18, 23), (-21, 32), (-25, 35), (-29, 32), (-32, 23),
          (-35, 10), (-37, -2), (-34, -12)])  # Nunchuk
    p.o(-25, -2, 6.5)  # stick
    p.o(-25, -2, 2.6)
    p.c([(-25, 35), (-24, 45), (-15, 53), (0, 57), (13, 57), (17, 50)])  # cable


def wiiu(p):  # Wii U GamePad
    p.rr(-50, -28, 50, 28, 14)
    p.rr(-26, -21, 26, 15, 3)  # screen
    for x in (-38.5, 38.5):  # slide pads
        p.o(x, -12, 6)
        p.o(x, -12, 2.6)
    dpad(p, -38.5, 5, 5.5, 2.2)
    for dx, dy in ((0, -6.5), (6.5, 0), (0, 6.5), (-6.5, 0)):  # X, A, B, Y
        p.o(38.5 + dx, 5 + dy, 2.4)
    p.l([(31, 19), (34, 19)])  # -
    p.l([(40, 19), (44, 19)])  # +
    p.l([(42, 17), (42, 21)])
    for x in (-8, 0, 8):  # TV, HOME, power
        p.o(x, 21.5, 1.6)


DRAWINGS = {"snes": snes, "famicom": famicom, "nes": nes, "n64": n64, "gc": gc, "wii": wii, "wiiu": wiiu}
