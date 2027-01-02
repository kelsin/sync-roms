import contextlib
import io
import os
import tempfile
import zipfile
import unittest
from unittest import mock

import helpers
from test_apk import manifest_bytes
from sync_roms import adb, android, android_access, android_handheld, android_mdns, android_settings, android_syncthing, applied, dosbox_conf, inventory, overlays, raofflineproxy, runtime, s3, settings_apply, store, ui, usersettings

E = applied.Entry


def by_key(entries):
    return {e.key: e for e in entries}


class CfgWanted(helpers.DataDir):
    def test_cfg_wanted_overlay(self):
        d = "/storage/ABCD-1234/Bezels/retroarch"
        self.assertEqual(android_settings.cfg_wanted(d)["overlay_directory"], d)

    def test_cfg_wanted_ra_off_clears(self):
        usersettings.save_settings({"ra_mode": "Hardcore", "ra_username": "bob", "ra_password": "pw"})
        store.update_card("c", retroachievements=False)
        w = android_settings.cfg_wanted(card="c")
        self.assertEqual({k: v for k, v in w.items() if k.startswith("cheevos_")}, android_settings.RA_CLEARED)

    def test_cfg_wanted_ra_off_without_settings(self):
        store.update_card("c", retroachievements=False)
        w = android_settings.cfg_wanted(card="c")
        self.assertEqual({k: v for k, v in w.items() if k.startswith("cheevos_")}, android_settings.RA_CLEARED)

    def test_cfg_entries_ra_off_clears_token(self):
        text = 'cheevos_enable = "true"\ncheevos_username = ""\ncheevos_password = ""\ncheevos_token = "abc"\n'
        entries = android_settings.cfg_entries(text, android_settings.RA_CLEARED)
        self.assertEqual([e.key for e in entries].count("cheevos_token"), 1)
        token = by_key(entries)["cheevos_token"]
        self.assertTrue(applied.changed(token))
        self.assertEqual(token.new, "")
        self.assertTrue(token.secret)
        self.assertEqual(len({e.key for e in entries}), len(entries))

    def test_cfg_entries_ra_off_already_clean(self):
        text = 'cheevos_enable = "false"\ncheevos_username = ""\ncheevos_password = ""\ncheevos_token = ""\n'
        entries = android_settings.cfg_entries(text, android_settings.RA_CLEARED)
        self.assertFalse(any(applied.changed(e) for e in entries))

    def test_cfg_wanted_syncthing_off_for_card(self):
        store.update_card("c", syncthing=False)
        w = android_settings.cfg_wanted(card="c")
        for key in store.repo_json("syncthing")["retroarch"]:
            self.assertNotIn(key, w)
        for key in ("savefile_directory", "savestate_directory", "savestate_auto_save"):
            self.assertNotIn(key, w)

    def test_cfg_wanted_no_overlay(self):
        self.assertNotIn("overlay_directory", android_settings.cfg_wanted())

    def test_cfg_wanted_steamos_skips_hotkeys_and_folders(self):
        w = android_settings.cfg_wanted("/some/overlay", platform="steamos")
        self.assertEqual([k for k in w if k.endswith("_btn")], [])
        for key in ("savefile_directory", "savestate_directory", "overlay_directory"):
            self.assertNotIn(key, w)
        self.assertEqual((w["sort_savefiles_enable"], w["cloud_sync_enable"], w["savestate_auto_load"]), ("true", "false", "true"))

    def test_cfg_wanted_android_unchanged(self):
        self.assertEqual(android_settings.cfg_wanted()["savefile_directory"], android.DEFAULT_SAVES)

    def wanted(self, **settings):
        usersettings.save_settings(settings)
        return android_settings.cfg_wanted()

    def test_by_mode(self):
        self.assertEqual(self.wanted(ra_mode="Disabled")["cheevos_enable"], "false")
        for mode in ("Casual", "Softcore"):
            w = self.wanted(ra_mode=mode)
            self.assertEqual((w["cheevos_enable"], w["cheevos_hardcore_mode_enable"]), ("true", "false"))
        w = self.wanted(ra_mode="Hardcore", ra_username="u", ra_password="p")
        self.assertEqual((w["cheevos_enable"], w["cheevos_hardcore_mode_enable"]), ("true", "true"))
        self.assertEqual((w["cheevos_username"], w["cheevos_password"]), ("u", "p"))
        for settings in ({}, {"ra_mode": "Manual"}):
            w = self.wanted(**settings)
            self.assertNotIn("cheevos_enable", w)
            self.assertNotIn("cheevos_hardcore_mode_enable", w)
            self.assertNotIn("cheevos_username", w)

    def test_hotkeys(self):
        w = android_settings.cfg_wanted()
        expected = {"input_enable_hotkey_btn": "109", "input_exit_emulator_btn": "108", "input_save_state_btn": "103",
                    "input_load_state_btn": "102", "input_toggle_fast_forward_btn": "105",
                    "input_toggle_slowmotion_btn": "104", "input_menu_toggle_btn": "99", "input_fps_toggle_btn": "100",
                    "input_state_slot_decrease_btn": "h0left", "input_state_slot_increase_btn": "h0right",
                    "input_hold_fast_forward_btn": "nul", "input_quit_gamepad_combo": "0",
                    "input_menu_toggle_gamepad_combo": "0", "input_exit_emulator_axis": "nul"}
        self.assertEqual({k: w[k] for k in expected}, expected)

    def test_hotkey_button_from_device(self):
        nova = android_settings.cfg_wanted(device_id="retroid-pocket-nova")
        self.assertEqual(nova["input_enable_hotkey_btn"], "98")
        self.assertEqual(nova["input_exit_emulator_btn"], "108")
        self.assertEqual(android_settings.cfg_wanted(device_id="retroid-pocket-5")["input_enable_hotkey_btn"], "109")

    def test_hotkeys_clear_a_vendor_preset(self):
        text = ('input_enable_hotkey_btn = "109"\ninput_exit_emulator_btn = "108"\ninput_state_slot_decrease_btn = "104"\n'
                'input_state_slot_increase_btn = "105"\ninput_toggle_fast_forward_btn = "96"\ninput_hold_fast_forward_btn = "105"\n')
        wanted = android_settings.cfg_wanted()
        cfg = android.parse_config(android_settings.cfg_apply(text, android_settings.cfg_entries(text, wanted)))
        held = {"99", "100", "102", "103", "104", "105", "108", "h0left", "h0right"}
        for key, value in cfg.items():
            if key.startswith("input_") and key.endswith("_btn") and not key.startswith("input_player") and value in held:
                self.assertEqual(wanted[key], value, key)
        self.assertEqual(cfg["input_hold_fast_forward_btn"], "nul")
        self.assertEqual(cfg["input_state_slot_decrease_btn"], "h0left")

    def test_clears_cloud_sync(self):
        w = self.wanted()
        self.assertEqual({k: w[k] for k in ("cloud_sync_enable", "webdav_url", "webdav_username", "webdav_password")},
                         {"cloud_sync_enable": "false", "webdav_url": "", "webdav_username": "", "webdav_password": ""})
        self.assertEqual(w["savefile_directory"], android.DEFAULT_SAVES)
        self.assertEqual(w["savestate_directory"], android.DEFAULT_STATES)
        self.assertEqual(w["sort_savefiles_enable"], "true")

    def test_syncthing_turns_on_savestate_auto_save_and_load(self):
        w = self.wanted(syncthing=True)
        self.assertEqual((w["savestate_auto_save"], w["savestate_auto_load"]), ("true", "true"))
        self.assertNotIn("savestate_auto_save", self.wanted(syncthing=False))

    def test_without_syncthing(self):
        w = self.wanted(syncthing=False)
        self.assertNotIn("savefile_directory", w)
        self.assertNotIn("sort_savefiles_enable", w)
        self.assertEqual(w["cloud_sync_enable"], "false")


class CfgEntries(unittest.TestCase):
    def test_marks_unchanged(self):
        found = by_key(android_settings.cfg_entries('cloud_sync_enable = "false"\nwebdav_url = "x"\n',
                                                    {"cloud_sync_enable": "false", "webdav_url": "", "webdav_password": ""}))
        self.assertFalse(applied.changed(found["cloud_sync_enable"]))
        self.assertEqual(found["webdav_url"], E("retroarch.cfg", "webdav_url", "x", "", False))
        self.assertEqual(found["webdav_password"], E("retroarch.cfg", "webdav_password", None, "", True))

    def test_username_change_clears_token(self):
        text = 'cheevos_username = "old"\ncheevos_token = "abc"\ncheevos_password = "pw"\n'
        found = by_key(android_settings.cfg_entries(text, {"cheevos_username": "new", "cheevos_password": "pw"}))
        self.assertEqual(found["cheevos_token"], E("retroarch.cfg", "cheevos_token", "abc", "", True))
        self.assertTrue(found["cheevos_password"].secret)
        same = by_key(android_settings.cfg_entries(text, {"cheevos_username": "old"}))
        self.assertNotIn("cheevos_token", same)
        empty = by_key(android_settings.cfg_entries('cheevos_token = ""\n', {"cheevos_username": "new"}))
        self.assertNotIn("cheevos_token", empty)

    def test_apply_keeps_crlf_and_other_lines(self):
        text = 'a = "1"\r\nwebdav_url = "x"\r\nb = "2"\r\n'
        entries = android_settings.cfg_entries(text, {"webdav_url": "", "b": "2"})
        self.assertEqual(android_settings.cfg_apply(text, entries), 'a = "1"\r\nwebdav_url = ""\r\nb = "2"\r\n')

    def test_apply_replaces_every_occurrence_literally(self):
        text = 'a = "1"\r\nwebdav_password = "x"\r\nb = "2"\r\nwebdav_password = "y"\r\n'
        entries = android_settings.cfg_entries(text, {"webdav_password": "p\\1\\g<0>"})
        self.assertEqual(android_settings.cfg_apply(text, entries),
                         'a = "1"\r\nwebdav_password = "p\\1\\g<0>"\r\nb = "2"\r\nwebdav_password = "p\\1\\g<0>"\r\n')

    def test_apply_appends_missing_key(self):
        entries = android_settings.cfg_entries('a = "1"', {"webdav_url": ""})
        self.assertEqual(android_settings.cfg_apply('a = "1"', entries), 'a = "1"\nwebdav_url = ""\n')

    def test_password_skipped_while_a_token_is_stored(self):
        wanted = {"cheevos_username": "u", "cheevos_password": "pw"}
        found = by_key(android_settings.cfg_entries('cheevos_username = "u"\ncheevos_token = "abc"\ncheevos_password = ""\n', wanted))
        self.assertNotIn("cheevos_password", found)
        self.assertFalse(any(applied.changed(e) for e in found.values()))
        found = by_key(android_settings.cfg_entries('cheevos_username = "u"\ncheevos_password = ""\n', wanted))
        self.assertEqual(found["cheevos_password"], E("retroarch.cfg", "cheevos_password", "", "pw", True))


