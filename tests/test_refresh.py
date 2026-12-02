import unittest
from unittest import mock

import helpers  # noqa: F401  (isolate first)
from sync_roms import commands


class RefreshTests(unittest.TestCase):
    def test_runs_steps_in_order(self):
        with mock.patch.object(commands, "run", return_value=0) as run:
            self.assertEqual(commands.refresh_cmd(None), 0)
        self.assertEqual([c.args[0] for c in run.call_args_list], list(commands.REFRESH_STEPS))

    def run_refresh(self, argv):
        with mock.patch.object(commands, "run", return_value=0) as run:
            args = commands.build_parser().parse_args(argv)
            self.assertEqual(args.fn(args), 0)
        return [c.args[0] for c in run.call_args_list]

    def test_normal_steps_exact(self):
        self.assertEqual(self.run_refresh(["refresh"]), [["cache", "update"], ["scrape", "--all"], ["collections", "retitle"], ["scrape", "art", "--for", "both"], ["site", "update"]])

    def test_full_steps_exact_and_ask_before_deleting(self):
        self.assertEqual(self.run_refresh(["refresh", "--full"]), [["storage", "clean"], ["cache", "update", "--full"], ["scrape", "--all"], ["scrape", "clean"], ["collections", "retitle"], ["scrape", "art", "--for", "both"], ["site", "update"]])

    def test_yes_goes_to_every_step_and_nothing_hard_codes_it(self):
        for argv, base in ((["refresh"], commands.REFRESH_STEPS), (["refresh", "--full"], commands.REFRESH_FULL_STEPS)):
            self.assertFalse(any("--yes" in s for s in base))
            self.assertEqual(self.run_refresh(argv + ["--yes"]), [s + ["--yes"] for s in base])

    def test_every_step_accepts_yes(self):
        for step in commands.REFRESH_FULL_STEPS:
            ap = commands.build_parser()
            ap.prog = f"sync-roms {step[0]}"
            args = ap.parse_args(commands.scrape_argv(step + ["--yes"]) if step[0] == "scrape" else step + ["--yes"])
            self.assertTrue(args.yes, step)

    def test_stops_at_first_failure(self):
        with mock.patch.object(commands, "run", side_effect=[0, 3, 0, 0]) as run:
            self.assertEqual(commands.refresh_cmd(None), 3)
        self.assertEqual(run.call_count, 2)


class CollectionsUpdateTests(unittest.TestCase):
    def update(self, argv, **kw):
        with mock.patch.object(commands, "run", **kw) as run:
            args = commands.build_parser().parse_args(argv)
            code = args.fn(args)
        return code, [c.args[0] for c in run.call_args_list]

    def test_runs_share_then_publish(self):
        self.assertEqual(self.update(["site", "update"], return_value=0),
                         (0, [["site", "share"], ["site", "publish"]]))

    def test_forwards_user(self):
        self.assertEqual(self.update(["site", "update", "--user", "sam"], return_value=0),
                         (0, [["site", "share"], ["site", "publish", "--user", "sam"]]))

    def test_stops_when_share_fails(self):
        self.assertEqual(self.update(["site", "update"], side_effect=[1, 0]), (1, [["site", "share"]]))


if __name__ == "__main__":
    unittest.main()
