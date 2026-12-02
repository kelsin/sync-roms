import contextlib
import io
import shutil
import subprocess
import unittest
from unittest import mock

import helpers
from sync_roms import spruce_syncthing, syncthing_login, usersettings

HASH = "$2y$10$" + "a1B2c3D4e5F6g7H8i9J0k." + "L" * 31


def completed(stdout=f"kelsin:{HASH}\n", code=0):
    return subprocess.CompletedProcess(["htpasswd"], code, stdout=stdout, stderr="")


class Login(helpers.DataDir):
    def run_login(self, user="kelsin", passwords=("secret", "secret"), run=None, tty=True):
        out, err = io.StringIO(), io.StringIO()
        run = run or mock.Mock(return_value=completed())
        with mock.patch("builtins.input", return_value=user), \
                mock.patch("getpass.getpass", side_effect=list(passwords)), \
                mock.patch("subprocess.run", run), \
                mock.patch("sys.stdin.isatty", return_value=tty), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = syncthing_login.run()
            except SystemExit as e:
                code = e.code
        return code, out.getvalue() + err.getvalue(), run

    def test_saves_the_hash_and_keeps_other_settings(self):
        usersettings.save_settings({"bucket": "b"})
        code, out, run = self.run_login()
        self.assertEqual(code, 0)
        self.assertEqual(usersettings.load_settings(), {"bucket": "b", "syncthing_gui": {"user": "kelsin", "password_hash": HASH}})
        self.assertIn("Saved the syncthing_gui login for kelsin.", out)
        for secret in ("secret", HASH):
            self.assertNotIn(secret, out)

    def test_argv_and_password_only_in_input(self):
        _, _, run = self.run_login()
        (argv,), kwargs = run.call_args
        self.assertEqual(argv, ["htpasswd", "-niBC", "10", "kelsin"])
        self.assertEqual(kwargs["input"], "secret\n")
        self.assertNotIn("secret", " ".join(argv))

    def test_missing_htpasswd(self):
        usersettings.save_settings({"bucket": "b"})
        code, out, _ = self.run_login(run=mock.Mock(side_effect=FileNotFoundError()))
        self.assertNotEqual(code, 0)
        for word in ("htpasswd", "macOS", "apache2-utils", "httpd-tools"):
            self.assertIn(word, out)
        self.assertEqual(usersettings.load_settings(), {"bucket": "b"})

    def test_dash_user_refused(self):
        usersettings.save_settings({"bucket": "b"})
        code, _, run = self.run_login(user="-n")
        self.assertNotEqual(code, 0)
        run.assert_not_called()
        self.assertEqual(usersettings.load_settings(), {"bucket": "b"})

    def test_htpasswd_stderr_shown(self):
        bad = subprocess.CompletedProcess(["htpasswd"], 1, stdout="", stderr="\nhtpasswd: bad things\nmore\n")
        code, out, _ = self.run_login(run=mock.Mock(return_value=bad))
        self.assertNotEqual(code, 0)
        self.assertIn("htpasswd: bad things", out)
        self.assertNotIn("more", out)

    def test_htpasswd_failure(self):
        code, _, _ = self.run_login(run=mock.Mock(return_value=completed("", 1)))
        self.assertNotEqual(code, 0)
        self.assertNotIn("syncthing_gui", usersettings.load_settings())

    def test_bad_output_is_refused(self):
        code, _, _ = self.run_login(run=mock.Mock(return_value=completed("kelsin:nothash\n")))
        self.assertNotEqual(code, 0)
        self.assertNotIn("syncthing_gui", usersettings.load_settings())

    def test_refusals_leave_settings(self):
        for passwords in (("a", "b"), ("", ""), ("x" * 73, "x" * 73)):
            code, out, run = self.run_login(passwords=passwords)
            self.assertNotEqual(code, 0, passwords)
            run.assert_not_called()
            self.assertNotIn("syncthing_gui", usersettings.load_settings())
            self.assertNotIn("x" * 73, out)

    def test_empty_user_refused(self):
        code, _, run = self.run_login(user="")
        self.assertNotEqual(code, 0)
        run.assert_not_called()

    def test_72_bytes_allowed(self):
        code, _, _ = self.run_login(passwords=("x" * 72, "x" * 72))
        self.assertEqual(code, 0)

    def test_no_terminal(self):
        code, _, run = self.run_login(tty=False)
        self.assertNotEqual(code, 0)
        run.assert_not_called()

    @unittest.skipUnless(shutil.which("htpasswd"), "htpasswd not installed")
    def test_real_htpasswd(self):
        self.assertRegex(syncthing_login.htpasswd_hash("kelsin", "secret"), spruce_syncthing.PASSWORD_HASH.pattern)


if __name__ == "__main__":
    unittest.main()
