import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools")
arcade_sets = helpers.load_script(os.path.join(TOOLS, "arcade_sets.py"))

DAT = """<?xml version="1.0"?>
<datafile>
\t<game name="futaribl"><description>Mushihime-Sama Futari Black Label - Another Ver (World, 2009/11/27 INTERNATIONAL BL)</description><manufacturer>Cave (AMI license)</manufacturer></game>
\t<game name="sf2ebl"><description>Street Fighter II: The World Warrior (Japan bl)</description><manufacturer>bootleg</manufacturer></game>
\t<game name="pacmanbl"><description>Pac-Man (Galaxian hardware, set 1 bl)</description><manufacturer>Namco</manufacturer></game>
</datafile>
"""


class LoadDatTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".dat")
        with os.fdopen(fd, "w") as f:
            f.write(DAT)
        self.addCleanup(os.remove, self.path)

    def test_black_label_is_not_a_bootleg(self):
        self.assertTrue(arcade_sets.load_dat(self.path)["futaribl"]["real"])

    def test_lowercase_bl_in_parentheses_is_a_bootleg(self):
        games = arcade_sets.load_dat(self.path)
        self.assertFalse(games["sf2ebl"]["real"])
        self.assertFalse(games["pacmanbl"]["real"])


if __name__ == "__main__":
    unittest.main()
