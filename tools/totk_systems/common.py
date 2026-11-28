"""Shapes several system drawings share. Drawings are in units of about -50..50, y down; see gen_theme_art.Pen."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gen_theme_art import arc, mirror, rounded, spline, star, turn  # noqa: E402,F401


def dpad(p, cx, cy, arm=6.5, half=2.6, r=1):
    """A plus-shaped D-pad centred at cx, cy: arms reach arm from the centre, each 2 * half wide."""
    a, h = arm, half
    pts = [(-h, -a), (h, -a), (h, -h), (a, -h), (a, h), (h, h), (h, a), (-h, a), (-h, h), (-a, h), (-a, -h), (-h, -h)]
    p.pg([(cx + x, cy + y) for x, y in pts], r)


def pill(p, cx, cy, w, h, rot=0):
    """A small capsule button (Start, Select), w by h, turned by rot degrees."""
    p.rr(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, min(w, h) / 2 - 0.1, rot=rot)


def grille(p, x0, y0, x1, y1, n, slant=0):
    """n parallel speaker slots spread from x0 to x1, from y0 down to y1, leaning right by slant."""
    for i in range(n):
        x = x0 + (x1 - x0) * i / max(1, n - 1)
        p.l([(x, y0), (x + slant, y1)])
