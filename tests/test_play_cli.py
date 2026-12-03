import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from unittest import mock  # noqa: E402
from sync_roms import cli, commands, play  # noqa: E402


class ParseWords(unittest.TestCase):
    def test_splits_action_system_and_query(self):
        self.assertEqual(play.parse_words([]), (None, None, None))
        self.assertEqual(play.parse_words(["check"]), ("check", None, None))
        self.assertEqual(play.parse_words(["dos", "1", "ton"]), (None, "dos", "1 ton"))
        self.assertEqual(play.parse_words(["reset", "dos", "x"]), ("reset", "dos", "x"))
        self.assertEqual(play.parse_words(["mario", "dos"]), (None, None, "mario dos"))
        self.assertEqual(play.parse_words(["dos"]), (None, "dos", None))


class PlayParser(unittest.TestCase):
    def test_parses_and_calls_play_command(self):
        a = commands.build_parser().parse_args(["play", "dos", "1 ton", "--yes"])
        with mock.patch("sync_roms.play.play_command", return_value=0) as m:
            self.assertEqual(a.fn(a), 0)
        got = m.call_args[0][0]
        self.assertEqual((got.action, got.system, got.query, got.yes), (None, "dos", "1 ton", True))
        for words in (["play"], ["play", "check"], ["play", "reset", "dos", "x"]):
            self.assertTrue(callable(commands.build_parser().parse_args(words).fn))

    def test_dry_run_refused(self):
        a = commands.build_parser().parse_args(["play", "-n", "dos", "doom"])
        with mock.patch("sync_roms.play.play_command") as m:
            self.assertEqual(a.fn(a), 2)
        m.assert_not_called()

    def test_topic_text(self):
        text = cli.TOPICS["play"]
        self.assertIn("0 unpacked games match", text)
        self.assertIn("--yes only affects reset", text)
        self.assertNotIn("lists the unpacked games", text)

    def test_registered(self):
        self.assertIn("play", commands.COMMANDS)
        self.assertIn("play", cli.SUBCOMMANDS)
        self.assertIn("play", cli.TOPICS)
        self.assertEqual(commands.second_words()["play"], ["check", "reset"])


if __name__ == "__main__":
    unittest.main()
