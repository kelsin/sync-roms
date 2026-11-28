"""Fantasy consoles, engines, ports and tools, and ES-DE's own collections and fallback."""
import math

from .common import arc, dpad, rounded, star, turn


def _cells(rows, size, x0, y0):
    """The outlines of the X cells in rows (a pixel picture), as closed polygons, size units a cell."""
    edges = set()
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch != "X":
                continue
            corners = [(c, r), (c + 1, r), (c + 1, r + 1), (c, r + 1)]
            for a, b in zip(corners, corners[1:] + corners[:1]):
                if (b, a) in edges:
                    edges.remove((b, a))
                else:
                    edges.add((a, b))
    nxt = {}
    for a, b in edges:
        assert a not in nxt, f"cells touch only at the corner {a}"
        nxt[a] = b
    loops = []
    while nxt:
        start = next(iter(nxt))
        loop, cur = [start], nxt.pop(start)
        while cur != start:
            loop.append(cur)
            cur = nxt.pop(cur)
        k = len(loop)
        keep = [q for i, q in enumerate(loop)
                if (q[0] - loop[i - 1][0]) * (loop[(i + 1) % k][1] - q[1])
                != (q[1] - loop[i - 1][1]) * (loop[(i + 1) % k][0] - q[0])]
        loops.append([(x0 + x * size, y0 + y * size) for x, y in keep])
    return loops


def pico8(p):  # PICO-8 logo: a chevron of pixel blocks
    for r, c in enumerate((2, 1, 0, 1, 2)):
        for k in range(2):
            x, y = -30 + (c + k) * 15, -37.5 + r * 15
            p.rr(x, y, x + 15, y + 15, 0.8)


def tic80(p):  # TIC-80's little smiling computer
    p.rr(-30, -40, 30, 30, 4)  # body
    p.l([(-30, -34), (30, -34)], 0)  # top panel
    p.rr(-24, -28, 24, 2, 3)  # screen
    p.rr(-14, -21, -8, -6, 1)  # eyes
    p.rr(8, -21, 14, -6, 1)
    p.pg([(-14, 7), (-9, 7), (-9, 11), (9, 11), (9, 7), (14, 7), (14, 15), (9, 15), (9, 20), (-9, 20), (-9, 15),
          (-14, 15)], 1)  # mouth
    p.l([(-30, 24), (30, 24)], 0)  # base strip
    p.rr(-24, 30, -12, 37, 1)  # feet
    p.rr(12, 30, 24, 37, 1)


def wasm4(p):  # WASM-4 logo: the WebAssembly square with a D-pad and two buttons
    s, n = 36, 11
    body = [(-s, -s)] + arc(0, -s, n, n, 180, 0) + [(s, -s), (s, s), (-s, s)]
    p.path(rounded(body, 2.5), True)
    dpad(p, -15, 10, 11, 4.2, 1.2)
    p.o(14, 16, 5.5)  # B
    p.o(25, 4, 5.5)  # A


def lowresnx(p):  # LowRes NX's handheld: D-pad grip, screen and keypad
    p.pg([(-50, -14), (-16, -14), (-16, -42), (50, -42), (50, 38), (-50, 38)], 9)  # body, screen part raised
    p.rr(-10, -36, 42, 2, 3)  # bezel
    p.rr(-5, -31, 37, -3, 1)  # screen
    p.o(-33, 12, 11)  # D-pad recess
    dpad(p, -33, 12, 7.5, 2.7)
    for row in range(2):  # keypad
        for col in range(4):
            x, y = 3 + col * 11, 14 + row * 11
            p.rr(x, y, x + 7.5, y + 6.5, 1.5)


def lutro(p):  # Lutro logo: a heart in a ring
    p.o(0, 0, 42)
    c, r, tip = 10.5, 11.5, (0, 22)
    d = math.dist((-c, -8), tip)
    a = math.degrees(math.atan2(tip[1] + 8, tip[0] + c)) + math.degrees(math.acos(r / d))
    p.path([tip] + arc(-c, -8, r, r, a, 335) + arc(c, -8, r, r, 205, 540 - a), True)


def zmachine(p):  # Z-machine: a text adventure's prompt
    p.pg([(-31, -40), (-19, -40), (12, -2), (-20, 30), (-34, 30), (-1, -2)], 1.5)
    p.rr(8, 23, 40, 31, 1.5)  # cursor


