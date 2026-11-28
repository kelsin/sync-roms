"""Western home computers (Commodore, Amstrad, Apple, Acorn) and their pads, sticks and mice."""
import math

from .common import arc, dpad, mirror, rounded, spline


def box(x0, y0, x1, y1, r):
    """A rounded rectangle's outline, for p.path and p.inside."""
    return rounded([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], r)


def keys(p, xs, y, w=5, h=4.5, r=1.2):
    """One row of keys, w by h, centred at each x of xs and at y."""
    for x in xs:
        p.rr(x - w / 2, y - h / 2, x + w / 2, y + h / 2, r)


def row(x0, n, pitch):
    return [x0 + pitch * i for i in range(n)]


def apple(p, cx, cy, s):  # the Apple logo, s tall
    half = [(0, -0.30), (0.20, -0.40), (0.40, -0.33), (0.50, -0.10), (0.49, 0.15), (0.38, 0.38), (0.20, 0.50),
            (0.08, 0.46)]
    pts = half + [(-x, y) for x, y in reversed(half[1:])]
    p.cc([(cx + x * s, cy + y * s) for x, y in pts])
    p.o(cx + 0.14 * s, cy - 0.62 * s, 0.16 * s, 0.08 * s, -50)


def cable(p, pts):
    p.c(pts)


def amiga(p):  # Competition Pro joystick, from above
    body = box(-40, -46, 40, 46, 12)
    p.path(body, True)
    for s in (-1, 1):  # fire buttons
        p.o(s * 25, -30, 9.5)
        p.o(s * 25, -30, 5.5)
    p.rr(-34, -14, 34, 40, 8)  # stick panel
    for s in (-1, 1):  # direction marks
        p.pg([(s * -30, -9), (s * -21, -9), (s * -29, 0)], 1.5)
    p.o(0, 15, 18)  # collar
    p.o(0, 15, 12)  # boot
    p.o(0, 15, 6)  # ball top
    p.rr(-5, -52, 5, -46, 1.5)  # cable sleeve
    cable(p, [(0, -52), (1, -58), (7, -62), (15, -62)])


def amigacd32(p):  # Amiga CD32 gamepad
    for s in (-1, 1):  # shoulder buttons
        p.rr(s * 40 - 9, -31, s * 40 + 9, -22, 3)
    half = [(0, -24), (14, -25), (28, -26), (41, -23), (50, -12), (53, 3), (50, 18), (41, 28), (30, 28), (21, 19),
            (12, 12)]
    body = spline(half + [(0, 11)] + mirror(half[::-1][:-1]), closed=True)
    p.path(body, True, opaque=True)
    p.o(-30, 0, 12.5)  # D-pad recess
    dpad(p, -30, 0, 9, 3)
    p.o(30, 0, 13.5)  # button ring
    for dx, dy in ((0, -7.5), (7.5, 0), (0, 7.5), (-7.5, 0)):  # red, blue, yellow, green
        p.o(30 + dx, dy, 3.2)
    p.pg([(-4, -17), (-4, -9), (-10, -13)], 1)  # reverse
    p.pg([(4, -17), (4, -9), (10, -13)], 1)  # forward
    p.o(0, 0, 3.5)  # play / pause
    cable(p, [(0, -24), (-1, -32), (3, -40), (1, -48)])


def cdtv(p):  # CDTV infrared remote (CD-1200), a pad with a keypad
    body = box(-52, -22, 52, 22, 8)
    p.path(body, True)
    with p.inside(body):
        p.l([(-60, -16), (60, -16)])  # top ridge
    dpad(p, -36, 3, 9, 3.6, 2.5)
    p.rr(-19, -11, 19, 16, 3)  # keypad
    for y in (-3, 8):
        keys(p, row(-10.5, 3, 10.5), y, 5, 4.5)
    p.o(34, 7, 4.5)  # A
    p.o(43, -3, 4.5)  # B


