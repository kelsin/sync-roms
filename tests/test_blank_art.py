import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401

from PIL import Image, ImageDraw  # noqa: E402

from sync_roms import blank_art  # noqa: E402


def encode(img, fmt="PNG"):
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


class IsBlankTests(unittest.TestCase):
    def test_empty_template_is_blank(self):
        img = Image.new("RGBA", (745, 745), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rectangle([4, 71, 4 + 736, 71 + 420], fill=(40, 40, 40, 255))
        d.rectangle([6, 73, 4 + 734, 71 + 418], fill=(0, 0, 0, 255))
        d.line([(10, 80), (700, 80)], fill=(63, 63, 63, 255))
        self.assertTrue(blank_art.is_blank(encode(img)))

    def test_fully_transparent_is_blank(self):
        self.assertTrue(blank_art.is_blank(encode(Image.new("RGBA", (64, 64), (0, 0, 0, 0)))))

    def test_dark_cover_with_highlights_is_not_blank(self):
        img = Image.new("RGB", (300, 400), (10, 10, 10))
        ImageDraw.Draw(img).rectangle([50, 50, 69, 69], fill=(200, 180, 40))
        self.assertFalse(blank_art.is_blank(encode(img)))

    def test_black_screen_with_text_is_not_blank(self):
        img = Image.new("RGB", (320, 240), (0, 0, 0))
        ImageDraw.Draw(img).rectangle([20, 20, 119, 27], fill=(255, 255, 255))
        self.assertFalse(blank_art.is_blank(encode(img)))

    def test_dim_gray_cover_is_not_blank(self):
        self.assertFalse(blank_art.is_blank(encode(Image.new("RGB", (100, 100), (50, 50, 50)))))

    def test_unreadable_is_not_blank(self):
        png = encode(Image.new("RGB", (50, 50), (0, 0, 0)))
        for data in (b"not an image", b"", png[:40]):
            self.assertFalse(blank_art.is_blank(data))

    def test_jpeg_black_is_blank(self):
        self.assertTrue(blank_art.is_blank(encode(Image.new("RGB", (100, 100), (0, 0, 0)), "JPEG")))

    def test_thin_bright_line_is_not_blank(self):
        img = Image.new("RGB", (745, 745), (0, 0, 0))
        ImageDraw.Draw(img).line([(0, 300), (744, 300)], fill=(255, 255, 255))
        self.assertFalse(blank_art.is_blank(encode(img)))

    def test_bright_pixels_under_transparency_ignored(self):
        img = Image.new("RGBA", (64, 64), (255, 255, 255, 0))
        ImageDraw.Draw(img).rectangle([10, 10, 19, 19], fill=(0, 0, 0, 255))
        self.assertTrue(blank_art.is_blank(encode(img)))


if __name__ == "__main__":
    unittest.main()
