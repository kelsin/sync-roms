import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
import isolate  # noqa: E402
from sync_roms import commands, github, usersettings  # noqa: E402

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools")
dats = helpers.load_script(os.path.join(TOOLS, "dats.py"))

TOKEN = "github_pat_s3cret"


class Response(io.BytesIO):
    headers = {}


class Token(helpers.DataDir):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(github, "get", isolate.REAL_GITHUB_GET))

    def fetch(self, fetch, url):
        """The Request that fetch(url) passed to urlopen."""
        with mock.patch("urllib.request.urlopen", return_value=Response(b"{}")) as urlopen:
            fetch(url)
        return urlopen.call_args.args[0]

    def test_sent_to_the_api_only_and_never_on_a_redirect(self):
        usersettings.save_setting("github_token", TOKEN)
        request = self.fetch(github.json, "https://api.github.com/repos/o/r/releases/latest")
        self.assertEqual(request.unredirected_hdrs, {"Authorization": f"Bearer {TOKEN}"})
        self.assertNotIn("Authorization", request.headers)
        for url in ("https://github.com/o/r/releases/download/v1/a.zip",
                    "https://objects.githubusercontent.com/x", "https://www.lexaloffle.com/bbs/?tid=1",
                    "https://api.github.com.example.com/x"):
            with self.subTest(url=url):
                request = self.fetch(github.get, url)
                self.assertFalse(request.has_header("Authorization"))

    def test_nothing_sent_without_a_token(self):
        for value in (None, ""):
            with self.subTest(value=value):
                usersettings.save_setting("github_token", value)
                request = self.fetch(github.get, "https://api.github.com/repos/o/r")
                self.assertFalse(request.has_header("Authorization"))

    def test_dats_download_sends_it_to_the_api(self):
        usersettings.save_setting("github_token", TOKEN)
        request = self.fetch(dats.download, "https://api.github.com/repos/o/r/commits?per_page=1")
        self.assertEqual(request.unredirected_hdrs, {"Authorization": f"Bearer {TOKEN}"})
        request = self.fetch(dats.download, "https://raw.githubusercontent.com/o/r/main/x.dat")
        self.assertFalse(request.has_header("Authorization"))


class Config(helpers.Cmd):
    def test_set_and_show_never_print_it(self):
        self.assertIn("github_token", commands.HIDDEN)
        code, out, err = self.run_cmd("config", "set", "github_token", TOKEN)
        self.assertEqual(code, 0)
        self.assertEqual(self.read("settings.json"), {"github_token": TOKEN})
        code, show, show_err = self.run_cmd("config", "show")
        self.assertEqual(code, 0)
        self.assertIn("github_token", show)
        self.assertIn("(set, not shown)", show)
        self.assertNotIn(TOKEN, out + err + show + show_err)


if __name__ == "__main__":
    unittest.main()
