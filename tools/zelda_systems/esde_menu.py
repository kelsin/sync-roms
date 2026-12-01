"""ES-DE's special top-menu entries: the automatic collections, the custom collections, Android and emulators."""
import math

from .common import arc, dpad, rounded


def _cart(dx, dy):
    """A cartridge lying flat, 84 by 40, its notched corner at the top right and its edge connector below, moved by
    dx, dy."""
    pts = [(-42, 0), (32, 0), (42, 10), (42, 40), (22, 40), (22, 46), (-22, 46), (-22, 40), (-42, 40)]
    return [(x + dx, y + dy) for x, y in pts]


def auto_allgames(p):  # All Games: a stack of cartridges lying flat
    for dx, dy in ((5, -40), (-5, -20)):  # the ones behind show their tops
        p.pg(_cart(dx, dy), 1.5, opaque=True)
    p.pg(_cart(0, 0), 1.5, opaque=True)
    p.rr(-32, 6, 22, 32, 2)  # label recess
    for x in range(-16, 17, 8):  # connector contacts
        p.l([(x, 40), (x, 46)], 0)


def auto_favorites(p):  # Favorites: a heart
    left = arc(-20, -14, 22, 22, 140, 336)
    right = arc(20, -14, 22, 22, 204, 400)
    p.path(rounded(left[:-1] + [(0, -22)] + right[1:-1] + [(0, 44)], 2.5), True)
    p.sparkle(-21, -16, 9)


def auto_lastplayed(p):  # Last Played: a clock
    p.o(0, 0, 46)
    p.o(0, 0, 39)
    for i in range(12):
        a = math.radians(i * 30)
        x, y = 30 * math.sin(a), -30 * math.cos(a)
        big = i % 3 == 0
        p.o(x, y, 3 if big else 2.2)
        p.o(x, y, 1.2 if big else 0.8)
    p.l([(0, -22), (0, 0), (14, 9)], 1.5)  # hands
    p.o(0, 0, 3.5, opaque=True)  # the hub over them


def custom_collections(p):  # Custom Collections: a shelf of upright cartridges
    # (x, width, height, notch, ridges) per cartridge, standing on the shelf at y 30
    carts = [(-48, 22, 56, False, True), (-21, 20, 48, True, False), (4, 22, 60, False, True),
             (31, 20, 46, True, False)]
    for x, w, h, notch, ridges in carts:
        top = 32 - h
        pts = ([(x, top), (x + w - 6, top), (x + w, top + 6)] if notch else [(x, top), (x + w, top)])
        p.pg(pts + [(x + w, 32), (x, 32)], 1.5)
        p.rr(x + 4, top + (12 if ridges else 10), x + w - 4, top + h * 0.62, 1.5)  # label recess
        if ridges:
            for gx in range(x + 5, x + w - 3, 6):  # grip ridges
                p.l([(gx, top + 3), (gx, top + 7)], 0)
    for s in (-1, 1):
        p.pg([(s * 42, 37), (s * 30, 37), (s * 42, 49)], 1)  # brackets
    p.rr(-54, 30, 54, 37, 1.5, opaque=True)  # the shelf, over the cartridges' feet


def androidapps(p):  # Android Apps: a grid of app tiles
    size, gap = 26, 9
    for row in range(3):
        for col in range(3):
            x0, y0 = -44.5 + col * (size + gap), -44.5 + row * (size + gap)
            cx, cy = x0 + size / 2, y0 + size / 2
            p.rr(x0, y0, x0 + size, y0 + size, 6)
            kind = (row * 3 + col) % 4
            if kind == 0:
                p.o(cx, cy, 6.5)
            elif kind == 1:
                p.pg([(cx - 4.5, cy - 7), (cx + 7, cy), (cx - 4.5, cy + 7)], 1.5)
            elif kind == 2:
                p.rr(cx - 6, cy - 6, cx + 6, cy + 6, 1.5, rot=45)
            else:
                dpad(p, cx, cy, 7, 2.6)


def androidgames(p):  # Android Games: a phone held sideways, a D-pad and buttons on its screen
    p.rr(-54, -29, 54, 29, 9)
    p.rr(-40, -23, 46, 23, 3)  # screen
    p.o(-47, 0, 2.2)  # camera
    p.o(-47, 0, 0.8)
    dpad(p, -22, 2, 11, 4.2, 1.2)
    for dx, dy in ((0, -9), (9, 0), (0, 9), (-9, 0)):  # face buttons
        p.o(27 + dx, 2 + dy, 4.2)


def emulators(p):  # Emulators: a chip with a small gamepad on it
    for i in range(5):
        t = -24 + i * 12
        p.rr(t - 2.5, -46, t + 2.5, -34)  # pins, under the body's edge
        p.rr(t - 2.5, 34, t + 2.5, 46)
        p.rr(-46, t - 2.5, -34, t + 2.5)
        p.rr(34, t - 2.5, 46, t + 2.5)
    p.rr(-37, -37, 37, 37, 4, opaque=True)
    p.o(-28, -28, 2.2)  # pin 1 mark
    p.o(-28, -28, 0.8)
    p.rr(-29, -15, 29, 15, 14.5)  # the gamepad
    dpad(p, -15, 0, 7, 2.6, 1)
    p.o(12, 4, 3.6)
    p.o(20, -4, 3.6)


DRAWINGS = {
    "auto-allgames": auto_allgames, "auto-favorites": auto_favorites, "auto-lastplayed": auto_lastplayed,
    "custom-collections": custom_collections, "androidapps": androidapps, "androidgames": androidgames,
    "emulators": emulators,
}
