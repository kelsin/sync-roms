"""The Pixel theme's screensaver: PyUI's clock, date and battery over a wall shelf in the palette's bar colour, five of
the variant's sprites standing on it, drawn on the sprites' own art-pixel grid at each screen size."""
import re

from . import build, frames  # build imports this module back: build.systems is read at call time
from .sprite import render

SPRITES = ("fc", "sfc", "md", "n64", "ps")
KINDS = {"consoles": "CONSOLES", "controllers": "CONTROLLERS"}  # variant id: build kind
TIMEOUT = 300  # seconds idle before the screensaver shows

INSET = 6  # board cells kept clear at each screen edge
BOARD = ("hi", "hi", "hi", "bar", "bar", "bar", "bar", "bar", "dark")  # the board's rows, top first
BRACKET = 14  # a bracket's height and its width at the top, in cells


def path(variant, size):
    return f"screensaver/{variant}-{size[0]}x{size[1]}.png"


def art_scale(size):
    """Screen pixels per art pixel: 3 at 640x480, more on larger screens, at least 2."""
    w, h = size
    return max(2, int(3 * min(w / 640, h / 480)))


def config_size(file_name):
    """The screen size a top-level config is for: config.json is 640x480, config_<W>x<H>.json is WxH."""
    m = re.fullmatch(r"config_(\d+)x(\d+)\.json", file_name)
    return (int(m[1]), int(m[2])) if m else (640, 480)


def block(bg_image):
    """The config's screensaver value; the widget colours are placeholders that recolor.recolor_config sets."""
    return {"bgImage": bg_image, "bgColor": "#000000", "overlayOpacity": 0, "blur": 0, "screensaverTimeoutSec": TIMEOUT,
            "widgets": [{"type": "clock", "x": 0.5, "y": 0.25, "fontSize": 120, "color": "#FFFFFF"},
                        {"type": "date", "x": 0.5, "y": 0.44, "fontSize": 24, "color": "#FFFFFF"},
                        {"type": "battery", "style": "segments", "x": 0.5, "y": 0.535, "fontSize": 24,
                         "color": "#FFFFFF"}]}


def _cropped(img):
    return img.crop(img.getchannel("A").getbbox())


def shelf(size, kind, shades):
    """The shelf picture at `size` for the build kind (CONSOLES or CONTROLLERS): black, the board and its two brackets
    in `shades`' colours (rgb, or recipes from recipe.shades()), the sprites in their own fixed colours."""
    w, h = size
    canvas = frames.Canvas(size, art_scale(size), (0, 0, w, h), background=(0, 0, 0))
    cols = canvas.cols
    top = round(0.76 * h) // canvas.cell
    for i, role in enumerate(BOARD):
        canvas.rect(INSET, top + i, cols - 2 * INSET, 1, getattr(shades, role))
    under = top + len(BOARD)
    for edge in (cols // 4 - 2, 3 * cols // 4 - 2):  # the wall edge, the triangle narrowing 1:1 down
        for i in range(BRACKET):
            canvas.rect(edge, under + i, BRACKET - i, 1, shades.mid)
            canvas.px(edge, under + i, shades.sh)
    drawn = build.systems(kind)
    for i, icon in enumerate(SPRITES):
        img = _cropped(render(drawn[icon](), 1, "sel"))
        left = round(cols * (i + 1) / (len(SPRITES) + 1) - img.width / 2)
        y0 = top - img.height  # its bottom row on the row above the board
        for y in range(img.height):
            for x in range(img.width):
                r, g, b, a = img.getpixel((x, y))
                if a:
                    canvas.px(left + x, y0 + y, (r, g, b))
    return canvas