BLOCK = "<alternativeEmulator>\n\t<label>FCEUmm</label>\n</alternativeEmulator>\n"


class Gamelist(unittest.TestCase):
    def test_replaces_existing_label(self):
        text = '<?xml version="1.0"?>\n<alternativeEmulator>\n\t<label>Nestopia</label>\n</alternativeEmulator>\n<gameList />\n'
        entry = android_settings.gamelist_entry("nes", text, "FCEUmm")
        self.assertEqual(entry, E("ES-DE/gamelists/nes/gamelist.xml", "alternativeEmulator", "Nestopia", "FCEUmm", False))
        self.assertEqual(android_settings.gamelist_apply(text, "FCEUmm"), '<?xml version="1.0"?>\n' + BLOCK + "<gameList />\n")

    def test_inserts_before_gamelist(self):
        text = '<?xml version="1.0"?>\r\n<gameList>\r\n</gameList>\r\n'
        self.assertIsNone(android_settings.gamelist_entry("nes", text, "FCEUmm").old)
        self.assertEqual(android_settings.gamelist_apply(text, "FCEUmm"),
                         '<?xml version="1.0"?>\r\n' + BLOCK.replace("\n", "\r\n") + "<gameList>\r\n</gameList>\r\n")
        self.assertEqual(android_settings.gamelist_apply("<gameList />\n", "FCEUmm"), BLOCK + "<gameList />\n")

    def test_creates_missing_file(self):
        self.assertIsNone(android_settings.gamelist_entry("nes", None, "FCEUmm").old)
        self.assertEqual(android_settings.gamelist_apply(None, "Snes9x & Co"),
                         '<?xml version="1.0"?>\n' + BLOCK.replace("FCEUmm", "Snes9x &amp; Co") + "<gameList />\n")

    def test_empty_file_is_made(self):
        for text in ("", " \n"):
            self.assertEqual(android_settings.gamelist_apply(text, "FCEUmm"), android_settings.gamelist_apply(None, "FCEUmm"))

    def test_unchanged_label_unescaped(self):
        text = BLOCK.replace("FCEUmm", "A &amp; B") + "<gameList />\n"
        self.assertFalse(applied.changed(android_settings.gamelist_entry("x", text, "A & B")))

    def test_is_gamelist(self):
        for text in (None, "", " \n", "<gameList />\n", '<?xml version="1.0"?>\n<gameList>\n</gameList>\n'):
            self.assertTrue(android_settings.is_gamelist(text), repr(text))
        for text in ("not xml", '<?xml version="1.0"?>\n<other />\n'):
            self.assertFalse(android_settings.is_gamelist(text), repr(text))


class EsdeWanted(helpers.DataDir):
    def test_maps_cores(self):
        found = android_settings.esde_wanted(["nes", "sg-1000", "zzz"])
        self.assertEqual(found, [("nes", "FCEUmm"), ("sg-1000", "Genesis Plus GX")])

    def test_set_without_syncthing(self):
        usersettings.save_settings({"syncthing": False})
        self.assertEqual(android_settings.esde_wanted(["nes"]), [("nes", "FCEUmm")])

    def test_android_labels_in_systems_order(self):
        found = android_settings.esde_wanted(["xbox360", "ps2", "dreamcast", "nes"])
        self.assertEqual(found, [("nes", "FCEUmm"), ("dreamcast", "Flycast"), ("ps2", "ARMSX2 (Standalone)"), ("xbox360", "XenDroid (Standalone)")])

    def test_psx_launches_duckstation_on_android(self):
        self.assertEqual(android_settings.esde_wanted(["psx"]), [("psx", "DuckStation (Standalone)")])
        self.assertEqual(android_settings.esde_wanted(["psx"], platform="steamos"), [("psx", "SwanStation")])

    def test_android_labels_by_esde_folder(self):
        found = dict(android_settings.esde_wanted(["n3ds", "ps3"]))
        self.assertEqual(found, {"n3ds": "Azahar (Standalone)", "ps3": "ARMSX3 Directory or ISO (Standalone)"})

    def test_steamos_gets_no_android_labels(self):
        found = android_settings.esde_wanted(["xbox360", "ps2", "dreamcast", "nes"], platform="steamos")
        self.assertEqual(found, [("nes", "FCEUmm")])


RULES = {"XENDROID": ["a.fork/a.Main", "a/.Main"]}
RULES_BLOCK = """    <emulator name="XENDROID">
        <rule type="androidpackage">
            <entry>a.fork/a.Main</entry>
            <entry>a/.Main</entry>
        </rule>
    </emulator>
"""


class FindRules(unittest.TestCase):
    def test_missing_and_blank_file_are_made(self):
        for text in (None, "", " \n"):
            self.assertEqual(android_settings.find_rules_apply(text, RULES), '<?xml version="1.0"?>\n<ruleList>\n' + RULES_BLOCK + "</ruleList>\n")
            [entry] = android_settings.find_rules_entries(text, RULES)
            self.assertEqual(entry, applied.Entry(android_settings.FIND_RULES, "XENDROID", None, "a.fork/a.Main, a/.Main", False))

    def test_inserted_before_rulelist_keeping_others(self):
        text = '<?xml version="1.0"?>\n<ruleList>\n    <!-- mine -->\n    <emulator name="OTHER">\n        <rule type="systempath">\n            <entry>x</entry>\n        </rule>\n    </emulator>\n</ruleList>\n'
        out = android_settings.find_rules_apply(text, RULES)
        self.assertEqual(out, text.replace("</ruleList>", RULES_BLOCK + "</ruleList>"))

    def test_existing_block_replaced_either_quote_style(self):
        old = "    <emulator name='XENDROID'>\n        <rule type=\"androidpackage\">\n            <entry>old/.Main</entry>\n        </rule>\n    </emulator>\n"
        text = f'<ruleList>\n    <emulator name="A">\n    </emulator>\n{old}</ruleList>\n'
        [entry] = android_settings.find_rules_entries(text, RULES)
        self.assertEqual((entry.old, entry.new), ("old/.Main", "a.fork/a.Main, a/.Main"))
        self.assertTrue(applied.changed(entry))
        self.assertEqual(android_settings.find_rules_apply(text, RULES), f'<ruleList>\n    <emulator name="A">\n    </emulator>\n{RULES_BLOCK}</ruleList>\n')

    def test_crlf_kept(self):
        text = "<ruleList>\r\n</ruleList>\r\n"
        out = android_settings.find_rules_apply(text, RULES)
        self.assertEqual(out.replace("\r\n", ""), "<ruleList>" + RULES_BLOCK.replace("\n", "") + "</ruleList>")
        self.assertNotIn("\n", out.replace("\r\n", ""))

    def test_already_right_is_unchanged(self):
        text = "<ruleList>\n" + RULES_BLOCK + "</ruleList>\n"
        [entry] = android_settings.find_rules_entries(text, RULES)
        self.assertFalse(applied.changed(entry))

    def test_not_a_rulelist_is_skipped(self):
        self.assertIsNone(android_settings.find_rules_entries("<html>oops</html>", RULES))


SYSTEMS = {"switch": {"fullname": "Nintendo Switch", "extension": ".nsp .xcz", "platform": "switch", "theme": "switch",
                      "commands": {"A": "%EMULATOR_A% %DATA%=%ROMPROVIDER%", "B <2>": "%EMULATOR_B% & x"}}}
SYSTEM_BLOCK = """    <system>
        <name>switch</name>
        <fullname>Nintendo Switch</fullname>
        <path>%ROMPATH%/switch</path>
        <extension>.nsp .xcz</extension>
        <command label="A">%EMULATOR_A% %DATA%=%ROMPROVIDER%</command>
        <command label="B &lt;2&gt;">%EMULATOR_B% &amp; x</command>
        <platform>switch</platform>
        <theme>switch</theme>
    </system>
"""
OTHER_SYSTEM = "    <system>\n        <name>nes</name>\n        <extension>.nes</extension>\n    </system>\n"


def system_list(*blocks):
    return '<?xml version="1.0"?>\n<systemList>\n' + "".join(blocks) + "</systemList>\n"


