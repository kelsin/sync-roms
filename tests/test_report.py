import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import report, ui  # noqa: E402


def run(fn):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        fn()
    return out.getvalue()


def one(title, body, **kw):
    def go():
        with report.step(title, **kw):
            body()
    return run(go)


class Report(unittest.TestCase):
    def setUp(self):
        report.start(False)

    def test_outside_step_is_silent(self):
        def go():
            report.changed()
            report.skipped("x")
            report.summary()
        self.assertEqual(run(go), "")

    def test_changed_line(self):
        out = one("WiFi", lambda: (report.changed(2), report.unchanged(3)))
        self.assertIn("▸ WiFi", out)
        self.assertIn("   ✅ changed 2 (3 already set)", out)

    def test_dry_run_would_change(self):
        report.start(True)
        self.assertIn("✅ would change 1", one("A", report.changed))

    def test_changed_without_count(self):
        out = one("A", lambda: report.changed(0))
        self.assertIn("   ✅ changed\n", out)

    def test_nothing_to_do(self):
        self.assertIn("· nothing to do", one("A", lambda: None))
        self.assertIn("· 4 already set", one("B", lambda: report.unchanged(4)))

    def test_skipped(self):
        out = one("A", lambda: report.skipped("ARMSX2 isn't installed"))
        self.assertIn("⏭  skipped: ARMSX2 isn't installed", out)

    def test_precedence(self):
        out = one("A", lambda: (report.skipped("a"), report.changed(), report.failed("b")))
        self.assertIn("❌ failed: b", out)

    def test_failed_list_growth(self):
        bad = []
        self.assertIn("❌ failed: failed", one("A", lambda: bad.append(1), failed=bad))
        bad = []
        self.assertIn("❌ failed: disk full", one("B", lambda: (ui.warn("disk full"), bad.append(1)), failed=bad))

    def test_check(self):
        self.assertIn("· nothing to do", one("A", lambda: report.check(0)))
        self.assertIn("❌ failed", one("B", lambda: report.check(2)))

    def test_exception_marks_failed_and_propagates(self):
        def go():
            with report.step("A"):
                raise RuntimeError("gone")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(RuntimeError):
                go()
            report.summary()
        self.assertIn("❌ failed: gone", out.getvalue())
        self.assertIn("Summary", out.getvalue())

    def test_exit_or_blank_exception_reason_falls_back(self):
        for exc, warning, reason in ((SystemExit(3), "disk full", "disk full"), (SystemExit(1), None, "failed"),
                                     (KeyboardInterrupt(), None, "failed")):
            def go():
                with report.step("A"):
                    if warning:
                        ui.warn(warning)
                    raise exc
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                with self.assertRaises(type(exc)):
                    go()
            self.assertIn(f"❌ failed: {reason}\n", out.getvalue())

    def test_clean_exit_is_not_a_failure(self):
        def go():
            with report.step("A"):
                report.skipped("stopped")
                raise SystemExit(0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit):
                go()
            report.summary()
        self.assertIn("   ⏭  skipped: stopped\n", out.getvalue())
        self.assertNotIn("failed", out.getvalue())

    def test_nested_step_records_into_inner_then_restores_outer(self):
        def go():
            with report.step("outer"):
                with report.step("inner"):
                    report.changed()
                report.skipped("x")
            report.summary()
        out = run(go)
        self.assertEqual(len(report._rows), 2)
        self.assertEqual(report._rows[1][3], "skipped")
        self.assertIn("skipped: x", out)

    def test_silent_warn_not_captured(self):
        def body():
            with ui.silent_thread():
                ui.warn("quiet")
            report.failed()
        self.assertIn("❌ failed: failed", one("A", body))

    def test_summary(self):
        def go():
            with report.step("one"):
                report.changed()
            with report.step("two"):
                report.failed("bad")
            with report.step("three"):
                report.unchanged()
            report.summary()
        out = run(go)
        tail = out.split("Summary")[1].splitlines()
        rows = [ln for ln in tail if ln.strip()]
        self.assertIn("two", rows[-2])
        self.assertEqual(rows[-1], "1 changed · 1 already set · 1 failed")

    def test_plain_markers(self):
        out = ui.plain(one("A", report.changed) + one("B", lambda: report.failed("x")))
        self.assertIn("ok changed", out)
        self.assertIn("failed: x", out)


if __name__ == "__main__":
    unittest.main()
