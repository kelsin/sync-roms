import contextlib
import io
import json
import urllib.parse
import unittest
from unittest import mock

import helpers
from sync_roms import adb, obtainium, s3, store, ui

NOISE = {"installedVersion": "1", "latestVersion": "2", "apkUrls": "[]", "lastUpdateCheck": 5}


def entry(id_, name=None, **extra):
    return {"id": id_, "url": f"https://x/{id_}", "name": name or id_, **extra}


def reason(name, package=None):
    return "no" if package == "bad.app" else None


class Pure(unittest.TestCase):
    def test_kept_drops_state(self):
        self.assertEqual(obtainium.kept(entry("a", **NOISE)), entry("a"))

    def test_digest_ignores_state_and_order(self):
        a = entry("a", **NOISE)
        b = dict(reversed(list(entry("a").items())))
        self.assertEqual(obtainium.digest(a), obtainium.digest(b))
        self.assertNotEqual(obtainium.digest(a), obtainium.digest(entry("a", name="other")))

    def test_plan(self):
        apps = [entry("new"), entry("same"), entry("changed", name="v2"), entry("bad.app", "Bad")]
        sent = {"same": obtainium.digest(entry("same")), "changed": "old", "gone": "x", "bad.app": "y"}
        send, skipped, removed = obtainium.plan(apps, reason, sent)
        self.assertEqual([e["id"] for e in send], ["new", "changed"])
        self.assertEqual(skipped, [("Bad", "no")])
        self.assertEqual(removed, ["bad.app", "gone"])

    def test_link_round_trips(self):
        entries = [entry("a", name="Ünï & co/#?")]
        url = obtainium.link(entries)
        self.assertTrue(url.startswith("obtainium://apps/"))
        self.assertEqual(json.loads(urllib.parse.unquote(url[len("obtainium://apps/"):])), entries)