def ports(p):  # Ports: the WASD keys of a PC keyboard
    for x, y in ((-13, -42), (-44, -11), (-13, -11), (18, -11)):
        p.rr(x, y, x + 26, y + 26, 4)
    p.l([(-7, -36), (-3.5, -22), (0, -31), (3.5, -22), (7, -36)], 0.8)  # W
    p.l([(-37, 9), (-31, -5), (-25, 9)], 0.8)  # A
    p.l([(-34.4, 3), (-27.6, 3)], 0)
    p.c([(5, -2), (0, -5), (-5, -2), (-4, 1), (0, 2), (4, 3.5), (5, 6.5), (0, 9), (-5, 6.5)])  # S
    p.path(rounded([(26, -5)] + arc(30, 2, 7, 7, -90, 90) + [(26, 9)], 1), True)  # D


def tools(p):  # Tools: a double open-end wrench
    def head(cy, r, jaw):
        a0 = math.degrees(math.acos(4 / r))
        a1 = math.degrees(math.acos(jaw / r))
        return ([(4, 0)] + arc(0, cy, r, r, a0, -a1) + [(jaw, cy + 4), (-jaw, cy + 4)]
                + arc(0, cy, r, r, -180 + a1, -180 - a0) + [(-4, 0)])

    top = head(-31, 15, 5.5)
    bottom = turn(head(-34, 13, 4.5), 180)
    p.path(rounded(top[:-1] + bottom[:-1], 1.8), True)


def emulators(p):  # Emulators: a Space Invaders crab
    rows = ["..X.....X..",
            "..XX...XX..",
            "..XXXXXXX..",
            ".XX.XXX.XX.",
            "XXXXXXXXXXX",
            "X.XXXXXXX.X",
            "X.XX...XX.X",
            "...XX.XX..."]
    for loop in _cells(rows, 8, -44, -32):
        p.pg(loop, 1)


def auto_allgames(p):  # All Games: a pile of games, a disc, a monitor, a cartridge and a pointer
    p.o(-12, -18, 25)  # disc
    p.o(-12, -18, 7)
    p.o(-12, -18, 2.6)
    p.rr(17, 30, 37, 35, 1.5)  # monitor stand
    p.l([(27, 22), (27, 30)], 0)
    p.rr(4, -10, 48, 24, 5, opaque=True)  # monitor
    p.rr(9, -5, 43, 18, 3)
    p.pg([(-42, 5), (-37, 0), (-13, 0), (-8, 5), (-8, 44), (-42, 44)], 2, opaque=True)  # cartridge
    p.rr(-37, 6, -13, 26, 2)  # label
    for x in (-33, -27, -21, -15):  # grip ridges
        p.l([(x, 34), (x, 39)], 0)
    tip = (-44, -46)
    arrow = [(0, 0), (0, 18), (4.5, 14), (8.5, 22), (12, 20.5), (8, 12.5), (14, 12)]
    p.pg([(tip[0] + x, tip[1] + y) for x, y in arrow], 1, opaque=True)  # pointer


def auto_favorites(p):  # Favorites: a star with eyes
    p.path(rounded(star(0, 3, 50, 24, 5), 9), True)
    p.l([(-7, -5), (-7, 6)], 0)
    p.l([(7, -5), (7, 6)], 0)


def auto_lastplayed(p):  # Last Played: a clock with a rewind arrow
    def at(r, a):
        return (r * math.cos(math.radians(a)), r * math.sin(math.radians(a)))
    ring = (arc(0, 0, 40, 40, -60, 235) + arc(0, 0, 33, 33, 235, -60)
            + [at(27, -60), at(36.5, -84), at(46, -60)])
    p.pg(ring, 1.2)
    p.l([(0, -22), (0, 0), (13, 10)], 1.5)  # hands


def completed(p):  # Completed: a check mark
    p.pg([(-44, 6), (-33, -4), (-15, 16), (30, -46), (42, -38), (-14, 40)], 4)


def custom_collections(p):  # Custom Collections: the same pile of games as All Games
    auto_allgames(p)


def now_playing(p):  # Now Playing: a play button in a double ring
    p.o(0, 0, 44)
    p.o(0, 0, 37)
    p.pg([(-12, -20), (22, 0), (-12, 20)], 3)


def default(p):  # the fallback: a pad's D-pad and four face buttons
    arm = [(-5, -22), (5, -22), (5, -11), (0, -6), (-5, -11)]
    for a in (0, 90, 180, 270):
        p.pg([(x - 26, y) for x, y in turn(arm, a)], 1.5)
    for dx, dy in ((0, -12), (12, 0), (0, 12), (-12, 0)):
        p.o(28 + dx, dy, 5.5)


DRAWINGS = {
    "pico8": pico8, "tic80": tic80, "wasm4": wasm4, "lowresnx": lowresnx, "lutro": lutro, "zmachine": zmachine,
    "ports": ports, "tools": tools, "emulators": emulators, "auto-allgames": auto_allgames,
    "auto-favorites": auto_favorites, "auto-lastplayed": auto_lastplayed, "completed": completed,
    "custom-collections": custom_collections, "now-playing": now_playing, "_default": default,
}
