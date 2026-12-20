import contextlib
import io
import json
import os
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

import helpers
from sync_roms import commands, local_ca, spruce_emu, spruce_syncthing, store, usersettings


class Data(unittest.TestCase):
    def test_shape(self):
        d = spruce_syncthing.data()
        self.assertTrue(isinstance(d["note"], str) and d["note"])
        systems = {s["bucket"]: s for s in store.repo_json("systems")}
        folders = {}
        for system, core in d["cores"].items():
            self.assertIn(system, systems)
            self.assertTrue(isinstance(core, str) and core)
            folders.setdefault(systems[system]["folders"].get("spruce"), set()).add(core)
        for folder, cores in folders.items():
            self.assertEqual(len(cores), 1, folder)
        sections = store.repo_json("spruce-settings")["sections"]
        for section, keys in d["spruce"]["settings"].items():
            for key, value in keys.items():
                self.assertIn(key, sections.get(section, []))
                self.assertIsInstance(value, str)
        for core in d["cores"].values():
            self.assertIn(core, d["esde_labels"])
        for value in d["retroarch"].values():
            self.assertIsInstance(value, str)


class Setting(helpers.DataDir):
    ENABLE = ("Network Settings", "enableSyncthing", "True")

    def test_on_by_default(self):
        self.assertTrue(spruce_syncthing.enabled())
        usersettings.save_settings({"syncthing": False})
        self.assertFalse(spruce_syncthing.enabled())
        usersettings.save_settings({"syncthing": True})
        self.assertTrue(spruce_syncthing.enabled())

    def test_forced_settings_skip_syncthing_without_wifi(self):
        store.write_cards({"c": {"device": "anbernic-rg-28xx", "layout": "spruce"}})
        self.assertNotIn(self.ENABLE, spruce_syncthing.forced_settings("c"))
        store.write_cards({"c": {"device": "anbernic-rg-sp", "layout": "spruce"}})
        self.assertIn(self.ENABLE, spruce_syncthing.forced_settings("c"))
        usersettings.save_settings({"syncthing": False})
        self.assertEqual(spruce_syncthing.forced_settings("c"), [])

    def test_device_name_settings_with_syncthing_on_or_off(self):
        names = [("Network Settings", "hostnameSource", "custom"), ("Network Settings", "hostname", "my-card")]
        store.write_cards({"my card": {"device": "anbernic-rg-sp", "layout": "spruce"}})
        self.assertEqual(spruce_syncthing.device_name_settings("my card"), names)
        self.assertFalse([i for i in names if i in spruce_syncthing.forced_settings("my card")])
        self.assertFalse({i[:2] for i in names} & spruce_syncthing.forced_keys())
        usersettings.save_settings({"syncthing": False})
        self.assertEqual(spruce_syncthing.device_name_settings("my card"), names)
        store.write_cards({"my card": {"device": "anbernic-rg-28xx", "layout": "spruce"}})
        self.assertEqual(spruce_syncthing.device_name_settings("my card"), [])

    def test_device_name_settings_skip_a_name_with_no_host(self):
        store.write_cards({"日本": {"device": "anbernic-rg-sp", "layout": "spruce"}})
        with mock.patch.object(local_ca, "_NO_HOST", set()), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(spruce_syncthing.device_name_settings("日本"), [])
        self.assertIn("no letter or digit", err.getvalue())

    def test_slow_device_starts_off_and_the_card_overrides(self):
        store.write_cards({"c": {"device": "miyoo-mini-flip", "layout": "spruce"}, "d": {"device": "anbernic-rg-sp", "layout": "spruce"}})
        self.assertFalse(spruce_syncthing.enabled("c"))
        self.assertEqual(spruce_syncthing.forced_settings("c"), [])
        self.assertTrue(spruce_syncthing.enabled("d"))
        cards = store.load_cards()
        spruce_syncthing.set_enabled(cards["c"], True)
        spruce_syncthing.set_enabled(cards["d"], False)
        self.assertEqual((cards["c"]["syncthing"], cards["d"]["syncthing"]), (True, False))
        store.write_cards(cards)
        self.assertTrue(spruce_syncthing.enabled("c"))
        self.assertFalse(spruce_syncthing.enabled("d"))
        self.assertEqual(spruce_syncthing.forced_settings("d"), [])
        spruce_syncthing.set_enabled(cards["d"], True)  # the default again: no field
        self.assertNotIn("syncthing", cards["d"])
        usersettings.save_settings({"syncthing": False})  # the setting wins over a card
        self.assertFalse(spruce_syncthing.enabled("c"))

    def test_toggle_in_the_card_editor(self):
        from sync_roms import cardedit
        store.write_cards({"c": {"device": "miyoo-mini-flip", "layout": "spruce"}})
        self.assertTrue(cardedit.toggle_syncthing("c"))
        self.assertIs(store.load_cards()["c"]["syncthing"], True)
        self.assertFalse(cardedit.toggle_syncthing("c"))
        self.assertNotIn("syncthing", store.load_cards()["c"])

    def test_config_set_takes_it(self):
        self.assertIs(commands.config_value("syncthing", "false"), False)


SERVER = "ABCDEFG-HIJKLMN-OPQRSTU-VWXYZ23-4567ABC-DEFGHIJ-KLMNOPQ-RSTUVWX"
SETTING = {"id": SERVER.lower(), "folders": {"saves": "jkx7j-mnlfo", "states": "w5nqg-xmpq6"}}
HASH = "$2a$10$Eycxnvj3BtN8fq7suC4.W.ZrDRyH6fgN/pFY.LrOJCG6xIBeDSxdO"
USER_HASH = "$2y$10$" + "a1B2c3D4e5F6g7H8i9J0k." + "L" * 31
OTHER_HASH = "$2y$10$" + "z9Y8x7W6v5U4t3S2r1Q0p." + "M" * 31


