"""Pictures for the theme's icons that are no console: a media player, search, a game and two CD add-ons."""
from .common import mirror


def ffplay(p):  # FFplay: a monitor playing a video
    p.rr(-46, -36, 46, 22, 4)
    p.rr(-39, -29, 39, 15, 2)  # screen
    p.pg([(-9, -19), (-9, 5), (13, -7)], 3)  # play triangle
    p.l([(-6, 22), (-6, 34)])
    p.l([(6, 22), (6, 34)])  # neck
    p.rr(-22, 34, 22, 43, 3)  # foot


def search(p):  # a magnifying glass
    p.rr(6, 19, 46, 29, 4, rot=45)  # handle, behind the lens
    p.o(-8, -10, 28, opaque=True)
    p.o(-8, -10, 21)  # inner rim
    p.l([(-20, -22), (-14, -28)], 0)  # glint


def wolf3d(p):  # a wolf's head, front view: tall ears, fur spikes on the cheeks, a long muzzle
    half = [(0, -22), (8, -24), (15, -48), (27, -26), (34, -12), (46, -4), (37, 6), (48, 20), (32, 24), (15, 28),
            (8, 42), (0, 44)]
    p.pg(half + mirror(half[::-1])[1:-1], 2)
    for s in (1, -1):
        p.pg([(s * 15, -31), (s * 17, -40), (s * 23, -29)], 1.5)  # inner ear
        p.l([(s * 22, -13), (s * 10, -6)], 1.5)  # eye
    p.fill([(-6, 35), (6, 35), (0, 42)])  # nose


def _disc(p, cx, cy):
    p.o(cx, cy, 32)
    p.o(cx, cy, 10)
    p.o(cx, cy, 3.2)
    p.l([(cx - 25, cy - 11), (cx - 18, cy - 20)], 0)  # shine


def msu1(p):  # a CD with one music note beside it
    _disc(p, -10, -12)
    p.o(24, 34, 6, 4.5, rot=-20)
    p.l([(29.5, 33), (29.5, 6)], 0)
    p.c([(29.5, 6), (35, 12), (38, 19)])


def msumd(p):  # a CD with two beamed notes beside it
    _disc(p, -10, -12)
    p.o(12, 36, 6, 4.5, rot=-20)
    p.o(36, 32, 6, 4.5, rot=-20)
    p.l([(17.5, 35), (17.5, 10)], 0)
    p.l([(41.5, 31), (41.5, 6)], 0)
    p.pg([(17.5, 10), (41.5, 6), (41.5, 13), (17.5, 17)], 0.8)  # beam


DRAWINGS = {"ffplay": ffplay, "search": search, "wolf3d": wolf3d, "msu1": msu1, "msumd": msumd}
