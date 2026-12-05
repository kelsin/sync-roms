"""Computers, platforms, apps, engines and games: drawn as the subject Art Book Next's outline shows (a keyboard, a
logo, a mascot), simplified."""
import math

from .common import arc, rounded, spline, turn


def keys(p, x0, y, widths, h, gap):
    """A row of keys from x0, each widths[i] wide and h high, gap apart."""
    x = x0
    for w in widths:
        p.rr(x, y, x + w, y + h, 1.2)
        x += w + gap


def band(center, w0, w1=None):
    """A closed outline around the open curve center, w0 wide at its start and w1 at its end."""
    w1 = w0 if w1 is None else w1
    pts = spline(center, n=10)
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        w = (w0 + (w1 - w0) * i / (len(pts) - 1)) / 2
        left.append((x - dy / n * w, y + dx / n * w))
        right.append((x + dy / n * w, y - dx / n * w))
    return left + right[::-1]


def cells(rows, size, x0, y0):
    """The outline loops of the '#' cells of rows (strings), each cell size units, top left at x0, y0."""
    edges = {}
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch != "#":
                continue
            corners = [(c, r), (c + 1, r), (c + 1, r + 1), (c, r + 1)]
            for a, b in zip(corners, corners[1:] + corners[:1]):
                if (b, a) in edges:
                    del edges[(b, a)]
                else:
                    edges[(a, b)] = True
    nxt = {}
    for a, b in edges:
        nxt.setdefault(a, []).append(b)
    loops = []
    while nxt:
        start = next(iter(nxt))
        loop, q = [start], start
        while True:
            b = nxt[q].pop()
            if not nxt[q]:
                del nxt[q]
            if b == start:
                break
            loop.append(b)
            q = b
        keep = [q for i, q in enumerate(loop)  # drop the points in the middle of a straight edge
                if (loop[i - 1][0] - q[0]) * (loop[(i + 1) % len(loop)][1] - q[1])
                != (loop[i - 1][1] - q[1]) * (loop[(i + 1) % len(loop)][0] - q[0])]
        loops.append([(x0 + x * size, y0 + y * size) for x, y in keep])
    return loops


def dos(p):  # MS-DOS: the command prompt, > and _
    p.pg([(-38, -36), (-24, -36), (8, 0), (-24, 36), (-38, 36), (-6, 0)], 1.5)
    p.rr(6, 28, 42, 36, 1.5)


def pc(p):  # IBM PC keyboard with its cable
    p.c([(-6, -27), (-7, -37), (2, -45), (18, -48), (34, -45)])  # cable
    p.rr(-53, -27, 53, 30, 4, opaque=True)
    p.rr(-47, -21, -40, -14, 1)  # status light
    keys(p, -30, -21, [6] * 6, 6, 4.5)  # function keys
    for y in (-9, 1.5, 12):
        keys(p, -47, y, [6] * 6, 6, 4.5)
    keys(p, -47, 22.5, [9, 43.5, 9][:2], 4, 4.5)  # space bar row
    for y in (-9, 1.5, 12):  # numeric keypad
        keys(p, 26, y, [6] * 2, 6, 4.5)
    keys(p, 26, 22.5, [16.5], 4, 4.5)


def windows(p):  # Windows keyboard with its Windows key
    p.rr(-52, -26, 52, 29, 5)
    gap = 3.5
    keys(p, -46, -20, [(92 - 7 * gap) / 8] * 8, 7, gap)
    keys(p, -46, -9.5, [12] + [(92 - 12 - 7 * gap) / 7] * 7, 7, gap)
    keys(p, -46, 1, [15] + [(92 - 30 - 7 * gap) / 6] * 6 + [15], 7, gap)
    x = -46
    for i, w in enumerate([10, 16, 10, 92 - 46 - 5 * gap, 10]):  # Ctrl, Windows, Alt, space, Alt
        p.rr(x, 11.5, x + w, 23.5, 1.2)
        if i == 1:  # the four-pane logo
            cx, cy = x + w / 2, 17.5
            for sx in (-1, 1):
                for sy in (-1, 1):
                    p.fill(rounded([(cx + sx * 0.8, cy + sy * 0.8), (cx + sx * 3.8, cy + sy * 0.8),
                                    (cx + sx * 3.8, cy + sy * 3.8), (cx + sx * 0.8, cy + sy * 3.8)], 0.3))
        x += w + gap