class Device(helpers.DataDir):
    def setUp(self):
        super().setUp()
        quiet = contextlib.ExitStack()
        self.out, self.err = io.StringIO(), io.StringIO()
        quiet.enter_context(contextlib.redirect_stdout(self.out))
        quiet.enter_context(contextlib.redirect_stderr(self.err))
        self.addCleanup(quiet.close)
        store.write_cards({"card": {}})
        self.calls, self.scripts = [], []
        self.installed = 5
        self.text = json.dumps({"apps": [entry("a"), entry("b", "B")]})
        self.confirm, self.terminal = True, True
        self.shell_error = None
        for obj, name, fn in ((adb, "installed_version", lambda s, p: self.installed),
                              (adb, "push", self.push), (adb, "shell", self.shell),
                              (s3, "get_text", self.get_text),
                              (ui, "has_terminal", lambda: self.terminal),
                              (ui, "confirm", self.ask)):
            self.enterContext(mock.patch.object(obj, name, fn))
        self.enterContext(mock.patch.object(ui, "ASSUME_YES", False))
        self.asked = 0

    def ask(self, q, default=True):
        self.asked += 1
        return self.confirm

    def get_text(self, key):
        if self.text is None:
            raise FileNotFoundError(key)
        return self.text

    def push(self, serial, local, remote):
        self.calls.append(("push", remote))
        with open(local) as f:
            self.scripts.append(f.read())

    def shell(self, serial, *words, check=True):
        self.calls.append(("shell",) + words)
        if self.shell_error:
            raise adb.AdbError(self.shell_error)
        return ""

    def run_apply(self, dry_run=False):
        obtainium.apply("S", "card", False, dry_run)

    def record(self):
        return store.saved_card("card").get("obtainium_sent")

    def test_send_pushes_runs_removes(self):
        obtainium.send("S", "obtainium://apps/a b")
        self.assertEqual(self.calls, [("push", obtainium.REMOTE), ("shell", "sh", obtainium.REMOTE), ("shell", "rm", "-f", obtainium.REMOTE)])
        self.assertIn("am start -a android.intent.action.VIEW -d 'obtainium://apps/a b'", self.scripts[0])

    def test_changed_list_sent_and_recorded(self):
        self.run_apply()
        self.assertIn(("push", obtainium.REMOTE), self.calls)
        self.assertEqual(self.asked, 1)
        self.assertEqual(self.record(), {"a": obtainium.digest(entry("a")), "b": obtainium.digest(entry("b", "B"))})

    def test_unchanged_list_does_nothing(self):
        store.update_card("card", obtainium_sent={"a": obtainium.digest(entry("a")), "b": obtainium.digest(entry("b", "B"))})
        self.run_apply()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.asked, 0)

    def test_raofflineproxy_follows_the_card_flag(self):
        self.text = json.dumps({"apps": [entry("a"), entry("com.raofflineproxy", "RAOfflineProxy")]})
        for flag, ids in ((True, {"a", "com.raofflineproxy"}), (False, {"a"})):
            with self.subTest(flag):
                store.write_cards({"card": {"raofflineproxy": flag}})
                self.run_apply()
                self.assertEqual(set(self.record()), ids)

    def test_declined_keeps_record(self):
        self.confirm = False
        self.run_apply()
        self.assertIn(("push", obtainium.REMOTE), self.calls)
        self.assertIsNone(self.record())

    def test_yes_terminal_dry_run_do_not_send(self):
        for setup in ("yes", "terminal", "dry"):
            self.calls.clear()
            with mock.patch.object(ui, "ASSUME_YES", setup == "yes"), mock.patch.object(ui, "has_terminal", lambda s=setup: s != "terminal"):
                self.run_apply(dry_run=setup == "dry")
            self.assertEqual(self.calls, [], setup)
            self.assertIsNone(self.record())
        self.assertIn("needs a terminal", self.out.getvalue())
        self.assertIn("would send", self.out.getvalue())

    def test_apply_returns_only_ids_recorded_as_imported(self):
        self.assertEqual(obtainium.apply("S", "card", False, True), [])
        self.assertEqual(obtainium.apply("S", "card", False, False), ["a", "b"])
        self.assertEqual(obtainium.apply("S", "card", False, True), ["a", "b"])
        self.confirm = False
        store.write_cards({"card": {}})
        self.assertEqual(obtainium.apply("S", "card", False, False), [])
        self.terminal = False
        self.assertEqual(obtainium.apply("S", "card", False, False), [])
        self.terminal = True
        self.text = None
        self.assertEqual(obtainium.apply("S", "card", False, False), [])
        self.text = '{"nope": 1}'
        self.assertEqual(obtainium.apply("S", "card", False, False), [])
        self.installed = None
        self.assertIsNone(obtainium.apply("S", "card", False, False))

    def test_track_only_entries_left_out_of_ids(self):
        self.text = json.dumps({"apps": [entry("a"), entry("1", additionalSettings='{"trackOnly": true}'), entry("c", additionalSettings="{bad")]})
        self.assertEqual(obtainium.apply("S", "card", False, False), ["a", "c"])

    def test_non_string_name_author_settings_skipped(self):
        self.text = json.dumps({"apps": [entry("a"), entry("n", name=5), {**entry("m"), "author": 1},
                                         {**entry("s"), "additionalSettings": {}}, {**entry("ok"), "author": "me", "additionalSettings": "{}"}]})
        self.run_apply()
        self.assertIn("skipped 3 entries", self.err.getvalue())
        self.assertEqual(sorted(self.record()), ["a", "ok"])

    def test_duplicate_ids_keep_first_warn_once(self):
        self.text = json.dumps({"apps": [entry("a", "first"), entry("a", "second"), entry("a", "third"), entry("b")]})
        apps = obtainium.load()
        self.assertEqual([a["name"] for a in apps], ["first", "b"])
        self.assertEqual(self.err.getvalue().count("duplicate"), 1)

    def test_link_batches_under_limit(self):
        big = {"apps": [entry(f"app{i}", additionalSettings="x" * 30000) for i in range(7)]}
        self.text = json.dumps(big)
        self.run_apply()
        pushes = [c for c in self.calls if c[0] == "push"]
        self.assertGreater(len(pushes), 1)
        self.assertEqual(self.asked, len(pushes))
        for script in self.scripts:
            self.assertLess(len(script), 100000 + 200)
        self.assertEqual(len(self.record()), 7)

    def test_batch_declined_records_only_confirmed(self):
        big = {"apps": [entry(f"app{i}", additionalSettings="x" * 30000) for i in range(7)]}
        self.text = json.dumps(big)
        answers = iter([True, False, False, False, False, False])
        with mock.patch.object(ui, "confirm", lambda q, default=True: next(answers)):
            self.run_apply()
        self.assertTrue(0 < len(self.record()) < 7)

    def test_missing_list(self):
        self.text = None
        self.run_apply()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.err.getvalue(), "")

    def test_bad_list_warns(self):
        self.text = '{"nope": 1}'
        self.run_apply()
        self.assertEqual(self.calls, [])
        self.assertIn("isn't an Obtainium export", self.err.getvalue())

    def test_entries_without_id_or_url_skipped_with_warning(self):
        self.text = json.dumps({"apps": [entry("a"), {"name": "no id", "url": "u"}, {"id": ["x"], "url": "u"}, {"id": "n"}]})
        self.run_apply()
        self.assertIn("skipped 3 entries", self.err.getvalue())
        self.assertEqual(list(self.record()), ["a"])

    def test_non_utf8_list_warns(self):
        def bad(key):
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad")
        with mock.patch.object(s3, "get_text", bad):
            self.run_apply()
        self.assertEqual(self.calls, [])
        self.assertIn("isn't an Obtainium export", self.err.getvalue())

    def test_removed_line_uses_names(self):
        store.update_card("card", obtainium_sent={"a": obtainium.digest(entry("a")), "b": "x", "gone": "y"})
        self.text = json.dumps({"apps": [entry("a"), entry("b", "Bee", additionalSettings="{}")]})
        with mock.patch.object(obtainium, "plan", lambda apps, r, s: ([], [], ["b", "gone"])):
            self.run_apply()
        self.assertIn("remove in Obtainium: Bee, gone", self.out.getvalue())

    def test_not_installed(self):
        self.installed = None
        self.run_apply()
        self.assertEqual(self.calls, [])

    def test_removed_dropped_from_record_on_real_run_only(self):
        store.update_card("card", obtainium_sent={"gone": "x", "a": obtainium.digest(entry("a")), "b": obtainium.digest(entry("b", "B"))})
        self.run_apply(dry_run=True)
        self.assertIn("gone", self.record())
        self.run_apply()
        self.assertEqual(sorted(self.record()), ["a", "b"])
        self.assertIn("remove in Obtainium: gone", self.out.getvalue())

    def test_adb_error_warns(self):
        self.shell_error = "boom"
        self.run_apply()
        self.assertIn("boom", self.err.getvalue())
        self.assertIsNone(self.record())


