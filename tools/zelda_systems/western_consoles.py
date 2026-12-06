"""Western consoles, computers and their controllers: Atari, Xbox, 3DO, CD-i, Mattel, Coleco, GCE, Fairchild,
GameTank."""
from .common import arc, dpad, grille, mirror, pill, rounded


def body(half):
    """A closed outline from its right half, listed from the top middle clockwise to the bottom middle."""
    return half + mirror(half[::-1])


def keypad(p, cx, y0, cols, rows, w, h, dx, dy, r=1.2):
    """A grid of rounded keys, top row at y0, centred on cx."""
    for j in range(rows):
        for i in range(cols):
            x = cx + (i - (cols - 1) / 2) * dx
            p.rr(x - w / 2, y0 + j * dy, x + w / 2, y0 + j * dy + h, r)


def atari2600(p):  # CX40 joystick, front
    p.c([(24, 0), (30, -10), (40, -14), (48, -26)])  # cable
    p.rr(-3.5, -40, 3.5, 2, 1.5)  # stick
    p.rr(-6, -48, 6, -38, 4, opaque=True)  # grip cap
    p.pg([(-40, 10), (-33, 0), (33, 0), (40, 10)], 2.5)  # top face
    p.rr(-40, 10, 40, 32, 3)  # front face
    p.path(rounded([(-14, 7), (-9, -2), (9, -2), (14, 7)], 3), True, True)  # rubber boot
    p.rr(-31, -3, -20, 5, 2, opaque=True)  # fire button


def atari5200(p):  # 5200 controller, top
    for s in (1, -1):  # side fire buttons
        for y in (-42, -28):
            p.rr(s * 23 - 3, y, s * 23 + 3, y + 8, 1.5)
    p.rr(-20, -48, 20, 46, 5, opaque=True)
    p.o(0, -32, 11)  # stick base
    p.o(0, -32, 5)  # stick
    for x in (-10, 0, 10):  # Start, Pause, Reset
        pill(p, x, -12, 6.5, 3)
    keypad(p, 0, -4, 3, 4, 7, 6, 11, 10.5)


def atari7800(p):  # ProLine joystick, front
    p.c([(-20, 4), (-26, -4), (-36, -8), (-44, -18)])  # cable
    p.pg([(-34, 14), (-26, 4), (26, 4), (34, 14)], 2.5)  # base top
    p.rr(-34, 14, 34, 30, 3)  # base front
    p.path(rounded([(-7, 9), (-8, -26), (-10, -40), (-7, -48), (7, -48), (10, -40), (8, -26), (7, 9)], 4), True, True)
    p.l([(-8.5, -33), (8.5, -33)])  # grip ridge
    for s in (1, -1):  # fire buttons
        p.rr(s * 18 - 5, 1, s * 18 + 5, 8, 2, opaque=True)


def atari800(p):  # Atari 800 computer, top
    p.rr(-52, -38, 52, 38, 4)
    grille(p, -40, -38, 40, -30, 11)  # vents
    p.rr(-46, -25, 46, -5, 3)  # cartridge lid
    p.rr(-20, -19, 20, -12, 2)  # lid latch
    p.rr(-46, 0, 28, 33, 2)  # keyboard well
    keypad(p, -9, 4, 6, 2, 7, 5, 11.5, 9)
    p.rr(-38, 23, 20, 28, 1.5)  # space bar
    for y in (1, 9, 17, 25):  # Start, Select, Option, Reset
        p.rr(34, y, 46, y + 4.5, 1.5)


def atarijaguar(p):  # Jaguar controller, top
    half = [(0, -28), (18, -28), (36, -25), (47, -14), (51, 4), (50, 24), (44, 38), (36, 41), (30, 34), (26, 23),
            (20, 32), (12, 39), (0, 40)]
    p.cc(body(half))
    dpad(p, -31, -6, 8.5, 3.2)
    for x, y in ((23.5, 4), (32.5, -2), (41.5, -8)):  # C, B, A
        p.o(x, y, 3.3)
    pill(p, -8, -16, 7, 3.4)  # Pause
    pill(p, 8, -16, 7, 3.4)  # Option
    p.rr(-15, -8, 15, 33, 4)  # keypad
    for j in range(4):
        for i in (-1, 0, 1):
            p.fill(arc(i * 9.5, -1 + j * 9, 1.8, 1.8, 0, 354))


