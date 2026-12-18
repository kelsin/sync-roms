import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402,F401
from sync_roms import store  # noqa: E402


class CardRaFlagTest(unittest.TestCase):
    def test_ra_enabled_default_on(self):
        self.assertTrue(store.ra_enabled({}))
        self.assertFalse(store.ra_enabled({"retroachievements": False}))

    def test_proxy_enabled_needs_retroachievements(self):
        self.assertTrue(store.proxy_enabled({}))
        self.assertFalse(store.proxy_enabled({"retroachievements": False}))
        self.assertFalse(store.proxy_enabled({"raofflineproxy": False}))


if __name__ == "__main__":
    unittest.main()