class Cleanup(helpers.DataDir):
    def setUp(self):
        super().setUp()
        quiet = contextlib.ExitStack()
        self.out = io.StringIO()
        quiet.enter_context(contextlib.redirect_stdout(self.out))
        self.addCleanup(quiet.close)
        self.listing = {"a": "com.sideload.store", "b": "null", "play": "com.android.vending", "ob": obtainium.PACKAGE, "org.es_de.frontend": "null",
                        "good": obtainium.PACKAGE}
        self.calls, self.waits = [], []
        self.answers, self.terminal, self.error = [True, True], True, None
        for obj, name, fn in ((adb, "shell", self.shell), (ui, "has_terminal", lambda: self.terminal),
                              (ui, "confirm", self.ask), (obtainium.android, "wait_for", self.wait)):
            self.enterContext(mock.patch.object(obj, name, fn))
        self.enterContext(mock.patch.object(ui, "ASSUME_YES", False))

    def shell(self, serial, *words, check=True):
        self.calls.append(words)
        if self.error:
            raise adb.AdbError(self.error)
        if words[:3] == ("pm", "uninstall", "-k"):
            self.listing.pop(words[3], None)
        if words[:3] == ("pm", "list", "packages"):
            return "".join(f"package:{p}  installer={i}\n" for p, i in self.listing.items())
        return ""

    def ask(self, q, default=True):
        self.assertFalse(default)
        return self.answers.pop(0)

    def wait(self, what, check):
        self.waits.append((what, check))
        return True

    def uninstalls(self):
        return [c for c in self.calls if c[:2] == ("pm", "uninstall")]

    def test_installers_parses_null(self):
        self.assertEqual(obtainium.installers("S")["b"], "null")
        self.assertEqual(obtainium.installers("S")["play"], "com.android.vending")

    def test_installers_parses_uid_and_single_spacing(self):
        text = "package:a uid:10001 installer=com.x\npackage:b installer=null uid:5\npackage:c  installer=\njunk\n"
        with mock.patch.object(adb, "shell", lambda *a, **k: text):
            self.assertEqual(obtainium.installers("S"), {"a": "com.x", "b": "null", "c": "null"})

    def test_adb_error_warns(self):
        self.error = "boom"
        with contextlib.redirect_stderr(io.StringIO()) as err:
            obtainium.cleanup("S", ["a"], False)
        self.assertIn("boom", err.getvalue())

    def test_replaced_not_offered_when_stale_wait_skipped(self):
        self.listing.update({"old.app": "x", "new.app": "y"})
        self.answers = [True]
        with mock.patch.object(obtainium.android, "wait_for", lambda what, check: False), \
                mock.patch.object(store, "repo_json", lambda n: {"replaces": {"old.app": "new.app"}}):
            obtainium.cleanup("S", ["new.app"], False)
        self.assertEqual(self.uninstalls(), [("pm", "uninstall", "-k", "new.app")])
        self.assertEqual(self.answers, [])

    def test_stale_excludes_esde_obtainium_and_obtainium_installed(self):
        obtainium.cleanup("S", ["a", "b", "ob", "good", "org.es_de.frontend", obtainium.PACKAGE, "absent"], False)
        self.assertEqual(self.uninstalls(), [("pm", "uninstall", "-k", "a"), ("pm", "uninstall", "-k", "b")])
        self.assertIn("a: installed by com.sideload.store, so Obtainium can't update it silently", self.out.getvalue())
        self.assertEqual(len(self.waits), 1)
        self.assertIn("install a, b from Obtainium", self.waits[0][0])

    def test_play_store_apps_left_out_of_stale_offer(self):
        obtainium.cleanup("S", ["play", "a"], False)
        self.assertEqual(self.uninstalls(), [("pm", "uninstall", "-k", "a")])
        self.assertNotIn("play", self.out.getvalue())

    def test_questions_warn_about_signatures_and_data(self):
        asked = []
        self.listing.update({"old.app": "x", "new.app": "y"})
        self.answers = [False, False]
        def ask(q, default=True):
            asked.append(q)
            return self.answers.pop(0)
        with mock.patch.object(ui, "confirm", ask), \
                mock.patch.object(store, "repo_json", lambda n: {"replaces": {"old.app": "new.app"}}):
            obtainium.cleanup("S", ["a"], False)
        self.assertIn("signed differently", asked[0])
        self.assertIn("full uninstall", asked[0])
        self.assertIn("data", asked[1])

    def test_wait_check_needs_obtainium_installer(self):
        obtainium.cleanup("S", ["a"], False)
        self.assertFalse(self.waits[0][1]())
        self.listing["a"] = obtainium.PACKAGE
        self.assertTrue(self.waits[0][1]())

    def test_no_uninstalls_nothing(self):
        self.answers = [False]
        obtainium.cleanup("S", ["a"], False)
        self.assertEqual(self.uninstalls(), [])
        self.assertEqual(self.waits, [])

    def test_replaced_only_when_both_installed(self):
        self.listing.update({"old.app": "x", "new.app": "y", "lonely.old": "x"})
        with mock.patch.object(store, "repo_json", lambda n: {"replaces": {"old.app": "new.app", "lonely.old": "lonely.new"}}):
            obtainium.cleanup("S", [], False)
        self.assertEqual(self.uninstalls(), [("pm", "uninstall", "old.app")])
        self.assertIn("old.app: replaced by new.app", self.out.getvalue())

    def test_replaced_declined(self):
        self.answers = [False]
        self.listing.update({"old.app": "x", "new.app": "y"})
        with mock.patch.object(store, "repo_json", lambda n: {"replaces": {"old.app": "new.app"}}):
            obtainium.cleanup("S", [], False)
        self.assertEqual(self.uninstalls(), [])

    def test_dry_run_and_yes_and_no_terminal_uninstall_nothing(self):
        self.listing.update({"old.app": "x", "new.app": "y"})
        for setup in ("dry", "yes", "terminal"):
            self.out.truncate(0)
            with mock.patch.object(store, "repo_json", lambda n: {"replaces": {"old.app": "new.app"}}), \
                    mock.patch.object(ui, "ASSUME_YES", setup == "yes"), \
                    mock.patch.object(ui, "has_terminal", lambda s=setup: s != "terminal"):
                obtainium.cleanup("S", ["a"], setup == "dry")
            self.assertEqual(self.uninstalls(), [], setup)
            self.assertEqual(self.waits, [], setup)
            if setup == "dry":
                self.assertIn("installed by", self.out.getvalue())
            self.assertTrue(self.out.getvalue(), setup)

    def test_nothing_to_clear_is_quiet(self):
        obtainium.cleanup("S", ["good"], False)
        self.assertEqual(self.out.getvalue(), "")


