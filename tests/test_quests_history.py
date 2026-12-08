import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
import isolate  # noqa: E402,F401
from sync_roms import adb, quests_history, store  # noqa: E402


def helpers_read(path):
    with open(path, "rb") as f:
        return f.read()


def line(**kw):
    return json.dumps(kw, ensure_ascii=False)


def v2(id, completed, **kw):
    return line(v=2, id=id, card="c", device="d", type="play", system="gba", game="Roms/GBA/a.gba",
                title="A", assigned_at=completed - 5, completed_at=completed, target=10, credited=[], **kw)


def v1(assigned, completed, type="play", game="Roms/GBA/a.gba", system="gba"):
    return line(assigned_at=assigned, completed_at=completed, type=type, game=game, system=system)


class QuestsHistory(helpers.DataDir):

    def test_merge_dedupes_v2_by_id(self):
        self.assertEqual(quests_history.merge(v2("x", 10) + "\n", v2("x", 10) + "\n" + v2("y", 20)), (2, 2))
        self.assertEqual([r["id"] for r in quests_history.load()], ["x", "y"])

    def test_merge_dedupes_v1_by_tuple(self):
        added, total = quests_history.merge(v1(1, 2) + "\n" + v1(1, 2) + "\n" + v1(1, 2, game="Roms/GBA/b.gba"))
        self.assertEqual((added, total), (2, 2))

    def test_merge_twice_is_noop(self):
        quests_history.merge(v2("x", 10))
        before = os.stat(quests_history.PATH())
        data = helpers_read(quests_history.PATH())
        self.assertEqual(quests_history.merge(v2("x", 10)), (0, 1))
        after = os.stat(quests_history.PATH())
        self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)
        self.assertEqual(data, helpers_read(quests_history.PATH()))

    def test_merge_skips_corrupt_and_partial_lines(self):
        text = "\n".join(["", "not json", "[1,2]", '"s"', v2("x", 1), '{"v":2,"id":"half']) + "\n"
        self.assertEqual(quests_history.merge(text), (1, 1))

    def test_merge_sorts_by_completed_at(self):
        quests_history.merge(v2("b", 30) + "\n" + v2("a", 10))
        quests_history.merge(v2("c", 20))
        self.assertEqual([r["id"] for r in quests_history.load()], ["a", "c", "b"])

    def test_unknown_type_kept(self):
        quests_history.merge(line(v=2, id="z", type="weird", completed_at=1))
        self.assertEqual(quests_history.load()[0]["type"], "weird")

    def test_invalid_utf8_tolerated(self):
        base = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, base)
        os.makedirs(os.path.join(base, "Saves"))
        with open(os.path.join(base, "Saves", "quests-history.jsonl"), "wb") as f:
            f.write(v2("x", 1).replace('"A"', '"A\\u00e9"').encode() + b"\n")
            f.write(b'{"v":2,"id":"bad","title":"\xff\xfe","completed_at":2}\n')
        self.assertEqual(quests_history.card_source(base).count("\n"), 2)
        self.assertEqual(quests_history.merge(quests_history.card_source(base)), (2, 2))

    def _card(self, text):
        base = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, base)
        os.makedirs(os.path.join(base, "Saves"))
        if text is not None:
            with open(os.path.join(base, "Saves", "quests-history.jsonl"), "w") as f:
                f.write(text)
        return base

    def test_import_card_reads_saves_file(self):
        base = self._card(v2("x", 1) + "\n")
        with mock.patch.object(store, "saved_card", lambda c, cards=None: {}):
            self.assertEqual(quests_history.import_card("C", "spruce", base, False), 0)
        self.assertEqual(len(quests_history.load()), 1)

    def test_import_card_ignores_non_spruce_and_guest(self):
        base = self._card(v2("x", 1) + "\n")
        with mock.patch.object(store, "saved_card", lambda c, cards=None: {}):
            self.assertEqual(quests_history.import_card("C", "onion", base, False), 0)
        with mock.patch.object(store, "saved_card", lambda c, cards=None: {"guest": True}):
            self.assertEqual(quests_history.import_card("C", "spruce", base, False), 0)
        self.assertEqual(quests_history.load(), [])

    def test_import_card_dry_run_writes_nothing(self):
        base = self._card(v2("x", 1) + "\n")
        with mock.patch.object(store, "saved_card", lambda c, cards=None: {}):
            self.assertEqual(quests_history.import_card("C", "spruce", base, True), 0)
        self.assertFalse(os.path.exists(quests_history.PATH()))

    def test_import_card_without_file_is_note(self):
        base = self._card(None)
        with mock.patch.object(store, "saved_card", lambda c, cards=None: {}):
            self.assertEqual(quests_history.import_card("C", "spruce", base, False), 0)

    def test_notes_are_printed(self):
        base = self._card(v2("x", 1) + "\n")
        out = io.StringIO()
        with mock.patch.object(store, "saved_card", lambda c, cards=None: {}), contextlib.redirect_stdout(out):
            quests_history.import_card("C", "spruce", base, False)
        self.assertIn("Quests history: +1 new (1 total)", out.getvalue())
        out = io.StringIO()
        with mock.patch.object(store, "saved_card", lambda c, cards=None: {}), contextlib.redirect_stdout(out):
            quests_history.import_card("C", "spruce", self._card(None), False)
        self.assertIn("Quests history: no file on the card", out.getvalue())

    def test_empty_first_merge_creates_no_file(self):
        self.assertEqual(quests_history.merge(""), (0, 0))
        self.assertFalse(os.path.exists(quests_history.PATH()))
        self.assertEqual(quests_history.merge(v2("x", 1)), (1, 1))

    def test_import_android_pulls_and_merges(self):
        def pull(serial, remote, local):
            with open(local, "w") as f:
                f.write(v2("x", 1) + "\n")
        with mock.patch.object(adb, "pull", pull), tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(quests_history.import_android("S", tmp, False), 0)
        self.assertEqual(len(quests_history.load()), 1)

    def test_import_android_missing_file_is_note(self):
        err = adb.AdbError("adb: error: failed to stat remote object 'x': No such file or directory")
        with mock.patch.object(adb, "pull", side_effect=err), tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(quests_history.import_android("S", tmp, False), 0)

    def test_import_android_other_error_warns_without_failing(self):
        with mock.patch.object(adb, "pull", side_effect=adb.AdbError("device offline")), \
                tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(quests_history.import_android("S", tmp, False), 0)
        self.assertIn("Quests history: device offline", err.getvalue())


if __name__ == "__main__":
    unittest.main()