class CustomSystems(unittest.TestCase):
    def entry(self, text):
        [entry] = android_settings.systems_entries(text, SYSTEMS)
        return entry

    def apply(self, text):
        return android_settings.systems_apply(text, SYSTEMS)

    def test_missing_and_blank_file_are_made(self):
        for text in (None, "", " \n"):
            self.assertEqual(self.apply(text), system_list(SYSTEM_BLOCK))
            self.assertEqual(self.entry(text), applied.Entry(android_settings.SYSTEMS, "switch", None, ".nsp .xcz", False))

    def test_inserted_before_systemlist_keeping_others_and_comments(self):
        text = system_list("    <!-- mine </systemList> -->\n", OTHER_SYSTEM) + "<!-- </systemList> -->\n"
        self.assertIsNone(self.entry(text).old)
        self.assertEqual(self.apply(text), system_list("    <!-- mine </systemList> -->\n", OTHER_SYSTEM, SYSTEM_BLOCK) + "<!-- </systemList> -->\n")

    def test_replaced_without_touching_neighbours(self):
        old = "    <system>\n        <name>switch</name>\n        <extension>.xci</extension>\n    </system>\n"
        after = OTHER_SYSTEM.replace("nes", "switch2")
        text = system_list(OTHER_SYSTEM, old, after)
        self.assertEqual(self.entry(text).old, ".xci")
        self.assertEqual(self.apply(text), system_list(OTHER_SYSTEM, SYSTEM_BLOCK, after))

    def test_comments_on_the_same_lines_are_kept(self):
        old = "<!-- a --> <system><name>switch</name></system> <!-- b -->\n"
        out = self.apply(system_list(old))
        self.assertEqual(out, system_list("<!-- a --> " + SYSTEM_BLOCK.rstrip("\n").lstrip() + " <!-- b -->\n"))

    def test_commented_out_system_left_alone(self):
        comment = "    <!--\n    <system>\n        <name>switch</name>\n    </system>\n    -->\n"
        text = system_list(comment, OTHER_SYSTEM)
        self.assertIsNone(self.entry(text).old)
        self.assertEqual(self.apply(text), system_list(comment, OTHER_SYSTEM, SYSTEM_BLOCK))

    def test_self_closing_systemlist_is_opened(self):
        self.assertEqual(self.apply('<?xml version="1.0"?>\n<systemList />\n'), system_list(SYSTEM_BLOCK))

    def test_crlf_kept(self):
        out = self.apply("<systemList>\r\n</systemList>\r\n")
        self.assertEqual(out, ("<systemList>\n" + SYSTEM_BLOCK + "</systemList>\n").replace("\n", "\r\n"))

    def test_already_right_is_unchanged(self):
        spaced = SYSTEM_BLOCK.replace("<extension>.nsp .xcz</extension>", "<extension>\n  .nsp .xcz\n </extension>")
        for block in (SYSTEM_BLOCK, spaced):
            self.assertFalse(applied.changed(self.entry(system_list(block))))

    def test_right_extensions_but_other_settings_differ(self):
        a, b = SYSTEM_BLOCK.splitlines(True)[5:7]
        for block in (SYSTEM_BLOCK.replace("& x", "y").replace("&amp; x", "y"), SYSTEM_BLOCK.replace(a + b, b + a),
                      SYSTEM_BLOCK.replace('label="A"', 'label="C"'), SYSTEM_BLOCK.replace("<theme>switch", "<theme>x")):
            self.assertEqual(self.entry(system_list(block)).old, ".nsp .xcz (other settings differ)")

    def test_unusable_text_is_skipped(self):
        for text in ("<systemList>", "<html>oops</html>", "<!-- <systemList></systemList> -->",
                     "<systemList></systemList><oops>"):
            self.assertIsNone(android_settings.systems_entries(text, SYSTEMS), text)

    def test_load_exclusive_beside_systemlist_is_accepted(self):
        text = '\ufeff<?xml version="1.0"?>\n<loadExclusive/>\n<systemList>\n</systemList>\n'
        self.assertIsNone(self.entry(text).old)
        self.assertEqual(self.apply(text), text.replace("</systemList>", SYSTEM_BLOCK + "</systemList>"))


class CustomSystemsOddFiles(unittest.TestCase):
    def test_valid_xml_the_text_edit_cant_handle_is_skipped(self):
        for text in ("<systemList><system><name>a</name><fullname><![CDATA[a </system> b]]></fullname></system></systemList>",
                     '<systemList xmlns:x="u"><system><x:name>a</x:name></system></systemList>',
                     "<systemList><system><name><![CDATA[<!--]]></name></system></systemList><!-- -->"):
            self.assertIsNone(android_settings.systems_entries(text, SYSTEMS), text)

    def test_system_and_list_tags_with_attributes(self):
        text = '<systemList a="1">\n<system b="2"/>\n<system a="1"><name>switch</name></system>\n</systemList>\n'
        out = android_settings.systems_apply(text, SYSTEMS)
        self.assertEqual(out.count("<name>switch</name>"), 1)
        self.assertIn('<system b="2"/>', out)
        for made in (out, android_settings.systems_apply('<systemList a="1"/>', SYSTEMS)):
            [entry] = android_settings.systems_entries(made, SYSTEMS)
            self.assertFalse(applied.changed(entry))


class EsdeEmulatorsData(unittest.TestCase):
    def test_shape(self):
        d = store.repo_json("esde-emulators")
        self.assertEqual(set(d), {"note", "android", "find_rules", "systems"})
        for name, system in d["systems"].items():
            self.assertEqual(set(system), {"fullname", "extension", "commands", "platform", "theme"})
            self.assertTrue(all(e.startswith(".") for e in system["extension"].split()))
            self.assertIn(d["android"][name], system["commands"])
        self.assertTrue({".xcz", ".XCZ", ".nsz", ".NSZ"} <= set(d["systems"]["switch"]["extension"].split()))
        self.assertEqual(d["android"]["switch"], "Eden Nightly (Standalone)")
        self.assertIsNotNone(android_settings.systems_entries(android_settings.systems_apply(None, d["systems"]), d["systems"]))
        for name, entries in d["find_rules"].items():
            self.assertEqual(name, name.upper())
            self.assertTrue(entries)
            for entry in entries:
                self.assertRegex(entry, r"^[\w.]+/[\w.]+$")
        self.assertTrue(d["systems"]["switch"]["commands"]["Eden Nightly (Standalone)"].endswith("%DATA%=%ROMSAF%"))
        self.assertIsInstance(d["note"], str)
        folders = {s["bucket"]: s.get("folders", {}).get("esde") for s in store.repo_json("systems")}
        for system, label in d["android"].items():
            self.assertTrue(folders.get(system), system)
            self.assertIsInstance(label, str)


OLD_CFG = 'cloud_sync_enable = "true"\nsavefile_directory = "x"\n'
RIGHT_CFG = "".join(f'{k} = "{v}"\n' for k, v in {**store.repo_json("retroarch")["settings"], **android_settings.hotkeys(), **android_settings.CLOUD_SYNC}.items())
ESDE_SYSTEMS = [{"bucket": "nes", "folders": {"esde": "nes"}}]
TARGET = android.Target("S", "Pixel", "6AF3-53E9", "card")
LAYOUT = {"roms_dir": "ROMs"}
APKS = "os/android/APKs/"
CARD_APK = "/storage/6AF3-53E9/APKs/app.apk"
OPT = "/storage/emulated/0/RetroArch/config/DOSBox-pure/DOSBox-pure.opt"
GAMELIST = "/storage/6AF3-53E9/ES-DE/gamelists/nes/gamelist.xml"
FIND_RULES_PATH = "/storage/6AF3-53E9/ES-DE/custom_systems/es_find_rules.xml"
SYSTEMS_PATH = "/storage/6AF3-53E9/ES-DE/custom_systems/es_systems.xml"


def wanted_systems():
    return android_settings.systems_apply(None, store.repo_json("esde-emulators")["systems"])


def wanted_rules():
    return android_settings.find_rules_apply(None, store.repo_json("esde-emulators")["find_rules"])