def amstradcpc(p):  # Amstrad CPC 464, from above
    body = box(-52, -28, 52, 28, 3)
    p.path(body, True)
    for x in row(-44, 11, 8.8):  # vents along the back
        p.path(arc(x, -28, 2.4, 3.6, 0, 180))
    for y, x0, n in ((-12, -45, 7), (-2, -42, 7), (8, -40, 7)):
        keys(p, row(x0, n, 10), y)
    keys(p, [-45, 14], 18)
    p.rr(-33, 15.75, 7, 20.25, 1.2)  # space
    p.rr(26, -21, 48, -2, 2)  # tape deck
    p.rr(30, -17, 44, -9, 1)  # tape window
    keys(p, [37], 7, 4.5, 4.5)  # cursor keys
    keys(p, [28, 37, 46], 16, 4.5, 4.5)


def gx4000(p):  # Amstrad GX4000 pad
    p.path(box(-46, -28, 46, 28, 10), True)
    p.rr(-41, -23, 41, 23, 7)
    p.o(-19, 1, 15)  # D-pad disc
    dpad(p, -19, 1, 11, 4.2, 1.5)
    p.o(17, 7, 6)  # 1
    p.o(30, -5, 6)  # 2
    cable(p, [(0, -28), (1, -36), (-4, -43), (-2, -50)])


def apple2(p):  # Apple II with its monitor
    case = rounded([(-40, 4), (40, 4), (46, 46), (-46, 46)], 3)
    p.path(case, True)
    with p.inside(case):
        p.l([(-60, 13), (60, 13)])  # lid seam
        p.l([(-60, 41), (60, 41)])  # front edge
    keys(p, row(-31.5, 8, 9), 19, 5, 4)
    keys(p, row(-34, 8, 9), 27, 5, 4)
    keys(p, [-36, 32], 35, 5, 4)
    p.rr(-25, 33, 23, 37, 1.2)  # space
    p.path(box(-32, -48, 32, 4, 4), True, opaque=True)  # monitor
    p.rr(-25, -42, 19, -8, 7)  # screen
    p.o(26, -36, 2.2)  # knobs
    p.o(26, -27, 2.2)


def apple2gs(p):  # Apple IIGS: the computer behind its keyboard
    p.rr(-38, -42, 38, -4, 3)  # computer
    p.o(-28, -32, 2.2)  # power light
    p.rr(8, -36, 28, -27, 2)  # badge
    p.path(box(-52, -16, 52, 38, 3), True, opaque=True)  # keyboard
    for y, x0 in ((-8, -47), (1, -45), (10, -44), (19, -46)):
        keys(p, row(x0, 8, 9.5), y)
    keys(p, [-47, -37.5, 19.5], 28)
    p.rr(-30, 25.75, 12, 30.25, 1.2)  # space
    for y in (-8, 1, 10, 19, 28):  # keypad
        keys(p, [37, 46], y)


def macintosh(p):  # Macintosh 128K, front
    body = box(-25, -36, 25, 36, 5)
    p.path(body, True)
    p.rr(-20, -31, 20, 3, 3)  # bezel
    p.rr(-16, -27, 16, -2, 3)  # screen
    p.rr(5, 11, 19, 14.5, 1.75)  # floppy slot
    apple(p, -14, 18, 9)
    with p.inside(body):
        p.l([(-30, 28), (30, 28)])  # foot


def c64(p):  # Commodore 64, from above
    body = box(-53, -27, 53, 27, 7)
    p.path(body, True)
    with p.inside(body):
        p.l([(-60, -17), (60, -17)])  # top ridge
    p.o(41, -22, 1.4)  # power light
    for y, x0 in ((-10, -46), (-1, -44), (8, -43)):
        keys(p, row(x0, 8, 9.5), y)
    keys(p, [-46, -36.5, 19.5], 17)
    p.rr(-27, 14.75, 10, 19.25, 1.2)  # space
    for y in (-10, -1, 8, 17):  # function keys
        keys(p, [41], y, 9)


