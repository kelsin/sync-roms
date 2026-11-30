"""Sega consoles, handhelds and arcade systems."""
from .common import dpad, grille, mirror, pill, rounded, spline


def _sym(half):
    """A closed outline from its right half (top centre to bottom centre, clockwise), mirrored for the left."""
    return half + mirror(half[::-1])[1:-1]


def megadrive(p):  # Mega Drive three-button controller
    half = [(0, -19), (14, -20), (30, -19), (42, -13), (48, -2), (46, 11), (38, 20), (26, 21), (14, 15), (6, 11),
            (0, 10)]
    body = spline(_sym(half), closed=True)
    p.path(body, True)
    p.o(-27, 0, 12.5)  # D-pad disc
    dpad(p, -27, 0, 8.5, 2.8)
    for x, y in ((17, 5), (27, -0.5), (37, -6)):  # A, B, C
        p.o(x, y, 4.4)
    pill(p, 4, -7, 9, 4, -20)  # Start
    p.c([(0, -19), (1, -28), (-3, -38), (-1, -48)])  # cable


def sega32x(p):  # Mega Drive six-button controller
    half = [(0, -19), (14, -20), (28, -19), (39, -13), (44, -2), (42, 11), (34, 19), (22, 19), (12, 13), (0, 10)]
    body = spline(_sym(half), closed=True)
    p.path(body, True)
    p.o(-26, 0, 11)  # D-pad disc
    dpad(p, -26, 0, 7.5, 2.6)
    for x, y in ((13, 5), (23, 2.5), (33, 0)):  # A, B, C
        p.o(x, y, 3.8)
    for x, y in ((13, -6), (22, -8.5), (31, -11)):  # X, Y, Z
        p.o(x, y, 2.8)
    pill(p, 0, -3, 7.5, 3.5)  # Start
    p.rr(26, -22.8, 34, -19.2, 1.5)  # Mode, on the shoulder
    p.c([(0, -19), (1, -28), (-3, -38), (-1, -48)])  # cable


def saturn(p):  # Saturn controller
    half = [(0, -18), (16, -19), (32, -18), (43, -11), (48, 0), (46, 12), (39, 21), (29, 22), (19, 16), (10, 12),
            (0, 11)]
    body = spline(_sym(half), closed=True)
    for s in (1, -1):  # L, R shoulders
        p.pg([(s * 20, -19), (s * 33, -22), (s * 42, -17), (s * 38, -13)], 2)
    p.path(body, True, opaque=True)
    p.o(-28, 1, 12.5)  # D-pad recess
    dpad(p, -28, 1, 8.5, 2.8)
    for x, y in ((17, 5), (27, 2), (37, -1)):  # A, B, C
        p.o(x, y, 3.8)
    for x, y in ((17, -6), (26, -9), (35, -12)):  # X, Y, Z
        p.o(x, y, 2.8)
    pill(p, 0, 4, 7, 3.4)  # Start
    p.c([(0, -18), (1, -27), (-3, -37), (-1, -47)])  # cable


def dreamcast(p):  # Dreamcast controller, front
    half = [(0, -30), (20, -30), (35, -26), (43, -14), (44, 2), (40, 20), (33, 36), (24, 38), (18, 28), (13, 16),
            (0, 14)]
    p.path(spline(_sym(half), closed=True), True)
    p.rr(-11, -27, 11, -2, 4)  # memory card slot
    p.rr(-7, -22, 7, -12, 1.5)  # VMU screen
    p.o(-26, -13, 9)  # analog stick
    p.o(-26, -13, 5)
    dpad(p, -17, 8, 6.5, 2.4)
    for x, y in ((25, -18), (18, -11), (32, -11), (25, -4)):  # Y, X, B, A
        p.o(x, y, 3.6)
    p.o(0, 7, 2.6)  # Start


def gamegear(p):  # Game Gear
    body = rounded([(-50, -27), (50, -27), (58, -17), (58, 17), (50, 27), (-50, 27), (-58, 17), (-58, -17)], 8)
    p.path(body, True)
    p.rr(-27, -22, 27, 22, 5)  # bezel
    p.rr(-20, -16, 20, 13, 1)  # screen
    p.o(-42.5, 2, 11)  # D-pad disc
    dpad(p, -42.5, 2, 7, 2.6)
    p.o(-42.5, -17, 1.6)  # power light
    p.o(36, 6, 4.6)  # 1
    p.o(48, 1, 4.6)  # 2
    p.o(46, -14, 2.6)  # Start
    grille(p, 36, 16, 46, 21, 3, 2)  # speaker


