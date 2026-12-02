import unittest

import helpers  # noqa: F401  (isolates HOME before sync_roms loads)
from sync_roms import external


class ToolTable(unittest.TestCase):
    def test_every_brew_tool_can_be_found_by_name(self):
        for tool in external.TOOL_FORMULAE:
            self.assertIn(tool, external.TOOL_NAMES)

    def test_aria2_is_installed_by_brew(self):
        self.assertEqual(external.TOOL_FORMULAE["aria2c"], "aria2")
        self.assertEqual(external.TOOL_NAMES["aria2c"], ("aria2c",))