def steam(p):  # Steam logo: the piston arm in a circle
    disc = arc(0, 0, 45, 45, 0, 360)
    p.path(disc, True)
    joint, valve = (-17, 15), (15, -9)
    with p.inside(disc):  # the arm runs in from the left edge to the joint
        p.l([(-70, 0), (joint[0] - 2, joint[1] - 9)], 0)
        p.l([(-70, 14), (joint[0] - 4, joint[1] + 8)], 0)
    a = math.atan2(valve[1] - joint[1], valve[0] - joint[0])
    nx, ny = -math.sin(a) * 6, math.cos(a) * 6
    p.pg([(joint[0] + nx, joint[1] + ny), (valve[0] + nx, valve[1] + ny), (valve[0] - nx, valve[1] - ny),
          (joint[0] - nx, joint[1] - ny)], 1, opaque=True)  # the rod
    p.o(*joint, 10, opaque=True)
    p.o(*joint, 4.5)
    p.o(*valve, 16, opaque=True)
    p.o(*valve, 9)


def epic(p):  # Epic Games logo: the shield with EPIC
    p.pg([(-36, -46), (36, -46), (36, 28), (0, 46), (-36, 28)], 5)
    x, t, b = -25, -34, -6
    p.l([(x + 11, t), (x, t), (x, b), (x + 11, b)], 1)  # E
    p.l([(x, (t + b) / 2), (x + 8, (t + b) / 2)])
    x += 17
    mid = t + 15
    p.path([(x, b), (x, t)] + arc(x + 5, (t + mid) / 2, 7.5, (mid - t) / 2, -90, 90)[:-1] + [(x, mid)])  # P
    p.path([(x, t), (x + 5, t)])
    p.path([(x, mid), (x + 5, mid)])
    x += 19
    p.l([(x, t), (x, b)])  # I
    x += 8
    p.path(arc(x + 7, (t + b) / 2, 8, (b - t) / 2, -55, -305, ))  # C
    p.l([(-22, 24), (0, 34), (22, 24)], 1)  # the chevron


def lutris(p):  # Lutris logo: an otter curled into a ring
    r_out, r_in = 40, 23
    outer = arc(0, 0, r_out, r_out, -50, -250)
    tail = []
    for i in range(1, 9):
        t = i / 8
        a = math.radians(-250 - 55 * t)
        r = r_out - (r_out - 31) * t
        tail.append((r * math.cos(a), r * math.sin(a)))
    a = math.radians(-310)
    tip = [(31 * math.cos(a), 31 * math.sin(a))]
    back = []
    for i in range(8, 0, -1):
        t = i / 8
        a = math.radians(-250 - 55 * t)
        r = r_in + (31 - r_in) * t
        back.append((r * math.cos(a), r * math.sin(a)))
    p.path(outer + tail + tip + back + arc(0, 0, r_in, r_in, -250, -50), True)
    # the head on the ring's upper end, its snout to the lower right
    p.o(7, -38, 4, opaque=True)  # ear
    p.o(17, -28, 14, 11, rot=28, opaque=True)
    p.o(30, -19, 7.5, 6, rot=28, opaque=True)  # muzzle
    p.fill(rounded([(34, -24), (38, -21), (35, -18)], 0.8))  # nose
    p.o(17, -31, 2.2)  # eye
    p.o(17, -31, 0.8)


def desktop(p):  # desktop shortcuts: a monitor with icons and a pointer
    p.rr(-50, -38, 50, 28, 4)
    p.rr(-44, -32, 44, 18, 1.5)  # screen
    p.l([(-44, 11), (44, 11)], 0)  # taskbar
    p.rr(-41, 13, -33, 16, 1)  # start button
    p.o(-33, -20, 7)  # globe
    with p.inside(arc(-33, -20, 7, 7, 0, 360)):
        p.l([(-45, -20), (-21, -20)], 0)
        p.path(arc(-33, -20, 3.5, 7, -90, 90))
        p.path(arc(-33, -20, 3.5, 7, 90, 270))
    p.pg([(-41, -6), (-35, -6), (-32, -3), (-25, -3), (-25, 6), (-41, 6)], 1)  # folder
    p.pg([(18, -16), (18, 4), (23, -1), (27, 7), (30, 5.5), (26.5, -2), (33, -2)], 0.8)  # pointer
    p.pg([(-8, 28), (8, 28), (10, 40), (-10, 40)], 1)  # neck
    p.rr(-24, 40, 24, 45, 2)  # foot


