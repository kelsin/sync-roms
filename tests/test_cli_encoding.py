import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401

from sync_roms import cli  # noqa: E402


def stream():
    return io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict", newline="\n")  # "\n" never becomes CRLF


class TolerateEncoding(unittest.TestCase):
    def test_windows_redirected_output_prints_emoji_as_question_marks(self):
        out, err = stream(), stream()
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            cli.tolerate_encoding()
            print("\U0001f4e1 ok")
            print("\U0001f4e1", file=sys.stderr)
        self.assertEqual(out.encoding, "cp1252")
        out.flush()
        self.assertEqual(out.buffer.getvalue(), b"? ok\n")

    def test_other_platforms_are_left_strict(self):
        out = stream()
        with mock.patch.object(sys, "platform", "linux"), mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", stream()):
            cli.tolerate_encoding()
            with self.assertRaises(UnicodeEncodeError):
                print("\U0001f4e1")


if __name__ == "__main__":
    unittest.main()
