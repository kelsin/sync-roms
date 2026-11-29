"""Home computers: MSX, the Japanese computers, the Sinclair line and other 8-bit machines, plus a few of their
controllers. Computers are drawn from above, keyboard to the front."""
from .common import arc, dpad, grille, mirror, pill, rounded


def keys(p, x0, y, widths, h=5, gap=4, r=1.2, oval=False):
    """A row of keys from x0, top at y, one per width; returns the x the row ends at."""
    x = x0
    for w in widths:
        if oval:
            pill(p, x + w / 2, y + h / 2, w, h)
        else:
            p.rr(x, y, x + w, y + h, r)
        x += w + gap
    return x - gap


def box(p, x0, y0, x1, y1, r):
    """A rounded rectangle's outline drawn and returned, for clipping details at it."""
    pts = rounded([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], r)
    p.path(pts, True)
    return pts


def msx(p):  # MSX computer (Sony HitBit style): vents, cartridge slot, five function keys
    body = box(p, -50, -34, 50, 40, 4)
    with p.inside(body):
        p.l([(-60, -14), (60, -14)])
    vents = box(p, -45, -29, -12, -19, 1.5)
    with p.inside(vents):
        grille(p, -40, -32, -17, -16, 6)
    p.rr(2, -27, 42, -21, 2)  # cartridge slot
    keys(p, -44, -8, [9] * 5, h=4.5, gap=4.5)  # F1-F5
    for i, y in enumerate((1.5, 11, 20.5)):
        keys(p, -44 + i * 2, y, [5] * 7)
    keys(p, -40, 30, [8, 30, 8], h=4)  # space row
    dpad(p, 36, 15, 10, 3.2)  # cursor keys


def msxturbor(p):  # Panasonic FS-A1GT (MSX turbo R): cartridge slot and floppy drive between the rear vents
    body = box(p, -50, -36, 50, 42, 4)
    with p.inside(body):
        p.l([(-60, -9), (60, -9)])
    with p.inside(rounded([(-50, -36), (50, -36), (50, -9), (-50, -9)], 4)):
        grille(p, -44, -40, -26, -5, 5)
        grille(p, 26, -40, 44, -5, 5)
    p.rr(-16, -31, 16, -25, 2)  # cartridge slot
    p.rr(-16, -21, 16, -15, 2)  # floppy drive
    keys(p, -44, -3, [10] * 5, h=4.5, gap=4)  # F1-F5
    for i, y in enumerate((6, 15.5, 25)):
        keys(p, -44 + i * 2, y, [5] * 7, h=4.5, gap=4)
    keys(p, -34, 33.5, [30], h=4)  # space bar
    dpad(p, 36, 20, 10, 3.2)


def pc88(p):  # NEC PC-8801 keyboard: STOP/COPY, function keys, main block, number pad
    p.rr(-52, -28, 52, 28, 4)
    p.rr(-46, -23, -36, -18, 1.5)  # STOP / COPY
    keys(p, -31, -23, [6] * 5)  # f1-f5
    keys(p, 24, -23, [5] * 3)
    for i, y in enumerate((-13, -3, 7)):
        keys(p, -46 + i * 2, y, [5] * 7)
    keys(p, -40, 17, [5, 26, 5])
    for y in (-13, -3, 7, 17):  # number pad
        keys(p, 24, y, [5] * 3)


def pc98(p):  # NEC PC-9801 keyboard: indicator lights, two groups of five function keys, cursor cluster
    p.rr(-52, -30, 52, 26, 4)
    for x in (-46, -41):  # indicator lights
        p.l([(x, -25), (x, -21)])
    keys(p, -34, -25, [4.5] * 5, h=4, gap=3.6)  # f1-f5
    keys(p, 8, -25, [4.5] * 5, h=4, gap=3.6)  # f6-f10
    for i, y in enumerate((-15, -5, 5)):
        keys(p, -47 + i * 2, y, [5] * 5)
    keys(p, -41, 15, [5, 16, 5])
    dpad(p, 15, 0, 8.5, 2.8)  # cursor keys
    for y in (-15, -5, 5, 15):  # number pad
        keys(p, 31, y, [5, 5])


def x1(p):  # Sharp X1 keyboard: five long flat function keys, number pad
    p.rr(-52, -28, 52, 28, 4)
    keys(p, -46, -22, [11] * 5, h=3.5, gap=5)  # flat function keys
    keys(p, 34, -22, [12], h=3.5)  # BREAK
    for i, y in enumerate((-12, -2, 8)):
        keys(p, -46 + i * 2, y, [5] * 7)
    keys(p, -40, 18, [5, 28, 5])
    for y in (-12, -2, 8, 18):
        keys(p, 26, y, [5, 5])
    p.rr(44, -12, 48.5, 23, 1.2)  # number pad enter


