import helpers  # noqa: F401  (isolate first)
import contextlib
import io
import os
import unittest
import zipfile
from unittest import mock

from PIL import Image

from sync_roms import inventory, scrape_art, scrape_state, ui, upload, usersettings

ba = helpers.load_script(os.path.join(os.path.dirname(__file__), "..", "tools", "blank_art.py"))

DOS_XML = """<?xml version="1.0"?><LaunchBox>
<Game><Title>Game</Title><ApplicationPath>eXo\\eXoDOS\\!dos\\game\\Game (1990).bat</ApplicationPath></Game>
</LaunchBox>"""


def png(color, size=(64, 48)):
    out = io.BytesIO()
    Image.new("RGBA", size, color).save(out, "PNG")
    return out.getvalue()


BLANK = png((0, 0, 0, 0))
REAL = png((200, 120, 40, 255))


class Tool(helpers.StorageDir):
    def setUp(self):
        super().setUp()
        inventory.reset()
        self.addCleanup(inventory.reset)
        scrape_state.reset()
        self.addCleanup(scrape_state.reset)
        self.enterContext(mock.patch.object(usersettings, "apply_settings"))
        for rom in ("A", "B", "C", "D"):
            self.put(f"gba/{rom}.gba", b"rom")
        for rom in ("A", "B", "C"):
            self.put(f"scrapes/gba/miximages/{rom}.png", BLANK)
        self.put("scrapes/gba/miximages/D.png", REAL)
        self.put("scrapes/gba/onion/A.png", REAL)
        self.put("scrapes/gba/onion/D.png", REAL)
        self.put("dos/Game (1990).zip", b"zip")
        self.put("scrapes/dos/metadata.json", b'{"Game (1990).zip": {"name": "Game"}}')
        path = self.put("os/exo/eXoDOS v6/Content/XODOSMetadata.zip", b"")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xml/all/MS-DOS.xml", DOS_XML)
            z.writestr("Images/MS-DOS/Box - Front/Game-01.png", REAL)

    def exists(self, key):
        return os.path.exists(os.path.join(self.root, key))

    def tree(self):
        found = {}
        for top, _, names in os.walk(self.root):
            for name in names:
                path = os.path.join(top, name)
                with open(path, "rb") as f:
                    found[os.path.relpath(path, self.root)] = f.read()
        return found

    def cmd(self, *argv, confirm=True):
        """(exit code, stdout) of main(argv); a SystemExit's code stands for the return value."""
        inventory.reset()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(ui, "confirm", return_value=confirm) as asked, \
                mock.patch.object(ui, "has_terminal", return_value=True), \
                mock.patch.object(scrape_art, "art_command", return_value=0) as art:
            try:
                code = ba.main(list(argv))
            except SystemExit as e:
                code = e.code
        self.asked, self.art = asked, art
        return code, out.getvalue()

    def test_find_blanks_lists_only_shared_blank_pictures(self):
        self.assertEqual(ba.find_blanks(["gba"]), {"gba": ["scrapes/gba/miximages/A.png", "scrapes/gba/miximages/B.png",
                                                           "scrapes/gba/miximages/C.png"]})

    def test_exo_covers_counts_the_cover_to_fill(self):
        self.assertEqual(ba.exo_covers(["dos", "gba"]), {"dos": 1})

    def test_plan_lists_blanks_and_writes_nothing(self):
        before = self.tree()
        code, out = self.cmd("plan")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), before)
        self.assertIn("miximages: 3", out)
        self.assertIn("A.png", out)
        self.assertIn("onion: 1", out)
        self.assertIn("dos/: 1 eXo cover(s) to fill", out)
        self.asked.assert_not_called()
        self.art.assert_not_called()

    def test_dry_run_is_plan(self):
        before = self.tree()
        code, _ = self.cmd("apply", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(self.tree(), before)
        self.asked.assert_not_called()

    def test_apply_asks_and_does_nothing_on_no(self):
        before = self.tree()
        code, _ = self.cmd("apply", confirm=False)
        self.assertEqual(code, 0)
        self.asked.assert_called_once()
        self.assertEqual(self.tree(), before)

    def test_apply_without_a_terminal_needs_yes(self):
        before = self.tree()
        with mock.patch.object(ui, "has_terminal", return_value=False):
            inventory.reset()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as raised:
                ba.main(["apply"])
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(self.tree(), before)

    def test_apply_deletes_blanks_and_their_art_and_marks_nomedia(self):
        code, out = self.cmd("apply")
        self.assertEqual(code, 0, out)
        for rom in ("A", "B", "C"):
            self.assertFalse(self.exists(f"scrapes/gba/miximages/{rom}.png"))
        self.assertFalse(self.exists("scrapes/gba/onion/A.png"))
        self.assertTrue(self.exists("scrapes/gba/miximages/D.png"))
        self.assertTrue(self.exists("scrapes/gba/onion/D.png"))
        scrape_state.reset()
        nomedia = scrape_state.nomedia()
        for rom in ("A", "B", "C"):
            self.assertEqual(nomedia.get(f"gba/{rom}.gba"), ["miximages"])
        self.assertNotIn("gba/D.gba", nomedia)
        self.assertEqual(sorted(c.args[0].system for c in self.art.call_args_list), ["dos", "gba"])
        self.assertEqual(self.art.call_args.args[0].target, "both")

    def test_apply_saves_its_changes_to_the_storage_cache(self):
        with contextlib.redirect_stdout(io.StringIO()):
            inventory.update(full=True)
        code, out = self.cmd("apply")
        self.assertEqual(code, 0, out)
        inventory.reset()
        files = inventory.current().files
        self.assertNotIn("scrapes/gba/miximages/A.png", files)
        self.assertNotIn("scrapes/gba/onion/A.png", files)
        self.assertIn("scrapes/dos/covers/Game (1990).png", files)

    def test_apply_keeps_types_already_marked(self):
        scrape_state.mark_nomedia("gba", "A.gba", ["videos"])
        scrape_state.flush()
        scrape_state.reset()
        code, out = self.cmd("apply")
        self.assertEqual(code, 0, out)
        scrape_state.reset()
        self.assertEqual(scrape_state.nomedia()["gba/A.gba"], ["miximages", "videos"])

    def test_apply_keeps_art_made_from_a_real_cover(self):
        self.put("gba/E.gba", b"rom")
        self.put("scrapes/gba/covers/E.png", REAL)
        self.put("scrapes/gba/miximages/E.png", BLANK)
        self.put("scrapes/gba/onion/E.png", REAL)
        code, out = self.cmd("apply")
        self.assertEqual(code, 0, out)
        self.assertFalse(self.exists("scrapes/gba/miximages/E.png"))
        self.assertTrue(self.exists("scrapes/gba/covers/E.png"))
        self.assertTrue(self.exists("scrapes/gba/onion/E.png"))
        self.assertFalse(self.exists("scrapes/gba/onion/A.png"))

    def test_apply_keeps_art_of_a_blank_title_screen(self):
        self.put("gba/F.gba", b"rom")
        self.put("scrapes/gba/titlescreens/F.png", BLANK)
        self.put("scrapes/gba/onion/F.png", REAL)
        code, out = self.cmd("plan")
        self.assertIn("titlescreens: 1", out)
        self.assertIn("onion: 1", out)  # A's only
        code, out = self.cmd("apply")
        self.assertEqual(code, 0, out)
        self.assertFalse(self.exists("scrapes/gba/titlescreens/F.png"))
        self.assertTrue(self.exists("scrapes/gba/onion/F.png"))
        scrape_state.reset()
        self.assertEqual(scrape_state.nomedia()["gba/F.gba"], ["titlescreens"])

    def test_apply_rechecks_bytes_before_delete(self):
        real = ba.find_blanks

        def more(systems):
            found = real(systems)
            found.setdefault("gba", []).append("scrapes/gba/miximages/D.png")
            return found
        with mock.patch.object(ba, "find_blanks", more):
            code, out = self.cmd("apply")
        self.assertEqual(code, 0, out)
        self.assertTrue(self.exists("scrapes/gba/miximages/D.png"))
        self.assertTrue(self.exists("scrapes/gba/onion/D.png"))
        self.assertFalse(self.exists("scrapes/gba/miximages/A.png"))
        scrape_state.reset()
        self.assertNotIn("gba/D.gba", scrape_state.nomedia())

    def test_apply_fills_exo_covers(self):
        code, out = self.cmd("apply", "dos")
        self.assertEqual(code, 0, out)
        with open(os.path.join(self.root, "scrapes/dos/covers/Game (1990).png"), "rb") as f:
            self.assertEqual(f.read(), REAL)
        self.assertEqual(self.read_json("scrapes/dos/metadata.json"), {"Game (1990).zip": {"name": "Game"}})
        self.assertTrue(self.exists("scrapes/gba/miximages/A.png"))  # only the named systems
        self.assertEqual(self.asked.call_args.args[0], "Fill the eXo covers in storage?")

    def test_apply_gives_no_entry_or_cover_to_a_zip_with_no_entry(self):
        self.put("dos/New (1991).zip", b"zip")
        path = os.path.join(self.root, "os/exo/eXoDOS v6/Content/XODOSMetadata.zip")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xml/all/MS-DOS.xml", DOS_XML.replace(
                "</LaunchBox>", "<Game><Title>New</Title><ApplicationPath>x\\New (1991).bat</ApplicationPath></Game>"
                                "</LaunchBox>"))
            z.writestr("Images/MS-DOS/Box - Front/Game-01.png", REAL)
            z.writestr("Images/MS-DOS/Box - Front/New-01.png", REAL)
        code, out = self.cmd("apply", "dos")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.read_json("scrapes/dos/metadata.json"), {"Game (1990).zip": {"name": "Game"}})
        self.assertFalse(self.exists("scrapes/dos/covers/New (1991).png"))
        self.assertTrue(self.exists("scrapes/dos/covers/Game (1990).png"))

    def test_apply_fails_when_a_cover_did_not_upload(self):
        with mock.patch.object(upload, "run_uploads", return_value=1):
            code, out = self.cmd("apply", "dos")
        self.assertEqual(code, 1, out)
        self.assertFalse(self.exists("scrapes/dos/covers/Game (1990).png"))

    def test_question_leaves_out_the_fill_with_none_to_do(self):
        code, out = self.cmd("apply", "gba")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.asked.call_args.args[0], "Delete 3 blank picture(s) and 1 box art file(s) in storage?")

    def test_nothing_to_do(self):
        for rom in ("A", "B", "C"):
            os.remove(os.path.join(self.root, f"scrapes/gba/miximages/{rom}.png"))
        os.remove(os.path.join(self.root, "os/exo/eXoDOS v6/Content/XODOSMetadata.zip"))
        code, out = self.cmd("apply")
        self.assertEqual(code, 0)
        self.assertIn("Nothing to do", out)
        self.asked.assert_not_called()


if __name__ == "__main__":
    unittest.main()
