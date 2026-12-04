import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402,F401  (imports isolate first)

from sync_roms.custom_themes import palettes  # noqa: E402
from sync_roms.custom_themes.pixel import frames, recipe, screensaver  # noqa: E402

SIZES = ((640, 480), (720, 480), (720, 720), (752, 560), (960, 720), (1024, 768), (1280, 720), (480, 800))


def board_rows(canvas):
    """The rows of the board: 9 from its top row."""
    top = round(0.76 * canvas.size[1]) // canvas.cell
    return top, range(top, top + 9)


class Screensaver(unittest.TestCase):
    def test_block_values(self):
        self.assertEqual(screensaver.block("screensaver/consoles-640x480.png"), {
            "bgImage": "screensaver/consoles-640x480.png", "bgColor": "#000000", "overlayOpacity": 0, "blur": 0,
            "screensaverTimeoutSec": 300,
            "widgets": [{"type": "clock", "x": 0.5, "y": 0.25, "fontSize": 120, "color": "#FFFFFF"},
                        {"type": "date", "x": 0.5, "y": 0.44, "fontSize": 24, "color": "#FFFFFF"},
                        {"type": "battery", "style": "segments", "x": 0.5, "y": 0.535, "fontSize": 24,
                         "color": "#FFFFFF"}]})

    def test_block_is_a_new_dict_each_time(self):
        a = screensaver.block("x.png")
        a["widgets"][0]["color"] = "#123456"
        self.assertEqual(screensaver.block("x.png")["widgets"][0]["color"], "#FFFFFF")

    def test_path(self):
        self.assertEqual(screensaver.path("controllers", (1280, 720)), "screensaver/controllers-1280x720.png")

    def test_art_scale(self):
        for size, want in (((640, 480), 3), ((1024, 768), 4), ((1280, 720), 4), ((480, 800), 2), ((720, 720), 3)):
            self.assertEqual(screensaver.art_scale(size), want, size)

    def test_config_size(self):
        self.assertEqual(screensaver.config_size("config.json"), (640, 480))
        self.assertEqual(screensaver.config_size("config_1280x720.json"), (1280, 720))

    def test_shelf_layout(self):
        shades = frames.shades(palettes.get("Gruvbox"))
        board_colors = {shades.hi, shades.bar, shades.dark}
        for kind in screensaver.KINDS.values():
            for size in SIZES:
                with self.subTest(kind=kind, size=size):
                    canvas = screensaver.shelf(size, kind, shades)
                    img = canvas.image()
                    self.assertEqual(img.size, size)
                    w, h = size
                    raw = img.convert("RGB").tobytes()
                    lit = [i // 3 // w for i in range(0, len(raw), 3) if raw[i:i + 3] != b"\0\0\0"]
                    self.assertTrue(lit)
                    self.assertGreaterEqual(min(lit), 0.58 * h)
                    top, rows = board_rows(canvas)
                    board = {xy: c for xy, c in canvas.cells.items() if xy[1] in rows}
                    self.assertTrue(board)
                    self.assertLessEqual(set(board.values()), board_colors)
                    self.assertEqual({y for _, y in board}, set(rows))
                    alone = frames.Canvas(canvas.size, canvas.cell, canvas.box)
                    alone.cells = dict(board)
                    alone.mirror()
                    self.assertEqual(alone.cells, board)
                    sprites = {xy for xy in canvas.cells if xy[1] < top}
                    self.assertEqual(max(y for _, y in sprites), top - 1)
                    runs, last = [], None  # the sprites' column runs, left to right
                    for x in sorted({x for x, _ in sprites}):
                        if last is None or x != last + 1:
                            runs.append([])
                        runs[-1].append(x)
                        last = x
                    self.assertEqual(len(runs), len(screensaver.SPRITES))
                    for run in runs:
                        self.assertEqual(max(y for x, y in sprites if x in run), top - 1)
                    inset = range(6, canvas.cols - 6)  # every board cell drawn: no sprite cell over one
                    self.assertEqual(set(board), {(x, y) for x in inset for y in rows})
                    brackets = {xy: c for xy, c in canvas.cells.items() if xy[1] >= top + 9}
                    self.assertEqual(len(brackets), 2 * sum(range(1, 15)))
                    self.assertEqual(set(brackets.values()), {shades.mid, shades.sh})

    def test_shelf_recipes_match_rgb(self):
        palette = palettes.get("Gruvbox")
        for kind in screensaver.KINDS.values():
            rgb = screensaver.shelf((640, 480), kind, frames.shades(palette))
            recipes = screensaver.shelf((640, 480), kind, recipe.shades())
            self.assertEqual({xy: recipe.resolve(c, palette) for xy, c in recipes.cells.items()}, rgb.cells)
            self.assertTrue(any(isinstance(c, recipe.Recipe) for c in recipes.cells.values()))


def load_tests(loader, tests, pattern):
    """Custom-theme building and art generation are tooling that Windows users don't need; they take minutes there."""
    return unittest.TestSuite() if sys.platform == "win32" else tests


if __name__ == "__main__":
    unittest.main()