def atarilynx(p):  # Lynx, front
    p.pg([(-48, -22), (48, -22), (56, -14), (56, 14), (48, 22), (-48, 22), (-56, 14), (-56, -14)], 8)
    dpad(p, -41, 0, 8, 3)
    p.rr(-26, -16, 22, 16, 4)  # bezel
    p.rr(-20, -11, 16, 11, 1)  # screen
    p.o(34, -5, 4.2)  # B
    p.o(44, 3, 4.2)  # A
    pill(p, 32, 13, 6, 3)  # Option 1
    pill(p, 43, 14.5, 6, 3)  # Option 2


def atarist(p):  # Atari 520ST, top
    p.rr(-54, -34, 54, 34, 4)
    p.rr(-48, -30, 48, -22, 2)  # vents
    grille(p, -40, -30, 40, -22, 11)
    for i in range(7):  # slanted function keys
        x = -38 + i * 11
        p.pg([(x, -11), (x + 6, -17), (x + 9.5, -17), (x + 3.5, -11)], 0.8)
    keypad(p, -16, -6, 6, 2, 7, 5, 11.5, 9)
    p.rr(-40, 12, 8, 17, 1.5)  # space bar
    p.rr(26, -6, 48, 26, 2)  # keypad
    keypad(p, 37, -2, 2, 3, 6, 5, 10, 9.5)


def xbox(p):  # Xbox "Duke" controller, top
    half = [(0, -30), (20, -32), (38, -30), (50, -20), (56, -4), (57, 14), (53, 34), (45, 46), (36, 44), (30, 32),
            (22, 22), (0, 21)]
    p.cc(body(half))
    p.o(-37, -10, 9.5)  # left stick
    p.o(-37, -10, 5)
    dpad(p, -18, 7, 7, 2.6)
    p.o(19, 7, 7)  # right stick
    p.o(19, 7, 3)
    jewel = arc(0, -12, 10, 10, 0, 354)
    p.path(jewel, True)
    with p.inside(jewel):
        p.l([(-8, -20), (8, -4)])
        p.l([(8, -20), (-8, -4)])
    for x, y in ((35, -3), (44, -11), (26, -11), (35, -19)):  # A, B, X, Y
        p.o(x, y, 3.8)
    p.o(42, 7, 2.4)  # black
    p.o(50, 2, 2.4)  # white


def xbox360(p):  # Xbox 360 controller, top
    half = [(0, -26), (18, -28), (34, -25), (45, -15), (50, 0), (52, 18), (48, 32), (40, 38), (32, 36), (24, 28),
            (12, 25), (0, 25)]
    p.cc(body(half))
    p.o(-30, -8, 8.5)  # left stick
    p.o(-30, -8, 5)
    dpad(p, -14, 12, 7, 2.6)
    p.o(14, 12, 8)  # right stick
    p.o(14, 12, 3.5)
    guide = arc(0, -12, 6.5, 6.5, 0, 354)
    p.path(guide, True)
    with p.inside(guide):
        p.l([(-6, -18), (6, -6)], 0)
        p.l([(6, -18), (-6, -6)], 0)
    p.o(-14, -11, 2)  # Back
    p.o(14, -11, 2)  # Start
    for x, y in ((32, -1), (40, -9), (24, -9), (32, -17)):  # A, B, X, Y
        p.o(x, y, 3.6)


def xboxone(p):  # Xbox One console, front, seen a little from above
    body = [(-50, 20), (50, 20), (50, 0), (44, -24), (-44, -24), (-50, 0)]
    p.path(body, True)
    p.l([(-50, 0), (50, 0)])  # front edge of the top
    with p.inside(rounded(body, 0.1)):
        for i in range(8):  # vents over the left of the top, running front to back
            x = -42 + i * 7.5
            p.l([(x, 0), (x * 0.88, -24)])
    p.rr(-42, 8, -6, 12, 1.5)  # disc slot
    guide = arc(38, 10, 6.5, 6.5, 0, 354)  # power button, the Xbox logo
    p.path(guide, True)
    with p.inside(guide):
        p.l([(32, 4), (44, 16)], 0)
        p.l([(44, 4), (32, 16)], 0)
    p.o(24, 10, 1.6)  # eject


def three_do(p):  # 3DO controller (Panasonic FZ-1), top
    for s in (1, -1):  # L, R shoulders
        p.rr(s * 32 - 10, -26, s * 32 + 10, -18, 3)
    p.rr(-50, -22, 50, 22, 20, opaque=True)
    p.o(-30, 0, 14)  # D-pad recess
    dpad(p, -30, 0, 9, 3.2)
    for x, y in ((14, 8), (26, 3), (38, -3)):  # A, B, C
        p.o(x, y, 4.4)
    pill(p, 6, -11, 6.5, 3)  # X (stop)
    pill(p, 17, -13, 6.5, 3)  # P (play)