def android(p):  # Google Android: a smartphone
    p.rr(-25, -48, 25, 48, 8)
    p.rr(-20, -38, 20, 38, 2)  # screen
    p.rr(-7, -44, 7, -41.5, 1.2)  # earpiece
    p.o(12, -43, 1.6)  # camera
    p.o(0, 43, 2.2)  # home


def kodi(p):  # Kodi logo: four pieces in a diamond, edges at 45 degrees
    p.pg([(-24, -2), (-24, 30), (-40, 14)], 2)  # the left wedge
    p.pg([(-22, -8), (6, -36), (20, -22), (-8, 6)], 2.5)  # the long piece
    p.pg([(18, -11), (30, 1), (18, 13), (6, 1)], 2.5)  # the right piece
    p.pg([(0, 6), (16, 22), (0, 38), (-16, 22)], 2.5)  # the bottom piece


def moonlight(p):  # Moonlight logo: a disc cut into slices
    disc = arc(0, 0, 45, 45, 0, 360)
    p.path(disc, True)
    p.o(0, 0, 4)
    with p.inside(disc):
        for i in range(8):
            a = math.radians(-80 + i * 45)
            p.l([(4 * math.cos(a), 4 * math.sin(a)), (60 * math.cos(a), 60 * math.sin(a))], 0)


def flash(p):  # Adobe Flash: the f on its square
    p.rr(-42, -42, 42, 42, 7)
    p.rr(-18, -6, 16, 2, 1.5)  # the crossbar, behind the stroke
    f = band([(26, -26), (12, -26), (2, -18), (-2, -4), (-6, 12), (-14, 22), (-26, 24)], 10, 9)
    p.path(f, True, True)


def doom(p):  # Doom: a space marine's armoured helmet, front
    for sx in (-1, 1):
        p.o(sx * 44, -4, 6, 10)  # ear pieces
    shell = rounded([(-28, -42), (28, -42), (42, -26), (44, 0), (36, 22), (20, 42), (-20, 42), (-36, 22), (-44, 0),
                     (-42, -26)], 10)
    p.rr(-13, -50, 13, -38, 3)  # top crest
    p.path(shell, True, True)
    for x in (-5, 5):  # crest vents
        p.l([(x, -47), (x, -42)], 0)
    p.pg([(-36, -24), (36, -24), (31, -4), (10, 1), (-10, 1), (-31, -4)], 4)  # visor
    with p.inside(shell):
        for sx in (-1, 1):
            p.c([(sx * 31, -4), (sx * 25, 10), (sx * 22, 28), (sx * 22, 50)])  # cheek plates
    p.rr(-13, 9, 13, 35, 6)  # mouth guard
    for y in (15.5, 24.5):
        p.rr(-7, y, 7, y + 3.5, 1.6)


def quake(p):  # Quake logo: the open ring and the nail
    p.path(arc(0, -6, 40, 40, -55, -338) + arc(5, -11, 32, 33, -338, -55), True)
    p.pg([(-12, 0), (20, 0), (8, 8), (7, 44), (4, 54), (1, 44), (0, 8)], 1, opaque=True)


def scummvm(p):  # ScummVM: a cartoon tentacle with its suckers
    center = [(-6, 46), (-4, 24), (-8, 2), (-6, -18), (4, -34), (18, -40), (28, -34), (28, -24), (20, -20)]
    p.path(band(center, 38, 8), True)
    pts = spline(center, n=10)
    for t, r in ((0.12, 7.5), (0.32, 6), (0.52, 4.6)):  # suckers down the inner side
        i = int(t * (len(pts) - 1))
        (ax, ay), (bx, by) = pts[i - 1], pts[i + 1]
        n = math.hypot(bx - ax, by - ay)
        w = (38 + (8 - 38) * i / (len(pts) - 1)) / 2
        x, y = pts[i][0] - (by - ay) / n * w * 0.3, pts[i][1] + (bx - ax) / n * w * 0.3
        rot = math.degrees(math.atan2(by - ay, bx - ax))
        p.o(x, y, r * 0.65, r, rot=rot)
        if r > 5:
            p.o(x, y, r * 0.65 - 3, r - 3.4, rot=rot)


def ags(p):  # Adventure Game Studio: its cup
    p.path(arc(-26, 4, 16, 15, 90, 270))  # handle, behind the cup
    p.path(arc(-26, 4, 9, 8, 90, 270))
    p.l([(-26, -11), (-26, -4)], 0)
    p.l([(-26, 12), (-26, 19)], 0)
    p.path(arc(-2, -22, 25, 7, 0, 180) + [(-27, -22), (-24, 32)] + arc(-2, 32, 22, 6, 180, 0) + [(20, 32)],
           True, True)
    p.o(-2, -22, 25, 7)
    for x in (-9, 5):  # steam
        p.c([(x, -36), (x + 4, -42), (x - 1, -48), (x + 3, -54)])


