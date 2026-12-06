import helpers  # noqa: F401  (isolate first)
import os
import unittest
from unittest import mock

from sync_roms import inventory, psp_addons

LISTING = {
    "os/psp/": 0,
    "os/psp/Idolmaster SP, The/GAME/NPXP00100/a.edat": 3,
    "os/psp/God Eater Burst/GAME/NPJH50352/b.sprx": 4,
    "os/psp/Queen's Gate - Spiral Chaos/TEXTURES/ULJS00377/c.png": 5,
    "os/psp/Queen's Gate - Spiral Chaos/.DS_Store": 1,
    "os/psp/Queen's Gate - Spiral Chaos/TEXTURES/._c.png": 1,
    "os/psp/God Eater Burst/__MACOSX/GAME/x": 1,
}
A = ("os/psp/Idolmaster SP, The/GAME/NPXP00100/a.edat", os.path.join("/card", "PSP", "GAME", "NPXP00100", "a.edat"), 3)
B = ("os/psp/God Eater Burst/GAME/NPJH50352/b.sprx", os.path.join("/card", "PSP", "GAME", "NPJH50352", "b.sprx"), 4)


class Jobs(unittest.TestCase):
    def setUp(self):
        self.files = mock.Mock(side_effect=lambda prefix, sizes=True: {k: v for k, v in LISTING.items() if k.startswith(prefix)})
        self.enterContext(mock.patch.object(inventory, "files", self.files))

    def test_exact_title_matches(self):
        self.assertEqual(psp_addons.jobs(["psp/God Eater Burst (Japan) [T-En by Yamato Nagasaki v4].chd"], "/card"), [B])

    def test_subtitle_matches_the_folder(self):
        self.assertEqual(psp_addons.jobs(["psp/Idolmaster SP, The - Missing Moon (Japan, Asia) [T-En by TLWiki v0.41] [i].chd"], "/card"), [A])

    def test_shared_prefix_does_not_match(self):
        self.assertEqual(psp_addons.jobs(["psp/Queen's Blade - Spiral Chaos (Japan).chd", "psp/God Eater 2 (Japan).chd"], "/card"), [])

    def test_several_roms_of_a_folder_give_each_file_once(self):
        keys = [f"psp/Idolmaster SP, The - {s} (Japan).chd" for s in ("Missing Moon", "Perfect Sun", "Wandering Star")]
        self.assertEqual(psp_addons.jobs(keys, "/card"), [A])

    def test_subfolder_rom_matches_by_file_name(self):
        self.assertEqual(psp_addons.jobs(["psp/Sub/God Eater Burst (Japan).chd"], "/card"), [B])

    def test_overlapping_folders_give_each_card_path_once(self):
        listing = {"os/psp/Foo/GAME/X/a.bin": 1, "os/psp/Foo - Bar/GAME/X/a.bin": 2}
        self.files.side_effect = lambda prefix, sizes=True: dict(listing)
        self.assertEqual(psp_addons.jobs(["psp/Foo - Bar (Japan).chd"], "/card"),
                         [("os/psp/Foo - Bar/GAME/X/a.bin", os.path.join("/card", "PSP", "GAME", "X", "a.bin"), 2)])

    def test_litter_is_skipped(self):
        keys = ["psp/Queen's Gate - Spiral Chaos (Japan) [T-En by leecherboy v1.3.2].chd", "psp/God Eater Burst (Japan).chd"]
        self.assertEqual([k for k, _, _ in psp_addons.jobs(keys, "/card")],
                         ["os/psp/God Eater Burst/GAME/NPJH50352/b.sprx", "os/psp/Queen's Gate - Spiral Chaos/TEXTURES/ULJS00377/c.png"])

    def test_non_psp_keys_list_nothing(self):
        self.assertEqual(psp_addons.jobs(["gba/God Eater Burst (Japan).gba"], "/card"), [])
        self.files.assert_not_called()

    def test_listing_error_warns_and_returns_nothing(self):
        with mock.patch.object(inventory, "files", side_effect=OSError("share gone")), mock.patch("sync_roms.ui.warn") as warn:
            self.assertEqual(psp_addons.jobs(["psp/God Eater Burst (Japan).chd"], "/card"), [])
        warn.assert_called()


if __name__ == "__main__":
    unittest.main()
