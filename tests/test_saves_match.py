import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import inventory, rom_ids, saves_match, serials  # noqa: E402
from sync_roms.saves_emulators import Found  # noqa: E402

WIPEOUT = "Wipeout Pulse (USA) (En,Fr,De,Es,It)"


class Match(unittest.TestCase):
    def setUp(self):
        saves_match.reset()
        self.addCleanup(saves_match.reset)

    def run_name(self, found, files=None, index=None, lookup=None, missing=False):
        files = files or {}
        index = index or {}
        with mock.patch.object(inventory, "files", side_effect=lambda p: files.get(p, {})), \
                mock.patch.object(rom_ids, "index", side_effect=lambda s: index.get(s, {})), \
                mock.patch.object(serials, "lookup", side_effect=lookup or (lambda *a: None)), \
                mock.patch.object(serials, "missing", return_value=missing):
            return saves_match.name(found)

    def test_stem_match(self):
        found = Found("ppsspp", ("psp",), stem="Game (USA)")
        self.assertEqual(self.run_name(found, files={"psp/": {"psp/Game (USA).iso": 1}}),
                         ("psp", "Game (USA)", "psp/Game (USA).iso"))

    def test_serial_match_psx(self):
        ff7 = "Final Fantasy VII (USA) (Disc 1)"
        found = Found("duckstation", ("psx",), ("SCUS94163",))
        files = {"psx/": {f"psx/{ff7}.chd": 1}}
        with mock.patch.object(inventory, "files", side_effect=lambda p: files.get(p, {})), \
                mock.patch.object(rom_ids, "index", return_value={}), \
                mock.patch.object(serials, "lookup", return_value=ff7), \
                mock.patch.object(serials, "missing", return_value=False):
            self.assertEqual(saves_match.name(found), ("psx", ff7, f"psx/{ff7}.chd"))

    def test_header_id_match_gc_four_chars(self):
        found = Found("dolphin", ("gc",), ids=("GFZE",))
        got = self.run_name(found, files={"gc/": {"gc/F-Zero GX.iso": 1}}, index={"gc": {"GFZE01": ["gc/F-Zero GX.iso"]}})
        self.assertEqual(got, ("gc", "F-Zero GX", "gc/F-Zero GX.iso"))

    def test_azahar_picks_n3ds(self):
        found = Found("azahar", ("3ds", "n3ds"), ids=("000400000008F800",))
        got = self.run_name(found, files={"n3ds/": {"n3ds/Game.cia": 1}},
                            index={"n3ds": {"000400000008F800": ["n3ds/Game.cia"]}})
        self.assertEqual(got, ("n3ds", "Game", "n3ds/Game.cia"))

    def test_serial_match_joins_save_and_state(self):
        save = Found("ppsspp", ("psp",), ids=("UCES00465",))
        state = Found("ppsspp", ("psp",), ids=("UCUS98712",))
        files = {"psp/": {f"psp/{WIPEOUT}.iso": 1}}
        with mock.patch.object(inventory, "files", side_effect=lambda p: files.get(p, {})), \
                mock.patch.object(rom_ids, "index", return_value={}), \
                mock.patch.object(serials, "lookup", return_value=WIPEOUT) as look, \
                mock.patch.object(serials, "missing", return_value=False):
            named = [saves_match.name(save), saves_match.name(state)]
        self.assertEqual(named, [("psp", WIPEOUT, f"psp/{WIPEOUT}.iso")] * 2)
        self.assertEqual(look.call_args.args[2], {WIPEOUT})

    def test_title_fallback(self):
        found = Found("ppsspp", ("psp",), ids=("NOPE1",), title="Some Game")
        self.assertEqual(self.run_name(found), ("psp", "Some Game", None))

    def test_title_matches_a_rom_title(self):
        found = Found("ppsspp", ("psp",), ids=("UCES00465",), title="WipEout® Pulse")
        files = {"psp/": {f"psp/{WIPEOUT}.chd": 1, "psp/Wipeout Pure (USA).chd": 1}}
        self.assertEqual(self.run_name(found, files=files), ("psp", WIPEOUT, f"psp/{WIPEOUT}.chd"))

    def test_title_match_prefers_usa(self):
        found = Found("ppsspp", ("psp",), ids=("X",), title="WIPEOUT  PULSE™")
        files = {"psp/": {"psp/Wipeout Pulse (Europe).chd": 1, f"psp/{WIPEOUT}.chd": 1,
                          "psp/Wipeout Pulse (Japan).chd": 1}}
        self.assertEqual(self.run_name(found, files=files)[1], WIPEOUT)

    def test_title_matches_before_its_tags(self):
        oot = "Legend of Zelda, The - Ocarina of Time (USA) (Rev 2)"
        found = Found("m64plus", ("n64",), ids=("57A9719AD547C516342E1A15D5C28C3D",),
                      title="Legend of Zelda, The - Ocarina of Time (U) (V1.2) [!]")
        files = {"n64/": {f"n64/{oot}.zip": 1, "n64/Legend of Zelda, The - Majora's Mask (USA).zip": 1}}
        self.assertEqual(self.run_name(found, files=files), ("n64", oot, f"n64/{oot}.zip"))

    def test_title_matches_before_a_bracket_tag(self):
        files = {"n64/": {"n64/Super Mario 64 (USA).zip": 1}}
        for title in ("Super Mario 64 [!]", "Super Mario 64 [o1]"):
            found = Found("m64plus", ("n64",), ids=("0" * 32,), title=title)
            self.assertEqual(self.run_name(found, files=files),
                             ("n64", "Super Mario 64 (USA)", "n64/Super Mario 64 (USA).zip"), title)

    def test_discs_named_after_their_playlist(self):
        ff7 = "Final Fantasy VII (USA)"
        files = {"psx/": {f"psx/{ff7}.m3u": 1, f"psx/{ff7} (Disc 1).chd": 1, f"psx/{ff7} (Disc 2).chd": 1,
                          "psx/Vagrant Story (USA).chd": 1}}
        serial_list = {"SCUS94163": f"{ff7} (Disc 1)", "SCUS94164": f"{ff7} (Disc 2)",
                       "SLUS01040": "Vagrant Story (USA)"}

        def lookup(system, serial, stems):
            stem = serial_list.get(serial)
            return stem if stem in stems else None
        founds = [Found("duckstation", ("psx",), (), ff7, ff7),
                  Found("duckstation", ("psx",), ("SCUS94163",)),
                  Found("duckstation", ("psx",), ("SCUS94164",)),
                  Found("duckstation", ("psx",), (), f"{ff7} (Disc 2) [!]")]
        for found in founds:
            self.assertEqual(self.run_name(found, files=files, lookup=lookup), ("psx", ff7, f"psx/{ff7}.m3u"), found)
        self.assertEqual(self.run_name(Found("duckstation", ("psx",), ("SLUS01040",)), files=files, lookup=lookup),
                         ("psx", "Vagrant Story (USA)", "psx/Vagrant Story (USA).chd"))

    def test_title_normalised(self):
        self.assertEqual(saves_match.normal_title("WipEout® Pulse"), "wipeout pulse")
        self.assertEqual(saves_match.normal_title("Ｆ-ＺＥＲＯ:  GX™"), "fzero gx")

    def test_serial_list_hint_once_per_run(self):
        found = Found("ppsspp", ("psp",), ids=("UCES00465",), title="WipEout® Pulse")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.run_name(found, missing=True)
            self.run_name(found, missing=True)
        self.assertEqual(out.getvalue().count("run `sync-roms saves serials`"), 1)
        saves_match.reset()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.run_name(found, missing=False)
            self.run_name(Found("dolphin", ("gc",), ids=("GFZE",)), missing=True)  # not a serial system
        self.assertEqual(out.getvalue(), "")

    def test_serial_list_hint_names_every_missing_system(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.run_name(Found("ppsspp", ("psp",), ids=("UCES00465",)), missing=True)
            self.run_name(Found("armsx2", ("ps2",), ids=("SCUS97258",)), missing=True)
            self.run_name(Found("armsx2", ("ps2",), ids=("SCUS97259",)), missing=True)
        text = out.getvalue()
        self.assertEqual(text.count("run `sync-roms saves serials`"), 2)
        self.assertIn("No psp serial list", text)
        self.assertIn("No ps2 serial list", text)

    def test_listing_error_warned_once_per_system(self):
        found = Found("watermelonds", ("nds",), stem="Puyo")
        with mock.patch.object(inventory, "files", side_effect=OSError("share gone")), \
                mock.patch.object(saves_match.ui, "warn") as warn:
            self.assertEqual(saves_match.name(found), ("nds", "Puyo", None))
            self.assertEqual(saves_match.name(found), ("nds", "Puyo", None))
        warn.assert_called_once()
        self.assertIn("nds/", warn.call_args[0][0])
        self.assertIn("share gone", warn.call_args[0][0])

    def test_id_fallback(self):
        found = Found("ppsspp", ("psp",), ids=("NOPE1",))
        self.assertEqual(self.run_name(found), ("psp", "NOPE1", None))

    def test_stem_without_rom_keeps_its_stem(self):
        found = Found("watermelonds", ("nds",), stem="Homebrew")  # WatermelonDS: no ids, no title
        self.assertEqual(self.run_name(found), ("nds", "Homebrew", None))

    def test_lists_loaded_once(self):
        found = Found("ppsspp", ("psp",), ids=("A1", "B2"))
        with mock.patch.object(inventory, "files", return_value={}) as files, \
                mock.patch.object(rom_ids, "index", return_value={}) as index, \
                mock.patch.object(serials, "lookup", return_value=None), \
                mock.patch.object(serials, "missing", return_value=False):
            saves_match.name(found)
            saves_match.name(found)
        self.assertEqual(files.call_count, 1)
        self.assertEqual(index.call_count, 1)


if __name__ == "__main__":
    unittest.main()
