import json
import os
import unittest

import helpers  # noqa: F401  (imports isolate first)
from sync_roms import scummvm_pick

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "exoscummvm")


def fixture_text(name):
    with open(os.path.join(FIX, name), "rb") as f:
        return f.read().decode("latin-1")


def folders(stem):
    """The real zip's folders as pick_version takes them: path -> file names."""
    with open(os.path.join(FIX, "folders.json"), encoding="utf-8") as f:
        entries = json.load(f)[stem]
    return {path: ({"menu.txt"} if menu else {"a"} if files else set()) for path, menu, files in entries}


class PickVersion(unittest.TestCase):
    def test_atlantis_picks_dos_cd(self):
        self.assertEqual(scummvm_pick.pick_version(folders("Indiana Jones and the Fate of Atlantis (Multi-Platform)")),
                         "Indiana Jones and the Fate of Atlantis (DOS CD)")

    def test_steel_sky_prefers_the_plain_dos_cd(self):
        self.assertEqual(scummvm_pick.pick_version(folders("Beneath a Steel Sky (Multi-Platform)")),
                         "Beneath a Steel Sky (DOS CD)")

    def test_single_folder_is_picked(self):
        self.assertEqual(scummvm_pick.pick_version(folders(".i.f (Macintosh)")), ".i.f (Macintosh)")

    def test_menu_folder_is_followed(self):
        got = scummvm_pick.pick_version(folders("Operation Stealth (Multi-Platform)"))
        self.assertIn("/", got)
        self.assertTrue(got.endswith("(DOS VGA)"), got)

    def test_nothing_to_pick(self):
        self.assertIsNone(scummvm_pick.pick_version({"G (DOS)": set(), "G (DOS)/Data": set()}))
        self.assertIsNone(scummvm_pick.pick_version({}))

    def test_files_only_in_sub_folders_still_count(self):
        self.assertEqual(scummvm_pick.pick_version({"G (CD DOS)": set(), "G (CD DOS)/ACT1": set(),
                                                    "G (CD DOS)/ACT1/X": {"a.smk"}}), "G (CD DOS)")

    def test_sub_folders_of_a_game_folder_are_not_versions(self):
        self.assertEqual(scummvm_pick.pick_version({"G (Amiga)": {"a"}, "G (Amiga)/Data": {"b"}}), "G (Amiga)")

    def test_other_languages_never_picked(self):
        self.assertEqual(scummvm_pick.pick_version({"G (DOS)": {"a.dat"}, "Other Languages": {"x"}}), "G (DOS)")
        self.assertIsNone(scummvm_pick.pick_version({"Other Languages": {"x"}}))

    def test_foreign_language_ranks_last(self):
        self.assertEqual(scummvm_pick.pick_version({"G (German DOS CD)": {"a"}, "G (Amiga)": {"a"}}), "G (Amiga)")

    def test_order(self):
        f = {f"G ({lab})": {"a"} for lab in ("Amiga", "Macintosh", "Windows", "DOS Floppy", "DOS EGA", "DOS VGA",
                                              "Windows CD", "DOS CD")}
        self.assertEqual(scummvm_pick.pick_version(f), "G (DOS CD)")
        del f["G (DOS CD)"], f["G (Windows CD)"]
        self.assertEqual(scummvm_pick.pick_version(f), "G (DOS VGA)")

    def test_unlisted_label_ranks_after_listed_by_name(self):
        self.assertEqual(scummvm_pick.pick_version({"G (C64)": {"a"}, "G (BBC)": {"a"}, "G (Atari ST)": {"a"}}),
                         "G (Atari ST)")
        self.assertEqual(scummvm_pick.pick_version({"G (C64)": {"a"}, "G (BBC)": {"a"}}), "G (BBC)")


class Index(unittest.TestCase):
    def test_parse_index(self):
        idx = scummvm_pick.parse_index("A (X);scumm:a;scummvm.exe\r\n\r\nshort;line\nB;sky:b;2.9.0\\scummvm.exe\n")
        self.assertEqual(idx, [("A (X)", "scumm:a"), ("B", "sky:b")])

    def test_exo_id_prefers_folder_then_stem(self):
        idx = scummvm_pick.parse_index(fixture_text("scummvm.txt"))
        self.assertEqual(scummvm_pick.exo_id(idx, "Indiana Jones and the Fate of Atlantis (Mac CD)",
                                             "Indiana Jones and the Fate of Atlantis (Multi-Platform)"), "scumm:atlantis")
        self.assertEqual(scummvm_pick.exo_id(idx, "Beneath a Steel Sky (DOS CD)",
                                             "Beneath a Steel Sky (Multi-Platform)"), "sky:sky")
        self.assertIsNone(scummvm_pick.exo_id(idx, "Nope", "Nope"))


class Entries(unittest.TestCase):
    def test_version_entries_skip_side_files(self):
        names = ["G/V/a.dat", "G/V/sound.txt", "G/V/sub/b.dat", "G/W/c.dat", "G/V/"]
        self.assertEqual(scummvm_pick.version_entries(names, "V"), ["G/V/a.dat", "G/V/sub/b.dat"])

    def test_version_entries_of_a_menu_sub_folder(self):
        names = ["G/M/menu.txt", "G/M/S/a.dat", "G/M/S/Platform.txt", "G/M/T/b.dat"]
        self.assertEqual(scummvm_pick.version_entries(names, "M/S"), ["G/M/S/a.dat"])


if __name__ == "__main__":
    unittest.main()
