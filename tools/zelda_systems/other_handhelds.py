"""Handhelds by other makers: Bandai, Bit Corp, Hartung, Watara, Welback, Tiger, Arduboy, Panic, Nokia, Palm, and J2ME."""
import math

from .common import arc, dpad, grille, mirror, pill, rounded, spline, turn


def _diamond(p, cx, cy, d, r):
    """Four round buttons in a diamond around cx, cy, d from the centre."""
    for dx, dy in ((0, -d), (d, 0), (0, d), (-d, 0)):
        p.o(cx + dx, cy + dy, r)


def _petals(p, cx, cy, k=1):
    """A four-button group (WonderSwan, Supervision): rounded wedges pointing at the centre, scaled by k."""
    for a in (0, 90, 180, 270):
        p.pg(turn([(cx, cy - 2.6 * k), (cx + 5 * k, cy - 9.5 * k), (cx - 5 * k, cy - 9.5 * k)], a, cx, cy), 1.6 * k)


def wonderswan(p):  # Bandai WonderSwan, landscape: X and Y button groups on the left, A and B on the right
    body = rounded([(-44, -28), (46, -28), (52, -20), (52, 22), (44, 30), (-44, 30), (-52, 20), (-54, 1),
                    (-52, -18)], 7)
    p.path(body, True)
    p.rr(-24, -21, 32, 17, 4)  # bezel
    p.rr(-17, -15, 25, 11, 1)  # screen
    _petals(p, -38, -13, 0.85)  # X1-X4
    _petals(p, -38, 13, 0.85)  # Y1-Y4
    p.o(44, 2, 3.6)  # A
    p.o(41, 14, 3.6)  # B
    pill(p, 41, -14, 7, 3.4)  # Start
    pill(p, 6, 23.5, 8, 3.6)  # sound
    pill(p, 20, 23.5, 8, 3.6)  # power


def wonderswancolor(p):  # Bandai WonderSwan Color, landscape: rounder shell, larger screen
    half = [(0, -27), (34, -27), (46, -23), (54, -12), (56, 2), (53, 17), (45, 27), (32, 30), (0, 30)]
    body = spline(half + mirror(half[::-1])[1:-1], closed=True)
    p.path(body, True)
    p.rr(-25, -21, 33, 19, 5)  # bezel
    p.rr(-18, -16, 26, 13, 1)  # screen
    _petals(p, -39, -12, 0.85)  # X1-X4
    _petals(p, -39, 13, 0.85)  # Y1-Y4
    p.o(45, 2, 3.6)  # A
    p.o(42, 14, 3.6)  # B
    pill(p, 42, -13, 7, 3.4)  # Start
    pill(p, 1, 24.5, 8, 3.6)  # sound
    pill(p, 15, 24.5, 8, 3.6)  # power


def gamate(p):  # Bit Corp Gamate, landscape: screen in the middle, D-pad in a round well on the left
    body = rounded([(-40, -28), (40, -28), (52, -14), (52, 14), (40, 28), (-40, 28), (-52, 14), (-52, -14)], 10)
    p.path(body, True)
    p.rr(-22, -22, 22, 14, 4)  # bezel
    p.rr(-15, -17, 15, 9, 1)  # screen
    p.o(-36, -2, 11)  # D-pad well
    dpad(p, -36, -2, 7.5, 2.8)
    p.o(41, -8, 4.3)  # A
    p.o(32, 2, 4.3)  # B
    pill(p, -6, 21, 8, 3.4)  # Select
    pill(p, 6, 21, 8, 3.4)  # Start
    grille(p, 30, 14, 42, 20, 3, 3)


def gmaster(p):  # Hartung Game Master, landscape: speaker, D-pad, screen, Start and Select, A and B
    body = rounded([(-50, -26), (50, -26), (56, -18), (56, 18), (50, 26), (-50, 26), (-56, 18), (-56, -18)], 8)
    p.path(body, True)
    grille(p, -52, -8, -40, 8, 3)  # speaker
    dpad(p, -29, 2, 7.5, 2.8)
    p.rr(-17, -20, 19, 17, 4)  # bezel
    p.rr(-11, -15, 13, 10, 1)  # screen
    pill(p, 27, -8, 7, 3.4)  # Select
    pill(p, 27, 0, 7, 3.4)  # Start
    p.o(37, 10, 4.3)  # A
    p.o(47, 3, 4.3)  # B
    p.rr(36, -31, 46, -26, 1.5)  # power switch on the top edge


def supervision(p):  # Watara Supervision: square screen on top, bendable middle, controls below
    p.rr(-36, -52, 36, 9, 8)  # screen half
    p.rr(-27, -45, 27, 3, 4)  # bezel
    p.rr(-21, -40, 21, -2, 1)  # screen
    p.rr(-28, 9, 28, 17, 2)  # hinge
    for x in (-14, 0, 14):  # hinge ridges
        p.l([(x, 9), (x, 17)])
    p.rr(-40, 17, 40, 52, 8)  # control half
    _petals(p, -24, 35)  # four-button D-pad
    p.o(21, 41, 4.3)  # B
    p.o(31, 33, 4.3)  # A
    pill(p, -2, 26, 7, 3.4)  # Select
    pill(p, 9, 26, 7, 3.4)  # Start


def megaduck(p):  # Welback Mega Duck (Cougar Boy), portrait: screen on top, D-pad left, A and B right
    body = rounded([(-30, -50), (30, -50), (30, 38), (18, 50), (-30, 50)], 6)
    p.path(body, True)
    p.rr(-24, -43, 24, -3, 4)  # bezel
    p.rr(-17, -37, 17, -9, 1)  # screen
    dpad(p, -15, 16, 7.5, 2.8)
    p.o(19, 10, 4.5)  # A
    p.o(9, 18, 4.5)  # B
    pill(p, -8, 36, 7.5, 3.4, -30)  # Select
    pill(p, 3, 36, 7.5, 3.4, -30)  # Start
    grille(p, 12, 31, 21, 38, 3, 3)


