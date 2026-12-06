"""Nintendo handhelds."""
from .common import arc, dpad, grille, pill, rounded, turn


def box(x0, y0, x1, y1, radii):
    """A rectangle with its own corner radii, clockwise from top left."""
    tl, tr, br, bl = radii
    return (arc(x0 + tl, y0 + tl, tl, tl, 180, 270) + arc(x1 - tr, y0 + tr, tr, tr, 270, 360)
            + arc(x1 - br, y1 - br, br, br, 0, 90) + arc(x0 + bl, y1 - bl, bl, bl, 90, 180))


def gba(p):  # Game Boy Advance, front
    body = rounded([(-38, -25), (38, -25), (47, -16), (50, 4), (46, 20), (38, 27), (-38, 27), (-46, 20), (-50, 4),
                    (-47, -16)], 9)
    p.path(body, True)
    with p.inside(body):
        for s in (1, -1):  # shoulder seams
            p.c([(s * -56, -2), (s * -45, -15), (s * -35, -21), (s * -26, -30)])
    p.rr(-22, -21, 22, 13, 5)  # bezel
    p.rr(-15, -16, 15, 4, 1)  # screen
    dpad(p, -34, -4)
    p.o(36, -8, 4.3)  # A
    p.o(28, 0, 4.3)  # B
    p.o(-36, 10, 1.8)  # Start
    p.o(-36, 17, 1.8)  # Select
    grille(p, 30, 13, 39, 18, 3, 4)
    p.o(-17, 19, 1.2)  # power light


def gbah(p):  # Game Boy Advance, front, as its outline shows
    gba(p)


def gb(p):  # original Game Boy (DMG), front
    body = box(-30, -50, 30, 50, (3, 3, 16, 3))
    p.path(body, True)
    p.l([(-30, -44), (30, -44)])  # top ridge
    p.l([(-24, -50), (-24, -44)])  # power switch slot ends
    p.l([(-17, -50), (-17, -44)])
    p.path(box(-25, -39, 25, 1, (2, 2, 10, 2)), True)  # bezel
    p.rr(-16, -33, 16, -5, 1)  # screen
    p.o(-21, -21, 1.3)  # battery light
    dpad(p, -15, 15, 7, 2.8)
    p.o(21, 10, 4.6)  # A
    p.o(10, 16, 4.6)  # B
    pill(p, -6, 32, 8, 3.4, -25)  # Select
    pill(p, 5, 32, 8, 3.4, -25)  # Start
    with p.inside(body):
        for i in range(4):  # speaker slots
            x, y = 12 + 5.5 * i, 43 - 1.5 * i
            p.l(turn([(x, y - 4.5), (x, y + 4.5)], 30, x, y))


def gbc(p):  # Game Boy Color, front
    body = (arc(-25, -46, 4, 4, 180, 270) + arc(25, -46, 4, 4, 270, 360)
            + [(29, 28)] + arc(0, 26, 29, 22, 0, 180) + [(-29, 28)])
    p.path(body, True)
    p.path(box(-24, -42, 24, -2, (3, 3, 9, 3)), True)  # bezel
    p.rr(-16, -36, 16, -8, 1)  # screen
    p.o(-20.5, -24, 1.3)  # power light
    dpad(p, -14, 12, 6.8, 2.7)
    p.o(20, 8, 4.4)  # A
    p.o(10, 14, 4.4)  # B
    pill(p, -9, 30, 7, 3.2, -25)  # Select
    pill(p, 2, 30, 7, 3.2, -25)  # Start
    for x, y in ((12, 35), (17.5, 31.5), (23, 28)):  # speaker holes
        p.o(x, y, 1.1)


def nds(p):  # Nintendo DS Lite, open
    p.rr(-40, -48, 40, -5, 7)  # lid
    p.rr(-16.5, -40, 16.5, -15, 1)  # top screen
    for s in (-1, 1):  # speakers
        for dy in (-31, -25):
            p.o(s * 27, dy, 1)
    p.rr(-40, -5, 40, 5, 5, opaque=True)  # hinge
    p.l([(-28, -5), (-28, 5)])
    p.l([(28, -5), (28, 5)])
    p.rr(-40, 5, 40, 48, 7)  # base
    p.rr(-16.5, 14, 16.5, 39, 1)  # touch screen
    dpad(p, -29, 22, 6, 2.4)
    for dx, dy in ((0, -5.5), (5.5, 0), (0, 5.5), (-5.5, 0)):  # X, A, B, Y
        p.o(28.5 + dx, 22 + dy, 2.3)
    p.o(28.5, 36, 1.3)  # Start
    p.o(28.5, 42, 1.3)  # Select