class Apply(helpers.DataDir):
    """android_settings.apply with adb mocked: a fake device of files by path."""

    def setUp(self):
        super().setUp()
        settings_apply.report.start(False)
        self.addCleanup(settings_apply.report.start, False)
        quiet = contextlib.ExitStack()
        self.out, self.err = io.StringIO(), io.StringIO()
        quiet.enter_context(contextlib.redirect_stdout(self.out))
        quiet.enter_context(contextlib.redirect_stderr(self.err))
        self.addCleanup(quiet.close)
        usersettings.save_settings({"syncthing": False})
        store.write_cards({"card": {"raofflineproxy": False}})
        self.calls = []
        self.refreshed = []
        self.files = {}
        self.dirs = {"/storage/6AF3-53E9/ROMs/nes"}
        self.files[OPT] = dosbox_conf.edit_options("")  # right unless a test changes it
        self.files[GAMELIST] = android_settings.gamelist_apply(None, "FCEUmm")  # likewise
        self.tmps = []
        self.pull_error = None
        self.push_error = None
        self.confirm = True
        pkg = "/storage/emulated/0/Android/data/com.retroarch/files/retroarch.cfg"
        self.cfg_path = pkg
        self.ra_pkg = "com.retroarch"
        for name, fn in (("retroarch_package", lambda s, required=True: self.ra_pkg), ("wait_closed", self.wait_closed)):
            self.enterContext(mock.patch.object(android, name, fn))
        self.enterContext(mock.patch.object(adb, "is_file", lambda s, p: p in self.files or p in self.card_apks))
        self.enterContext(mock.patch.object(adb, "is_dir", lambda s, p: p in self.dirs))
        self.enterContext(mock.patch.object(adb, "pull", self.pull))
        self.enterContext(mock.patch.object(adb, "push", self.push))
        self.enterContext(mock.patch.object(adb, "shell", self.shell))
        self.enterContext(mock.patch.object(android_settings.android_emulators, "apply", lambda *a: None))
        real_entries = android_handheld.entries  # off unless a test turns it on: it adds reads to every exact call list
        self.handheld = False
        self.enterContext(mock.patch.object(android_handheld, "entries",
                                            lambda serial, device_id: real_entries(serial, device_id) if self.handheld else []))
        real_check = android_handheld.check_tile
        self.enterContext(mock.patch.object(android_handheld, "check_tile", lambda serial: real_check(serial) if self.handheld else None))
        self.tile_on = False  # whether `dumpsys package com.android.settings` lists the Wireless debugging tile as enabled
        self.settings = {}  # (namespace, key) -> value `settings get` answers
        self.lock_disabled = False
        self.lock_sticks = True  # False: a PIN, so set-disabled leaves get-disabled false
        self.apks = {}  # storage key -> APK bytes
        self.packages = {}  # installed package -> versionCode
        self.card_apks = {}  # card path -> APK bytes
        self.pm_install = "Success"
        self.install_error = None
        self.enterContext(mock.patch.object(inventory, "files", lambda prefix, sizes=True: {k: len(v) for k, v in self.apks.items()}))
        self.enterContext(mock.patch.object(s3, "download", self.download))
        self.enterContext(mock.patch.object(adb, "exec_out", self.exec_out))
        self.enterContext(mock.patch.object(adb, "install", self.install))
        self.enterContext(mock.patch.object(adb, "installed_version", lambda s, pkg: self.packages.get(pkg)))
        self.enterContext(mock.patch.object(ui, "confirm", lambda q, default=True: self.confirm))
        self.enterContext(mock.patch.object(android_settings.obtainium, "apply", lambda *a: None))
        self.quests = []
        self.quests_result = 0
        self.enterContext(mock.patch.object(android_settings.quests_history, "import_android",
                                            lambda serial, tmp, dry_run: self.quests.append((serial, dry_run)) or self.quests_result))
        self.enterContext(mock.patch.object(android_settings.android_releases, "update", lambda dry_run: self.refreshed.append(dry_run)))
        real = tempfile.mkdtemp
        self.enterContext(mock.patch.object(tempfile, "mkdtemp", lambda **k: self.tmps.append(real(**k)) or self.tmps[-1]))

    def shell(self, serial, *words, check=True):
        self.calls.append(("shell",) + words)
        if words[:3] == ("pm", "list", "packages"):
            return "".join(f"package:{p}\n" for p in self.packages)
        if words[0] == "stat":
            return f"{len(self.card_apks[words[-1]])}\n"
        if words[:2] == ("pm", "install"):
            return self.pm_install
        if words[:2] == ("settings", "get"):
            return self.settings.get(words[2:], "null") + "\n"
        if words[:2] == ("locksettings", "get-disabled"):
            return ("true" if self.lock_disabled else "false") + "\n"
        if words[:1] == ("dumpsys",):
            return f"      enabledComponents:\n        {android_handheld.TILE_CLASS}\n" if self.tile_on else ""
        if words[:2] == ("locksettings", "set-disabled"):
            self.lock_disabled = self.lock_sticks
            return "Lock screen disabled set to true\n"
        return ""

    def download(self, job):
        key, path, size = job
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(self.apks[key])
        self.calls.append(("download", key))

    def exec_out(self, serial, *words):
        self.calls.append(("exec_out",) + words)
        with zipfile.ZipFile(io.BytesIO(self.card_apks[words[2]])) as z:
            return z.read("AndroidManifest.xml")

    def install(self, serial, local, replace=False):
        if self.install_error:
            raise adb.AdbError(self.install_error)
        self.calls.append(("install", os.path.basename(local), replace))

    def wait_closed(self, serial, pkg):
        self.calls.append(("wait_closed",))

    def pull(self, serial, remote, local):
        if self.pull_error:
            raise self.pull_error
        with open(local, "w") as f:
            f.write(self.files[remote])

    def push(self, serial, local, remote):
        if self.push_error:
            raise self.push_error
        self.calls.append(("push", remote))
        with open(local) as f:
            self.files[remote] = f.read()

    def names(self):
        return [c[0] if c[0] != "shell" else c[2] for c in self.calls]

    def run_apply(self, dry_run=False, device_id=None):
        return android_settings.apply(TARGET, LAYOUT, ESDE_SYSTEMS, dry_run, device_id)

    def apk_setup(self, name="app.apk", package="com.example.app", version=65, installed=None):
        self.files[self.cfg_path] = RIGHT_CFG
        self.apks[APKS + name] = apk_zip(package, version)
        if installed is not None:
            self.packages[package] = installed

    def test_apply_runs_syncthing_after_apks(self):
        self.files[self.cfg_path] = RIGHT_CFG
        for dry_run in (True, False):
            order = []
            with mock.patch.object(android_settings, "_apk_part", lambda *a: order.append("apks")), \
                    mock.patch.object(android_syncthing, "apply", lambda serial, dry, failed, folders=None, card=None: order.append(("syncthing", serial, dry, folders["ps2"], folders["n64"]))), \
                    mock.patch.object(android_settings.android_ps2, "apply", lambda serial, target, dry, failed: order.append("ps2") or "/p"), \
                    mock.patch.object(android_settings.android_n64, "apply", lambda serial, target, dry, failed: order.append("n64") or "/n"), \
                    mock.patch.object(android_settings.android_emulators, "apply", lambda serial, target, dry, failed, device_id=None: order.append("emulators")):
                self.assertEqual(self.run_apply(dry_run), 0)
            self.assertEqual(order, ["apks", "ps2", "n64", "emulators", ("syncthing", TARGET.serial, dry_run, "/p", "/n")])

    def test_apply_sends_obtainium_list_between_apks_and_proxy(self):
        self.files[self.cfg_path] = RIGHT_CFG
        self.packages.update({"com.android.vending": 1, "dev.imranr.obtainium": 1})
        for dry_run in (True, False):
            order = []
            with mock.patch.object(android_settings, "_apk_part", lambda *a: order.append("apks")), \
                    mock.patch.object(android_settings.obtainium, "apply", lambda *a: order.append(("obtainium",) + a[1:])), \
                    mock.patch.object(android_settings, "_proxy_part", lambda *a: order.append("proxy")):
                self.assertEqual(self.run_apply(dry_run), 0)
            self.assertEqual(order, ["apks", ("obtainium", "card", True, dry_run), "proxy"])

    def test_apply_starts_android_mdns_after_the_obtainium_import(self):
        self.files[self.cfg_path] = RIGHT_CFG
        for dry_run in (True, False):
            order = []
            with mock.patch.object(android_settings, "_apk_part", lambda *a: None), \
                    mock.patch.object(android_settings, "_obtainium_import", lambda *a: order.append("import")), \
                    mock.patch.object(android_settings.android_mdns, "apply", lambda *a: order.append(("mdns",) + a[1:3])), \
                    mock.patch.object(android_settings.android_quests, "apply", lambda *a: order.append(("quests",) + a[1:3])), \
                    mock.patch.object(android_settings, "_proxy_part", lambda *a: order.append("proxy")):
                self.assertEqual(self.run_apply(dry_run), 0)
            self.assertEqual(order, ["import", ("mdns", "card", dry_run), ("quests", TARGET.volume, dry_run), "proxy"])

    def test_apply_clears_old_installs_after_the_import(self):
        self.files[self.cfg_path] = RIGHT_CFG
        self.packages.update({"com.android.vending": 1, "dev.imranr.obtainium": 1})
        for dry_run in (True, False):
            seen = []
            with mock.patch.object(android_settings, "_apk_part", lambda *a: None), \
                    mock.patch.object(android_settings, "_proxy_part", lambda *a: None), \
                    mock.patch.object(android_settings.obtainium, "apply", lambda *a: ["x"]), \
                    mock.patch.object(android_settings.obtainium, "cleanup", lambda *a: seen.append(a[1:])):
                self.assertEqual(self.run_apply(dry_run), 0)
            self.assertEqual(seen, [(["x"], dry_run)])

    def test_apply_refreshes_apks_before_listing_them(self):
        self.files[self.cfg_path] = RIGHT_CFG
        for dry_run in (True, False):
            order = []
            self.refreshed.clear()
            with mock.patch.object(android_settings.android_releases, "update", lambda d: order.append("refresh") or self.refreshed.append(d)), \
                    mock.patch.object(android_settings, "_apk_part", lambda *a: order.append("apks")):
                self.assertEqual(self.run_apply(dry_run), 0)
            self.assertEqual(order[:2], ["refresh", "apks"])
            self.assertEqual(self.refreshed, [dry_run])

    def test_apply_without_retroarch_still_installs_apks(self):
        self.ra_pkg = None
        self.apk_setup()
        for dry_run in (True, False):
            self.calls.clear()
            self.assertEqual(self.run_apply(dry_run), 0)
            self.assertIn("No RetroArch installed", self.err.getvalue())
            self.assertNotIn(("push", self.cfg_path), self.calls)
        self.assertIn("install", self.names())

    def proxy_setup(self, installed=True, on=True):
        self.files[self.cfg_path] = RIGHT_CFG
        if installed:
            self.packages[raofflineproxy.ANDROID_PACKAGE] = 1
        store.write_cards({"card": {"raofflineproxy": on}})
        self.access = [(applied.Entry("RAOfflineProxy", "battery optimization", "on", "exempt", False), [["dumpsys", "x"]]),
                       (applied.Entry("RAOfflineProxy", "all files access", "allow", "allow", False), [["appops", "x"]])]
        self.enterContext(mock.patch.object(android_access, "entries", lambda serial, pkg, where: self.access))
        self.enterContext(mock.patch.object(android_access, "apply", lambda serial, access: self.calls.append(("access", access))))

    def test_proxy_access_dry_run_lists_without_setting(self):
        self.proxy_setup()
        self.assertEqual(self.run_apply(True), 0)
        self.assertNotIn("access", self.names())
        self.assertIn("battery optimization", self.out.getvalue())
        self.assertIn("all files access", self.out.getvalue())

    def test_proxy_access_real_run_sets_and_shows_changed(self):
        self.proxy_setup()
        self.assertEqual(self.run_apply(), 0)
        self.assertIn(("access", self.access), self.calls)
        self.assertIn("battery optimization = exempt", self.out.getvalue())
        self.assertNotIn("all files access", self.out.getvalue())

    def test_proxy_access_off_does_nothing(self):
        self.proxy_setup(on=False)
        for dry_run in (True, False):
            self.assertEqual(self.run_apply(dry_run), 0)
        self.assertNotIn("access", self.names())
        self.assertNotIn("RAOfflineProxy", self.out.getvalue().replace("▸ RAOfflineProxy\n   ⏭  skipped: off for this card\n", ""))

    def test_proxy_access_not_installed_hints_and_sets_nothing(self):
        self.proxy_setup(installed=False)
        for dry_run in (True, False):
            self.assertEqual(self.run_apply(dry_run), 0)
        self.assertNotIn("access", self.names())
        self.assertIn("RAOfflineProxy is on for this card but isn't installed: install it from Obtainium", self.out.getvalue())

    def test_proxy_access_waits_for_the_install(self):
        self.proxy_setup(installed=False)
        def installed(what, check):
            if "android-mdns" in what:
                return False
            self.assertIn("install RAOfflineProxy", what)
            self.packages[raofflineproxy.ANDROID_PACKAGE] = 1
            return check()
        with mock.patch.object(android_settings.android, "wait_for", installed):
            self.assertEqual(self.run_apply(), 0)
        self.assertIn(("access", self.access), self.calls)

    def test_proxy_access_adb_error_warns_and_fails(self):
        self.proxy_setup()
        def boom(serial, pkg, where):
            raise adb.AdbError("no device")
        for dry_run in (True, False):
            self.err.seek(0)
            self.err.truncate()
            with mock.patch.object(android_access, "entries", boom):
                self.assertEqual(self.run_apply(dry_run), 1)
            self.assertIn("RAOfflineProxy: no device", self.err.getvalue())

    def test_proxy_access_between_apks_and_syncthing(self):
        self.proxy_setup()
        for dry_run in (True, False):
            order = []
            with mock.patch.object(android_settings, "_apk_part", lambda *a: order.append("apks")), \
                    mock.patch.object(android_access, "entries", lambda *a: order.append("proxy") or self.access), \
                    mock.patch.object(android_syncthing, "apply", lambda serial, dry, failed, folders=None, card=None: order.append("syncthing")):
                self.run_apply(dry_run)
            self.assertEqual(order, ["apks", "proxy", "syncthing"])

    def test_handheld_settings_put_on_ayn_and_not_in_dry_run(self):
        self.handheld = True
        self.files[self.cfg_path] = RIGHT_CFG
        self.assertEqual(self.run_apply(True, "ayn-odin2"), 0)
        self.assertNotIn("put", self.names())
        self.assertNotIn("set_dnd", self.names()[-3:])
        self.assertIn("would set   flip_button_layout = 0 (was missing)", self.out.getvalue())
        self.assertEqual(self.run_apply(False, "ayn-odin2"), 0)
        puts = [c[4:] for c in self.calls if c[:4] == ("shell", "settings", "put", "system")]
        self.assertEqual(puts[0], ("screen_off_timeout", "1800000"))
        self.assertEqual(puts[1], ("performance_mode", "2"))
        self.assertEqual(puts[-1], ("flip_button_layout", "0"))
        self.assertEqual(len(puts), 7)

    def test_other_and_no_device_get_timeout_dnd_and_lock(self):
        self.handheld = True
        self.files[self.cfg_path] = RIGHT_CFG
        for device in ("anbernic-rg-sp", "full", None):
            self.calls.clear()
            self.lock_disabled = False
            self.assertEqual(self.run_apply(False, device), 0)
            writes = [c[1:] for c in self.calls if c[1:3] in (("settings", "put"), ("cmd", "notification"), ("locksettings", "set-disabled"))]
            self.assertEqual(writes, [("settings", "put", "system", "screen_off_timeout", "1800000"),
                                      ("cmd", "notification", "set_dnd", "priority"),
                                      ("locksettings", "set-disabled", "true"),
                                      ("settings", "put", "global", "adb_allowed_connection_time", "0")])
        self.assertIn("   do not disturb = priority", self.out.getvalue())
        self.assertIn("   lock screen = off", self.out.getvalue())

    def test_dnd_and_lock_written_only_when_changed(self):
        self.handheld = True
        self.files[self.cfg_path] = RIGHT_CFG
        self.settings = {("system", "screen_off_timeout"): "1800000", ("global", "zen_mode"): "1",
                         ("global", "adb_allowed_connection_time"): "0"}
        self.lock_disabled = True
        self.assertEqual(self.run_apply(False), 0)
        self.assertNotIn("put", self.names())
        self.assertNotIn("set_dnd", self.calls_flat())
        self.assertNotIn("set-disabled", self.calls_flat())

    def test_tile_checked_on_dry_and_real_runs(self):
        self.handheld = True
        self.files[self.cfg_path] = RIGHT_CFG
        for dry_run in (True, False):
            for on in (False, True):
                self.tile_on = on
                self.calls.clear()
                with mock.patch.object(ui, "warn") as warn:
                    self.run_apply(dry_run)
                self.assertIn(("shell", "dumpsys", "package", "com.android.settings"), self.calls)
                tile = [c for c in warn.call_args_list if "Wireless debugging" in c[0][0]]
                self.assertEqual(len(tile), 0 if on else 1)
                self.assertNotIn("sysui_qs_tiles", self.calls_flat())

    def calls_flat(self):
        return [w for c in self.calls for w in c]

    def test_zen_mode_values_read(self):
        self.handheld = True
        self.files[self.cfg_path] = RIGHT_CFG
        for zen, name in (("0", "off"), ("2", "total silence"), ("3", "alarms only"), ("9", None)):
            self.settings = {("global", "zen_mode"): zen}
            self.out.seek(0)
            self.out.truncate()
            self.run_apply(True)
            shown = "(was missing)" if name is None else f"(was {name})"
            self.assertIn(f"would set   do not disturb = priority {shown}", self.out.getvalue())

    def test_lock_failure_warns_and_is_not_a_failure(self):
        self.handheld = True
        self.files[self.cfg_path] = RIGHT_CFG
        self.lock_sticks = False
        self.assertEqual(self.run_apply(False), 0)
        self.assertIn("PIN, pattern or password", self.err.getvalue())

    def test_lock_success_does_not_warn(self):
        self.handheld = True
        self.files[self.cfg_path] = RIGHT_CFG
        self.run_apply(False)
        self.assertNotIn("PIN", self.err.getvalue())

    def test_apply_installs_only_missing_packages(self):
        self.apk_setup()
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.calls, [("shell", "pm", "list", "packages"), ("download", APKS + "app.apk"), ("install", "app.apk", False)])
        self.calls.clear()
        self.packages["com.example.app"] = 65
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn("install", self.names())
        self.assertEqual(self.run_apply(dry_run=True), 0)
        self.assertIn("up to date", self.out.getvalue())

    def test_apply_upgrades_newer_apk(self):
        self.apk_setup(installed=64)
        self.assertEqual(self.run_apply(dry_run=True), 0)
        self.assertIn("would upgrade 64 → 65", self.out.getvalue())
        self.assertNotIn("install", self.names())
        self.assertEqual(self.run_apply(), 0)
        self.assertIn(("install", "app.apk", True), self.calls)
        self.assertIn("⬆️ Upgrading app.apk (64 → 65)", self.out.getvalue())

    def test_apply_never_downgrades(self):
        self.apk_setup(installed=66)
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn("install", self.names())
        self.assertNotIn("Upgrading", self.out.getvalue())

    def test_apply_warns_on_incompatible_upgrade(self):
        self.apk_setup(installed=64)
        self.install_error = "Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]"
        self.assertEqual(self.run_apply(), 1)
        self.assertIn("uninstall", self.err.getvalue())

    def test_apply_installs_from_card_copy_when_same_size(self):
        self.apk_setup()
        self.card_apks[CARD_APK] = self.apks[APKS + "app.apk"]
        self.assertEqual(self.run_apply(), 0)
        self.assertIn(("shell", "pm", "install", CARD_APK), self.calls)
        self.assertEqual([c for c in self.calls if c[0] in ("download", "install")], [])

    def test_apply_bucket_downloads_once_and_removes_each_copy_when_done(self):
        self.apk_setup(name="a.apk", package="com.a", installed=65)  # up to date
        self.apk_setup(name="b.apk", package="com.b", installed=70)  # newer installed
        self.apk_setup(name="c.apk", package="com.c")  # to install
        self.apk_setup(name="d.apk", package="com.d")  # to install
        held = []
        real = self.download

        def watching(job):
            real(job)
            held.append((os.path.basename(job[1]), sorted(os.listdir(os.path.dirname(job[1])))))
        self.enterContext(mock.patch.object(s3, "download", watching))
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(held, [("a.apk", ["a.apk"]), ("b.apk", ["b.apk"]), ("c.apk", ["c.apk"]), ("d.apk", ["d.apk"])])

    def test_apply_reads_and_installs_from_a_storage_folder_in_place(self):
        self.apk_setup()
        root = os.path.join(self.tmp.name, "root")
        path = os.path.join(root, *(APKS + "app.apk").split("/"))
        os.makedirs(os.path.dirname(path))
        with open(path, "wb") as f:
            f.write(self.apks[APKS + "app.apk"])
        self.enterContext(mock.patch.object(runtime, "ROOT", root))
        installed = []
        self.enterContext(mock.patch.object(adb, "install", lambda s, local, replace=False: installed.append(local)))
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(installed, [path])
        self.assertNotIn("download", self.names())

    def test_apply_storage_error_in_apks_still_writes_cfg(self):
        self.files[self.cfg_path] = OLD_CFG

        def boom(prefix, sizes=True):
            raise OSError("share gone")
        self.enterContext(mock.patch.object(inventory, "files", boom))
        self.assertEqual(self.run_apply(), 1)
        self.assertIn(("push", self.cfg_path), self.calls)
        self.assertIn("share gone", self.err.getvalue())

    def test_apply_ignores_card_copy_of_another_size(self):
        self.apk_setup()
        self.card_apks[CARD_APK] = self.apks[APKS + "app.apk"] + b"x"
        self.run_apply()
        self.assertIn(("download", APKS + "app.apk"), self.calls)

    def test_apply_skips_no_play_store_apk_when_device_has_google_play(self):
        self.apk_setup(name="mixplorer-1.apk", package="com.mixplorer")
        self.packages[android_settings.PLAY_STORE] = 1
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn("install", self.names())
        del self.packages[android_settings.PLAY_STORE]
        self.assertEqual(self.run_apply(), 0)
        self.assertIn(("install", "mixplorer-1.apk", False), self.calls)

    def test_apply_skips_package_rule_apk_by_manifest_package(self):
        self.apk_setup(name="gba-ds-v1-android.apk", package="io.github.kyannon.gbads")
        self.use_device("retroid-pocket-nova")
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn("install", self.names())
        self.assertIn("gba-ds-v1-android.apk: skipped (not a dual-screen device)", self.run_dry())
        self.use_device("retroid-pocket-duo")
        self.assertEqual(self.run_apply(), 0)
        self.assertIn(("install", "gba-ds-v1-android.apk", False), self.calls)

    def use_device(self, device):
        store.write_cards({"card": {"raofflineproxy": False, "device": device, "layout": "esde"}})

    def run_dry(self):
        self.out.truncate(0)
        self.out.seek(0)
        self.run_apply(dry_run=True)
        return self.out.getvalue()

    def test_apply_skips_apk_replaced_by_an_installed_app(self):
        self.apk_setup(name="eden-stable.apk", package="dev.eden.eden_emulator")
        self.packages["dev.eden.eden_emulator.nightly"] = 1
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn("install", self.names())
        del self.packages["dev.eden.eden_emulator.nightly"]
        self.assertEqual(self.run_apply(), 0)
        self.assertIn(("install", "eden-stable.apk", False), self.calls)

    def test_apply_installs_free_mixplorer_without_silver(self):
        self.apk_setup(name="mixplorer-1.apk", package="com.mixplorer")
        self.packages["com.mixplorer.silver"] = 1
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn("install", self.names())
        self.assertIn("replaced by com.mixplorer.silver", self.run_dry())
        del self.packages["com.mixplorer.silver"]
        self.assertEqual(self.run_apply(), 0)
        self.assertIn(("install", "mixplorer-1.apk", False), self.calls)

    def test_apply_asks_obtainium_to_check_for_updates_last(self):
        refresh = ("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", "obtainium://refresh")
        self.files[self.cfg_path] = RIGHT_CFG
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn(refresh, self.calls)
        self.packages[android_settings.OBTAINIUM] = 1
        self.assertEqual(self.run_apply(dry_run=True), 0)
        self.assertNotIn(refresh, self.calls)
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.calls[-1], refresh)

    def test_apply_falls_back_to_storage_when_pm_install_fails(self):
        self.apk_setup(installed=64)
        self.card_apks[CARD_APK] = self.apks[APKS + "app.apk"]
        self.pm_install = "Failure [INSTALL_FAILED_INVALID_URI]"
        self.assertEqual(self.run_apply(), 0)
        self.assertIn(("shell", "pm", "install", "-r", CARD_APK), self.calls)
        self.assertIn(("install", "app.apk", True), self.calls)

    def test_apply_dry_run_lists_every_apk(self):
        self.apk_setup()
        self.apks[APKS + "skipme.apk"] = apk_zip("com.skip", 1)
        self.enterContext(mock.patch.object(store, "repo_json", never_rule(store.repo_json)))
        self.apks[APKS + "obtainium.json"] = b"{}"
        self.assertEqual(self.run_apply(dry_run=True), 0)
        self.assertEqual([c[0] for c in self.calls if c[0] in ("install",)], [])
        shown = self.out.getvalue()
        self.assertIn("app.apk: would install", shown)
        self.assertIn("skipme.apk: skipped (not needed)", shown)
        self.assertNotIn("obtainium", shown)

    def test_apply_skips_unreadable_apk(self):
        self.files[self.cfg_path] = RIGHT_CFG
        self.apks[APKS + "bad.apk"] = b"not a zip"
        self.assertEqual(self.run_apply(), 0)
        self.assertIn("Can't read bad.apk", self.err.getvalue())

    def test_apply_overlay_folder_when_card_gets_overlays(self):
        self.files[self.cfg_path] = RIGHT_CFG
        with mock.patch.object(overlays, "files", lambda d, s: {"os/overlays/640x480/p/nes/a.cfg": 1}):
            self.run_apply(dry_run=True, device_id="d")
        self.assertIn("overlay_directory", self.out.getvalue())
        self.assertIn("/storage/6AF3-53E9/Bezels/retroarch", self.out.getvalue())

    def test_apply_no_overlay_folder_without_overlays(self):
        self.files[self.cfg_path] = RIGHT_CFG
        with mock.patch.object(overlays, "files", lambda d, s: {}):
            self.run_apply(dry_run=True, device_id="d")
        self.assertNotIn("overlay_directory", self.out.getvalue())

    def test_apply_overlay_uses_card_systems(self):
        self.files[self.cfg_path] = RIGHT_CFG
        seen = []
        systems = [{"bucket": "nes"}, {"bucket": "snes"}, {"bucket": "gb"}]
        card = {"games": {"nes": [{"bucket": "nes/a.nes"}], "snes": [{"bucket": "snes/b.sfc"}]}, "systems_off": ["snes"]}
        with mock.patch.object(overlays, "files", lambda d, s: seen.append((d, set(s))) or {}):
            android_settings.apply(TARGET, LAYOUT, systems, True, "d", card, {"id": "d"})
        self.assertEqual(seen, [({"id": "d"}, {"nes"})])

    def test_apply_no_overlay_for_seedlessds_only_bezels(self):
        """The device's old RetroArch bezels in os/bezels/ no longer decide the overlay folder: only os/overlays/ does."""
        self.files[self.cfg_path] = RIGHT_CFG
        card = {"games": {"nes": [{"bucket": "nes/a.nes"}]}}
        device = {"id": "d", "resolution": "640x480"}
        for overlay, wanted in (("os/overlays/1920x1080/germantacos/nes/a.cfg", False), ("os/overlays/640x480/germantacos/nes/a.cfg", True)):
            listing = {"os/bezels/d/retroarch/a.cfg": 1, overlay: 1}
            with self.subTest(overlay=overlay), \
                    mock.patch.object(inventory, "files", lambda prefix, sizes=True: {k: v for k, v in listing.items() if k.startswith(prefix)}):
                self.out.truncate(0)
                self.out.seek(0)
                android_settings.apply(TARGET, LAYOUT, ESDE_SYSTEMS, True, "d", card, device)
                (self.assertIn if wanted else self.assertNotIn)("overlay_directory", self.out.getvalue())

    def test_apply_dry_run_writes_nothing(self):
        self.files[self.cfg_path] = OLD_CFG
        self.assertEqual(self.run_apply(dry_run=True), 0)
        self.assertEqual(self.calls, [])

    def test_apply_pushes_only_changed_cfg(self):
        self.files[self.cfg_path] = RIGHT_CFG
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.calls, [])
        self.files[self.cfg_path] = OLD_CFG
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.names(), ["wait_closed", "push"])
        self.assertIn('cloud_sync_enable = "false"', self.files[self.cfg_path])

    def test_apply_binds_the_devices_hotkey_button(self):
        self.files[self.cfg_path] = RIGHT_CFG
        with mock.patch.object(overlays, "files", lambda d, s: {}):
            self.assertEqual(self.run_apply(device_id="retroid-pocket-nova"), 0)
        self.assertIn('input_enable_hotkey_btn = "98"', self.files[self.cfg_path])

    def test_apply_restarts_esde_after_writing_gamelists(self):
        del self.files[GAMELIST]
        self.files[self.cfg_path] = "".join(f'{k} = "{v}"\n' for k, v in android_settings.cfg_wanted().items())
        self.run_apply()
        gamelist = "/storage/6AF3-53E9/ES-DE/gamelists/nes/gamelist.xml"
        names = self.names()
        self.assertEqual([n for n in names if n in ("force-stop", "push", "start")], ["force-stop", "push", "start"])
        self.assertIn("FCEUmm", self.files[gamelist])

    def test_apply_declined_esde_skips_gamelists(self):
        del self.files[GAMELIST]
        self.files[self.cfg_path] = "".join(f'{k} = "{v}"\n' for k, v in android_settings.cfg_wanted().items())
        self.confirm = False
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn("force-stop", self.names())
        self.assertNotIn("push", self.names())

    def synced_cfg(self):
        return "".join(f'{k} = "{v}"\n' for k, v in android_settings.cfg_wanted().items())

    def test_apply_prints_a_group_only_after_its_write(self):
        self.files[self.cfg_path] = OLD_CFG
        self.run_apply()
        self.assertIn("cloud_sync_enable = false", self.out.getvalue())
        self.out.truncate(0), self.out.seek(0)
        self.files[self.cfg_path] = OLD_CFG
        self.push_error = adb.AdbError("denied")
        self.run_apply()
        self.assertNotIn("cloud_sync_enable", self.out.getvalue())
        self.out.truncate(0), self.out.seek(0)
        del self.files[GAMELIST]
        self.push_error = None
        self.files[self.cfg_path] = self.synced_cfg()
        self.confirm = False
        self.run_apply()
        self.assertEqual(self.out.getvalue().count("alternativeEmulator"), 0)
        self.confirm = True
        self.run_apply()
        self.assertIn("alternativeEmulator = FCEUmm", self.out.getvalue())

    def test_apply_relaunches_home_when_a_write_raises(self):
        del self.files[GAMELIST]
        self.files[self.cfg_path] = self.synced_cfg()
        self.push_error = RuntimeError("boom")
        with self.assertRaises(RuntimeError):
            self.run_apply()
        self.assertEqual([n for n in self.names() if n in ("force-stop", "start")], ["force-stop", "start"])

    def test_apply_rereads_gamelist_changed_while_esde_closes(self):
        gamelist = GAMELIST
        self.files[self.cfg_path] = self.synced_cfg()
        self.files[gamelist] = '<?xml version="1.0"?>\n<gameList>\n</gameList>\n'
        real = self.shell

        def shell(serial, *words, check=True):
            if words[:2] == ("am", "force-stop"):  # ES-DE saves its gamelist as it quits
                self.files[gamelist] = '<?xml version="1.0"?>\n<gameList>\n<game><playcount>7</playcount></game>\n</gameList>\n'
            return real(serial, *words, check=check)
        with mock.patch.object(adb, "shell", shell):
            self.assertEqual(self.run_apply(), 0)
        self.assertIn("<playcount>7</playcount>", self.files[gamelist])
        self.assertIn("FCEUmm", self.files[gamelist])

    def rules_setup(self, text=None):
        self.dirs.add("/storage/6AF3-53E9/ES-DE")
        self.files[self.cfg_path] = self.synced_cfg()
        if text is not None:
            self.files[FIND_RULES_PATH] = text

    def test_apply_writes_find_rules_with_one_restart(self):
        self.rules_setup()
        self.assertEqual(self.run_apply(), 0)
        names = self.names()
        self.assertEqual([n for n in names if n in ("force-stop", "push", "start")], ["force-stop", "push", "push", "start"])
        self.assertEqual(self.files[SYSTEMS_PATH], wanted_systems())
        self.assertIn(("shell", "mkdir", "-p", "/storage/6AF3-53E9/ES-DE/custom_systems"), self.calls)
        wanted = store.repo_json("esde-emulators")["find_rules"]
        self.assertEqual(self.files[FIND_RULES_PATH], android_settings.find_rules_apply(None, wanted))
        self.assertIn("XENDROID", self.out.getvalue())

    def test_apply_right_find_rules_do_not_restart_esde(self):
        wanted = store.repo_json("esde-emulators")["find_rules"]
        self.rules_setup(android_settings.find_rules_apply(None, wanted))
        self.files[SYSTEMS_PATH] = wanted_systems()
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn("force-stop", self.names())
        self.assertNotIn(("push", FIND_RULES_PATH), self.calls)

    def test_apply_without_esde_folder_leaves_find_rules(self):
        self.files[self.cfg_path] = self.synced_cfg()
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn(("push", FIND_RULES_PATH), self.calls)
        self.assertNotIn(("push", SYSTEMS_PATH), self.calls)
        self.assertNotIn("force-stop", self.names())

    def test_apply_declined_esde_skips_find_rules(self):
        self.rules_setup()
        self.confirm = False
        self.assertEqual(self.run_apply(), 0)
        self.assertNotIn(FIND_RULES_PATH, self.files)
        self.assertNotIn(SYSTEMS_PATH, self.files)
        self.assertNotIn("force-stop", self.names())

    def test_apply_dry_run_lists_find_rules(self):
        self.rules_setup()
        self.assertEqual(self.run_apply(dry_run=True), 0)
        self.assertIn("XENDROID", self.out.getvalue())
        self.assertIn(android_settings.SYSTEMS, self.out.getvalue())
        self.assertNotIn("push", self.names())
        self.assertNotIn(FIND_RULES_PATH, self.files)
        self.assertNotIn(SYSTEMS_PATH, self.files)

    def test_apply_skips_find_rules_that_are_not_find_rules(self):
        self.rules_setup("<html>oops</html>")
        self.files[SYSTEMS_PATH] = wanted_systems()
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.files[FIND_RULES_PATH], "<html>oops</html>")
        self.assertNotIn("force-stop", self.names())
        self.assertEqual(self.err.getvalue().count("find rules"), 1)

    def test_apply_bad_systems_file_still_writes_find_rules(self):
        self.rules_setup()
        self.files[SYSTEMS_PATH] = "<systemList>"
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.files[SYSTEMS_PATH], "<systemList>")
        self.assertEqual(self.files[FIND_RULES_PATH], wanted_rules())
        self.assertEqual(self.err.getvalue().count(SYSTEMS_PATH), 1)

    def test_apply_bad_find_rules_still_write_systems(self):
        self.rules_setup("<html>oops</html>")
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.files[FIND_RULES_PATH], "<html>oops</html>")
        self.assertEqual(self.files[SYSTEMS_PATH], wanted_systems())

    def test_apply_repulls_systems_after_esde_stops(self):
        self.rules_setup(wanted_rules())
        real = self.shell

        def shell(serial, *words, check=True):
            if words[:2] == ("am", "force-stop"):
                self.files[SYSTEMS_PATH] = system_list(OTHER_SYSTEM)
            return real(serial, *words, check=check)
        with mock.patch.object(adb, "shell", shell):
            self.assertEqual(self.run_apply(), 0)
        self.assertIn(OTHER_SYSTEM, self.files[SYSTEMS_PATH])
        self.assertIn("<name>switch</name>", self.files[SYSTEMS_PATH])

    def test_apply_systems_file_that_is_not_utf8_is_skipped(self):
        self.rules_setup()
        self.files[SYSTEMS_PATH] = ""
        real = self.pull

        def pull(serial, remote, local):
            if remote != SYSTEMS_PATH:
                return real(serial, remote, local)
            with open(local, "wb") as f:
                f.write(b"<systemList>Pok\xe9mon</systemList>")
        with mock.patch.object(adb, "pull", pull):
            self.assertEqual(self.run_apply(), 0)
        self.assertIn(("push", FIND_RULES_PATH), self.calls)
        self.assertNotIn(("push", SYSTEMS_PATH), self.calls)
        self.assertEqual(self.err.getvalue().count(SYSTEMS_PATH), 1)

    def test_apply_skips_gamelist_that_is_not_a_gamelist(self):
        gamelist = GAMELIST
        self.files[self.cfg_path] = self.synced_cfg()
        self.files[gamelist] = "<html>oops</html>"
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.files[gamelist], "<html>oops</html>")
        self.assertNotIn("force-stop", self.names())
        self.assertIn("Can't read", self.err.getvalue())

    def test_apply_dry_run_names_the_cache_age(self):
        self.apk_setup()
        tree = inventory.Tree("src", 1000.0, {}, {})
        with mock.patch.object(inventory, "current", lambda: tree), mock.patch.object(inventory, "_clock", lambda: 1000.0 + 7200):
            self.run_apply(dry_run=True)
        self.assertIn("2 hours ago", self.out.getvalue())
        self.assertIn(inventory.UPDATE_HINT, self.out.getvalue())

    def test_apply_lost_device_removes_temp(self):
        self.files[self.cfg_path] = OLD_CFG
        self.pull_error = adb.AdbError("device offline")
        with self.assertRaises(adb.AdbError):
            self.run_apply()
        self.assertTrue(self.tmps)
        self.assertFalse(any(os.path.exists(t) for t in self.tmps))

    def test_apply_failed_push_returns_one(self):
        self.files[self.cfg_path] = OLD_CFG
        self.push_error = adb.AdbError("denied")
        self.assertEqual(self.run_apply(), 1)

    def test_apply_rereads_cfg_after_retroarch_closes(self):
        self.files[self.cfg_path] = OLD_CFG
        saved = 'cloud_sync_enable = "true"\nsavefile_directory = "x"\nnew_key = "kept"\n'

        def closed(serial, pkg):
            self.calls.append(("wait_closed",))
            self.files[self.cfg_path] = saved
        with mock.patch.object(android, "wait_closed", closed):
            self.assertEqual(self.run_apply(), 0)
        pushed = self.files[self.cfg_path]
        self.assertIn('new_key = "kept"', pushed)
        self.assertIn('cloud_sync_enable = "false"', pushed)

    def test_apply_skips_push_when_close_fixed_cfg(self):
        self.files[self.cfg_path] = OLD_CFG

        def closed(serial, pkg):
            self.files[self.cfg_path] = RIGHT_CFG
        with mock.patch.object(android, "wait_closed", closed):
            self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.calls, [])

    def test_apply_missing_cfg_warns_and_skips_retroarch(self):
        with mock.patch.object(ui, "warn") as warn:
            self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.calls, [])
        self.assertIn("retroarch.cfg", warn.call_args[0][0])

    def test_apply_creates_missing_gamelist(self):
        del self.files[GAMELIST]
        self.files[self.cfg_path] = "".join(f'{k} = "{v}"\n' for k, v in android_settings.cfg_wanted().items())
        self.run_apply()
        gamelist = "/storage/6AF3-53E9/ES-DE/gamelists/nes/gamelist.xml"
        self.assertIn(("shell", "mkdir", "-p", "/storage/6AF3-53E9/ES-DE/gamelists/nes"), self.calls)
        self.assertLess(self.calls.index(("shell", "mkdir", "-p", "/storage/6AF3-53E9/ES-DE/gamelists/nes")),
                        self.calls.index(("push", gamelist)))

    def test_android_core_options_path_default_and_custom(self):
        self.assertEqual(android_settings.core_options_path(""), OPT)
        self.assertEqual(android_settings.core_options_path('rgui_config_directory = "/storage/emulated/0/RA/cfg"\n'),
                         "/storage/emulated/0/RA/cfg/DOSBox-pure/DOSBox-pure.opt")
        for written in ("~/RA/cfg", ":/RA/cfg"):
            self.assertEqual(android_settings.core_options_path(f'rgui_config_directory = "{written}"\n'),
                             "/storage/emulated/0/RA/cfg/DOSBox-pure/DOSBox-pure.opt")

    def test_android_apply_pushes_the_opt(self):
        self.files[self.cfg_path] = RIGHT_CFG
        old = 'dosbox_pure_conf = "inside"\ndosbox_pure_cycles = "auto"\n'
        self.files[OPT] = old
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.files[OPT], dosbox_conf.edit_options(old))
        self.assertEqual(self.calls, [("wait_closed",), ("shell", "mkdir", "-p", "/storage/emulated/0/RetroArch/config/DOSBox-pure"),
                                      ("push", OPT)])
        self.assertIn("dosbox_pure_conf = outside", self.out.getvalue())
        self.calls.clear()
        self.assertEqual(self.run_apply(), 0)
        self.assertEqual(self.calls, [])

    def test_android_apply_makes_a_missing_opt_in_the_cfgs_folder(self):
        self.files[self.cfg_path] = RIGHT_CFG + 'rgui_config_directory = "~/RA/cfg"\n'
        self.assertEqual(self.run_apply(), 0)
        remote = "/storage/emulated/0/RA/cfg/DOSBox-pure/DOSBox-pure.opt"
        self.assertEqual(self.files[remote], dosbox_conf.edit_options(""))
        self.assertIn(("shell", "mkdir", "-p", "/storage/emulated/0/RA/cfg/DOSBox-pure"), self.calls)

    def test_android_dry_run_pushes_nothing(self):
        self.files[self.cfg_path] = RIGHT_CFG
        self.files[OPT] = 'dosbox_pure_conf = "inside"\n'
        self.assertEqual(self.run_apply(dry_run=True), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.files[OPT], 'dosbox_pure_conf = "inside"\n')
        self.assertIn("would set   dosbox_pure_conf = outside (was inside)", self.out.getvalue())

    def test_android_unreadable_opt_warns_and_the_rest_runs(self):
        self.files[self.cfg_path] = OLD_CFG
        real = self.pull

        def pull(serial, remote, local):
            if remote == OPT:
                raise adb.AdbError("permission denied")
            real(serial, remote, local)
        for dry_run in (True, False):
            with mock.patch.object(adb, "pull", pull):
                self.assertEqual(self.run_apply(dry_run=dry_run), 0)
        self.assertIn(f"Can't read {OPT}", self.err.getvalue())
        self.assertIn('cloud_sync_enable = "false"', self.files[self.cfg_path])
        self.assertNotIn(("push", OPT), self.calls)
        self.assertEqual(self.refreshed, [True, False])

    def test_quests_history_imported_once_per_run(self):
        self.files[self.cfg_path] = RIGHT_CFG
        for dry_run in (True, False):
            self.assertEqual(self.run_apply(dry_run=dry_run), 0)
        self.assertEqual(self.quests, [("S", True), ("S", False)])

    def test_quests_history_failure_fails_apply(self):
        self.files[self.cfg_path] = RIGHT_CFG
        self.quests_result = 1
        self.assertEqual(self.run_apply(), 1)  # an OSError writing the merged file

    def test_android_non_utf8_opt_warns(self):
        self.files[self.cfg_path] = RIGHT_CFG
        real = self.pull

        def pull(serial, remote, local):
            if remote != OPT:
                return real(serial, remote, local)
            with open(local, "wb") as f:
                f.write(b"dosbox_pure_conf = \"\xff\"\n")
        with mock.patch.object(adb, "pull", pull):
            self.assertEqual(self.run_apply(), 0)
        self.assertIn(f"Can't read {OPT}", self.err.getvalue())
        self.assertEqual(self.calls, [])

    def test_android_failed_mkdir_warns_and_fails(self):
        self.files[self.cfg_path] = RIGHT_CFG
        self.files[OPT] = 'dosbox_pure_conf = "inside"\n'
        real = self.shell

        def shell(serial, *words, check=True):
            if words[0] == "mkdir":
                raise adb.AdbError("read-only")
            return real(serial, *words, check=check)
        with mock.patch.object(adb, "shell", shell):
            self.assertEqual(self.run_apply(), 1)
        self.assertIn("Couldn't make", self.err.getvalue())
        self.assertEqual(self.files[OPT], 'dosbox_pure_conf = "inside"\n')

    def test_android_no_cfg_skips_the_opt(self):
        del self.files[OPT]
        with mock.patch.object(ui, "warn"):
            self.assertEqual(self.run_apply(), 0)
        self.assertNotIn(OPT, self.files)

    STEPS = ("APK releases", "RetroArch settings", "DOSBox Pure options", "ES-DE emulators", "Handheld settings", "APKs",
             "Obtainium list", "android-mdns", "Quests", "RAOfflineProxy", "PS2 memory cards", "N64 saves",
             "Standalone emulators", "Syncthing-Fork", "Obtainium updates", "Quests history")

    def step_text(self, title):
        """The output of one step: its header line up to the next header (or the summary)."""
        out = self.out.getvalue()
        start = out.index(f"▸ {title}\n")
        ends = [i for i in (out.find("\n▸ ", start + 1), out.find("\nSummary", start)) if i != -1]
        return out[start:min(ends) if ends else len(out)]

    def lists_every_step(self, dry_run):
        self.files[self.cfg_path] = RIGHT_CFG
        settings_apply.report.start(dry_run)
        self.assertEqual(self.run_apply(dry_run), 0)
        settings_apply.report.summary()
        out = self.out.getvalue()
        at = [out.index(f"▸ {title}\n") for title in self.STEPS]
        self.assertEqual(at, sorted(at))
        self.assertIn("\nSummary", out)
        self.assertGreater(out.index("\nSummary"), at[-1])

    def test_apply_lists_every_step(self):
        self.lists_every_step(False)
        self.assertRegex(self.step_text("RetroArch settings"), r"\n   · \d+ already set$")
        self.assertIn("   · 2 already set", self.step_text("DOSBox Pure options"))
        self.assertIn("⏭  skipped: Obtainium isn't installed", self.step_text("Obtainium list"))

    def test_apply_dry_run_lists_every_step(self):
        self.lists_every_step(True)
        self.assertIn("already set cloud_sync_enable", self.step_text("RetroArch settings"))
        self.assertNotIn("dosbox_pure_conf", self.step_text("RetroArch settings"))
        self.assertIn("dosbox_pure_conf", self.step_text("DOSBox Pure options"))
        self.assertIn("alternativeEmulator", self.step_text("ES-DE emulators"))

    def test_no_retroarch_is_skipped(self):
        self.ra_pkg = None
        settings_apply.report.start(False)
        self.assertEqual(self.run_apply(), 0)
        for title in ("RetroArch settings", "DOSBox Pure options"):
            self.assertIn("⏭  skipped: RetroArch isn't installed", self.step_text(title))

    def test_declined_esde_is_skipped(self):
        del self.files[GAMELIST]
        self.files[self.cfg_path] = self.synced_cfg()
        self.confirm = False
        settings_apply.report.start(False)
        self.assertEqual(self.run_apply(), 0)
        self.assertIn("⏭  skipped: ES-DE wasn't closed", self.step_text("ES-DE emulators"))

    def test_missing_emulator_is_skipped(self):
        self.files[self.cfg_path] = RIGHT_CFG
        sync = android_settings.android_ps2.spruce_syncthing
        with mock.patch.object(sync, "enabled", lambda card=None: True), \
                mock.patch.object(sync, "server", lambda: {"ps2": "PS2ID"}), \
                mock.patch.object(android_settings.android_ps2, "plays_ps2", lambda card: True), \
                mock.patch.object(android_syncthing, "apply", lambda *a: None):
            settings_apply.report.start(True)
            self.assertEqual(self.run_apply(True), 0)
        self.assertIn("⏭  skipped: ARMSX2 isn't installed", self.step_text("PS2 memory cards"))

    def test_save_folders_reach_syncthing(self):
        self.files[self.cfg_path] = RIGHT_CFG
        seen = {}
        with mock.patch.object(android_settings.android_save_folders, "apply", lambda *a: {"nds": "/storage/V/NDS"}), \
                mock.patch.object(android_syncthing, "apply", lambda serial, dry_run, failed, folders=None, card_name=None: seen.update(folders)):
            settings_apply.report.start(True)
            self.assertEqual(self.run_apply(True), 0)
        self.assertEqual(seen["nds"], "/storage/V/NDS")
        self.assertIn("PSP, 3DS and NDS saves", self.out.getvalue())

    def test_failed_step_in_summary(self):
        self.proxy_setup()

        def boom(serial, pkg, where):
            raise adb.AdbError("no device")
        settings_apply.report.start(False)
        with mock.patch.object(android_access, "entries", boom):
            self.assertEqual(self.run_apply(), 1)
        settings_apply.report.summary()
        lines = self.out.getvalue().split("\nSummary\n", 1)[1].splitlines()
        self.assertIn("❌", lines[-2])
        self.assertIn("RAOfflineProxy", lines[-2])
        self.assertIn("RAOfflineProxy: no device", lines[-2])
        self.assertIn("1 failed", lines[-1])

    def test_adb_error_prints_summary(self):
        self.files[self.cfg_path] = OLD_CFG
        self.pull_error = adb.AdbError("device offline")
        with mock.patch.object(ui, "has_terminal", lambda: True), \
                mock.patch.object(adb, "require", lambda mounted=False: "adb"), \
                mock.patch.object(android, "resolve", lambda *a: TARGET), \
                mock.patch("sync_roms.picker.saved_setup", lambda saved, d, layouts, name=None: (None, "esde")):
            with self.assertRaises(SystemExit) as raised:
                settings_apply.run(None, False)
        self.assertEqual(raised.exception.code, 1)
        out = self.out.getvalue()
        self.assertIn("\nSummary", out)
        self.assertIn("❌", out.split("\nSummary", 1)[1])
        self.assertIn("Lost the connection to the device: device offline", self.err.getvalue())