def gamecom(p):  # Tiger game.com, landscape: touch screen in the middle, D-pad left, A B C D right
    half = [(0, -30), (44, -30), (54, -24), (58, -12), (58, 8), (52, 22), (38, 30), (0, 33)]
    body = spline(half + mirror(half[::-1])[1:-1], closed=True)
    p.path(body, True)
    p.rr(-25, -24, 25, 18, 4)  # bezel
    p.rr(-19, -19, 19, 12, 1)  # touch screen
    p.o(-40, -2, 12)  # D-pad well
    dpad(p, -40, -2, 7, 2.5)
    for x, y in ((34, 4), (41, -4), (48, -12), (48, 6)):  # A, B, C, D
        p.o(x, y, 3.4)
    for x in (-16.5, -5.5, 5.5, 16.5):  # menu, sound, pause, power
        pill(p, x, 25, 7, 3.6)
    p.rr(26, -35, 50, -30, 2.4)  # stylus in its slot on the top edge


def arduboy(p):  # Arduboy, a credit-card-sized handheld: OLED window, four-button D-pad, A and B
    p.rr(-28, -44, 28, 44, 5)  # body
    p.rr(-21, -37, 21, -5, 2)  # screen window
    p.rr(-15, -31, 15, -11, 0.8)  # OLED
    _diamond(p, -12, 20, 8, 3.6)  # D-pad buttons
    p.o(8, 25, 4.4)  # B
    p.o(19, 17, 4.4)  # A
    p.o(20, 1, 1.4)  # LED


def playdate(p):  # Panic Playdate: big screen, D-pad, A and B, crank unfolded on the right side
    p.rr(39, -7, 56, -1, 2.6)  # crank arm
    p.o(57, 7, 4, 7)  # crank knob
    p.rr(37, -9, 42, 9, 1.5)  # crank hub
    p.rr(-37, -36, 37, 36, 7, opaque=True)  # body
    p.rr(-32, -31, 23, 3, 2)  # screen
    p.o(30, -26, 2.4)  # menu button
    dpad(p, -20, 20, 8, 3)
    p.o(12, 22, 4.8)  # B
    p.o(25, 18, 4.8)  # A
    p.rr(-12, -40, -2, -36, 1.4)  # lock button on the top edge


def ngage(p):  # Nokia N-Gage, the taco: tall screen in the middle, round D-pad left, keypad right
    half = [(0, -28), (34, -28), (48, -24), (56, -14), (58, 0), (56, 14), (48, 24), (34, 28), (0, 29)]
    body = spline(half + mirror(half[::-1])[1:-1], closed=True)
    p.path(body, True)
    p.rr(-14, -23, 14, 21, 4)  # bezel
    p.rr(-9, -18, 9, 12, 1)  # screen
    p.o(-35, -2, 11)  # D-pad
    p.o(-35, -2, 3.2)
    for dx, dy in ((0, -7.5), (7.5, 0), (0, 7.5), (-7.5, 0)):
        p.l([(-35 + dx * 0.55, -2 + dy * 0.55), (-35 + dx, -2 + dy)])
    for x in (24, 34, 44):  # keypad, 3 by 4
        for y in (-15, -5, 5, 15):
            p.rr(x - 2.6, y - 2.4, x + 2.6, y + 2.4, 1.3)


def palm(p):  # Palm Pilot: screen, Graffiti area, four app buttons around the scroll rocker
    p.rr(-32, -52, 32, 52, 9)  # body
    p.rr(-24, -45, 24, 8, 2)  # screen
    p.rr(-24, 13, 24, 31, 2)  # Graffiti area
    p.l([(0, 13), (0, 31)])
    p.l([(-24, 22), (-17, 22)])  # silkscreen icons
    p.l([(-17, 13), (-17, 31)])
    p.l([(17, 13), (17, 31)])
    p.l([(17, 22), (24, 22)])
    for x in (-24, -13, 13, 24):  # app buttons
        p.o(x, 42, 3.6)
    p.rr(-4, 35, 4, 49, 3.5)  # scroll rocker
    p.l([(-4, 42), (4, 42)])


def j2me(p):  # Java ME: the steaming coffee cup
    p.o(0, 34, 34, 7)  # saucer
    cup = arc(0, 0, 24, 5, 180, 0) + spline([(24, 0), (22, 14), (16, 26), (8, 31), (0, 32)])[1:] + \
        spline([(0, 32), (-8, 31), (-16, 26), (-22, 14), (-24, 0)])[1:]
    p.path(arc(21, 11, 10, 9, -80, 80) + arc(21, 11, 5, 4, 80, -80), True)  # handle
    p.path(cup, True, opaque=True)
    p.path(arc(0, 0, 24, 5, 0, 180))  # rim, front
    for x, h in ((-5, 40), (8, 24)):  # steam
        p.path([(x + 4.5 * math.sin(t / 20 * 2 * math.pi * h / 32), -9 - h * t / 20) for t in range(21)])


DRAWINGS = {
    "wonderswan": wonderswan,
    "wonderswancolor": wonderswancolor,
    "gamate": gamate,
    "gmaster": gmaster,
    "supervision": supervision,
    "megaduck": megaduck,
    "gamecom": gamecom,
    "arduboy": arduboy,
    "playdate": playdate,
    "ngage": ngage,
    "palm": palm,
    "j2me": j2me,
}