def dsi(p):  # Nintendo DSi, open: squarer than the DS Lite, camera on the hinge, round power button
    p.rr(-42, -48, 42, -7, 3)  # lid
    p.rr(-19, -42, 19, -13, 1)  # top screen
    for s in (-1, 1):  # speakers
        for dy in (-34, -28, -22):
            p.o(s * 31, dy, 1)
    p.rr(-42, -7, 42, 7, 3, opaque=True)  # hinge
    p.o(0, 0, 2.2)  # camera
    p.rr(-42, 7, 42, 48, 3)  # base
    p.rr(-17, 13, 17, 40, 1)  # touch screen
    dpad(p, -30, 21, 6, 2.4)
    p.o(-30, 39, 3.2)  # power
    for dx, dy in ((0, -5.5), (5.5, 0), (0, 5.5), (-5.5, 0)):  # X, A, B, Y
        p.o(30 + dx, 21 + dy, 2.3)
    p.o(30, 35, 1.3)  # Start
    p.o(30, 41, 1.3)  # Select


def n3ds(p):  # Nintendo 3DS, open
    p.rr(-44, -50, 44, -5, 6)  # lid
    p.rr(-25, -38, 25, -10, 1)  # 3D screen
    p.o(0, -44, 1)  # inner camera, above the screen
    p.rr(-44, -5, 44, 5, 4, opaque=True)  # hinge
    p.rr(-44, 5, 44, 48, 6)  # base
    p.rr(-19, 9, 19, 37, 1)  # touch screen
    p.o(-33, 17, 6)  # Circle Pad
    p.o(-33, 17, 3.2)
    dpad(p, -33, 33, 5.4, 2.1)
    for dx, dy in ((0, -5.5), (5.5, 0), (0, 5.5), (-5.5, 0)):  # X, A, B, Y
        p.o(32 + dx, 20 + dy, 2.2)
    for x in (-11, 0, 11):  # Select, Home, Start
        pill(p, x, 42.5, 8, 2.8)
    p.o(32, 37, 1.3)  # power


def gameandwatch(p):  # Game & Watch, Wide Screen
    p.rr(-50, -31, 50, 31, 4)  # body
    p.rr(-46, -27, 46, 27, 2)  # faceplate
    p.rr(-24, -21, 24, 14, 2)  # screen frame
    p.rr(-19, -16, 19, 9, 1)  # screen
    p.rr(-42, -21, -29, -11, 2)  # logo plate
    p.o(-35.5, 9, 6.5)  # left button
    p.o(-35.5, 9, 3.5)
    p.o(35.5, 9, 6.5)  # right button
    p.o(35.5, 9, 3.5)
    for y in (-21, -13, -5):  # Game A, Game B, Time
        pill(p, 35.5, y, 11, 2.6)
    p.o(8, 21, 1)  # ACL
    pill(p, 18, 21, 6, 2.6)  # Alarm


def virtualboy(p):  # Virtual Boy controller
    for s in (-1, 1):  # grips, behind
        p.pg([(s * 20, -2), (s * 36, -2), (s * 38, 38), (s * 26, 40)], 5)
    p.rr(-22, -19, 22, 4, 3)  # battery bridge
    p.c([(0, -19), (2, -27), (-2, -36), (1, -46)])  # cable
    for s in (-1, 1):  # handles
        p.o(s * 28, -6, 23, 15, opaque=True)
    dpad(p, -33, -9, 6.5, 2.6)  # left D-pad
    dpad(p, 33, -9, 6.5, 2.6)  # right D-pad
    p.o(-21, 5, 1.9)  # Select
    p.o(-13, -1, 1.9)  # Start
    p.o(22, 5, 2.6)  # A
    p.o(14, -1, 2.6)  # B


def pokemini(p):  # Pokémon mini, front (its C button is on the side)
    body = box(-40, -32, 40, 32, (14, 6, 6, 6))
    p.path(body, True)
    p.path(box(-33, -26, 33, 8, (14, 3, 3, 14)), True)  # screen surround
    p.rr(-20, -20, 22, 3, 1)  # screen
    dpad(p, -25, 19, 6, 2.4)
    p.o(28, 16, 3.6)  # A
    p.o(19, 21, 3.6)  # B
    p.o(0, 18, 1.6)  # power


def switch(p):  # Nintendo Switch with Joy-Con attached
    p.path(box(-50, -21, -32, 21, (8, 0, 0, 8)), True)  # Joy-Con L
    p.path(box(32, -21, 50, 21, (0, 8, 8, 0)), True)  # Joy-Con R
    p.rr(-32, -21, 32, 21, 1.5)  # console
    p.rr(-28, -17, 28, 17, 1)  # screen
    p.l([(-44, -17), (-38, -17)])  # minus
    p.l([(38, -17), (44, -17)])  # plus
    p.l([(41, -20), (41, -14)])
    p.o(-41, -7, 3.6)  # left stick
    p.o(41, 8.5, 3.6)  # right stick
    for dx, dy in ((0, -4.6), (4.6, 0), (0, 4.6), (-4.6, 0)):  # direction buttons; X, A, B, Y
        p.fill(arc(-41 + dx, 8.5 + dy, 1.8, 1.8, 0, 354))
        p.fill(arc(41 + dx, -7 + dy, 1.8, 1.8, 0, 354))


DRAWINGS = {"gb": gb, "gbc": gbc, "gba": gba, "gbah": gbah, "nds": nds, "dsi": dsi, "n3ds": n3ds,
            "gameandwatch": gameandwatch, "virtualboy": virtualboy, "pokemini": pokemini, "switch": switch}
