import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


class PlayDocsTest(unittest.TestCase):
    def test_wiki(self):
        text = read("wiki", "Playing-on-a-computer.md")
        self.assertNotIn("a changed file in storage unpacks it again", text)
        self.assertIn("`play reset`", text)
        self.assertIn("play dos check", text)
        self.assertIn("DREAMM is given `<game>/home`", text)
        self.assertIn("global preferences", text)
        for part in ("`R`", "`i`", "`e`", "📦", "💾", "local only"):
            self.assertIn(part, text)

    def test_spec(self):
        text = read("docs", "superpowers", "specs", "2026-12-02-play-command-design.md")
        for wrong in ("DOSBox-Staging.DOSBox-Staging", "MAMEDev.MAME", "unless the user names one"):
            self.assertNotIn(wrong, text)
        for right in ("DOSBoxStaging.DOSBoxStaging", "MAMEdev.MAME", "always blocked"):
            self.assertIn(right, text)

    def test_claude_md(self):
        text = read("CLAUDE.md")
        self.assertIn("play-probe.json", text)
        self.assertIn("play/mame-roms/", text)
        self.assertIn("scummvm_id", text)


if __name__ == "__main__":
    unittest.main()