def cdimono1(p):  # Philips CD-i wired controller, top
    p.c([(0, -20), (2, -30), (-4, -40), (0, -48)])  # cable
    p.rr(-50, -20, 50, 20, 18)
    p.o(-30, 0, 14)  # thumbpad well
    p.o(-30, 0, 9)  # thumbpad
    p.fill(arc(-30, 0, 1.8, 1.8, 0, 354))
    p.o(20, -3, 5.5)  # button 1
    p.o(36, 3, 5.5)  # button 2
    pill(p, 0, 9, 7, 3.4)  # both


def intellivision(p):  # Intellivision controller, top
    p.c([(0, -50), (-2, -55), (3, -60), (1, -64)])  # cable
    for s in (1, -1):  # side buttons
        for y in (-38, -22):
            p.rr(s * 23 - 3, y, s * 23 + 3, y + 9, 1.5)
    p.rr(-20, -50, 20, 50, 4, opaque=True)
    p.rr(-16, -46, 16, 5, 2)  # overlay
    keypad(p, 0, -41, 3, 4, 5, 5, 10.5, 11.5)
    p.o(0, 27, 13)  # disc
    p.o(0, 27, 7)


def colecovision(p):  # ColecoVision controller, top
    p.c([(0, -50), (2, -55), (-3, -60), (-1, -64)])  # cable
    for s in (1, -1):  # side fire buttons
        p.rr(s * 21 - 3, -36, s * 21 + 3, -24, 1.5)
    p.rr(-18, -50, 18, 50, 5, opaque=True)
    p.o(0, -30, 11)  # stick base
    p.o(0, -30, 6)  # knob
    keypad(p, 0, -8, 3, 4, 7, 7, 11, 13)


def vectrex(p):  # Vectrex controller, front
    p.c([(0, -22), (2, -27), (-2, -32), (0, -36)])  # cable
    p.rr(-56, -22, 56, 22, 5)
    p.rr(-51, -17, 51, 17, 3)  # panel
    p.o(-34, 4, 9, 6)  # stick base
    p.rr(-36, -8, -32, 4, 1.5, opaque=True)  # stick
    p.o(-34, -9, 4, opaque=True)  # knob
    for x in (4, 17, 30, 43):  # buttons 1-4
        p.o(x, 2, 4.5)


def channelf(p):  # Fairchild Channel F hand controller, front
    p.c([(0, 48), (2, 53), (-2, 58), (0, 62)])  # cable
    p.rr(-10, -24, 10, 48, 6)  # grip
    with p.inside(rounded([(-10, -24), (10, -24), (10, 48), (-10, 48)], 6)):
        for y in range(-16, 44, 6):  # ridges
            p.l([(-12, y), (12, y)], 0)
    p.rr(-12, -30, 12, -22, 2, opaque=True)  # collar
    p.rr(-4, -37, 4, -28, 1, opaque=True)  # neck
    p.path(rounded([(-15, -38), (-14, -46), (-7, -50), (7, -50), (14, -46), (15, -38)], 4), True, True)  # cap


def gametank(p):  # GameTank, front: a box with the cartridge standing in its top slot, two controller ports
    p.l([(-15, -12), (-15, -44), (15, -44), (15, -12)])  # cartridge
    p.l([(-15, -37), (15, -37)])  # grip
    p.rr(-10, -32, 10, -18, 1.5)  # label
    p.rr(-44, -12, 44, 30, 2.5)  # case
    for s in (-1, 1):
        for i in range(5):  # vents
            y = -3 + i * 6
            p.l([(s * 38, y), (s * 29, y)])
        x = s * 13
        p.pg([(x - 8, 12), (x + 8, 12), (x + 6, 20), (x - 6, 20)], 1.5)  # controller port
    p.rr(-7, -5, 7, 1, 1.2)  # power switch


DRAWINGS = {
    "atari2600": atari2600,
    "atari5200": atari5200,
    "atari7800": atari7800,
    "atari800": atari800,
    "atarijaguar": atarijaguar,
    "atarilynx": atarilynx,
    "atarist": atarist,
    "xbox": xbox,
    "xbox360": xbox360,
    "xboxone": xboxone,
    "3do": three_do,
    "cdimono1": cdimono1,
    "intellivision": intellivision,
    "colecovision": colecovision,
    "vectrex": vectrex,
    "channelf": channelf,
    "gametank": gametank,
}