def apk_zip(package="com.example.app", version=65):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("AndroidManifest.xml", manifest_bytes(package, version))
    return out.getvalue()


def never_rule(repo_json):
    """store.repo_json with a `never` rule for `skipme` added to android-apks (no shipped rule is `never`)."""
    def patched(name):
        data = repo_json(name)
        if name == "android-apks":
            data = {**data, "apks": [{"prefix": "skipme", "never": True}, *data["apks"]]}
        return data
    return patched


def tier_rule(repo_json):
    """store.repo_json with `switch`-tier rules for gamenative and DroidDeck added to android-apks (no shipped rule has a tier)."""
    def patched(name):
        data = repo_json(name)
        if name == "android-apks":
            data = {**data, "apks": [{"prefix": "gamenative", "tier": "switch"}, {"prefix": "DroidDeck", "tier": "switch"}, *data["apks"]]}
        return data
    return patched


class ApkRules(helpers.DataDir):
    def rule(self, device, name, play_store=False, package=None, **card):
        self.write_json("cards.json", {"c": {"device": device, "layout": "esde", **card}})
        return android_settings.apk_rules("c", play_store)(name, package)

    def test_never(self):
        self.enterContext(mock.patch.object(store, "repo_json", never_rule(store.repo_json)))
        self.assertEqual(self.rule("full", "skipme-1.apk"), "not needed")

    def test_tier(self):
        self.enterContext(mock.patch.object(store, "repo_json", tier_rule(store.repo_json)))
        for name in ("gamenative-1.apk", "DroidDeck.apk"):
            self.assertIsNone(self.rule("retroid-pocket-nova", name))
            self.assertIsNone(self.rule("full", name))
            self.assertEqual(self.rule("retroid-pocket-mini", name), "device is below the Nova's tier")
        self.write_json("device-systems.json", {"retroid-pocket-mini": {"add": ["switch"]}})
        self.assertEqual(self.rule("retroid-pocket-mini", "gamenative-1.apk"), "device is below the Nova's tier")

    def test_package_rules(self):
        eden = "dev.eden.eden_emulator.nightly"
        self.assertIsNone(self.rule("retroid-pocket-nova", "", package=eden))
        self.assertEqual(self.rule("retroid-pocket-mini", "", package=eden), "device doesn't play Switch")
        self.assertIsNone(self.rule("full", "", package=eden))
        self.write_json("device-systems.json", {"retroid-pocket-mini": {"add": ["switch"]}})
        self.assertIsNone(self.rule("retroid-pocket-mini", "", package=eden))
        gba = "io.github.kyannon.gbads"
        self.assertIsNone(self.rule("retroid-pocket-duo", "", package=gba))
        self.assertEqual(self.rule("retroid-pocket-nova", "", package=gba), "not a dual-screen device")
        self.assertIsNone(self.rule("full", "", package=gba))

    def test_stable_eden_needs_switch(self):
        eden = "dev.eden.eden_emulator"
        self.assertIsNone(self.rule("retroid-pocket-nova", "", package=eden))
        self.assertEqual(self.rule("retroid-pocket-mini", "", package=eden), "device doesn't play Switch")

    def test_file_names_do_not_match_package_rules(self):
        self.assertIsNone(self.rule("retroid-pocket-mini", "Eden-1.apk"))
        self.assertIsNone(self.rule("retroid-pocket-nova", "gba-ds.apk"))

    def test_no_play_store(self):
        for device in ("magicx-zero40", "retroid-pocket-nova", "full"):
            self.assertIsNone(self.rule(device, "mixplorer-6.70.0-26022410.apk"))
            self.assertEqual(self.rule(device, "mixplorer-6.70.0-26022410.apk", play_store=True), "device has Google Play")
            self.assertIsNone(self.rule(device, "app.apk", play_store=True))

    def test_raofflineproxy(self):
        self.assertIsNone(self.rule("full", "RAOfflineProxy-1.apk"))
        self.assertEqual(android_settings._obtainium_only("RAOfflineProxy-1.apk"), "installed by Obtainium")
        self.assertEqual(android_settings._obtainium_only("x.apk", raofflineproxy.ANDROID_PACKAGE), "installed by Obtainium")
        self.assertIsNone(android_settings._obtainium_only("Obtainium.apk", "dev.imranr.obtainium"))
        self.assertEqual(self.rule("full", "RAOfflineProxy-1.apk", raofflineproxy=False),
                         "RAOfflineProxy is off for this card")
        self.assertEqual(self.rule("full", "RAOfflineProxy-1.apk", retroachievements=False),
                         "RAOfflineProxy is off for this card")
        package = raofflineproxy.ANDROID_PACKAGE
        self.assertIsNone(self.rule("full", "", package=package))
        self.assertEqual(self.rule("full", "", package=package, raofflineproxy=False), "RAOfflineProxy is off for this card")

    def test_full_installs_everything_else(self):
        self.assertIsNone(self.rule("full", "Obtainium.apk"))