def easyrpg(p):  # EasyRPG logo: a ball with an S swirl
    disc = arc(0, 0, 44, 44, 0, 360)
    p.path(disc, True)
    with p.inside(disc):
        for d in (-7, 7):
            p.c([(62, -20 + d), (30, -24 + d), (8, -14 + d), (-8, 14 + d), (-30, 24 + d), (-62, 20 + d)])


def solarus(p):  # Solarus logo: a sword before the sun
    p.o(0, -2, 42)
    p.pg([(-5, -26), (5, -26), (5, 38), (0, 50), (-5, 38)], 1, opaque=True)  # blade
    p.path(arc(0, -14, 22, 10, 180, 360) + arc(0, -14, 22, 4, 0, -180), True, True)  # crossguard
    p.rr(-3.5, -40, 3.5, -24, 1.5, opaque=True)  # grip
    p.o(0, -44, 5, opaque=True)  # pommel


def stratagus(p):  # Stratagus logo: a blackletter S
    p.pg([(-16, -46), (32, -46), (32, -32), (-14, -32), (-14, -18), (32, 14), (32, 34), (20, 46), (-32, 46), (-32, 32),
          (14, 32), (14, 18), (-32, -14), (-32, -30)], 1.5)
    p.l([(32, -46), (40, -52)], 0)  # serifs
    p.l([(-32, 46), (-40, 52)], 0)


def cavestory(p):  # Cave Story: a little pixel hero in a cap
    rows = ["...######...",
            "..########..",
            "..##########",
            "..########..",
            "..########..",
            "..########..",
            "...######...",
            "..########..",
            ".##########.",
            ".##########.",
            "..########..",
            "..###..###..",
            "..###..###..",
            ".####..####."]
    s, x0, y0 = 7, -42, -49
    for loop in cells(rows, s, x0, y0):
        p.pg(loop, 0.6)
    p.l([(x0 + 2 * s, y0 + 3 * s), (x0 + 10 * s, y0 + 3 * s)], 0)  # cap's brim
    p.fill(rounded([(x0 + 7 * s, y0 + 4 * s), (x0 + 8 * s, y0 + 4 * s), (x0 + 8 * s, y0 + 5 * s),
                    (x0 + 7 * s, y0 + 5 * s)], 0.4))  # eye
    p.l([(x0 + 2 * s, y0 + 10 * s), (x0 + 10 * s, y0 + 10 * s)], 0)  # belt


def mkxp_z(p):  # MKXP-Z, the RPG Maker XP engine: a round shield before two crossed swords
    for s in (1, -1):  # tip at the top right, then at the top left

        def at(t, w):  # t along the blade from the shield's middle, w across it
            return (s * (t + w) * math.sqrt(0.5), (w - t) * math.sqrt(0.5))

        p.pg([at(-31, -4), at(37, -4), at(46, 0), at(37, 4), at(-31, 4)], 0.8)  # blade
        p.pg([at(-31, -12), at(-31, 12), at(-36, 12), at(-36, -12)], 1.5)  # crossguard
        end = -47.5 + math.sqrt(3.6 ** 2 - 2.4 ** 2)  # where the grip's sides meet the pommel
        p.l([at(-36, -2.4), at(end, -2.4)], 0)  # grip
        p.l([at(-36, 2.4), at(end, 2.4)], 0)
        p.o(*at(-47.5, 0), 3.6)  # pommel
    p.o(0, 0, 25, opaque=True)  # shield
    p.o(0, 0, 19)  # rim
    p.o(0, 0, 6)  # boss
    for x, y in ((12.5, 0), (-12.5, 0), (0, 12.5), (0, -12.5)):  # rivets
        p.o(x, y, 1.3)


DRAWINGS = {"dos": dos, "pc": pc, "windows": windows, "steam": steam, "epic": epic, "lutris": lutris,
            "desktop": desktop, "android": android, "kodi": kodi, "moonlight": moonlight,
            "flash": flash, "doom": doom, "quake": quake, "scummvm": scummvm, "ags": ags, "easyrpg": easyrpg,
            "solarus": solarus, "stratagus": stratagus, "cavestory": cavestory, "mkxp-z": mkxp_z}
