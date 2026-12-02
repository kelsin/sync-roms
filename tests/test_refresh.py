import unittest
from unittest import mock

import helpers  # noqa: F401  (isolate first)
from sync_roms import commands


class RefreshTests(unittest.TestCase):
    def test_runs_steps_in_order(self):
        with mock.patch.object(commands, "run", return_value=0) as run:
            self.assertEqual(commands.refresh_cmd(None), 0)
        self.assertEqual([c.args[0] for c in run.call_args_list], list(commands.REFRESH_STEPS))

    def test_cleans_litter_before_the_cache_walk(self):
        self.assertEqual(list(commands.REFRESH_STEPS)[:2], [["storage", "clean", "--yes"], ["cache", "update"]])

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
