"""Spot ScreenScraper's empty miximage template: a transparent picture, or a black frame with nothing in it."""
import io

from PIL import Image, ImageChops

OPAQUE = 128
BRIGHT = 80
BLACK = 8
BLACK_SHARE = 0.9
MAX_SIDE = 256


def is_blank(data: bytes) -> bool:
    """True when the picture has no visible pixel, or is (nearly) all black with nothing bright in it."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            img = opened.convert("RGBA")
        if max(img.size) > MAX_SIDE:
            scale = MAX_SIDE / max(img.size)
            img = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))),
                             Image.NEAREST)
        r, g, b, alpha = img.split()
        mask = alpha.point(lambda v: 255 if v > OPAQUE else 0)
        visible = mask.histogram()[255]
        if not visible:
            return True
        # The brightest channel of each pixel: the pixel is dark when even that is low.
        top = ImageChops.lighter(ImageChops.lighter(r, g), b)
        hist = top.histogram(mask)
        if sum(hist[BRIGHT + 1:]):
            return False
        return sum(hist[:BLACK + 1]) >= BLACK_SHARE * visible
    except Exception:
        return False