class Config(helpers.DataDir):
    def server(self, setting=SETTING):
        usersettings.save_settings({"syncthing_server": setting})
        return spruce_syncthing.server()

    def test_data_has_folders(self):
        folders = spruce_syncthing.data()["spruce"]["folders"]
        self.assertEqual(set(folders), {"saves", "states"})
        for folder in folders.values():
            self.assertTrue(isinstance(folder["path"], str) and folder["path"])
            self.assertTrue(isinstance(folder["label"], str) and folder["label"])

    def test_data_has_android_ps2_folder(self):
        self.assertEqual(spruce_syncthing.data()["android"]["folders"]["ps2"],
                         {"path": "PS2/memcards", "label": "ps2-memcards"})

    def test_server_ps2_id(self):
        srv = self.server({**SETTING, "folders": {**SETTING["folders"], "ps2": "ps2-memcards"}})
        self.assertEqual(srv["ps2"], "ps2-memcards")
        self.assertEqual([f[0] for f in srv["folders"]], ["saves", "states"])

    def test_data_has_android_n64_folder(self):
        self.assertEqual(spruce_syncthing.data()["android"]["folders"]["n64"],
                         {"path": "N64/GameData", "label": "n64-gamedata"})

    def test_data_has_android_save_folders(self):
        folders = spruce_syncthing.data()["android"]["folders"]
        self.assertEqual(folders["psp-saves"], {"path": "PSP/SAVEDATA", "label": "psp-saves"})
        self.assertEqual(folders["psp-states"], {"path": "PSP/PPSSPP_STATE", "label": "psp-states"})
        self.assertEqual(folders["3ds-saves"], {"path": "3DS/sdmc/Nintendo 3DS", "label": "3ds-saves",
                                                "ignore": ["/*/*/title/0004000e", "/*/*/title/0004008c"]})
        self.assertEqual(folders["3ds-states"], {"path": "3DS/states", "label": "3ds-states"})
        self.assertEqual(folders["nds"], {"path": "NDS", "label": "nds",
                                           "ignore": ["!/*.sav", "!/*.ml[0-9]*", "*"]})

    def test_server_reads_every_android_folder_id(self):
        srv = self.server({**SETTING, "folders": {**SETTING["folders"], "psp-saves": "a", "3ds-states": "b", "nds": "c"}})
        self.assertEqual((srv["psp-saves"], srv["3ds-states"], srv["nds"]), ("a", "b", "c"))
        self.assertIsNone(srv["psp-states"])
        self.assertIsNone(srv["3ds-saves"])

    def test_server_bad_nds_warns(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            srv = self.server({**SETTING, "folders": {**SETTING["folders"], "nds": 5}})
        self.assertIsNone(srv["nds"])
        self.assertIn("folders.nds", err.getvalue())

    def test_server_n64_id(self):
        srv = self.server({**SETTING, "folders": {**SETTING["folders"], "n64": "n64-gamedata"}})
        self.assertEqual(srv["n64"], "n64-gamedata")

    def test_server_without_n64_is_none_and_quiet(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertIsNone(self.server()["n64"])
            self.assertIsNone(self.server({**SETTING, "folders": {**SETTING["folders"], "n64": ""}})["n64"])
        self.assertEqual(err.getvalue(), "")

    def test_server_bad_n64_warns(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            srv = self.server({**SETTING, "folders": {**SETTING["folders"], "n64": 5}})
        self.assertIsNone(srv["n64"])
        self.assertIn("folders.n64", err.getvalue())

    def test_server_without_ps2_is_none_and_quiet(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertIsNone(self.server()["ps2"])
            self.assertIsNone(self.server({**SETTING, "folders": {**SETTING["folders"], "ps2": ""}})["ps2"])
        self.assertEqual(err.getvalue(), "")

    def test_server_bad_ps2_warns_and_keeps_saves(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            srv = self.server({**SETTING, "folders": {**SETTING["folders"], "ps2": 5}})
        self.assertIsNone(srv["ps2"])
        self.assertEqual(len(srv["folders"]), 2)
        self.assertIn("folders.ps2", err.getvalue())

    def test_server_unset_is_none(self):
        self.assertIsNone(spruce_syncthing.server())

    def test_server_parsed(self):
        srv = self.server()
        self.assertEqual(srv["id"], SERVER)
        self.assertEqual(srv["address"], "dynamic")
        self.assertEqual(srv["folders"][0], ("saves", "jkx7j-mnlfo", "ra-saves", "/mnt/SDCARD/Saves/saves"))
        self.assertEqual(srv["folders"][1], ("states", "w5nqg-xmpq6", "ra-states", "/mnt/SDCARD/Saves/states"))
        self.assertEqual(self.server({**SETTING, "address": "tcp://h:22000"})["address"], "tcp://h:22000")

    def test_server_malformed_warns_and_is_none(self):
        bad = [{**SETTING, "id": "nope"}, {**SETTING, "id": 5},
               {"id": SERVER, "folders": {"saves": "a"}},
               {"id": SERVER, "folders": {"saves": "a", "states": ""}},
               {"id": SERVER, "folders": ["saves"]},
               {**SETTING, "address": ""}, {**SETTING, "address": 3}, ["x"]]
        for setting in bad:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertIsNone(self.server(setting), setting)
            self.assertEqual(err.getvalue().count("syncthing_server in settings.json"), 1, setting)

    def fresh(self):
        return spruce_syncthing.merge_config(None, self.server())

    def test_fresh_config_with_login_merges_again_unchanged(self):
        text, _, _ = spruce_syncthing.merge_config(None, self.server(), ("k", USER_HASH))
        again, lines, warnings = spruce_syncthing.merge_config(text, self.server(), ("k", USER_HASH))
        self.assertEqual((again, lines, warnings), (None, [], []))

    def test_fresh_config(self):
        text, lines, warnings = self.fresh()
        root = ET.fromstring(text)
        self.assertEqual(root.tag, "configuration")
        gui = root.find("gui")
        self.assertEqual(gui.findtext("address"), "0.0.0.0:8384")
        self.assertEqual(gui.findtext("user"), "spruce")
        self.assertEqual(gui.findtext("password"), HASH)
        self.assertEqual(root.findtext("options/listenAddress"), "default")
        device = root.find("device")
        self.assertEqual((device.get("id"), device.get("name")), (SERVER, "server"))
        self.assertEqual(device.findtext("address"), "dynamic")
        folders = root.findall("folder")
        self.assertEqual([f.get("id") for f in folders], ["jkx7j-mnlfo", "w5nqg-xmpq6"])
        for f in folders:
            self.assertEqual(f.get("type"), "sendreceive")
            self.assertEqual([d.get("id") for d in f.findall("device")], [SERVER])
            self.assertEqual(f.findtext("modTimeWindowS"), "2")
            self.assertEqual(f.findtext("ignorePerms"), "true")
            self.assertEqual(f.findtext("maxConflicts"), "0")
            self.assertEqual(f.find("versioning").get("type"), "simple")
            self.assertEqual(f.find("versioning/param").attrib, {"key": "keep", "val": "5"})
        self.assertEqual(folders[0].get("path"), "/mnt/SDCARD/Saves/saves")
        self.assertEqual(folders[0].get("label"), "ra-saves")
        self.assertEqual(lines[0], "   config.xml: new config")
        self.assertEqual(warnings, [])
        self.assertTrue(text.endswith("\n"))

    OLD = ('<configuration version="37"><folder id="other" label="o" path="/mnt/SDCARD/Other" type="sendreceive">'
           '<device id="MINE"/></folder><device id="MINE" name="me"><address>dynamic</address></device>'
           '<gui enabled="true"><apikey>KEY</apikey></gui></configuration>')

    def test_merge_keeps_other_content(self):
        srv = self.server()
        text, lines, warnings = spruce_syncthing.merge_config(self.OLD, srv)
        root = ET.fromstring(text)
        self.assertEqual([f.get("id") for f in root.findall("folder")], ["other", "jkx7j-mnlfo", "w5nqg-xmpq6"])
        self.assertEqual([d.get("id") for d in root.findall("device")], ["MINE", SERVER])
        self.assertEqual(root.findtext("gui/apikey"), "KEY")
        self.assertIn("   config.xml: server device", lines)
        self.assertIn("   config.xml: folder ra-saves at /mnt/SDCARD/Saves/saves", lines)
        self.assertNotIn("   config.xml: new config", lines)
        self.assertEqual(warnings, [])

    def existing(self, path="/mnt/SDCARD/Saves/saves", window="0"):
        return ('<configuration><folder id="jkx7j-mnlfo" label="x" path="%s" type="sendreceive">'
                '<device id="MINE"/><modTimeWindowS>%s</modTimeWindowS></folder></configuration>' % (path, window))

    def test_merge_existing_folder_same_path(self):
        text, lines, warnings = spruce_syncthing.merge_config(self.existing(), self.server())
        folder = ET.fromstring(text).findall("folder")[0]
        self.assertEqual([d.get("id") for d in folder.findall("device")], ["MINE", SERVER])
        self.assertEqual(folder.findtext("modTimeWindowS"), "2")
        self.assertEqual(len(folder.findall("modTimeWindowS")), 1)
        self.assertNotIn("   config.xml: folder ra-saves at /mnt/SDCARD/Saves/saves", lines)
        self.assertIn("   config.xml: ra-saves modTimeWindowS = 2", lines)
        self.assertIn("   config.xml: ra-saves ignorePerms = true", lines)
        self.assertIn("   config.xml: ra-saves maxConflicts = 0", lines)
        self.assertIn("   config.xml: ra-saves versioning = simple, keep 5", lines)
        self.assertEqual(folder.get("label"), "ra-saves")
        self.assertIn("   config.xml: jkx7j-mnlfo label = ra-saves", lines)
        again, lines, _ = spruce_syncthing.merge_config(text, self.server())
        self.assertIsNone(again)
        self.assertEqual(len(ET.fromstring(text).findall("folder")[0].findall("versioning")), 1)
        self.assertEqual(warnings, [])

    def test_merge_relabels_only_the_label(self):
        fresh, _, _ = self.fresh()
        old = fresh.replace('label="ra-saves"', 'label="RetroArch saves"')
        self.assertNotEqual(old, fresh)
        text, lines, warnings = spruce_syncthing.merge_config(old, self.server())
        self.assertEqual((lines, warnings), (["   config.xml: jkx7j-mnlfo label = ra-saves"], []))
        self.assertEqual(ET.fromstring(text).findall("folder")[0].get("label"), "ra-saves")
        self.assertEqual(spruce_syncthing.merge_config(text, self.server()), (None, [], []))

    def test_merge_folder_at_other_path_warns(self):
        old = self.existing(path="/mnt/SDCARD/Elsewhere")
        text, lines, warnings = spruce_syncthing.merge_config(old, self.server())
        folder = [f for f in ET.fromstring(text).findall("folder") if f.get("id") == "jkx7j-mnlfo"]
        self.assertEqual(len(folder), 1)
        self.assertEqual(folder[0].get("path"), "/mnt/SDCARD/Elsewhere")
        self.assertEqual([d.get("id") for d in folder[0].findall("device")], ["MINE"])
        self.assertEqual(len(warnings), 1)
        for part in ("jkx7j-mnlfo", "/mnt/SDCARD/Elsewhere", "/mnt/SDCARD/Saves/saves"):
            self.assertIn(part, warnings[0])

    def test_merge_folder_path_clash_warns(self):
        old = self.existing().replace("jkx7j-mnlfo", "other-id")
        text, lines, warnings = spruce_syncthing.merge_config(old, self.server())
        ids = [f.get("id") for f in ET.fromstring(text).findall("folder")]
        self.assertNotIn("jkx7j-mnlfo", ids)
        self.assertEqual(len([w for w in warnings if "other-id" in w and "jkx7j-mnlfo" in w and "/mnt/SDCARD/Saves/saves" in w]), 1)

    def test_merge_folder_path_trailing_slash_is_same(self):
        text, lines, warnings = spruce_syncthing.merge_config(self.existing(path="/mnt/SDCARD/Saves/saves/"), self.server())
        self.assertEqual(warnings, [])
        self.assertEqual(ET.fromstring(text).findall("folder")[0].get("path"), "/mnt/SDCARD/Saves/saves/")

    def test_server_id_with_trailing_newline_is_malformed(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertIsNone(self.server({**SETTING, "id": SERVER + "\n"}))
        self.assertIn("ignored", err.getvalue())

    def test_merge_existing_server_device_untouched(self):
        old = ('<configuration><device id="%s" name="mine"><address>tcp://x:1</address></device></configuration>' % SERVER)
        text, lines, _ = spruce_syncthing.merge_config(old, self.server())
        devices = ET.fromstring(text).findall("device")
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].get("name"), "mine")
        self.assertEqual(devices[0].findtext("address"), "tcp://x:1")
        self.assertNotIn("   config.xml: server device", lines)

    def test_merge_unchanged_returns_none(self):
        srv = self.server()
        text = spruce_syncthing.merge_config(self.OLD, srv)[0]
        self.assertEqual(spruce_syncthing.merge_config(text, srv), (None, [], []))
        fresh = spruce_syncthing.merge_config(None, srv)[0]
        self.assertEqual(spruce_syncthing.merge_config(fresh, srv), (None, [], []))

    def test_merge_unparsable_warns(self):
        new, lines, warnings = spruce_syncthing.merge_config("<configuration", self.server())
        self.assertEqual((new, lines), (None, []))
        self.assertEqual(warnings, ["Saves/syncthing/config/config.xml can't be parsed; Syncthing's config left as it is"])
        login = ("kelsin", USER_HASH)
        self.assertEqual(spruce_syncthing.merge_config("<nope/>", None, login),
                         (None, [], ["Saves/syncthing/config/config.xml isn't a Syncthing config; Syncthing's config left as it is"]))

    LOGIN = ("kelsin", USER_HASH)

    def test_fresh_config_with_login(self):
        text = spruce_syncthing.merge_config(None, self.server(), self.LOGIN)[0]
        gui = ET.fromstring(text).find("gui")
        self.assertEqual(gui.findtext("user"), "kelsin")
        self.assertEqual(gui.findtext("password"), USER_HASH)
        self.assertEqual(gui.findtext("address"), "0.0.0.0:8384")

    def test_fresh_config_without_login_keeps_default(self):
        gui = ET.fromstring(spruce_syncthing.merge_config(None, self.server(), None)[0]).find("gui")
        self.assertEqual((gui.findtext("user"), gui.findtext("password")), ("spruce", HASH))

    def test_merge_replaces_default_login(self):
        srv = self.server()
        old = spruce_syncthing.merge_config(None, srv)[0]
        text, lines, warnings = spruce_syncthing.merge_config(old, srv, self.LOGIN)
        root = ET.fromstring(text)
        self.assertEqual(root.findtext("gui/user"), "kelsin")
        self.assertEqual(root.findtext("gui/password"), USER_HASH)
        self.assertEqual(root.findtext("gui/address"), "0.0.0.0:8384")
        self.assertEqual(lines, ["   config.xml: GUI login"])
        self.assertEqual(warnings, [])
        text, lines, _ = spruce_syncthing.merge_config(self.OLD, srv, self.LOGIN)
        root = ET.fromstring(text)
        self.assertIn("   config.xml: GUI login", lines)
        self.assertIn("   config.xml: server device", lines)
        self.assertEqual(len(root.findall("folder")), 3)

    def test_merge_right_login_untouched(self):
        srv = self.server()
        old = spruce_syncthing.merge_config(None, srv)[0].replace(">spruce<", ">kelsin<").replace(
            HASH, USER_HASH)
        self.assertEqual(spruce_syncthing.merge_config(old, srv, self.LOGIN), (None, [], []))

    def test_merge_login_creates_gui_elements(self):
        for old in ('<configuration><device id="MINE"/></configuration>',
                    '<configuration><gui enabled="true"><address>1.2.3.4:8384</address></gui></configuration>'):
            text, lines, _ = spruce_syncthing.merge_config(old, None, self.LOGIN)
            root = ET.fromstring(text)
            self.assertEqual(len(root.findall("gui")), 1, old)
            self.assertEqual(root.findtext("gui/user"), "kelsin")
            self.assertEqual(root.findtext("gui/password"), USER_HASH)
            self.assertEqual(lines, ["   config.xml: GUI login"])
        self.assertEqual(root.findtext("gui/address"), "1.2.3.4:8384")

    def test_merge_login_only(self):
        text, lines, _ = spruce_syncthing.merge_config(self.OLD, None, self.LOGIN)
        root = ET.fromstring(text)
        self.assertEqual([d.get("id") for d in root.findall("device")], ["MINE"])
        self.assertEqual([f.get("id") for f in root.findall("folder")], ["other"])
        self.assertEqual(root.findtext("gui/apikey"), "KEY")
        self.assertEqual(root.findtext("gui/user"), "kelsin")
        self.assertEqual(lines, ["   config.xml: GUI login"])
        self.assertEqual(spruce_syncthing.merge_config(text, None, self.LOGIN), (None, [], []))


class Card(helpers.CardDir):
    FIELD = "spruce_emu"

    def setUp(self):
        super().setUp()
        store.write_cards({"c": {"device": "anbernic-rg-sp", "layout": "spruce"}})

    def put(self, rel, text):
        path = self.cp(*rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path

    def read(self, rel):
        with open(self.cp(*rel.split("/")), encoding="utf-8", newline="") as f:
            return f.read()

    def run_sync(self, layout="spruce", dry_run=False, failures=0, card="c"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = spruce_syncthing.run(card, layout, self.card, dry_run)
        self.assertEqual(code, failures)
        return out.getvalue()

    def emu(self, **extra):
        config = {"menuOptions": {"Emulator_64": {"options": ["mednafen_supafaust", "snes9x"], "selected": "mednafen_supafaust"},
                                  "Emulator_32": {"options": ["snes9x2010"], "selected": "snes9x2010"}}, **extra}
        return json.dumps(config, indent=2) + "\n"

    CFG = 'autosave_interval = "0"\nsort_savefiles_enable="true"\nother = "1"\n'

    def test_sets_the_core_in_every_entry_that_offers_it(self):
        self.put("Emu/SFC/config.json", self.emu(ignoreList=["x.zip"]))
        out = self.run_sync()
        text = self.read("Emu/SFC/config.json")
        data = json.loads(text)
        self.assertEqual(data["menuOptions"]["Emulator_64"]["selected"], "snes9x")
        self.assertEqual(data["menuOptions"]["Emulator_32"]["selected"], "snes9x2010")
        self.assertEqual(data["ignoreList"], ["x.zip"])
        self.assertIn('\n  "menuOptions"', text)
        self.assertTrue(text.endswith("\n"))
        self.assertIn("Emu/SFC: snes9x", out)

    def test_entries_lists_unchanged_too(self):
        self.put("Emu/SFC/config.json", self.emu())
        self.put("Saves/ra-configs/retroarch-A.cfg", 'autosave_interval = "10"\nother = "1"\n')
        found = {(e.where, e.key): e for e in spruce_syncthing.entries("c", self.card)}
        core = found[("Emu/SFC/config.json", "core")]
        self.assertEqual((core.old, core.new), ("mednafen_supafaust", "snes9x"))
        same = found[("Saves/ra-configs/retroarch-A.cfg", "autosave_interval")]
        self.assertEqual((same.old, same.new), ("10", "10"))
        added = found[("Saves/ra-configs/retroarch-A.cfg", "savestates_in_content_dir")]
        self.assertEqual((added.old, added.new), (None, "false"))
        self.assertFalse(any(e.secret for e in found.values()))

    def test_entries_empty_when_off(self):
        usersettings.save_settings({"syncthing": False})
        self.put("Emu/SFC/config.json", self.emu())
        self.assertEqual(spruce_syncthing.entries("c", self.card), [])

    def entries_err(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            found = spruce_syncthing.entries("c", self.card)
        return found, err.getvalue()

    def test_entries_warn_like_run(self):
        self.put("Emu/SFC/config.json", "{nope")
        path = self.cp("Saves", "ra-configs", "retroarch-A.cfg")
        os.makedirs(os.path.dirname(path))
        with open(path, "wb") as f:
            f.write(b"\xff\xfe = bad")
        found, err = self.entries_err()
        self.assertEqual([e.key for e in found], ["certificate"])
        self.assertIn("Emu/SFC/config.json can't be read; its core left as it is", err)
        self.assertIn("Saves/ra-configs/retroarch-A.cfg can't be read; its save settings left as they are", err)

    def test_entries_warn_without_a_cfg(self):
        self.assertIn("Saves/ra-configs has no retroarch-*.cfg yet", self.entries_err()[1])

    def test_reason_kept_without_server(self):
        self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
        self.assertIn("🔄 Syncthing: set 7 setting(s) so saves and states sync", self.run_sync())

    def test_missing_emu_config_is_skipped_quietly(self):
        self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
        self.assertNotIn("Emu/", self.run_sync())
        self.assertFalse(os.path.exists(self.cp("Emu")))

    def test_unreadable_emu_config_warns(self):
        self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
        self.put("Emu/SFC/config.json", "{nope")
        self.assertIn("Emu/SFC/config.json can't be read; its core left as it is", self.run_sync())
        self.assertEqual(self.read("Emu/SFC/config.json"), "{nope")

    def test_non_utf8_emu_config_warns(self):
        self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
        path = self.cp("Emu", "SFC", "config.json")
        os.makedirs(os.path.dirname(path))
        with open(path, "wb") as f:
            f.write(b"\xff\xfe{}")
        self.assertIn("Emu/SFC/config.json can't be read; its core left as it is", self.run_sync())

    def test_retroarch_cfg_keys_replaced_and_appended(self):
        self.put("Saves/ra-configs/retroarch-Anbernic.cfg", self.CFG)
        self.run_sync()
        lines = self.read("Saves/ra-configs/retroarch-Anbernic.cfg").splitlines()
        self.assertEqual(lines.count('autosave_interval = "10"'), 1)
        self.assertNotIn('autosave_interval = "0"', lines)
        self.assertIn('sort_savefiles_enable="true"', lines)
        self.assertEqual(lines.count('savestates_in_content_dir = "false"'), 1)
        self.assertIn('other = "1"', lines)

    def test_crlf_and_no_trailing_newline_kept(self):
        self.put("Saves/ra-configs/retroarch-A.cfg", 'autosave_interval = "0"\r\nother = "1"')
        self.run_sync()
        text = self.read("Saves/ra-configs/retroarch-A.cfg")
        self.assertTrue(text.startswith('autosave_interval = "10"\r\nother = "1"\r\n'))
        self.assertTrue(text.endswith('\r\n'))
        self.assertNotIn("\n", text.replace("\r\n", ""))

    def test_unreadable_cfg_warns(self):
        path = self.cp("Saves", "ra-configs", "retroarch-A.cfg")
        os.makedirs(os.path.dirname(path))
        with open(path, "wb") as f:
            f.write(b"\xff\xfe = bad")
        self.assertIn("Saves/ra-configs/retroarch-A.cfg can't be read; its save settings left as they are", self.run_sync())
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"\xff\xfe = bad")

    def test_no_cfg_warns(self):
        self.assertIn("Saves/ra-configs has no retroarch-*.cfg yet", self.run_sync())

    def test_second_run_writes_and_prints_nothing(self):
        self.put("Emu/SFC/config.json", self.emu())
        self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
        self.assertIn("Syncthing", self.run_sync())
        before = {rel: self.read(rel) for rel in ("Emu/SFC/config.json", "Saves/ra-configs/retroarch-A.cfg")}
        self.assertEqual(self.run_sync(), "")
        self.assertEqual(before, {rel: self.read(rel) for rel in before})

    def test_off_leaves_the_card_identical(self):
        usersettings.save_settings({"syncthing": False})
        self.put("Emu/SFC/config.json", self.emu())
        self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
        before = self.snapshot(), self.read("Emu/SFC/config.json"), self.read("Saves/ra-configs/retroarch-A.cfg")
        self.assertEqual(self.run_sync(), "")
        self.assertEqual(before, (self.snapshot(), self.read("Emu/SFC/config.json"), self.read("Saves/ra-configs/retroarch-A.cfg")))

    def test_other_layouts_untouched(self):
        self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
        self.assertEqual(self.run_sync("muos"), "")
        self.assertEqual(self.read("Saves/ra-configs/retroarch-A.cfg"), self.CFG)

    def test_dry_run_writes_nothing_and_lists(self):
        self.put("Emu/SFC/config.json", self.emu())
        self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
        out = self.run_sync(dry_run=True)
        self.assertIn("would set for Syncthing", out)
        self.assertIn("Emu/SFC: snes9x", out)
        self.assertIn("retroarch-A.cfg: autosave_interval = 10", out)
        self.assertEqual(self.read("Saves/ra-configs/retroarch-A.cfg"), self.CFG)
        self.assertEqual(self.read("Emu/SFC/config.json"), self.emu())

    CONF = "Saves/syncthing/config/config.xml"

    def set_server(self):
        usersettings.save_settings({"syncthing_server": SETTING})

    def test_fresh_config_written(self):
        self.set_server()
        os.makedirs(self.cp("Saves"))
        out = self.run_sync()
        self.assertIn("config.xml: new config", out)
        self.assertIn("🔄 Syncthing: set 4 setting(s) so saves and states sync", out)
        root = ET.fromstring(self.read(self.CONF))
        self.assertEqual([f.get("id") for f in root.findall("folder")], ["jkx7j-mnlfo", "w5nqg-xmpq6"])
        self.assertTrue(os.path.isdir(self.cp("Saves", "saves", ".stfolder")))
        self.assertTrue(os.path.isdir(self.cp("Saves", "states", ".stfolder")))

    def test_no_saves_folder_warns(self):
        self.set_server()
        self.assertIn("spruceOS isn't installed", self.run_sync())
        self.assertFalse(os.path.exists(self.cp("Saves")))

    def test_existing_config_merged(self):
        self.set_server()
        self.put(self.CONF, "<configuration><device id=\"MINE\"/></configuration>")
        self.run_sync()
        root = ET.fromstring(self.read(self.CONF))
        self.assertEqual([d.get("id") for d in root.findall("device")], ["MINE", SERVER])
        self.assertEqual(len(root.findall("folder")), 2)

    def test_no_wifi_device_skipped(self):
        self.set_server()
        store.write_cards({"c": {"device": "miyoo-mini", "layout": "spruce"}})
        os.makedirs(self.cp("Saves"))
        self.assertNotIn("config.xml", self.run_sync())
        self.assertFalse(os.path.exists(self.cp(*self.CONF.split("/"))))

    def test_unset_setting_skipped(self):
        os.makedirs(self.cp("Saves"))
        self.assertNotIn("config.xml: new config", self.run_sync())
        self.assertFalse(os.path.exists(self.cp(*self.CONF.split("/"))))
        self.assertTrue(os.path.exists(self.cp(*self.CERT.split("/"))))
        self.assertTrue(os.path.exists(self.cp(*self.KEY.split("/"))))
        self.assertEqual(sorted(os.listdir(self.cp("Saves", "syncthing", "config"))), ["https-cert.pem", "https-key.pem"])

    CERT = "Saves/syncthing/config/https-cert.pem"
    KEY = "Saves/syncthing/config/https-key.pem"

    def test_certificate_written_and_tls_on(self):
        self.set_server()
        os.makedirs(self.cp("Saves"))
        out = self.run_sync()
        pem, key, _, _ = local_ca.ensure_device_cert("c")
        self.assertEqual(self.read(self.CERT), pem.decode())
        self.assertEqual(self.read(self.KEY), key.decode())
        self.assertEqual(ET.fromstring(self.read(self.CONF)).find("gui").get("tls"), "true")
        self.assertIn("GUI certificate c.local", out)
        self.assertIn("local CA", out)  # made_ca_hint
        self.assertNotIn("GUI certificate", self.run_sync())

    def test_certificate_replaced_when_different_and_tls_fixed(self):
        self.put(self.CONF, '<configuration><gui enabled="true" tls="false"><user>u</user></gui></configuration>')
        self.put(self.CERT, "old")
        self.put(self.KEY, "old")
        out = self.run_sync()
        self.assertEqual(self.read(self.CERT), local_ca.ensure_device_cert("c")[0].decode())
        self.assertEqual(ET.fromstring(self.read(self.CONF)).find("gui").get("tls"), "true")
        self.assertEqual(ET.fromstring(self.read(self.CONF)).findtext("gui/user"), "u")
        self.assertIn("GUI certificate", out)

    def test_certificate_dry_run_makes_nothing(self):
        os.makedirs(self.cp("Saves"))
        out = self.run_sync(dry_run=True)
        self.assertIn("   Syncthing: GUI certificate c.local (https-cert.pem, https-key.pem)", out)
        self.assertFalse(os.path.exists(self.cp(*self.CONF.split("/"))))
        self.assertFalse(os.path.exists(self.cp(*self.CERT.split("/"))))
        self.assertFalse(os.path.exists(local_ca.cert_paths("c")[0]))
        self.assertFalse(os.path.exists(local_ca._paths()[0]))

    def damage_ca(self, half):
        local_ca.ensure_ca()
        if half:
            os.remove(local_ca._paths()[1])
        else:
            with open(local_ca._paths()[0], "w") as f:
                f.write("garbage")

    def test_damaged_or_half_ca_warns_counts_and_skips_tls(self):
        for half in (False, True):
            with self.subTest(half=half):
                for path in local_ca._paths():
                    if os.path.exists(path):
                        os.remove(path)
                self.damage_ca(half)
                self.put(self.CONF, '<configuration><gui enabled="true" tls="false"><user>u</user></gui></configuration>')
                self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
                out = self.run_sync(failures=1)
                self.assertIn("Syncthing's GUI certificate isn't set", out)
                self.assertIn(store.data_dir(), out)
                self.assertFalse(os.path.exists(self.cp(*self.CERT.split("/"))))
                self.assertEqual(ET.fromstring(self.read(self.CONF)).find("gui").get("tls"), "false")
                self.assertIn('autosave_interval = "10"', self.read("Saves/ra-configs/retroarch-A.cfg"))

    def test_card_name_with_no_host_skips_the_certificate(self):
        store.write_cards({"日本": {"device": "anbernic-rg-sp", "layout": "spruce"}})
        self.put(self.CONF, '<configuration><gui enabled="true" tls="false"/></configuration>')
        with mock.patch.object(local_ca, "_NO_HOST", set()):
            out = self.run_sync(card="日本")
            self.assertEqual(out.count("no letter or digit"), 1)
            self.assertFalse(os.path.exists(self.cp(*self.CERT.split("/"))))
            self.assertEqual(ET.fromstring(self.read(self.CONF)).find("gui").get("tls"), "false")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse([e for e in spruce_syncthing.entries("日本", self.card) if e.key in ("certificate", "gui tls")])

    def test_no_certificate_without_wifi_or_when_off(self):
        os.makedirs(self.cp("Saves"))
        store.write_cards({"c": {"device": "miyoo-mini", "layout": "spruce"}})
        self.run_sync()
        usersettings.save_settings({"syncthing": False})
        store.write_cards({"c": {"device": "anbernic-rg-sp", "layout": "spruce"}})
        self.run_sync()
        self.assertFalse(os.path.exists(self.cp(*self.CERT.split("/"))))

    def test_dry_run_writes_nothing_config(self):
        self.set_server()
        os.makedirs(self.cp("Saves"))
        out = self.run_sync(dry_run=True)
        self.assertIn("would set for Syncthing", out)
        self.assertIn("config.xml: new config", out)
        self.assertFalse(os.path.exists(self.cp(*self.CONF.split("/"))))
        self.assertFalse(os.path.exists(self.cp("Saves", "saves")))

    def test_second_sync_quiet_config(self):
        self.set_server()
        os.makedirs(self.cp("Saves"))
        self.run_sync()
        self.assertNotIn("config.xml", self.run_sync())

    def test_bad_setting_still_applies_cores(self):
        usersettings.save_settings({"syncthing_server": {"id": "nope"}})
        self.put("Saves/ra-configs/retroarch-A.cfg", self.CFG)
        out = self.run_sync()
        self.assertIn("syncthing_server in settings.json is ignored", out)
        self.assertIn('autosave_interval = "10"', self.read("Saves/ra-configs/retroarch-A.cfg"))
        self.assertFalse(os.path.exists(self.cp(*self.CONF.split("/"))))

    def test_entries_list_config(self):
        self.set_server()
        os.makedirs(self.cp("Saves"))
        with contextlib.redirect_stderr(io.StringIO()):  # no retroarch-*.cfg on this card
            found = {(e.where, e.key): e for e in spruce_syncthing.entries("c", self.card)}
        server = found[(self.CONF, "server")]
        self.assertEqual((server.old, server.new), (None, SERVER))
        saves = found[(self.CONF, "ra-saves")]
        self.assertEqual((saves.old, saves.new), (None, "/mnt/SDCARD/Saves/saves"))
        shared = found[(self.CONF, "ra-saves shared with server")]
        self.assertEqual((shared.old, shared.new), (None, "yes"))
        window = found[(self.CONF, "ra-saves modTimeWindowS")]
        self.assertEqual((window.old, window.new), (None, "2"))
        label = found[(self.CONF, "ra-saves label")]
        self.assertEqual((label.old, label.new), (None, "ra-saves"))
        self.run_sync()
        with contextlib.redirect_stderr(io.StringIO()):
            found = {(e.where, e.key): e for e in spruce_syncthing.entries("c", self.card)}
        self.assertEqual(found[(self.CONF, "ra-saves shared with server")].old, "yes")
        self.assertEqual(found[(self.CONF, "ra-saves modTimeWindowS")].old, "2")
        self.assertEqual(found[(self.CONF, "server")].old, SERVER)
        self.assertEqual(found[(self.CONF, "ra-saves")].old, "/mnt/SDCARD/Saves/saves")
        self.assertEqual(found[(self.CONF, "ra-saves label")].old, "ra-saves")

    def cert_entries(self):
        with contextlib.redirect_stderr(io.StringIO()):
            return {e.key: e for e in spruce_syncthing.entries("c", self.card)
                    if e.key in ("certificate", "gui tls")}

    def test_entries_list_certificate_without_making_one(self):
        os.makedirs(self.cp("Saves"))
        found = self.cert_entries()
        self.assertEqual((found["certificate"].old, found["certificate"].new), (None, "c.local"))
        self.assertNotIn("gui tls", found)  # no config of ours is written
        self.assertFalse(os.path.exists(local_ca.cert_paths("c")[0]))
        self.assertFalse(os.path.exists(local_ca._paths()[0]))

    def test_entries_certificate_and_tls_old_values(self):
        self.put(self.CONF, '<configuration><gui enabled="true" tls="false"/></configuration>')
        self.put(self.CERT, "other")
        found = self.cert_entries()
        self.assertEqual(found["certificate"].old, "another certificate")
        self.assertEqual((found["gui tls"].old, found["gui tls"].new), ("false", "true"))
        self.run_sync()
        found = self.cert_entries()
        self.assertEqual(found["certificate"].old, "c.local")
        self.assertEqual(found["gui tls"].old, "true")

    def test_entries_tls_with_a_server_and_no_config(self):
        self.set_server()
        os.makedirs(self.cp("Saves"))
        self.assertEqual(self.cert_entries()["gui tls"].old, None)

    def set_login(self, password_hash=USER_HASH, **extra):
        usersettings.save_settings({"syncthing_gui": {"user": "kelsin", "password_hash": password_hash}, **extra})

    def test_login_without_server_existing_config(self):
        self.set_login()
        self.put(self.CONF, '<configuration><gui enabled="true"><address>0.0.0.0:8384</address><user>spruce</user>'
                 '<password>%s</password></gui></configuration>' % HASH)
        out = self.run_sync()
        self.assertIn("🔄 Syncthing: set 3 setting(s)\n", out)
        root = ET.fromstring(self.read(self.CONF))
        self.assertEqual(root.findtext("gui/user"), "kelsin")
        self.assertEqual(root.findtext("gui/password"), USER_HASH)
        self.assertEqual(root.findall("device"), [])
        self.assertEqual(root.findall("folder"), [])

    def test_login_without_server_fresh_config(self):
        self.set_login()
        os.makedirs(self.cp("Saves"))
        out = self.run_sync()
        self.assertIn("config.xml: new config", out)
        self.assertIn("🔄 Syncthing: set 2 setting(s)\n", out)
        self.assertNotIn("so saves and states sync", out)
        root = ET.fromstring(self.read(self.CONF))
        self.assertEqual(root.findtext("gui/user"), "kelsin")
        self.assertEqual(root.findtext("gui/password"), USER_HASH)
        self.assertEqual((root.findall("device"), root.findall("folder")), ([], []))
        self.assertFalse(os.path.exists(self.cp("Saves", "saves")))
        self.assertNotIn("config.xml", self.run_sync())

    def test_login_no_wifi_device_skipped(self):
        self.set_login()
        store.write_cards({"c": {"device": "miyoo-mini", "layout": "spruce"}})
        old = '<configuration><gui><user>spruce</user><password>%s</password></gui></configuration>' % HASH
        self.put(self.CONF, old)
        self.assertNotIn("config.xml", self.run_sync())
        self.assertEqual(self.read(self.CONF), old)

    def test_password_never_printed(self):
        self.set_login("$2y$10$" + "s3cretHASH" + "x" * 43, syncthing_server=SETTING)
        os.makedirs(self.cp("Saves"))
        out = self.run_sync(dry_run=True) + self.run_sync()
        self.put(self.CONF, self.read(self.CONF).replace(">kelsin<", ">spruce<"))
        out += self.run_sync()
        self.assertIn("config.xml: GUI login", out)
        self.assertNotIn("s3cretHASH", out)
        self.assertNotIn("$2y$", out)
        with contextlib.redirect_stderr(io.StringIO()):
            found = {(e.where, e.key): e for e in spruce_syncthing.entries("c", self.card)}
        user, password = found[(self.CONF, "gui user")], found[(self.CONF, "gui password")]
        self.assertFalse(user.secret)
        self.assertTrue(password.secret)
        self.assertEqual((user.old, user.new), ("kelsin", "kelsin"))
        self.assertEqual(password.old, password.new)
        self.put(self.CONF, self.read(self.CONF).replace(">kelsin<", ">spruce<").replace(password.old, HASH))
        with contextlib.redirect_stderr(io.StringIO()):
            found = {(e.where, e.key): e for e in spruce_syncthing.entries("c", self.card)}
        self.assertEqual(found[(self.CONF, "gui user")].old, "spruce")
        self.assertNotEqual(found[(self.CONF, "gui password")].old, found[(self.CONF, "gui password")].new)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            from sync_roms import applied
            applied.show(list(found.values()), True)
        self.assertNotIn("s3cretHASH", out.getvalue())
        self.assertNotIn("$2y$", out.getvalue())

    def test_emu_ignore_list_and_core_both_kept_in_one_sync(self):
        # cli.py runs spruce_emu_step (apply) before stage_spruce (this run) in a real sync
        self.put("Emu/SFC/config.json", self.emu())
        plan = spruce_emu.plan(self.card, {"SFC": ["bios.zip"]}, {})
        spruce_emu.apply(plan)
        self.run_sync()
        data = json.loads(self.read("Emu/SFC/config.json"))
        self.assertEqual(data["ignoreList"], ["bios.zip"])
        self.assertEqual(data["menuOptions"]["Emulator_64"]["selected"], "snes9x")


class GuiLogin(helpers.DataDir):
    def gui(self, value):
        usersettings.save_settings({"syncthing_gui": value})
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):
            return spruce_syncthing.gui_login(), err.getvalue()

    def test_unset_is_none(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):
            self.assertIsNone(spruce_syncthing.gui_login())
        self.assertEqual(err.getvalue(), "")

    def test_valid(self):
        login, out = self.gui({"user": "kelsin", "password_hash": USER_HASH})
        self.assertEqual(login, ("kelsin", USER_HASH))
        self.assertEqual(out, "")

    def test_all_minor_letters_valid(self):
        for letter in "aby":
            h = f"$2{letter}$10$" + "A" * 53
            self.assertEqual(self.gui({"user": "k", "password_hash": h})[0], ("k", h))

    def test_malformed_warns_and_ignored(self):
        for value in ("x", {"user": "", "password_hash": USER_HASH}, {"user": "k"},
                      {"user": "k", "password_hash": 5}, {"user": "k", "password_hash": "$2y$10$short"},
                      {"user": "k", "password_hash": "plain"}, {"user": "k", "password_hash": USER_HASH + "x"}):
            login, out = self.gui(value)
            self.assertIsNone(login, value)
            self.assertIn("syncthing_gui in settings.json is ignored", out)

    def test_old_password_shape_names_the_command(self):
        login, out = self.gui({"user": "k", "password": "pw"})
        self.assertIsNone(login)
        self.assertIn("syncthing_gui in settings.json is ignored", out)
        self.assertIn("sync-roms config syncthing-login", out)
        self.assertEqual(out.count("syncthing_gui in settings.json is ignored"), 1)
        self.assertNotRegex(out, r"(?<![\w-])pw(?![\w-])")

    def test_differs_equal(self):
        self.assertFalse(spruce_syncthing.login_differs(("k", USER_HASH), "k", USER_HASH))

    def test_differs_on_user(self):
        self.assertTrue(spruce_syncthing.login_differs(("k", USER_HASH), "spruce", USER_HASH))

    def test_differs_on_hash(self):
        self.assertTrue(spruce_syncthing.login_differs(("k", USER_HASH), "k", OTHER_HASH))

    def test_differs_on_missing(self):
        for stored in (None, "", "pw"):
            self.assertTrue(spruce_syncthing.login_differs(("k", USER_HASH), "k", stored))


if __name__ == "__main__":
    unittest.main()
