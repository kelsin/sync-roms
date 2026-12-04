import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402,F401  (imports isolate first)
from PIL import Image  # noqa: E402
from test_custom_themes import make_base  # noqa: E402

from sync_roms import commands, custom_themes, ui, usersettings  # noqa: E402
from sync_roms.custom_themes import palettes  # noqa: E402
from sync_roms.custom_themes.pixel import recolor  # noqa: E402
from sync_roms.custom_themes.pixel.build import build_theme  # noqa: E402

GRAY = (80, 73, 69)
NAMES = ["Gruvbox", "Arcade", "Candy", "Mint", "Game Boy", "Pocket",
         "GBA Indigo", "GBA Glacier", "GBA Fuchsia", "GBA Flame", "GBA Cobalt", "GBA Platinum", "Virtual Boy", "Famicom", "NES", "SNES", "Genesis",
         "Dreamcast", "GameCube", "PlayStation", "Neo Geo", "PICO-8", "Commodore", "Amber CRT", "Green CRT", "Nord", "Dracula",
         "Solarized", "Synthwave", "Sunset", "Ocean", "Sakura", "Forest", "Grape",
         "Jigglypuff", "Pikachu", "Snorlax", "Bulbasaur", "Charmander", "Squirtle", "Eevee", "Monochrome"]


def full_config():
    text = {"font": "nunwen.ttf", "size": 25, "color": "#EBDBB2"}
    return {
        "name": "Spruce", "author": "tenlevels", "description": "x", "unrelated": {"color": "#123456"},
        "batteryPercentage": dict(text), "title": dict(text), "hint": dict(text, contextbuttons=True),
        "currentpage": dict(text), "total": dict(text, color="#D65D0E"),
        "grid": {"font": "nunwen.ttf", "grid1x4": 25, "grid3x4": 18, "color": "#7C6F64", "selectedcolor": "#FBF1C7"},
        "list": {"font": "nunwen.ttf", "size": 24, "color": "#FBF1C7", "selectedcolor": "#FBF1C7"},
        "screensaver": {"bgColor": "#282828", "widgets": [
            {"type": "clock", "fontSize": 82, "color": "#FFFFFF", "font": "nunwen.ttf"},
            {"type": "date", "fontSize": 24, "color": "#EBDBB2"},
            {"type": "battery", "fontSize": 20, "color": "#88CC88"}]},
    }


def rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def bar_png(path):
    """The base gray bar with one red pixel at (0, 0) and a half-transparent gray one at (1, 0)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGBA", (8, 4), GRAY + (255,))
    img.putpixel((0, 0), (200, 10, 10, 255))
    img.putpixel((1, 0), GRAY + (128,))
    img.save(path)


def pixels(path):
    with Image.open(path) as im:
        return im.convert("RGBA").load()


def palette_base(path):
    make_base(path)
    with open(os.path.join(path, "config.json"), "w") as f:
        json.dump(full_config(), f)
    with open(os.path.join(path, "config_720x480.json"), "w") as f:
        json.dump(full_config(), f)
    bar_png(os.path.join(path, "skin", "div-line-h.png"))  # a frame file not redrawn: only recolored
    bar_png(os.path.join(path, "skin_720x480", "div-line-h.png"))


class Palettes(unittest.TestCase):
    def test_palettes_data(self):
        self.assertEqual(len(palettes.PALETTES), 42)
        self.assertEqual(palettes.names(), NAMES)
        self.assertEqual(list(palettes.PALETTES), NAMES)
        for name, p in palettes.PALETTES.items():
            self.assertEqual(p.name, name)
            for value in (p.text, p.list, p.selected, p.accent, p.dim, p.bar):
                self.assertRegex(value, r"^#[0-9A-F]{6}$", name)
        self.assertEqual(palettes.get("Candy").accent, "#FF7FB8")
        self.assertEqual(palettes.get("Gruvbox").bar, "#504945")
        with self.assertRaises(KeyError):
            palettes.get("Nope")

class Recolor(unittest.TestCase):
    def test_recolor_config(self):
        p = palettes.get("Arcade")
        cfg = full_config()
        recolor.recolor_config(cfg, p)
        for key in ("batteryPercentage", "title", "hint", "currentpage"):
            self.assertEqual(cfg[key]["color"], p.text, key)
        self.assertEqual(cfg["total"]["color"], p.accent)
        self.assertEqual((cfg["grid"]["color"], cfg["grid"]["selectedcolor"]), (p.dim, p.accent))
        self.assertEqual((cfg["list"]["color"], cfg["list"]["selectedcolor"]), (p.list, p.selected))
        widgets = {w["type"]: w["color"] for w in cfg["screensaver"]["widgets"]}
        self.assertEqual(widgets, {"clock": p.selected, "date": p.text, "battery": p.accent})
        expected = full_config()
        for section in (cfg, expected):  # everything but the recolored values stays as it was
            for key in ("batteryPercentage", "title", "hint", "currentpage", "total"):
                section[key].pop("color")
            for key in ("grid", "list"):
                section[key].pop("color")
                section[key].pop("selectedcolor")
            for w in section["screensaver"]["widgets"]:
                w.pop("color")
        self.assertEqual(cfg, expected)

    def test_recolor_config_missing_sections(self):
        cfg = {"name": "x", "title": {"size": 3}, "screensaver": {"widgets": [{"type": "other", "color": "#000000"}]}}
        recolor.recolor_config(cfg, palettes.get("Arcade"))
        self.assertEqual(cfg["screensaver"]["widgets"][0]["color"], "#000000")
        self.assertEqual(cfg["title"]["color"], palettes.get("Arcade").text)
        recolor.recolor_config({}, palettes.get("Arcade"))

    def test_recolor_bar(self):
        with tempfile.TemporaryDirectory() as tmp:
            for folder in ("skin", "skin_720x480", "icons"):
                bar_png(os.path.join(tmp, folder, "bg-list-l.png"))
            with open(os.path.join(tmp, "icons", "bg-list-l.png"), "rb") as f:
                untouched = f.read()
            p = palettes.get("Famicom")
            recolor.recolor_bar(tmp, p)
            for folder in ("skin", "skin_720x480"):
                px = pixels(os.path.join(tmp, folder, "bg-list-l.png"))
                self.assertEqual(px[0, 0], (200, 10, 10, 255))
                self.assertEqual(px[1, 0], rgb(p.bar) + (128,))
                self.assertEqual(px[5, 2], rgb(p.bar) + (255,))
            with open(os.path.join(tmp, "icons", "bg-list-l.png"), "rb") as f:
                self.assertEqual(f.read(), untouched)


class Build(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(usersettings, "apply_settings"))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        palette_base(os.path.join(self.root, "os", "spruceos", "themes", "SPRUCE"))

    def theme(self, palette, kind="CONSOLES", name="T"):
        base = os.path.join(self.root, "os", "spruceos", "themes", "SPRUCE")
        return build_theme(base, os.path.join(self.tmp.name, "out"), name, kind, palettes.get(palette))

    def test_build_two_palettes(self):
        configs, icons = [], []
        for name in ("Gruvbox", "Candy"):
            folder = self.theme(name, name=f"T - {name}")
            with open(os.path.join(folder, "config.json")) as f:
                config = json.load(f)
            self.assertEqual(config["name"], f"T - {name}")
            configs.append(config["title"]["color"])
            with open(os.path.join(folder, "config_720x480.json")) as f:
                self.assertEqual(json.load(f)["list"]["selectedcolor"], palettes.get(name).selected)
            with open(os.path.join(folder, "icons", "sel", "gba.png"), "rb") as f:
                icons.append(f.read())
            self.assertEqual(pixels(os.path.join(folder, "skin_720x480", "div-line-h.png"))[5, 2],
                             rgb(palettes.get(name).bar) + (255,))
        self.assertNotEqual(configs[0], configs[1])
        self.assertEqual(icons[0], icons[1])

    def test_build_uses_the_pixel_font(self):
        base = os.path.join(self.root, "os", "spruceos", "themes", "SPRUCE")
        with open(os.path.join(base, "nunwen.ttf"), "wb") as f:
            f.write(b"font")
        folder = self.theme("Gruvbox")
        font = "fusion-pixel-12px-proportional-ja.ttf"
        self.assertTrue(os.path.isfile(os.path.join(folder, font)))
        self.assertTrue(os.path.isfile(os.path.join(folder, "FONT-LICENSE.txt")))
        self.assertFalse(os.path.exists(os.path.join(folder, "nunwen.ttf")))
        with open(os.path.join(folder, "CREDITS.txt")) as f:
            self.assertIn("Fusion Pixel", f.read())

        def fonts(node):
            if isinstance(node, dict):
                yield from ([node] if "font" in node else [])
                for child in node.values():
                    yield from fonts(child)
            elif isinstance(node, list):
                for child in node:
                    yield from fonts(child)

        for file in ("config.json", "config_720x480.json"):
            with open(os.path.join(folder, file)) as f:
                config = json.load(f)
            found = list(fonts(config))
            self.assertEqual(len(found), 7, file)  # the base's screensaver (its clock font) is replaced, with no font
            self.assertEqual({entry["font"] for entry in found}, {font}, file)
            sizes = [v for entry in found for k, v in entry.items() if k in ("size", "grid1x4", "grid3x4")]
            self.assertEqual(len(sizes), 8, file)
            self.assertLessEqual(set(sizes), {12, 24}, file)
            self.assertEqual((config["batteryPercentage"]["size"], config["title"]["size"], config["grid"]["grid1x4"],
                              config["grid"]["grid3x4"]), (24, 24, 24, 12), file)  # 25 and 18, rounded down

    def test_unknown_style_raises_keyerror(self):
        with self.assertRaises(KeyError):
            custom_themes.build(["Nope"], os.path.join(self.tmp.name, "out"))


def hexrgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


class PaletteSheet(helpers.StorageDir):
    def test_render_panel_size_and_colors(self):
        from sync_roms.custom_themes import palette_sheet
        from sync_roms.custom_themes.pixel import preview
        p = palettes.get("Gruvbox")
        img = palette_sheet.render_panel(p)
        self.assertEqual((img.size, img.mode), ((320, 240), "RGB"))
        half = lambda pt: (pt[0] // 2, pt[1] // 2)
        self.assertEqual(img.getpixel(half(preview.LAYOUT["row_bar"])), hexrgb(p.bar))
        self.assertEqual([img.getpixel(half(pt)) for pt in preview.LAYOUT["swatches"]],
                         [hexrgb(c) for c in (p.text, p.list, p.selected, p.accent, p.dim, p.bar)])

    def test_render_sheet_size(self):
        from sync_roms.custom_themes import palette_sheet
        img = palette_sheet.render_sheet(palettes.PALETTES.values())
        self.assertEqual(len(palettes.PALETTES), 42)
        self.assertEqual(img.size, (5 * 320 + 6 * 8, 9 * 240 + 10 * 8))
        self.assertEqual(img.getpixel((0, 0)), (28, 28, 28))

    def test_write_sheet_creates_png(self):
        from sync_roms.custom_themes import palette_sheet
        path = os.path.join(self.tmp.name, "a", "b", "palettes.png")
        self.assertEqual(palette_sheet.write_sheet(path), path)
        with Image.open(path) as img:
            self.assertEqual(img.format, "PNG")

    def test_font_path_is_the_bundled_font(self):
        from sync_roms.custom_themes import palette_sheet
        self.assertTrue(os.path.isfile(palette_sheet.font_path()))
        self.assertEqual(os.path.basename(palette_sheet.font_path()), "fusion-pixel-12px-proportional-ja.ttf")

    def test_palettes_command_opens_viewer(self):
        from sync_roms.custom_themes import palette_sheet
        path = os.path.join(self.data, "cache", "themes", "palettes.png")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("webbrowser.open", return_value=True) as opened:
            self.assertEqual(commands.run(["themes", "palettes"]), 0)
        self.assertIn(path, out.getvalue())
        self.assertTrue(os.path.isfile(path))
        opened.assert_called_once()
        with self.assertRaises(SystemExit) as raised, mock.patch("sys.stderr") as err, \
                contextlib.redirect_stdout(io.StringIO()), mock.patch("webbrowser.open", return_value=False):
            commands.run(["themes", "palettes"])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("open the file above yourself", "".join(c.args[0] for c in err.write.call_args_list))


class PaletteSheetErrors(helpers.StorageDir):
    def test_write_sheet_is_atomic(self):
        from sync_roms.custom_themes import palette_sheet
        folder = os.path.join(self.tmp.name, "sheet")
        os.makedirs(folder)
        path = os.path.join(folder, "palettes.png")
        with open(path, "wb") as f:
            f.write(b"old")

        def half_written(image, fp, *args, **kwargs):
            with open(fp, "wb") as f:
                f.write(b"partial")
            raise OSError("disk full")
        with mock.patch.object(Image.Image, "save", half_written), self.assertRaises(OSError):
            palette_sheet.write_sheet(path)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"old")
        self.assertEqual(os.listdir(folder), ["palettes.png"])

    def test_palettes_command_write_error_exits_1(self):
        from sync_roms.custom_themes import palette_sheet
        with self.assertRaises(SystemExit) as raised, mock.patch("sys.stderr") as err, \
                contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(palette_sheet, "write_sheet", side_effect=OSError(28, "No space left on device")), \
                mock.patch("webbrowser.open") as opened:
            commands.run(["themes", "palettes"])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("No space left on device", "".join(c.args[0] for c in err.write.call_args_list))
        opened.assert_not_called()


class Picker(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        from sync_roms.custom_themes import palette_picker
        self.pp = palette_picker

    def test_swatches(self):
        p = palettes.get("Famicom")
        parts = self.pp.swatches(p)
        colors = [p.text, p.list, p.selected, p.accent, p.dim, p.bar]
        self.assertEqual(len(parts), 6)
        for (text, style), color in zip(parts, colors):
            self.assertEqual(text, "  ")
            self.assertEqual(style, f"{color} on {color}")

    def test_pick_one_passes_rows_and_returns_the_name(self):
        calls = []

        def fake(title, labels, **kw):
            calls.append((title, labels, kw))
            return 2
        pals = {n: palettes.get(n) for n in ("Gruvbox", "Nord", "Candy")}
        with mock.patch.object(self.pp.picker, "filter_list", side_effect=fake):
            got = self.pp.pick_one("Palette", ["Gruvbox", "Nord", "Candy"], pals, "Nord")
        self.assertEqual(got, "Candy")
        title, labels, kw = calls[0]
        self.assertEqual((title, labels, kw["cursor"]), ("Palette", ["Gruvbox", "Nord", "Candy"], 1))
        self.assertEqual(kw["extras"], [self.pp.swatches(pals[n]) for n in labels])
        self.assertTrue(kw["hint"])
        path = kw["preview"](0)
        self.assertEqual(path, os.path.join(self.data, "cache", "themes", "palette-previews", "Gruvbox.png"))
        with Image.open(path) as img:
            self.assertEqual((img.format, img.size), ("PNG", (320, 240)))


def visible_backgrounds(app, row):
    """The colors a terminal shows behind each blank run of a list row: reverse swaps foreground and background."""
    lines = app.screen_stack[0].query_one("_ListLines")
    strip = lines.render_lines(lines.region.at_offset((0, 0)))[row]
    shown = []
    for s in strip:
        if s.text.strip() or not s.style:
            continue
        color = s.style.color if s.style.reverse else s.style.bgcolor
        shown.append(color.name if color else None)
    return shown


class SwatchRendering(unittest.TestCase):
    """The swatch is visible on a plain row and on the highlighted one (which the list draws reversed)."""

    def shown(self, style):
        rows = {}

        async def script(pilot):
            await pilot.pause()
            rows["cur"], rows["other"] = visible_backgrounds(pilot.app, 0), visible_backgrounds(pilot.app, 1)
            await pilot.press("escape")
        with mock.patch.object(ui, "has_terminal", return_value=True):
            helpers.pilot_list(script, "t", ["a", "b"], multi=True, esc_asks=False,
                               extras=[[("  ", style)], [("  ", style)]])
        return rows

    def test_background_only_is_lost_on_the_highlighted_row(self):
        rows = self.shown("on #ff0000")
        self.assertIn("#ff0000", rows["other"])
        self.assertNotIn("#ff0000", rows["cur"])

    def test_swatch_style_shows_on_both_rows(self):
        from sync_roms.custom_themes import palette_picker
        style = palette_picker.swatches(palettes.Palette("x", *["#FF0000"] * 6))[0][1]
        rows = self.shown(style)
        self.assertIn("#ff0000", rows["other"])
        self.assertIn("#ff0000", rows["cur"])


def load_tests(loader, tests, pattern):
    """Custom-theme building and art generation are tooling that Windows users don't need; they take minutes there."""
    return unittest.TestSuite() if sys.platform == "win32" else tests


if __name__ == "__main__":
    unittest.main()