class WaitInstalled(helpers.DataDir):
    def setUp(self):
        super().setUp()
        quiet = contextlib.ExitStack()
        self.out, self.err = io.StringIO(), io.StringIO()
        quiet.enter_context(contextlib.redirect_stdout(self.out))
        quiet.enter_context(contextlib.redirect_stderr(self.err))
        self.addCleanup(quiet.close)
        self.have, self.waits, self.result, self.error = ["a"], [], False, None
        self.enterContext(mock.patch.object(adb, "shell", self.shell))
        self.enterContext(mock.patch.object(obtainium.android, "wait_for", self.wait))

    def shell(self, serial, *words, check=True):
        if self.error:
            raise adb.AdbError(self.error)
        return "".join(f"package:{p}\n" for p in self.have)

    def wait(self, what, check):
        self.waits.append((what, check))
        return self.result

    def test_all_installed_is_quiet(self):
        obtainium.wait_installed("S", ["a"], False)
        self.assertEqual((self.out.getvalue(), self.err.getvalue(), self.waits), ("", "", []))

    def test_dry_run_lists_missing(self):
        obtainium.wait_installed("S", ["a", "b", "c"], True)
        self.assertIn("not installed yet: b, c", self.out.getvalue())
        self.assertEqual(self.waits, [])

    def test_waits_and_check_re_lists(self):
        self.result = True
        obtainium.wait_installed("S", ["b", "a", "c"], False)
        self.assertEqual(self.waits[0][0], "install b, c from Obtainium")
        self.assertFalse(self.waits[0][1]())
        self.have = ["a", "b", "c"]
        self.assertTrue(self.waits[0][1]())
        self.assertEqual(self.err.getvalue(), "")

    def test_skipped_warns_with_still_missing(self):
        obtainium.wait_installed("S", ["a", "b", "c"], False)
        self.assertIn("Not installed from the Obtainium list: b, c", self.err.getvalue())

    def test_adb_error_warns(self):
        self.error = "boom"
        obtainium.wait_installed("S", ["a"], False)
        self.assertIn("Couldn't check the Obtainium list's installs: boom", self.err.getvalue())

    def test_track_only(self):
        self.assertTrue(obtainium.track_only({"additionalSettings": '{"trackOnly": true}'}))
        for settings in ('{"trackOnly": false}', "{bad", None, "[]", '{"x": 1}'):
            self.assertFalse(obtainium.track_only({"additionalSettings": settings}))
        self.assertFalse(obtainium.track_only({}))
