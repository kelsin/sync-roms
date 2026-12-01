import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import inventory, s3, spruce_os, store  # noqa: E402

P = "os/spruceos/"
V46 = "spruceV4.6.0.7z"


class Newest(unittest.TestCase):
    def test_newest_compares_versions_as_numbers(self):
        listing = {P + n: 1 for n in ("spruceV4.6.0.7z", "spruceV4.10.0.7z", "spruceOTA-v4.5.6-to-v4.6.0.7z",
                                      "spruceos-installer-windows.exe", "old/spruceV9.0.0.7z")}
        self.assertEqual(inventory.newest(listing, P, spruce_os.PATTERN), P + "spruceV4.10.0.7z")
        self.assertIsNone(inventory.newest({}, P, spruce_os.PATTERN))

    def test_newest_skips_a_key_outside_the_prefix(self):
        listing = {"x" * len(P) + "spruceV9.0.0.7z": 1, P + V46: 1}
        self.assertEqual(inventory.newest(listing, P, spruce_os.PATTERN), P + V46)


class Install(helpers.CardDir):
    FIELD = "spruce_os"
    touch = staticmethod(helpers.touch)

    def setUp(self):
        super().setUp()
        store.update_card("c", layout="spruce")

    def run_install(self, layout="spruce", dry_run=False, **kw):
        out, self.err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(self.err):
            self.failures = spruce_os.install("c", layout, self.card, dry_run, **kw)
        return out.getvalue()

    def test_other_layouts_get_nothing(self):
        self.put(P + V46, b"new")
        self.run_install("onion")
        self.assertEqual(self.failures, 0)
        self.assertEqual(os.listdir(self.card), [])
        self.assertIsNone(self.recorded())

    def test_no_release_in_storage_does_nothing(self):
        self.run_install()
        self.assertEqual(self.failures, 0)
        self.assertEqual(os.listdir(self.card), [])

    def test_malformed_card_entry_is_read_as_no_entry(self):
        store.write_cards({"c": ["junk"]})
        self.put(P + V46, b"new")
        self.run_install()
        self.assertEqual((self.failures, self.recorded()), (0, V46))

    def test_stages_the_newest_7z_at_the_card_root(self):
        self.put(P + V46, b"new")
        wrote = []
        out = self.run_install(wrote=wrote)
        self.assertEqual(wrote, [self.cp(V46)])
        self.assertEqual(self.failures, 0)
        self.assertEqual(os.listdir(self.card), [V46])
        with open(self.cp(V46), "rb") as f:
            self.assertEqual(f.read(), b"new")
        self.assertEqual(self.recorded(), V46)
        self.assertIn(V46, out)
        self.assertNotIn("EZ Updater", out)  # the sync's last line says it: spruce_os.remind
        self.assertIn(f"🌲 Staging spruceOS {V46} (3 B)…", out)

    def test_remind_names_each_staged_7z(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            spruce_os.remind([])
            self.assertEqual(out.getvalue(), "")
            spruce_os.remind([self.cp(V46)])
        self.assertIn(f"spruceOS {V46} is on the card: run Apps → EZ Updater on the device to install it", out.getvalue())

    def test_stages_nothing_without_room_for_it(self):
        store.update_card("c", spruce_os="spruceV4.5.6.7z")
        self.touch(self.cp("spruceV4.5.6.7z"))
        self.put(P + V46, b"new")
        with mock.patch.object(spruce_os.downloads, "free_space", return_value=spruce_os.MARGIN):
            self.run_install()
        self.assertEqual(self.failures, 1)
        self.assertEqual(os.listdir(self.card), ["spruceV4.5.6.7z"])
        self.assertEqual(self.recorded(), "spruceV4.5.6.7z")
        self.assertIn(V46, self.err.getvalue())
        self.assertIn("64.0 MB", self.err.getvalue())

    def test_the_old_staged_file_counts_as_room_for_the_new_one(self):
        store.update_card("c", spruce_os="spruceV4.5.6.7z")
        self.touch(self.cp("spruceV4.5.6.7z"), b"x" * 10)
        self.put(P + V46, b"new")
        with mock.patch.object(spruce_os.downloads, "free_space", return_value=spruce_os.MARGIN + 2):
            self.run_install()
        self.assertEqual(self.failures, 0)
        self.assertEqual(os.listdir(self.card), [V46])
        self.assertEqual(self.recorded(), V46)

    def test_no_delete_does_not_count_the_old_file_as_room(self):
        store.update_card("c", spruce_os="spruceV4.5.6.7z")
        self.touch(self.cp("spruceV4.5.6.7z"), b"x" * 10)
        self.put(P + V46, b"new")
        with mock.patch.object(spruce_os.downloads, "free_space", return_value=spruce_os.MARGIN + 2):
            self.run_install(keep=True)
        self.assertEqual(self.failures, 1)
        self.assertEqual(os.listdir(self.card), ["spruceV4.5.6.7z"])

    def test_a_file_already_on_the_card_needs_no_room(self):
        self.put(P + V46, b"new")
        self.touch(self.cp(V46), b"abc")
        with mock.patch.object(spruce_os.downloads, "free_space", return_value=0):
            self.run_install()
        self.assertEqual(self.failures, 0)
        self.assertEqual(self.recorded(), V46)

    def test_no_delete_keeps_the_old_staged_file(self):
        store.update_card("c", spruce_os="spruceV4.5.6.7z")
        self.touch(self.cp("spruceV4.5.6.7z"))
        self.put(P + V46, b"new")
        out = self.run_install(keep=True)
        self.assertEqual(sorted(os.listdir(self.card)), ["spruceV4.5.6.7z", V46])
        self.assertEqual(self.recorded(), V46)
        self.assertIn("keeping", out)
        self.assertIn("spruceV4.5.6.7z", out)

    def test_a_later_sync_removes_the_files_no_delete_kept(self):
        V45, V47 = "spruceV4.5.6.7z", "spruceV4.7.0.7z"
        self.put(P + V45, b"old")
        self.run_install()
        self.put(P + V46, b"new")
        self.run_install(keep=True)
        self.assertEqual(sorted(os.listdir(self.card)), [V45, V46])
        self.assertEqual(store.load_cards()["c"]["spruce_os_kept"], [V45])
        self.put(P + V47, b"newer")
        self.run_install()
        self.assertEqual(os.listdir(self.card), [V47])
        self.assertNotIn("spruce_os_kept", store.load_cards()["c"])

    def test_every_no_delete_sync_adds_to_the_kept_files(self):
        for name in ("spruceV4.5.6.7z", V46, "spruceV4.7.0.7z"):
            self.put(P + name, b"x")
            self.run_install(keep=True)
        self.assertEqual(self.recorded(), "spruceV4.7.0.7z")
        self.assertEqual(store.load_cards()["c"]["spruce_os_kept"], ["spruceV4.5.6.7z", V46])

    def test_a_kept_name_outside_the_pattern_is_never_removed(self):
        outside = os.path.join(self.tmp.name, "outside.7z")
        self.touch(outside)
        self.touch(self.cp("game.zip"))
        store.update_card("c", spruce_os_kept=["../outside.7z", "game.zip"])
        self.put(P + V46, b"new")
        self.run_install()
        self.assertTrue(os.path.isfile(outside))
        self.assertTrue(os.path.isfile(self.cp("game.zip")))

    def test_once_per_version_even_after_the_updater_removed_it(self):
        self.put(P + V46, b"new")
        store.update_card("c", spruce_os=V46)
        self.run_install()
        self.assertEqual(self.failures, 0)
        self.assertEqual(os.listdir(self.card), [])

    def test_same_file_already_on_the_card_is_recorded_without_copying(self):
        self.put(P + V46, b"new")
        self.touch(self.cp(V46), b"abc")
        with mock.patch.object(s3, "download") as dl:
            self.run_install()
        dl.assert_not_called()
        self.assertEqual(self.recorded(), V46)
        with open(self.cp(V46), "rb") as f:
            self.assertEqual(f.read(), b"abc")

    def test_newer_version_removes_only_the_one_sync_staged(self):
        store.update_card("c", spruce_os="spruceV4.5.6.7z")
        self.touch(self.cp("spruceV4.5.6.7z"))
        self.touch(self.cp("spruceV4.0.0.7z"))
        self.put(P + V46, b"new")
        self.run_install()
        self.assertEqual(sorted(os.listdir(self.card)), ["spruceV4.0.0.7z", V46])

    def test_recorded_name_outside_the_pattern_is_never_removed(self):
        self.put(P + V46, b"new")
        outside = os.path.join(self.tmp.name, "outside.7z")
        for record, path in (("Roms", self.cp("Roms", "game.zip")), ("../outside.7z", outside)):
            with self.subTest(record):
                self.touch(path)
                store.update_card("c", spruce_os=record)
                self.run_install()
                self.assertTrue(os.path.isfile(path))

    def test_dry_run_writes_nothing(self):
        self.put(P + V46, b"new")
        out = self.run_install(dry_run=True)
        self.assertIn("Dry run", out)
        self.assertIn(f"{V46} (3 B)", out)
        self.assertNotIn("delete", out)
        self.assertEqual(os.listdir(self.card), [])
        self.assertIsNone(self.recorded())

    def test_dry_run_says_it_would_delete_the_old_staged_file(self):
        store.update_card("c", spruce_os="spruceV4.5.6.7z")
        self.touch(self.cp("spruceV4.5.6.7z"))
        self.put(P + V46, b"new")
        out = self.run_install(dry_run=True)
        self.assertIn("and delete spruceV4.5.6.7z", out)
        self.assertEqual(os.listdir(self.card), ["spruceV4.5.6.7z"])
        self.assertIn("keeping spruceV4.5.6.7z", self.run_install(dry_run=True, keep=True))

    def test_failed_copy_warns_and_keeps_the_old_file(self):
        store.update_card("c", spruce_os="spruceV4.5.6.7z")
        self.touch(self.cp("spruceV4.5.6.7z"))
        self.put(P + V46, b"new")
        with mock.patch.object(s3, "download", side_effect=OSError("No space left")):
            self.run_install()
        self.assertEqual(self.failures, 1)
        self.assertEqual(self.recorded(), "spruceV4.5.6.7z")
        self.assertEqual(os.listdir(self.card), ["spruceV4.5.6.7z"])


if __name__ == "__main__":
    unittest.main()