def x68000(p):  # Sharp X68000 keyboard: row of thin function keys, main block, cursor cluster, number pad
    p.rr(-52, -30, 52, 26, 4)
    keys(p, -46, -24, [5, 5], h=4.5)  # BREAK / COPY
    keys(p, -28, -23.5, [8] * 5, h=3.5, gap=4)  # thin function keys
    keys(p, 34, -23.5, [13], h=3.5)  # mode keys strip
    for i, y in enumerate((-14, -4, 6)):
        keys(p, -46 + i * 2, y, [5] * 5)
    keys(p, -40, 16, [5, 15, 5])
    dpad(p, 16, 1, 8.5, 2.8)
    for y in (-14, -4, 6, 16):
        keys(p, 32, y, [5, 5])


def fmtowns(p):  # FM Towns pad: round D-pad, SELECT and RUN above B and A
    half = [(0, -18), (-26, -18), (-40, -14), (-48, -4), (-48, 6), (-42, 16), (-30, 20), (-18, 17), (-8, 14), (0, 14)]
    body = rounded(half + mirror(half)[::-1][1:-1], 9)
    p.path(body, True)
    p.o(-30, 1, 13)  # D-pad disc
    dpad(p, -30, 1, 9.5, 3)
    pill(p, 17, -8, 8, 3.6)  # SELECT
    pill(p, 31, -8, 8, 3.6)  # RUN
    p.o(18, 4, 5)  # B
    p.o(32, 4, 5)  # A
    p.c([(0, -18), (1, -28), (-3, -38), (-1, -46)])  # cable


def moto(p):  # Thomson MO5/TO7 joystick: a box with a stick on a gear-shaped boot, a fire button and grilles
    body = box(p, -24, -46, 24, 46, 4)
    p.rr(-18, -40, -4, -26, 1.5)  # fire button
    vents = box(p, 1, -41, 18, -25, 1.5)
    with p.inside(vents):
        for y in (-37, -33, -29):
            p.l([(-5, y), (25, y)])
    with p.inside(body):
        for y in (28, 33, 38):
            p.l([(-30, y), (30, y)])
    gear = []
    for i in range(16):  # rubber boot
        r = 13 if i % 2 == 0 else 10.5
        a = i * 360 / 16
        gear += arc(0, 4, r, r, a - 6, a + 6)
    p.path(gear, True)
    p.o(0, 4, 4)
    p.l([(0, 0), (0, -9)])  # stick, seen at a slant
    p.o(0, -13, 5, opaque=True)  # knob


def zxspectrum(p):  # Sinclair ZX Spectrum: 40 rubber keys and the rainbow stripe
    body = box(p, -50, -26, 50, 30, 3)
    for y in (-10, -1, 8, 17):
        keys(p, -46, y, [5] * 10, h=4.5, gap=3.8)
    with p.inside(body):  # rainbow stripe, bottom right
        for k in (7, 13, 19, 25):
            p.l([(50 - k, 36), (56, 30 - k - 6)], 0)
    p.l([(-44, -18), (-12, -18)])  # name plate


def zx81(p):  # Sinclair ZX81: the logo and the 40-key membrane keyboard
    p.rr(-50, -34, 50, 32, 3)
    p.rr(-46, -4, 46, 28, 2)  # keyboard panel
    for y in (0, 7, 14, 20.5):
        keys(p, -42, y, [4.5] * 10, h=3, gap=4, r=1)
    # ZX81
    p.l([(-38, -26), (-28, -26), (-38, -12), (-28, -12)], 0.5)  # Z
    p.l([(-24, -26), (-14, -12)], 0)
    p.l([(-14, -26), (-24, -12)], 0)  # X
    p.o(-5, -22.5, 3.6, 3.5)  # 8
    p.o(-5, -15.5, 4.3, 3.5)
    p.l([(5, -22), (9, -26), (9, -12)], 0.5)  # 1


def zxnext(p):  # ZX Spectrum Next: wedge case, rounded-front rubber keys
    p.rr(-50, -26, 50, 30, 4)
    p.l([(-44, -18), (-12, -18)])
    for i, y in enumerate((-10, -1, 8, 17)):
        x = -44
        for _ in range(10):
            p.path(arc(x + 3, y, 3, 5, 0, 180) + [(x, y)], True)  # flat back, rounded front
            x += 9


def samcoupe(p):  # MGT SAM Coupe: rear grille, keyboard with function keys, rounded flank, front drive bays
    body = rounded([(-46, -30), (50, -30), (50, 30), (-46, 30), (-50, 22), (-50, -22)], 5)
    p.path(body, True)
    vents = box(p, -40, -27, 44, -18, 1.5)
    with p.inside(vents):
        grille(p, -36, -30, 40, -15, 16)
    for i, y in enumerate((-12, -3, 6)):
        keys(p, -40 + i * 2, y, [5] * 6)
    keys(p, -34, 15, [5, 21, 5])
    for y in (-12, -3, 6, 15):  # F0-F9 pad
        keys(p, 22, y, [5, 5, 5])
    with p.inside(body):
        p.l([(-60, 24), (60, 24)])  # front edge
    p.rr(-38, 26, -8, 28, 0.8)  # drive bays
    p.rr(8, 26, 38, 28, 0.8)


