import datetime
import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import inventory, names, picker, runtime, s3, save_store, saves_manage, store, ui  # noqa: E402


class SessionFree:
    """picker.one_app runs its function in place (no Textual app) while has_terminal is true."""
    def run(self, fn, args, kwargs):
        return fn(*args, **kwargs)


SYSTEMS = [{"name": "Game Boy", "bucket": "gb", "folders": {"muos": "GB"}},
           {"name": "Game Boy Advance", "bucket": "gba", "folders": {"muos": "GBA"}},
           {"name": "GameCube", "bucket": "gc", "folders": {"esde": "gc"}}]
GCI = "GC/USA/Card A/8P-GFZE-f_zero.dat.gci"


class ManageCommandTest(helpers.Cmd):
    def setUp(self):
        super().setUp()
        catalog = {"layouts": {}, "systems": SYSTEMS, "devices": []}
        self.storage = os.path.join(self.tmp.name, "storage")
        os.makedirs(self.storage)
        inventory.reset()
        self.addCleanup(inventory.reset)
        self.notes = []
        for p in (mock.patch.object(store, "load_catalog", lambda: catalog),
                  mock.patch.object(ui, "has_terminal", lambda: True),
                  mock.patch.object(picker, "_Session", SessionFree),
                  mock.patch.object(picker, "queue_note", lambda text, keep=False: self.notes.append(text) or True),
                  mock.patch.object(runtime, "ROOT", self.storage), mock.patch.object(runtime, "BUCKET", None),
                  mock.patch.object(s3, "_root_checked", self.storage),
                  mock.patch.object(save_store.getpass, "getuser", return_value="tester")):
            self.enterContext(p)
        self.calls = []

    def lists(self, *answers):
        """picker.filter_list answers in turn: a value, or a callable(labels) giving one; calls are kept."""
        it = iter(answers)

        def fake(title, labels, multi=False, **kw):
            self.calls.append((title, list(labels), kw))
            a = next(it)
            return a(labels) if callable(a) else a
        self.enterContext(mock.patch.object(picker, "filter_list", fake))

    def put(self, system, game, card, files, layout="onion", day=1):
        """Seed storage with the card's stash of the game: files are (stash.json file entry, data)."""
        entries = []
        for i, (entry, data) in enumerate(files):
            path = os.path.join(self.tmp.name, "src", card, system, game, str(i))
            helpers.touch(path, data)
            entries.append({**entry, "path": path})
        return save_store.write("tester", system, game, card, layout, entries, datetime.datetime(2026, 12, day, 10))

    def retroarch(self, game="Game", system="gba", card="SHARE", day=1):
        return self.put(system, game, card, [({"emulator": "retroarch", "rel": f"{game}.srm", "kind": "save",
                                               "core": "gpSP"}, "save"),
                                             ({"emulator": "retroarch", "rel": f"{game}.state.auto", "kind": "state",
                                               "core": "gpSP"}, "state")], day=day)

    def dolphin(self, game="F-Zero GX (USA)", card="POCKETNOVA"):
        return self.put("gc", game, card, [({"emulator": "dolphin", "rel": GCI, "kind": "save"}, "gci")], layout="esde")

    def keys(self):
        return sorted(os.path.relpath(os.path.join(d, n), self.storage).replace(os.sep, "/")
                      for d, _, ns in os.walk(self.storage) for n in ns)

    def test_no_stashes_says_so(self):
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertIn("No stashed saves in saves/tester/", out)

    def test_manage_rows_from_storage(self):
        self.retroarch(card="SHARE")
        self.retroarch(card="RGCUBE", day=2)
        self.dolphin()
        self.put("gc", "Bad", "X", [({"emulator": "dolphin", "rel": GCI, "kind": "save"}, "x")])
        with open(os.path.join(self.storage, "saves/tester/gc/Bad/X/stash.json"), "w") as f:
            f.write("{")  # a broken folder: listed last, by its folder
        self.lists(None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        title, labels, kw = self.calls[0]
        self.assertEqual(labels, ["F-Zero GX (USA)", "Game", "Game", "saves/tester/gc/Bad/X/"])
        self.assertEqual([text.strip() for text, _ in kw["extras"][3]][-4:],
                         ["", "", "2 file(s), no valid stash.json", ""])
        self.assertEqual([c.id for c in kw["columns"]], ["name", "system", "year", "from", "stashed", "kinds",
                                                         "emulator"])
        self.assertEqual([[text.strip() for text, _ in cells] for cells in kw["extras"]][1][-4:],
                         ["from RGCUBE", "2026-12-02 10:00", "1 save · 1 state", "gpSP"])
        self.assertEqual(kw["extras"][0][-1][0].strip(), "Dolphin")
        self.assertEqual(kw["sort_value"](1, "stashed"), "2026-12-02 10:00")
        self.assertIs(kw["sort"], saves_manage.saves.NAME_SORT)
        self.assertNotIn("note", [c.id for c in kw["columns"]])

    def test_manage_hint_text(self):
        self.retroarch()
        self.lists(None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(saves_manage.HINT, "Enter files · m move · d delete · Esc done")
        self.assertEqual(self.calls[0][2]["hint"], "Enter files · m move · d delete · Esc done")
        self.assertEqual([k for k, _ in saves_manage.KEY_HELP], ["Space/Tab", "Enter", "m", "d", "Esc"])

    def test_no_label_or_prune_keys(self):
        self.retroarch()
        self.lists(None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        kw = self.calls[0][2]
        self.assertIsNone(kw.get("on_note"))
        self.assertNotIn("w", kw["hotkeys"])
        self.assertNotIn("p", kw["hotkeys"])
        self.assertFalse(hasattr(saves_manage, "set_label") or hasattr(saves_manage, "prune_picks"))

    def test_move_refused_for_emulator_stash(self):
        self.dolphin()
        before = self.keys()
        self.lists(("m", 0), None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.notes, ["Only RetroArch stashes can move to another system: F-Zero GX (USA) · POCKETNOVA"])
        self.assertEqual(len(self.calls), 2)  # no system list
        self.assertEqual(self.keys(), before)
        self.assertIn("Nothing changed", out)

    def test_move_retroarch_stash(self):
        self.retroarch()
        self.lists(("m", 0), 0, None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls[1][1], ["Game Boy", "Game Boy Advance", "GameCube"])
        self.assertEqual(self.calls[1][2]["cursor"], 1)
        self.assertEqual({k.split("/")[2] for k in self.keys()}, {"gb"})
        (stash,) = save_store.stashes("tester")
        self.assertEqual((stash["system"], stash["key"]), ("gb", "saves/tester/gb/Game/SHARE/"))
        gb = store.short_name(next(s for s in store.repo_json("systems") if s["bucket"] == "gb"))
        self.assertIn(gb, [text.strip() for text, _ in self.calls[2][2]["extras"][0]])  # the row shows its new system
        self.assertIn("moved 1", out)

    def test_move_dry_run_changes_nothing(self):
        self.retroarch()
        before = self.keys()
        self.lists(("m", 0), 0, ("m", 0), 0, None)
        code, out, err = self.run_cmd("saves", "manage", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.keys(), before)
        self.assertIn("saves/tester/gba/Game/SHARE/ → saves/tester/gb/Game/SHARE/", out)
        self.assertIn("move 1", out)

    def test_move_to_a_taken_folder_is_refused(self):
        self.retroarch()
        self.retroarch(system="gb")
        self.lists(("m", 1), 0, None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(len(save_store.stashes("tester")), 2)
        self.assertEqual(len(self.notes), 1)
        self.assertIn("already holds files", self.notes[0])

    def test_delete_asks_and_deletes(self):
        self.retroarch(game="A")
        self.retroarch(game="B")
        asked = []
        self.lists(("d", 0), None)
        with mock.patch.object(ui, "confirm", lambda text, default=True: asked.append((text, default)) or True):
            code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(asked, [("Delete 1 stash(es) from storage? This can't be undone.", False)])
        self.assertIn("A · Game Boy Advance · from SHARE", out)
        self.assertEqual({k.split("/")[3] for k in self.keys()}, {"B"})
        self.assertEqual(self.calls[1][1], ["B"])
        self.assertIn("Deleted 1 stash(es)", out)

    def test_delete_declined_keeps(self):
        self.retroarch()
        before = self.keys()
        self.lists(("d", 0), None)
        with mock.patch.object(ui, "confirm", lambda *a, **k: False):
            code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.keys(), before)
        self.assertIn("Nothing changed", out)

    def test_yes_skips_the_question(self):
        self.retroarch()
        self.lists(("d", 0), None)
        with mock.patch.object(ui, "confirm", side_effect=AssertionError("asked")):
            code, out, err = self.run_cmd("saves", "manage", "--yes")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.keys(), [])

    def test_delete_picked(self):
        self.retroarch(game="A"), self.retroarch(game="B"), self.retroarch(game="C")

        def pick(labels):
            self.calls[-1][2]["session"]["sel"][:] = [True, False, True]
            return ("d", 1)
        self.lists(pick, None)
        with mock.patch.object(ui, "confirm", lambda *a, **k: True):
            code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual({k.split("/")[3] for k in self.keys()}, {"B"})
        self.assertIn("Deleted 2 stash(es)", out)

    def test_dry_run_deletes_nothing(self):
        self.retroarch()
        before = self.keys()
        self.lists(("d", 0), None)
        with mock.patch.object(ui, "confirm", lambda *a, **k: True):
            code, out, err = self.run_cmd("saves", "manage", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.keys(), before)
        self.assertIn("would delete saves/tester/gba/Game/SHARE/", out)
        self.assertIn("Would delete 1", out)

    def test_user_flag(self):
        self.retroarch()
        code, out, err = self.run_cmd("saves", "manage", "--user", "other")
        self.assertEqual(code, 0, err)
        self.assertIn("No stashed saves in saves/other/", out)

    def test_enter_lists_files(self):
        self.dolphin()
        self.lists(("enter", 0), None, None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls[1][1], ["dolphin/" + GCI])
        kw = self.calls[1][2]
        self.assertEqual([c.id for c in kw["columns"]], ["name", "kind", "size", "emulator"])
        self.assertIs(kw["sort"], saves_manage.FILES_SORT)
        self.assertEqual(kw["sort_value"](0, "size"), 3)
        self.assertIn("Nothing changed", out)

    def broken(self):
        """A RetroArch stash whose stash.json is gone (as after a move cut short): its folder key."""
        folder = self.retroarch(game="Lost")
        os.remove(os.path.join(self.storage, folder, "stash.json"))
        return folder

    def test_broken_folder_lists_its_files(self):
        folder = self.broken()
        self.lists(("enter", 0), None, None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls[0][1], [folder])
        self.assertEqual(self.calls[1][1], ["20261201-100000/retroarch/Lost.srm",
                                            "20261201-100000/retroarch/Lost.state.auto"])

    def test_broken_folder_cant_move(self):
        self.broken()
        before = self.keys()
        self.lists(("m", 0), None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.notes, ["A folder without a valid stash.json can only be deleted"])
        self.assertEqual(len(self.calls), 2)  # no system list
        self.assertEqual(self.keys(), before)

    def test_broken_folder_deleted_after_asking(self):
        folder = self.broken()
        self.retroarch(game="Kept")
        asked = []
        self.lists(("d", 1), None)
        with mock.patch.object(ui, "confirm", lambda text, default=True: asked.append((text, default)) or True):
            code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls[0][1], ["Kept", folder])
        self.assertEqual(asked, [("Delete 1 stash(es) from storage? This can't be undone.", False)])
        self.assertIn(f"{folder} (2 file(s), no valid stash.json)", out)
        self.assertEqual({k.split("/")[3] for k in self.keys()}, {"Kept"})
        self.assertEqual(self.calls[1][1], ["Kept"])

    def test_only_broken_folders_still_listed(self):
        folder = self.broken()
        self.lists(None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls[0][1], [folder])

    def test_reads_each_stash_json_once(self):
        self.retroarch()
        self.lists(None)
        real = s3.get_bytes
        with mock.patch.object(s3, "get_bytes", side_effect=real) as get:
            code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(get.call_count, 1)

    def test_mixed_move_names_the_refused(self):
        self.retroarch(game="A")
        self.dolphin(game="F-Zero GX (USA)", card="POCKETNOVA")

        def pick(labels):
            self.calls[-1][2]["session"]["sel"][:] = [True, True]
            return ("m", 0)
        self.lists(pick, 0, None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.notes, ["Only RetroArch stashes can move to another system: F-Zero GX (USA) · POCKETNOVA"])
        self.assertIn("moved 1", out)

    def test_dry_run_delete_keeps_the_rows(self):
        self.retroarch(game="A")
        self.retroarch(game="B")
        self.lists(("d", 0), ("d", 0), None)
        with mock.patch.object(ui, "confirm", lambda *a, **k: True):
            code, out, err = self.run_cmd("saves", "manage", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls[1][1], ["A", "B"])
        self.assertEqual(self.calls[2][1], ["A", "B"])
        self.assertIn("Would delete 1 stash(es)", out)

    def test_stray_files_listed_and_deleted(self):
        self.retroarch()
        helpers.touch(os.path.join(self.storage, "saves/tester/gba/stray.bin"), "x")
        self.lists(("d", 1), None)
        with mock.patch.object(ui, "confirm", lambda *a, **k: True):
            code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls[0][1], ["Game", "saves/tester/gba/"])
        self.assertEqual([text.strip() for text, _ in self.calls[0][2]["extras"][1]][-2], "1 file(s), outside a card folder")
        self.assertIn("1 file(s) in saves/tester/gba/ (outside a card folder)", out)
        self.assertNotIn("saves/tester/gba/stray.bin", self.keys())
        self.assertEqual(len(save_store.stashes("tester")), 1)

    def test_rows_show_the_scraped_name(self):
        self.enterContext(mock.patch.object(names, "_scraped", {"mame": {"sf2.zip": "Street Fighter II"}}))
        folder = self.put("mame", "sf2", "SHARE", [({"emulator": "retroarch", "rel": "sf2.srm", "kind": "save"}, "s")])
        meta = os.path.join(self.storage, folder, "stash.json")
        with open(meta) as f:
            data = json.load(f)
        with open(meta, "w") as f:
            json.dump(dict(data, rom="mame/sf2.zip"), f)
        self.lists(None)
        code, out, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls[0][1], ["Street Fighter II"])

    def test_dry_run_delete_of_stray_files_names_the_files(self):
        self.retroarch()
        helpers.touch(os.path.join(self.storage, "saves/tester/gba/stray.bin"), "x")
        before = self.keys()
        self.lists(("d", 1), None)
        with mock.patch.object(ui, "confirm", lambda *a, **k: True):
            code, out, err = self.run_cmd("saves", "manage", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("would delete 1 file(s) in saves/tester/gba/", out)
        self.assertNotIn("would delete saves/tester/gba/\n", out)
        self.assertEqual(self.keys(), before)

    def test_needs_a_terminal(self):
        self.retroarch()
        with mock.patch.object(ui, "has_terminal", lambda: False):
            code, _, err = self.run_cmd("saves", "manage")
        self.assertEqual(code, 2)
        self.assertIn("`saves manage` needs a terminal", err)


if __name__ == "__main__":
    unittest.main()