def plus4(p):  # Commodore T-1341 joystick of the Plus/4 and C16, front
    base = rounded([(-32, 22), (32, 22), (42, 44), (-42, 44)], 3)
    p.path(base, True)
    with p.inside(base):
        p.l([(-60, 36), (60, 36)])
    p.pg([(-11, 22), (11, 22), (7, 13), (-7, 13)], 1.5)  # boot
    p.rr(-3.5, -14, 3.5, 13, 1.5)  # shaft
    p.path(box(-9, -42, 9, -10, 5), True, opaque=True)  # grip
    with p.inside(box(-9, -42, 9, -10, 5)):
        for y in (-30, -24, -18):  # finger ridges
            p.l([(-12, y), (-4, y)])
    p.rr(-6, -48, 6, -42, 2)  # fire button
    p.rr(-30, 17, -20, 22, 2)  # second fire button


def vic20(p):  # Commodore VIC-1311 joystick, the Atari kind
    base = rounded([(-36, 4), (36, 4), (46, 30), (46, 40), (-46, 40), (-46, 30)], 3)
    p.path(base, True)
    with p.inside(base):
        p.l([(-60, 30), (60, 30)])  # front face
    cable(p, [(18, 4), (22, -6), (32, -12), (42, -12)])
    p.rr(-35, 9, -21, 15, 3)  # fire button
    p.o(0, 18, 17, 7.5)  # boot
    p.o(0, 18, 9, 3.8)
    a = math.degrees(math.acos(5 / 9))
    stick = arc(0, -28, 5, 5, 180, 360) + arc(0, 18, 9, 3.8, a, 180 - a)
    p.path(stick, True, opaque=True)


def bbcmicro(p):  # BBC Micro, from above
    body = box(-54, -30, 54, 33, 3)
    p.path(body, True)
    with p.inside(body):
        p.l([(-60, -14), (60, -14)])  # keyboard well
    p.rr(-44, -10.5, 26, -4, 1.2)  # red function keys
    for x in row(-34, 7, 10):
        p.l([(x, -10.5), (x, -4)])
    for y, x0 in ((2, -47), (11, -45), (20, -44)):
        keys(p, row(x0, 9, 9.5), y)
    for y in (2, 11, 20):  # cursor keys
        keys(p, [46], y)
    for x in (-47, -40, -33):  # lights
        p.o(x, 28, 1.2)
    p.rr(-24, 25.75, 22, 30.25, 1.2)  # space


def electron(p):  # Acorn Electron, from above
    body = box(-52, -32, 52, 34, 3)
    p.path(body, True)
    with p.inside(body):
        p.l([(-46, -60), (-46, 60)])  # side panel
        p.l([(-46, -6), (60, -6)])  # keyboard well
    p.rr(-36, -24, 14, -14, 2)  # name plate
    p.o(38, -19, 1.6)  # power light
    for y, x0 in ((1, -38), (10, -36), (19, -35)):
        keys(p, row(x0, 9, 10), y)
    keys(p, [-38, 42], 28)
    p.rr(-26, 25.75, 30, 30.25, 1.2)  # space


def archimedes(p):  # Acorn Archimedes three-button mouse
    p.pg([(-22, -30), (22, -30), (25, 32), (-25, 32)], 10)
    for x in (-14, 0, 14):  # Select, Menu, Adjust
        p.rr(x - 4.5, -25, x + 4.5, -9, 2)
    p.rr(-5, -35, 5, -30, 1.5)  # cable sleeve
    p.rr(-3, -39, 3, -35, 1)
    cable(p, [(0, -39), (1, -46), (8, -52), (18, -52)])


DRAWINGS = {
    "amiga": amiga,
    "amigacd32": amigacd32,
    "cdtv": cdtv,
    "amstradcpc": amstradcpc,
    "gx4000": gx4000,
    "apple2": apple2,
    "apple2gs": apple2gs,
    "macintosh": macintosh,
    "c64": c64,
    "plus4": plus4,
    "vic20": vic20,
    "bbcmicro": bbcmicro,
    "electron": electron,
    "archimedes": archimedes,
}