def oric(p):  # Oric-1: plain top and rows of small oval keys
    p.rr(-50, -30, 50, 30, 3)
    p.l([(-50, -12), (50, -12)], 0)
    for i, y in enumerate((-6, 2, 10)):
        keys(p, -44 + i * 3, y, [6] * 8, h=3.6, gap=4.5, oval=True)
    keys(p, -40, 18, [6, 34, 6], h=3.6, gap=4.5, oval=True)
    p.l([(-50, 25), (50, 25)], 0)


def coco(p):  # Tandy TRS-80 Color Computer: vented top, cartridge slot at the right, recessed keyboard
    body = box(p, -50, -34, 50, 35, 4)
    with p.inside(body):
        for y in (-28, -23, -18):
            p.l([(-38, y), (14, y)])
    p.rr(22, -25, 44, -19, 2)  # cartridge slot
    p.rr(-44, -12, 44, 25, 3)  # keyboard recess
    for i, y in enumerate((-8, 0, 8)):
        keys(p, -41 + i * 1.5, y, [5] * 9, h=4, gap=4)
    keys(p, -28, 16, [44], h=4)  # space bar
    p.l([(-50, 30), (50, 30)], 0)


def dragon32(p):  # Dragon 32 joystick: analogue stick in a square gate, fire button, grip
    head = rounded([(-22, -48), (22, -48), (22, -14), (-22, -14)], 5)
    grip = rounded([(-11, -18), (11, -18), (9, 46), (-9, 46)], 5)
    p.path(grip, True)
    p.path(head, True, True)
    p.rr(-15, -42, 15, -20, 3)  # gate
    p.o(0, -31, 7)  # stick top
    p.l([(-4, -31), (4, -31)], 0)
    p.l([(0, -35), (0, -27)], 0)
    p.rr(-5, -6, 5, 4, 1.5)  # fire button


def trs_80(p):  # TRS-80 Model I keyboard: name plate, keys, number pad, rear grille
    p.rr(-52, -30, 52, 30, 4)
    p.rr(-46, -25, -8, -19, 1.5)  # name plate
    vents = box(p, 14, -25, 46, -19, 1.5)
    with p.inside(vents):
        grille(p, 19, -28, 41, -16, 5)
    for i, y in enumerate((-12, -3, 6)):
        keys(p, -46 + i * 2, y, [5] * 7)
    keys(p, -40, 15, [5, 25, 5])
    for y in (-12, -3, 6, 15):
        keys(p, 24, y, [5] * 3)
    p.l([(-52, 24), (52, 24)], 0)


def ti99(p):  # TI-99/4A: metal top, keyboard in a bezel, cartridge port at the right
    p.rr(-52, -30, 52, 30, 4)
    p.l([(-52, -12), (52, -12)], 0)
    p.rr(-46, -6, 22, 26, 3)  # keyboard bezel
    for i, y in enumerate((-2, 5.5, 13)):
        keys(p, -42 + i * 1.5, y, [4.5] * 7, h=3.5, gap=4.5, oval=True)
    keys(p, -30, 20, [30], h=4, oval=True)  # space bar
    p.rr(28, -4, 46, 22, 2)  # cartridge port
    p.l([(31, 9), (43, 9)])
    p.o(-44, -21, 2)  # power light


def spectravideo(p):  # Spectravideo SV-318: cartridge slot, function keys and the built-in cursor joystick
    p.rr(-52, -32, 52, 32, 4)
    p.rr(-34, -26, -4, -18, 1.5)  # cartridge slot
    p.rr(2, -26, 22, -18, 1.5)
    for i in range(5):  # F1-F5
        keys(p, -44 + i * 14, -12, [10], h=3.5)
    for i, y in enumerate((-4, 4, 12)):
        keys(p, -44 + i * 2, y, [5] * 7, h=4, gap=4, oval=True)
    keys(p, -38, 20, [5, 25, 5], h=4, oval=True)
    p.o(35, 8, 12)  # joystick disc
    p.o(35, 8, 4.5)


def adam(p):  # Coleco Adam / ColecoVision controller: stick, side buttons, 12-key keypad
    p.rr(-19, -48, 19, 48, 6)
    p.o(0, -30, 12)  # stick base
    p.o(0, -30, 6)  # knob
    for s in (-1, 1):  # side fire buttons
        p.rr(s * 19 - 2.5, -14, s * 19 + 2.5, -4, 1, opaque=True)
    for row in range(4):
        for col in range(3):
            x, y = -13 + col * 9.5, -4 + row * 12
            p.rr(x, y, x + 7, y + 8, 2)


DRAWINGS = {
    "msx": msx, "msxturbor": msxturbor, "pc88": pc88, "pc98": pc98, "x1": x1, "x68000": x68000, "fmtowns": fmtowns,
    "moto": moto, "zxspectrum": zxspectrum, "zx81": zx81, "zxnext": zxnext, "samcoupe": samcoupe, "oric": oric,
    "coco": coco, "dragon32": dragon32, "trs-80": trs_80, "ti99": ti99, "spectravideo": spectravideo, "adam": adam,
}
