import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401

from helpers import script_for  # noqa: E402
from sync_roms import commands  # noqa: E402

STUB = """#!/bin/sh
# stands in for sync-roms: `completion list WHAT`
case "$3" in
  cards) echo "SD One"; echo RGSP;;
  systems) echo gba; echo gbc; echo snes;;
  devices) echo full; echo rg35xx-sp;;
  layouts) echo knulli; echo muos;;
esac
"""


@unittest.skipUnless(shutil.which("bash"), "bash not installed")
@unittest.skipIf(sys.platform == "win32", "bash on Windows is the WSL launcher, which can hang")
class BashCompletion(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        stub = os.path.join(self.dir, "sync-roms")
        with open(stub, "w") as f:
            f.write(STUB)
        os.chmod(stub, os.stat(stub).st_mode | stat.S_IEXEC)
        with open(os.path.join(self.dir, "comp.bash"), "w") as f:
            f.write(script_for("bash"))

    def complete(self, *words):
        """What bash would offer with the cursor on the last word."""
        quoted = " ".join("'%s'" % w for w in words)
        code = (f'source {self.dir}/comp.bash; COMP_WORDS=({quoted}); COMP_CWORD={len(words) - 1}; '
                'COMPREPLY=(); _sync_roms; printf "%s\\n" "${COMPREPLY[@]}"')
        env = dict(os.environ, PATH=self.dir + os.pathsep + os.environ["PATH"])
        out = subprocess.run([shutil.which("bash"), "-c", code], capture_output=True, text=True, env=env, cwd=self.dir)
        self.assertEqual(out.stderr, "")
        return out.stdout.splitlines()

    def test_syntax(self):
        self.assertEqual(subprocess.run([shutil.which("bash"), "-n", f"{self.dir}/comp.bash"]).returncode, 0)

    def test_values(self):
        self.assertEqual(self.complete("sync-roms", "--layout", "m"), ["muos"])
        self.assertEqual(self.complete("sync-roms", "--device", "f"), ["full"])
        self.assertIn("RGSP", self.complete("sync-roms", "--card", "R"))

    def test_system_completes_system_ids(self):
        self.assertEqual(self.complete("sync-roms", "--system", "g"), ["gba", "gbc"])

    def test_commands_and_flags(self):
        self.assertIn("games", self.complete("sync-roms", ""))
        self.assertIn("--profile", self.complete("sync-roms", "--pro"))
        self.assertEqual(self.complete("sync-roms", "check", "--bucket-"), ["--bucket-keys"])

    def test_completion_main_names_only(self):
        offered = self.complete("sync-roms", "")
        self.assertIn("cards", offered)
        for alias in ("card", "game", "tag", "scrapes", "umount"):
            self.assertNotIn(alias, offered)

    def test_subcommands(self):
        self.assertNotIn("sets", self.complete("sync-roms", "games", ""))
        self.assertIn("add", self.complete("sync-roms", "games", ""))
        self.assertEqual(self.complete("sync-roms", "scrape", "c"), ["clean"])
        self.assertIn("art", self.complete("sync-roms", "scrape", ""))
        self.assertEqual(self.complete("sync-roms", "scrape", "art", "--fo"), ["--for"])
        self.assertEqual(self.complete("sync-roms", "scrape", "art", "--wor"), ["--workers"])
        self.assertEqual(self.complete("sync-roms", "games", "add", "gb"), ["gba", "gbc"])
        self.assertEqual(self.complete("sync-roms", "tags", "sug"), ["suggest"])
        self.assertEqual(self.complete("sync-roms", "tags", "suggest", "gb"), ["gba", "gbc"])
        self.assertEqual(self.complete("sync-roms", "tag", "suggest", "gba", "s"), ["snes"])
        self.assertIn("layout", self.complete("sync-roms", "cards", "lay"))
        self.assertNotIn("convert", self.complete("sync-roms", "cards", ""))
        self.assertEqual(self.complete("sync-roms", "card", "lay"), ["layout"])
        self.assertEqual(self.complete("sync-roms", "config", "s"), ["show", "set", "syncthing-login"])
        self.assertEqual(self.complete("sync-roms", "config", "im"), ["import"])
        self.assertEqual(self.complete("sync-roms", "config", "unset", "surprise_t"), ["surprise_ttl_days"])


class OtherShells(unittest.TestCase):
    def test_zsh_loads_bash_script(self):
        self.assertTrue(script_for("zsh").startswith("autoload -U +X bashcompinit && bashcompinit\n_sync_roms()"))

    def test_fish_completes_values_and_every_flag(self):
        text = script_for("fish")
        self.assertIn('-l card -x -a "(sync-roms completion list cards)"', text)
        self.assertIn('-l system -x -a "(sync-roms completion list systems)"', text)
        self.assertIn('(commandline -opc)[2] config; and __fish_seen_subcommand_from set unset" -a "bucket ', text)
        for flag in commands.all_flags():
            if flag.startswith("--"):
                self.assertIn(f"-l {flag[2:]}", text)

    def test_fish_second_words_are_tied_to_the_first_word(self):
        # `set` is cards' and config's second word: a "seen anywhere" test offers `edit` after `cards set`
        text = script_for("fish")
        self.assertNotIn("__fish_seen_subcommand_from tags tag", text)
        self.assertNotIn("__fish_seen_subcommand_from cards card", text)
        self.assertIn("contains -- (commandline -opc)[2] tags tag", text)
        self.assertIn("contains -- (commandline -opc)[2] cards card", text)
        self.assertIn("contains -- (commandline -opc)[2] tags tag; and __fish_seen_subcommand_from suggest\" "
                      "-a \"(sync-roms completion list systems)\"", text)
        self.assertIn("contains -- (commandline -opc)[2] config;", text)


if __name__ == "__main__":
    unittest.main()
