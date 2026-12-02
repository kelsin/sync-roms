"""The special entries' character cards: a 156x328 menu card's art in a 336x480 Zelda card template (`esde-characters/`),
meeting the frame hard at the top and fading out at the sides and bottom above the divider and title."""
from PIL import Image, ImageChops, ImageDraw, ImageFilter

INNER = (16, 33, 140, 267)  # the art inside a menu card's cream border
PIC = (11, 11, 325, 362)  # where the art goes on the card, above the divider (y 370)
FEATHER = 14  # px the sides and bottom fade over
FRAME = ((11, 11, 324, 468), 15)  # the inside of the template's rounded frame: no art outside it


def mask(size):
    """An L mask of size: opaque along the top edge, feathered at the sides and bottom."""
    w, h = size
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rectangle((FEATHER, 0, w - 1 - FEATHER, h - 1 - FEATHER), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(FEATHER / 2))
    ImageDraw.Draw(m).rectangle((FEATHER, 0, w - 1 - FEATHER, FEATHER - 1), fill=255)  # the hard top edge
    return m


def card(template_path, art_path, top=0):
    """The template with the art of the menu card at art_path in PIC, RGBA 336x480.

    top is how many source pixels inside INNER the crop starts below the art's top (scaled like the art), so a
    character whose face sits low shows it above the bottom fade."""
    with Image.open(template_path) as tpl:
        img = tpl.convert("RGBA")
    with Image.open(art_path) as src:
        art = src.convert("RGB").crop(INNER)
    pw, ph = PIC[2] - PIC[0], PIC[3] - PIC[1]
    y = round(top * pw / art.width)
    art = art.resize((pw, round(art.height * pw / art.width)), Image.LANCZOS).crop((0, y, pw, y + ph))
    layer = Image.new("RGB", img.size)
    layer.paste(art, PIC[:2])
    full = Image.new("L", img.size, 0)
    full.paste(mask(art.size), PIC[:2])
    frame = Image.new("L", img.size, 0)
    ImageDraw.Draw(frame).rounded_rectangle(*FRAME, fill=255)
    img.paste(layer, (0, 0), ImageChops.darker(full, frame))
    return img
