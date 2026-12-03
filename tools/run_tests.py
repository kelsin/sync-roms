"""Runs the test suite in parallel processes: `uv run python tools/run_tests.py [-j N]`.

Slow modules are split into shards (`module@i/k`, one process each) and started first, then the modules that stay
one process each, then the rest, batched `BATCH` modules to a process. A process runs its units in one `unittest`
run, so `isolate` gives it one throwaway HOME (like the single-process `python -m unittest discover -s tests`); the
tests are the same ones. Output is shown only for failing processes, each as it finishes. A process running past
`--timeout` seconds is killed and reported as `TIMEOUT: <units>` with the last tests it started (a hang)."""
import argparse
import os
import re
import subprocess
import sys
import time
import unittest
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

TESTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests")
SHARDS = {"test_picker_session": 5, "test_custom_themes": 4, "test_theme_palettes": 3, "test_templates_equality": 3, "test_edit": 2}
SOLO = ["test_frames", "test_pixel_options", "test_cardedit", "test_s3", "test_flash", "test_imports", "test_scrape_run", "test_pages_site"]
BATCH = 6


def modules():
    return sorted(f[:-3] for f in os.listdir(TESTS) if f.startswith("test_") and f.endswith(".py"))


def plan(names):
    """The processes to start, each a list of units (`module` or `module@i/k`), in start order."""
    shards = [[f"{m}@{i}/{SHARDS[m]}"] for m in names if m in SHARDS for i in range(SHARDS[m])]
    solo = [[m] for m in names if m in SOLO]
    rest = [m for m in names if m not in SHARDS and m not in SOLO]
    return shards + solo + [rest[i:i + BATCH] for i in range(0, len(rest), BATCH)]


def flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test


def shard(tests, i, k):
    return tests[i::k]


def child(units):
    sys.path.insert(0, TESTS)
    tests = []
    for unit in units:
        name, _, part = unit.partition("@")
        found = list(flatten(unittest.defaultTestLoader.loadTestsFromName(name)))
        if part:
            i, k = map(int, part.split("/"))
            found = shard(found, i, k)
        tests += found
    return 0 if unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests)).wasSuccessful() else 1


def run(units, timeout):
    """(units, exit code, output, seconds, timed out). The child is verbose, so a killed one's output ends with the
    test it was in; a finished one's passing lines are dropped."""
    start = time.time()
    timed_out = False
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as out:
        # stdin is a closed pipe, not DEVNULL: Windows's NUL is a character device, so isatty() is true for it and
        # every "only on a terminal" prompt would run
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--child", *units],
                             stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT)
        p.stdin.close()
        try:
            p.wait(timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            if sys.platform == "win32":  # kill the process tree: a grandchild must not outlive it
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
            p.kill()
            p.wait()
        out.seek(0)
        lines = out.read().splitlines()
    if timed_out:
        text = "\n".join(lines[-15:])
    else:
        text = "\n".join(l for l in lines if not l.endswith(" ... ok"))
    return units, p.returncode if not timed_out else 1, text, time.time() - start, timed_out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--timeout", type=int, default=300, help="seconds a test process may run before it is killed")
    ap.add_argument("--child", nargs="+", help=argparse.SUPPRESS)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # a failing batch's output may hold emoji (cp1252 console)
    if args.child:
        return child(args.child)
    names = modules()
    procs = plan(names)
    failed = []
    count = 0
    start = time.time()
    with ThreadPoolExecutor(args.j) as pool:
        for future in as_completed([pool.submit(run, units, args.timeout) for units in procs]):
            units, code, output, took, timed_out = future.result()
            count += sum(int(n) for n in re.findall(r"^Ran (\d+) tests?", output, re.M))
            label = " ".join(units)
            if timed_out:
                failed.append(f"TIMEOUT: {label}")
                print(f"=== TIMEOUT: {label} (killed after {took:.0f}s); last output:\n{output}", flush=True)
            elif code:
                failed.append(label)
                print(f"=== {label} FAILED ({took:.1f}s)\n{output}", flush=True)
            else:
                print(f"ok {label} ({took:.1f}s)", flush=True)
    print(f"{count} tests in {len(names)} modules ({len(procs)} processes) in {time.time() - start:.1f}s; "
          + (f"failed: {', '.join(failed)}" if failed else "all passed"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