def mastersystem(p):  # Master System controller
    p.rr(-46, -24, 46, 24, 7)
    p.rr(-36, -14, -8, 14, 4)  # D-pad
    p.o(-22, 0, 4.5)  # thumb stick socket
    for a in ((-22, -11, -22, -7), (-22, 11, -22, 7), (-33, 0, -29, 0), (-11, 0, -15, 0)):  # arrows
        p.l([a[:2], a[2:]])
    p.rr(10, -4, 24, 10, 3)  # 1
    p.rr(28, -4, 42, 10, 3)  # 2
    p.c([(34, -24), (35, -32), (31, -40), (34, -48)])  # cable


def sg_1000(p):  # SG-1000 SJ-200 joystick
    p.rr(-20, -46, 20, 46, 4)
    p.rr(-13, -40, 13, -31, 1.5)  # label plate
    p.o(-11, -23, 3.8)  # fire buttons
    p.o(11, -23, 3.8)
    p.o(0, 25, 16, 8.5)  # stick base
    for x0, x1, y0, y1 in ((-16, -11, 25, 25), (16, 11, 25, 25), (0, 0, 33.5, 29.5)):
        p.l([(x0, y0), (x1, y1)])
    p.o(0, 24, 4.5, 2.2)  # collar
    p.path([(-2, 22), (-2, -1), (2, -1), (2, 22)])  # shaft
    p.o(0, -6, 6.5, opaque=True)  # ball top
    p.c([(0, -46), (1, -52), (-3, -58), (0, -64)])  # cable


def naomi(p):  # NAOMI Universal arcade cabinet, front
    p.rr(-24, -60, 24, -49, 2)  # marquee
    p.rr(-26, -49, 26, 8, 2)  # upper body
    p.rr(-22, -44, 22, 2, 3)  # screen bezel
    p.rr(-18, -40, 18, -3, 1)  # screen
    p.rr(-36, 8, 36, 20, 3)  # control panel
    for x in (-26, 9):  # two players: stick and buttons
        p.o(x, 14, 3)
        for i in range(2):
            p.o(x + 9 + i * 7.5, 14, 1.7)
            p.o(x + 9 + i * 7.5, 14, 0.6)
    p.rr(-23, 20, 23, 40, 2)  # lower body
    p.rr(-8, 24, 8, 35, 1.5)  # coin door
    for s in (-1, 1):  # legs and feet
        p.l([(s * 18, 40), (s * 20, 54)], 0)
        p.rr(s * 20 - 5, 54, s * 20 + 5, 57, 1.4)


def atomiswave(p):  # Atomiswave unit with a cartridge, top
    p.rr(-48, -26, 48, 30, 4)  # case
    with p.inside(rounded([(-48, -26), (48, -26), (48, 30), (-48, 30)], 4)):
        grille(p, 22, -18, 40, -2, 4)  # vents
    p.rr(-40, -38, 12, 22, 3, opaque=True)  # cartridge
    p.rr(-33, -32, 5, -6, 2)  # label
    grille(p, -30, 8, 2, 16, 6)  # grip ridges
    p.rr(-30, 30, 30, 38, 1)  # JAMMA edge
    grille(p, -24, 30, 24, 38, 9)


def mark3(p):  # Mark III console, front, seen a little from above
    body = [(-50, 22), (50, 22), (50, 0), (44, -22), (-44, -22), (-50, 0)]
    p.path(body, True)
    p.l([(-50, 0), (50, 0)])  # front edge of the top
    p.rr(-26, -18, 14, -12, 1.5)  # cartridge slot
    p.rr(23, -11, 31, -5, 1)  # Power
    p.rr(35, -11, 43, -5, 1)  # Hold
    p.rr(-42, 9, -6, 14, 1.5)  # My Card slot
    for x in (10, 30):  # controller ports
        p.pg([(x, 6), (x + 12, 6), (x + 10, 15), (x + 2, 15)], 1.5)


DRAWINGS = {
    "megadrive": megadrive,
    "mastersystem": mastersystem,
    "saturn": saturn,
    "dreamcast": dreamcast,
    "gamegear": gamegear,
    "sega32x": sega32x,
    "sg-1000": sg_1000,
    "naomi": naomi,
    "atomiswave": atomiswave,
    "mark3": mark3,
}
