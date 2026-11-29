"""The Zelda app drawings: every batch module holds DRAWINGS, {lowercase app name: draw(a)}."""
from . import batch_a, batch_b, batch_c

DRAWINGS = {}
for _module in (batch_a, batch_b, batch_c):
    for _name, _draw in _module.DRAWINGS.items():
        if _name in DRAWINGS:
            raise ValueError(f"{_name} is drawn twice")
        DRAWINGS[_name] = _draw
