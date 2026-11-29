"""What the app drawings share: the shapes of gen_zelda_icons.py. A drawing is draw(a) with a an Art, in units of about
-40..40 around the centre, y down (drawn at half size on the 70x70 card: 1 unit = 0.5 px); a.out(...) is the bright
outline, a.det(...) the dim details, a.dot(x, y, r) a solid dot."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gen_zelda_icons import Art, arc, circ, dpad, ell, line, rot, rpoly, rr, star, sym  # noqa: E402,F401
