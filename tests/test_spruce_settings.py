import contextlib
import io
import json
import os
import pathlib
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import commands, spruce_settings, store, usersettings  # noqa: E402

BASE = {"menuOptions": {"Other": {"x": {"selected": "1"}}}, "theme": "dark"}


class InstallBase(helpers.CardDir):
    syncthing = False  # the forced Syncthing settings are tested in Forced

    def setUp(self):
        super().setUp()
        self.path = self.cp("Saves", "spruce", "spruce-config.json")

    def put_config(self, data, raw=None):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(raw if raw is not None else json.dumps(data, indent=4) + "\n")

    def config(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def run_install(self, layout="spruce", dry_run=False, **settings):
        if not self.syncthing:
            settings.setdefault("syncthing", False)
        usersettings.save_settings(settings)
        out, self.err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(self.err):
            self.failures = spruce_settings.install("c", layout, self.card, dry_run)
        return out.getvalue()

    def block(self):
        return self.config()["menuOptions"]["RetroAchievements Settings"]


class Install(InstallBase):
    def test_sets_keys_and_keeps_the_rest(self):
        self.put_config(BASE)
        out = self.run_install(ra_mode="Hardcore", ra_username="me", ra_password="pw1",
                               ra_api_key="key1")
        self.assertEqual(self.failures, 0)
        self.assertEqual(self.block(), {"modeToggle": {"selected": "Hardcore"}, "username": {"selected": "me"},
                                        "password": {"selected": "pw1"}, "webApiKey": {"selected": "key1"}})
        config = self.config()
        self.assertEqual(config["theme"], "dark")
        self.assertEqual(config["menuOptions"]["Other"], BASE["menuOptions"]["Other"])
        self.assertIn("modeToggle = Hardcore", out)
        self.assertIn("username = me", out)
        self.assertIn("password = (hidden)", out)
        self.assertIn("webApiKey = (hidden)", out)
        self.assertNotIn("pw1", out + self.err.getvalue())
        self.assertNotIn("key1", out + self.err.getvalue())

    def test_existing_entry_keeps_its_sibling_fields(self):
        self.put_config({"menuOptions": {"RetroAchievements Settings": {
            "username": {"selected": "old", "options": ["a"]}, "other": {"selected": "z"}}}})
        self.run_install(ra_username="new")
        self.assertEqual(self.block(), {"username": {"selected": "new", "options": ["a"]}, "other": {"selected": "z"}})

    def test_bools_become_strings(self):
        self.put_config(BASE)
        self.run_install(ra_offline_proxy=True, ra_proxy_stats=False)
        self.assertEqual(self.block(), {"enableOfflineProxy": {"selected": "True"},
                                        "raproxyUsageStats": {"selected": "False"}})

    def test_nothing_set_does_nothing(self):
        store.write_cards({"c": {"device": "miyoo-mini", "layout": "spruce"}})  # no WiFi: no device name either
        self.put_config(BASE, raw='{"menuOptions":{}}')
        self.assertEqual(self.run_install(), "")
        self.assertEqual(self.failures, 0)
        self.assertEqual(self.err.getvalue(), "")
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"menuOptions":{}}')

    def test_no_rewrite_when_unchanged(self):
        self.put_config(BASE, raw=json.dumps({"menuOptions": {"RetroAchievements Settings": {
            "username": {"selected": "me"}}}}))  # compact formatting would change if rewritten
        before = os.stat(self.path).st_mtime_ns
        self.assertEqual(self.run_install(ra_username="me"), "")
        with open(self.path, encoding="utf-8") as f:
            self.assertNotIn("\n", f.read())
        self.assertEqual(os.stat(self.path).st_mtime_ns, before)

    def test_missing_file_is_skipped_with_a_warning(self):
        self.run_install(ra_username="me")
        self.assertFalse(os.path.exists(self.path))
        self.assertIn("spruce-config.json is missing", self.err.getvalue())
        self.assertEqual(self.failures, 0)

    def test_unusable_files_are_left_alone_with_a_warning(self):
        for raw in ("{not json", "[]", '{"menuOptions": 3}', "{}"):
            with self.subTest(raw=raw):
                self.put_config(None, raw=raw)
                self.run_install(ra_username="me")
                self.assertIn("can't be read", self.err.getvalue())
                with open(self.path, encoding="utf-8") as f:
                    self.assertEqual(f.read(), raw)

    def test_other_layouts_are_untouched(self):
        self.put_config(BASE)
        before = self.snapshot()
        self.assertEqual(self.run_install("onion", ra_username="me"), "")
        self.assertEqual(self.snapshot(), before)
        self.assertNotIn("RetroAchievements Settings", self.config()["menuOptions"])

    def test_dry_run_writes_nothing(self):
        self.put_config(BASE)
        out = self.run_install(dry_run=True, ra_password="pw1", ra_username="me")
        self.assertIn("Dry run: would set 2", out)
        self.assertIn("username = me", out)
        self.assertIn("password = (hidden)", out)
        self.assertNotIn("pw1", out)
        self.assertEqual(self.config(), BASE)

    def test_keeps_the_files_indent(self):
        self.put_config(None, raw=json.dumps(BASE, indent=2))
        self.run_install(ra_username="me")
        with open(self.path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('\n  "menuOptions"', text)
        self.assertFalse(text.endswith("\n"))


RICH = {"menuOptions": {
    "Button Settings": {"menuButton": {"selected": "L3", "options": ["L3", "Select"]}, "homeAction": {"selected": "Nothing"}},
    "Emulator Settings": {"raAutoSave": {"selected": "Custom"}, "perfectOverlays": {"selected": "False"}},
    "Battery Settings": {"lowPowerWarningPercent": {"selected": "4"}},
    "RetroAchievements Settings": {"username": {"selected": "me"}, "password": {"selected": "pw9"}}}}


class Entries(InstallBase):
    def entries(self, **settings):
        if not self.syncthing:
            settings.setdefault("syncthing", False)
        usersettings.save_settings(settings)
        with contextlib.redirect_stderr(io.StringIO()):
            return spruce_settings.entries("c", self.card)

    def test_entries_lists_unchanged_too(self):
        self.put_config({"menuOptions": {"RetroAchievements Settings": {"modeToggle": {"selected": "Casual"}}}})
        found = {e.key: e for e in self.entries(ra_mode="Casual", ra_username="me")}
        self.assertEqual(found["RetroAchievements Settings / modeToggle"].old, "Casual")
        self.assertEqual(found["RetroAchievements Settings / modeToggle"].new, "Casual")
        self.assertIsNone(found["RetroAchievements Settings / username"].old)
        self.assertEqual(found["RetroAchievements Settings / username"].new, "me")
        self.assertEqual({e.where for e in found.values()}, {"Saves/spruce/spruce-config.json"})

    def test_entries_hides_password(self):
        self.put_config(BASE)
        found = {e.key: e for e in self.entries(ra_password="pw1", ra_api_key="k", ra_username="me")}
        self.assertTrue(found["RetroAchievements Settings / password"].secret)
        self.assertTrue(found["RetroAchievements Settings / webApiKey"].secret)
        self.assertFalse(found["RetroAchievements Settings / username"].secret)

    def test_entries_empty_when_the_file_is_missing_or_unreadable(self):
        self.assertEqual(self.entries(ra_mode="Casual"), [])
        self.put_config(None, raw="not json")
        self.assertEqual(self.entries(ra_mode="Casual"), [])

    def test_entries_leaves_out_settings_the_file_lacks(self):
        self.put_config({"menuOptions": {"Emulator Settings": {"raAutoSave": {"selected": "True"}}}})
        keys = [e.key for e in self.entries(spruce_settings={"Emulator Settings": {"raAutoSave": "False"}})]
        self.assertEqual(keys, ["Emulator Settings / raAutoSave"])


KEY = "0123456789abcdefABCDEF0123456789"


class ApiKeyFile(InstallBase):
    def setUp(self):
        super().setUp()
        self.key_path = self.cp("Saves", "cheevos", "apikey.txt")

    def key_file(self):
        with open(self.key_path, encoding="utf-8") as f:
            return f.read()

    def test_writes_the_key_for_cheevos(self):
        self.put_config(BASE)
        out = self.run_install(ra_api_key=KEY)
        self.assertEqual(self.key_file(), KEY + "\n")
        self.assertEqual(self.block()["webApiKey"], {"selected": KEY})
        self.assertIn("Saves/cheevos/apikey.txt", out)
        self.assertNotIn(KEY, out + self.err.getvalue())

    def test_written_without_spruce_config(self):
        os.makedirs(self.cp("Saves"))
        self.run_install(ra_api_key=KEY)
        self.assertEqual(self.key_file(), KEY + "\n")

    def test_not_written_without_saves(self):
        self.run_install(ra_api_key=KEY)
        self.assertFalse(os.path.exists(self.key_path))

    def test_same_key_is_not_rewritten(self):
        self.put_config(BASE)
        os.makedirs(os.path.dirname(self.key_path))
        with open(self.key_path, "w", encoding="utf-8", newline="") as f:
            f.write("\n" + KEY + "  \r\n")
        out = self.run_install(ra_api_key=KEY)
        self.assertEqual(self.key_file(), "\n" + KEY + "  \n")
        self.assertNotIn("apikey.txt", out)

    def test_other_key_is_replaced(self):
        self.put_config(BASE)
        os.makedirs(os.path.dirname(self.key_path))
        with open(self.key_path, "w", encoding="utf-8") as f:
            f.write("x" * 32 + "\n")
        self.run_install(ra_api_key=KEY)
        self.assertEqual(self.key_file(), KEY + "\n")

    def test_bad_key_is_warned_about_and_not_written(self):
        self.put_config(BASE)
        self.run_install(ra_api_key="short")
        self.assertFalse(os.path.exists(self.key_path))
        self.assertIn("isn't a RetroAchievements Web API key", self.err.getvalue())
        self.assertNotIn("short", self.err.getvalue())

    def test_unset_key_leaves_the_file(self):
        self.put_config(BASE)
        os.makedirs(os.path.dirname(self.key_path))
        with open(self.key_path, "w", encoding="utf-8") as f:
            f.write(KEY + "\n")
        self.run_install(ra_mode="Casual")
        self.assertEqual(self.key_file(), KEY + "\n")

    def test_dry_run_writes_nothing(self):
        self.put_config(BASE)
        out = self.run_install(dry_run=True, ra_api_key=KEY)
        self.assertFalse(os.path.exists(self.key_path))
        self.assertIn("would write the RetroAchievements Web API key", out)

    def test_other_layouts_are_untouched(self):
        self.put_config(BASE)
        self.run_install(layout="onion", ra_api_key=KEY)
        self.assertFalse(os.path.exists(self.key_path))

    def test_entries_list_the_key_file_hidden(self):
        self.put_config(BASE)
        usersettings.save_settings({"syncthing": False, "ra_api_key": KEY})
        with contextlib.redirect_stderr(io.StringIO()):
            found = {e.where: e for e in spruce_settings.entries("c", self.card)}
        entry = found["Saves/cheevos/apikey.txt"]
        self.assertIsNone(entry.old)
        self.assertEqual(entry.new, KEY)
        self.assertTrue(entry.secret)


class CardOff(InstallBase):
    """A card with retroachievements off gets the block's login cleared, whatever the ra_* settings say."""
    SET = dict(ra_mode="Hardcore", ra_username="me", ra_password="pw1", ra_api_key=KEY, ra_offline_proxy=True)
    FULL = {"menuOptions": {"RetroAchievements Settings": {
        "modeToggle": {"selected": "Hardcore"}, "username": {"selected": "me"}, "password": {"selected": "pw1"},
        "webApiKey": {"selected": KEY}, "enableOfflineProxy": {"selected": "True"}, "raproxyUsageStats": {"selected": "True"}}}}

    def setUp(self):
        super().setUp()
        store.write_cards({"c": {"retroachievements": False}})
        self.key_path = self.cp("Saves", "cheevos", "apikey.txt")

    def put_key(self):
        os.makedirs(os.path.dirname(self.key_path), exist_ok=True)
        with open(self.key_path, "w", encoding="utf-8") as f:
            f.write(KEY + "\n")

    def test_cleared_values(self):
        self.assertEqual(spruce_settings.CLEARED, {"modeToggle": "Disabled", "username": "", "password": "",
                                                   "webApiKey": "", "enableOfflineProxy": "False"})

    def test_block_is_cleared_and_secrets_hidden(self):
        self.put_config(self.FULL)
        out = self.run_install(**self.SET)
        block = self.block()
        self.assertEqual({k: v["selected"] for k, v in block.items()},
                         {**spruce_settings.CLEARED, "raproxyUsageStats": "True"})
        self.assertIn("modeToggle = Disabled", out)
        self.assertNotIn("pw1", out + self.err.getvalue())
        self.assertNotIn(KEY, out + self.err.getvalue())

    def test_clears_with_no_ra_settings(self):
        self.put_config(self.FULL)
        self.run_install()
        self.assertEqual(self.block()["username"], {"selected": ""})

    def test_already_cleared_leaves_the_file_alone(self):
        cleared = {"menuOptions": {"RetroAchievements Settings": {k: {"selected": v} for k, v in spruce_settings.CLEARED.items()}}}
        self.put_config(cleared)
        before = pathlib.Path(self.path).read_bytes()
        out = self.run_install(**self.SET)
        self.assertEqual(pathlib.Path(self.path).read_bytes(), before)
        self.assertEqual(out, "")

    def test_missing_keys_are_not_added(self):
        self.put_config(BASE)
        before = pathlib.Path(self.path).read_bytes()
        self.run_install(**self.SET)
        self.assertEqual(pathlib.Path(self.path).read_bytes(), before)
        usersettings.save_settings({"syncthing": False, **self.SET})
        with contextlib.redirect_stderr(io.StringIO()):
            found = spruce_settings.entries("c", self.card)
        self.assertEqual([e for e in found if "RetroAchievements" in e.key], [])

    def test_entries_are_the_cleared_values(self):
        self.put_config(self.FULL)
        usersettings.save_settings({"syncthing": False, **self.SET})
        with contextlib.redirect_stderr(io.StringIO()):
            found = {e.key.split(" / ")[1]: e for e in spruce_settings.entries("c", self.card) if "RetroAchievements" in e.key}
        self.assertEqual({k: e.new for k, e in found.items() if k in spruce_settings.CLEARED}, spruce_settings.CLEARED)

    def test_key_file_is_removed(self):
        self.put_config(BASE)
        self.put_key()
        out = self.run_install(**self.SET)
        self.assertFalse(os.path.exists(self.key_path))
        self.assertIn("RetroAchievements Web API key removed from Saves/cheevos/apikey.txt", out)
        self.assertNotIn(KEY, out)

    def test_key_file_dry_run_keeps_it(self):
        self.put_config(BASE)
        self.put_key()
        out = self.run_install(dry_run=True, **self.SET)
        self.assertTrue(os.path.exists(self.key_path))
        self.assertIn("would remove", out)

    def test_key_file_listed_as_secret(self):
        self.put_config(BASE)
        self.put_key()
        usersettings.save_settings({"syncthing": False})
        with contextlib.redirect_stderr(io.StringIO()):
            found = {e.where: e for e in spruce_settings.entries("c", self.card)}["Saves/cheevos/apikey.txt"]
        self.assertTrue(found.secret)
        self.assertEqual(found.new, "")

    def test_no_key_file_no_entry(self):
        self.put_config(BASE)
        usersettings.save_settings({"syncthing": False})
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertNotIn("Saves/cheevos/apikey.txt", {e.where for e in spruce_settings.entries("c", self.card)})
        self.run_install(**self.SET)
        self.assertFalse(os.path.exists(self.key_path))

    def test_card_on_is_unchanged(self):
        store.write_cards({"c": {}})
        self.put_config(BASE)
        self.run_install(ra_username="me")
        self.assertEqual(self.block(), {"username": {"selected": "me"}})


class SharedSettings(Install):
    def shared(self, data):
        usersettings.save_settings({"spruce_settings": data})

    def selected(self, section, key):
        return self.config()["menuOptions"][section][key]["selected"]

    def test_applies_allowlisted_keys_keeping_other_fields(self):
        self.put_config(RICH)
        out = self.run_install(spruce_settings={"Button Settings": {"menuButton": "Select"},
                                                "Emulator Settings": {"perfectOverlays": "True"}})
        self.assertEqual(self.selected("Button Settings", "menuButton"), "Select")
        self.assertEqual(self.config()["menuOptions"]["Button Settings"]["menuButton"]["options"], ["L3", "Select"])
        self.assertEqual(self.selected("Emulator Settings", "perfectOverlays"), "True")
        self.assertIn("   Button Settings / menuButton = Select", out)
        self.assertIn("(2 set)", out)

    def test_value_types_are_kept(self):
        self.put_config({"menuOptions": {"Emulator Settings": {"raAutoSave": {"selected": "x"}}}})
        self.run_install(spruce_settings={"Emulator Settings": {"raAutoSave": 3}})
        self.assertIs(type(self.selected("Emulator Settings", "raAutoSave")), int)

    def test_missing_section_or_key_is_not_created(self):
        self.put_config(RICH)
        self.run_install(spruce_settings={"Network Settings": {"enableSSH": "True"},
                                          "Emulator Settings": {"raAutoLoad": "Custom"}})
        self.assertEqual(self.config(), RICH)

    def test_not_allowlisted_is_ignored_with_a_warning(self):
        self.put_config(RICH)
        self.run_install(spruce_settings={"Button Settings": {"homeAction": "Other"},
                                          "Battery Settings": {"lowPowerWarningPercent": "9"}})
        self.assertEqual(self.config(), RICH)
        self.assertEqual(self.err.getvalue().count("aren't shared"), 1)
        self.assertIn("Button Settings / homeAction", self.err.getvalue())

    def test_malformed_is_ignored_with_a_warning(self):
        for bad in ("x", ["a"], {"Button Settings": "L3"}):
            with self.subTest(bad=bad):
                self.put_config(RICH)
                self.assertEqual(self.run_install(spruce_settings=bad), "")
                self.assertIn("must be {section: {key: value}}", self.err.getvalue())
                self.assertEqual(self.config(), RICH)

    def test_no_rewrite_when_unchanged(self):
        self.put_config(None, raw=json.dumps(RICH))
        before = os.stat(self.path).st_mtime_ns
        self.assertEqual(self.run_install(spruce_settings={"Button Settings": {"menuButton": "L3"}}), "")
        self.assertEqual(os.stat(self.path).st_mtime_ns, before)

    def test_combined_with_retroachievements_in_one_write(self):
        self.put_config(RICH)
        out = self.run_install(ra_username="you", spruce_settings={"Button Settings": {"menuButton": "Select"}})
        self.assertIn("(2 set)", out)
        self.assertEqual(self.block()["username"]["selected"], "you")
        self.assertEqual(self.selected("Button Settings", "menuButton"), "Select")

    def test_dry_run_writes_nothing(self):
        self.put_config(RICH)
        out = self.run_install(dry_run=True, spruce_settings={"Button Settings": {"menuButton": "Select"}})
        self.assertIn("Dry run: would set 1", out)
        self.assertIn("Button Settings / menuButton = Select", out)
        self.assertEqual(self.config(), RICH)


FORCED = {"menuOptions": {
    "Emulator Settings": {"raAutoSave": {"selected": "Custom"}, "raAutoLoad": {"selected": "Custom"},
                          "keepSavesBetweenCores": {"selected": "Prompt"}},
    "Network Settings": {"enableSyncthing": {"selected": "False"}}}}


class Forced(InstallBase):
    syncthing = True

    def setUp(self):
        super().setUp()
        store.write_cards({"c": {"device": "anbernic-rg-sp", "layout": "spruce"}})
        self.put_config(FORCED)

    def selected(self, section, key):
        return self.config()["menuOptions"][section][key]["selected"]

    def values(self):
        return [self.selected("Emulator Settings", k) for k in ("raAutoSave", "raAutoLoad", "keepSavesBetweenCores")] + [
            self.selected("Network Settings", "enableSyncthing")]

    def test_forced_settings_applied_by_default(self):
        out = self.run_install()
        self.assertEqual(self.values(), ["True", "True", "Always", "True"])
        self.assertIn("   Emulator Settings / raAutoSave = True (Syncthing)", out)
        self.assertIn("   Network Settings / enableSyncthing = True (Syncthing)", out)

    def test_forced_beat_saved_values_silently(self):
        self.run_install(spruce_settings={"Emulator Settings": {"raAutoLoad": "False"}})
        self.assertEqual(self.selected("Emulator Settings", "raAutoLoad"), "True")
        self.assertNotIn("aren't shared", self.err.getvalue())

    def test_no_wifi_device_keeps_syncthing_off(self):
        store.write_cards({"c": {"device": "anbernic-rg-28xx", "layout": "spruce"}})
        self.run_install()
        self.assertEqual(self.values(), ["True", "True", "Always", "False"])

    def test_off_uses_saved_values(self):
        out = self.run_install(syncthing=False, spruce_settings={"Emulator Settings": {"raAutoLoad": "False"}})
        self.assertEqual(self.values(), ["Custom", "False", "Prompt", "False"])
        self.assertNotIn("Syncthing", out)

    def test_missing_forced_key_warns(self):
        self.put_config({"menuOptions": {"Emulator Settings": {"raAutoSave": {"selected": "Custom"}}}})
        self.run_install()
        self.assertIn("spruce-config.json has no Emulator Settings / raAutoLoad; update spruceOS for Syncthing saves to work",
                      self.err.getvalue())
        self.assertEqual(self.selected("Emulator Settings", "raAutoSave"), "True")

    def test_old_card_without_the_device_name_keys_warns_once(self):
        self.run_install()
        err = self.err.getvalue()
        self.assertEqual(err.count("Network Settings / hostname"), 1)
        self.assertIn("has no Network Settings / hostnameSource; update spruceOS for the device name it answers to over mDNS", err)

    def test_device_name_set_when_the_card_has_the_keys(self):
        cfg = json.loads(json.dumps(FORCED))
        cfg["menuOptions"]["Network Settings"].update(hostnameSource={"selected": "device"}, hostname={"selected": ""})
        self.put_config(cfg)
        out = self.run_install()
        self.assertEqual(self.selected("Network Settings", "hostnameSource"), "custom")
        self.assertEqual(self.selected("Network Settings", "hostname"), "c")
        self.assertIn("hostname = c (device name)", out)

    def test_device_name_set_with_syncthing_off(self):
        cfg = json.loads(json.dumps(FORCED))
        cfg["menuOptions"]["Network Settings"].update(hostnameSource={"selected": "device"}, hostname={"selected": ""})
        self.put_config(cfg)
        out = self.run_install(syncthing=False)
        self.assertEqual(self.selected("Network Settings", "hostname"), "c")
        self.assertEqual(self.selected("Network Settings", "enableSyncthing"), "False")
        self.assertIn("hostname = c (device name)", out)

    def test_hotkey_button_set_from_the_device(self):
        cfg = json.loads(json.dumps(FORCED))
        cfg["menuOptions"]["Emulator Settings"]["raHotkeyMiyoo"] = {"selected": "Select"}
        self.put_config(cfg)
        out = self.run_install()
        self.assertEqual(self.selected("Emulator Settings", "raHotkeyMiyoo"), "Menu")
        self.assertIn("raHotkeyMiyoo = Menu (hotkey)", out)

    def test_hotkey_button_not_forced_on_other_devices(self):
        store.write_cards({"c": {"device": "trimui-brick", "layout": "spruce"}})
        cfg = json.loads(json.dumps(FORCED))
        cfg["menuOptions"]["Emulator Settings"]["raHotkeyMiyoo"] = {"selected": "Select"}
        self.put_config(cfg)
        self.run_install()
        self.assertEqual(self.selected("Emulator Settings", "raHotkeyMiyoo"), "Select")
        self.assertIn("raHotkeyMiyoo", spruce_settings.allowed("c")["Emulator Settings"])

    def test_hotkey_button_never_allowlisted_on_its_devices(self):
        self.assertNotIn("raHotkeyMiyoo", spruce_settings.allowed("c")["Emulator Settings"])

    def test_device_name_skipped_without_wifi(self):
        store.write_cards({"c": {"device": "anbernic-rg-28xx", "layout": "spruce"}})
        cfg = json.loads(json.dumps(FORCED))
        cfg["menuOptions"]["Network Settings"].update(hostnameSource={"selected": "device"}, hostname={"selected": ""})
        self.put_config(cfg)
        self.run_install(syncthing=False)
        self.assertEqual(self.selected("Network Settings", "hostnameSource"), "device")

    def test_device_name_keys_never_allowlisted_or_imported(self):
        usersettings.save_settings({"syncthing": False, "spruce_settings": {"Network Settings": {"hostname": "x"}}})
        self.assertNotIn("hostname", spruce_settings.allowed().get("Network Settings", []))
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(spruce_settings.wanted_settings("c"), [])
        self.assertEqual(err.getvalue(), "")

    def test_allowlist_drops_forced_keys_only_while_on(self):
        keys = {k for ks in spruce_settings.allowed().values() for k in ks}
        self.assertFalse(keys & {"raAutoSave", "raAutoLoad", "keepSavesBetweenCores", "enableSyncthing"})
        usersettings.save_settings({"syncthing": False})
        self.assertIn("raAutoSave", spruce_settings.allowed()["Emulator Settings"])


class Import(helpers.Cmd):
    def setUp(self):
        super().setUp()
        usersettings.save_settings({"syncthing": False})
        self.card = os.path.join(self.tmp.name, "RGSP")
        store.write_cards({"RGSP": {"device": "full", "layout": "spruce"}})
        path = os.path.join(self.card, "Saves", "spruce", "spruce-config.json")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(RICH, f)

    def imp(self, answers):
        from unittest import mock
        with mock.patch("builtins.input", side_effect=answers):
            return self.run_cmd("config", "import", self.card)

    def saved(self):
        return self.read("settings.json")["spruce_settings"]

    ALL = {"Button Settings": {"menuButton": "L3"},
           "Emulator Settings": {"raAutoSave": "Custom", "perfectOverlays": "False"}}

    def test_yes_copies_only_allowlisted_keys(self):
        code, out, _ = self.imp(["y"])
        self.assertEqual(code, 0)
        self.assertEqual(self.saved(), self.ALL)
        self.assertIn("Button Settings / menuButton = L3", out)
        self.assertIn("Different or new (3)", out)
        self.assertNotIn("pw9", out)
        self.assertNotIn("RetroAchievements", out)

    def test_no_saves_nothing(self):
        code, out, _ = self.imp(["n"])
        self.assertEqual(code, 0)
        self.assertIsNone(self.read_or_none())

    def read_or_none(self):
        try:
            return self.read("settings.json").get("spruce_settings")
        except (OSError, ValueError):
            return None

    def test_enter_re_asks(self):
        code, _, _ = self.imp(["", "  ", "maybe", "y"])
        self.assertEqual(code, 0)
        self.assertEqual(self.saved(), self.ALL)

    def test_pick_saves_only_accepted(self):
        code, _, _ = self.imp(["p", "y", "", "n", "y"])  # raAutoSave y, a blank answer re-asks, perfectOverlays n, menuButton y
        self.assertEqual(code, 0)
        self.assertEqual(self.saved(), {"Button Settings": {"menuButton": "L3"},
                                        "Emulator Settings": {"raAutoSave": "Custom"}})

    def test_lists_identical_and_different(self):
        usersettings.save_settings({"eject": False, "syncthing": False, "spruce_settings": {
            "Button Settings": {"menuButton": "L3"}, "Emulator Settings": {"raAutoSave": "Old"}}})
        code, out, _ = self.imp(["y"])
        self.assertIn("Identical (1)", out)
        self.assertIn("Emulator Settings / raAutoSave = Old -> Custom", out)
        self.assertIn("Different or new (2)", out)
        saved = self.read("settings.json")
        self.assertEqual(saved["eject"], False)
        self.assertEqual(saved["spruce_settings"], self.ALL)

    def test_nothing_different_does_not_prompt(self):
        usersettings.save_settings({"syncthing": False, "spruce_settings": self.ALL})
        code, out, _ = self.imp([])  # any input() call would raise StopIteration
        self.assertEqual(code, 0)
        self.assertIn("nothing to import", out)

    def test_no_input_saves_nothing(self):
        code, _, err = self.imp(EOFError)
        self.assertEqual(code, 2)
        self.assertIn("nothing was saved", err)
        self.assertIsNone(self.read_or_none())

    def test_by_name_finds_the_mounted_folder(self):
        from unittest import mock
        with mock.patch("sync_roms.store.card_folder", lambda name: os.path.join(self.tmp.name, name)), \
                mock.patch("builtins.input", side_effect=["y"]):
            code, out, _ = self.run_cmd("config", "import", "RGSP")
        self.assertEqual(code, 0)
        self.assertEqual(self.saved(), self.ALL)

    def test_name_with_no_mounted_folder(self):
        from unittest import mock
        # /Volumes/RGSP can be a real mounted card on a dev machine
        with mock.patch("sync_roms.store.card_folder", lambda name: os.path.join(self.tmp.name, "none", name)):
            code, _, err = self.run_cmd("config", "import", "RGSP")
        self.assertEqual(code, 2)
        self.assertIn("No folder", err)

    def test_unknown_card(self):
        other = os.path.join(self.tmp.name, "NOPE")
        os.makedirs(other)
        code, _, err = self.run_cmd("config", "import", other)
        self.assertEqual(code, 2)
        self.assertIn("No card named 'NOPE'", err)
        self.assertIn("cards new", err)

    def test_card_without_a_layout(self):
        store.write_cards({"RGSP": {"device": "full"}})
        code, _, err = self.run_cmd("config", "import", self.card)
        self.assertEqual(code, 2)
        self.assertIn("has no layout", err)

    def test_unsupported_layout(self):
        store.write_cards({"RGSP": {"device": "full", "layout": "onion"}})
        code, _, err = self.run_cmd("config", "import", self.card)
        self.assertEqual(code, 2)
        self.assertIn("importing settings from onion cards isn't supported yet (supported: spruce, knulli)", err)

    def test_card_without_a_settings_file(self):
        os.makedirs(os.path.join(self.tmp.name, "RGSP2"))
        store.write_cards({"RGSP2": {"device": "full", "layout": "spruce"}})
        self.assertEqual(self.run_cmd("config", "import", os.path.join(self.tmp.name, "RGSP2"))[0], 2)

    def test_import_skips_forced_keys_while_on(self):
        usersettings.save_settings({})
        code, out, _ = self.imp(["y"])
        self.assertEqual(code, 0)
        self.assertNotIn("raAutoSave", out)
        self.assertEqual(self.saved(), {"Button Settings": {"menuButton": "L3"}, "Emulator Settings": {"perfectOverlays": "False"}})

    def test_spruce_spruce_import_is_gone(self):
        self.assertEqual(self.run_cmd("config", "spruce-import", self.card)[0], 2)


class AllowlistData(unittest.TestCase):
    def test_shape(self):
        from sync_roms import store
        data = store.repo_json("spruce-settings")
        self.assertIsInstance(data["note"], str)
        self.assertTrue(data["sections"])
        for section, keys in data["sections"].items():
            with self.subTest(section=section):
                self.assertTrue(keys)
                self.assertTrue(all(isinstance(k, str) for k in keys))
                self.assertEqual(len(keys), len(set(keys)))
        banned = {"homeAction", "overclockSpeedA30", "verboseLogging", "enableProxy", "lowPowerWarningPercent"}
        self.assertFalse(banned & {k for keys in data["sections"].values() for k in keys})
        for name in ("Battery Settings", "Proxy Settings", "RGB LED Settings", "LEDs Settings", "Audio Settings",
                     "RetroAchievements Settings"):
            self.assertNotIn(name, data["sections"])


class ConfigSet(helpers.Cmd):
    def test_mode_is_validated(self):
        code, _, err = self.run_cmd("config", "set", "ra_mode", "Nope")
        self.assertEqual(code, 2)
        self.assertIn("Hardcore", err)
        code, _, err = self.run_cmd("config", "set", "ra_mode", "Softcore")
        self.assertEqual(code, 0)
        self.assertEqual(self.read("settings.json"), {"ra_mode": "Softcore"})

    def test_hidden_values_are_never_printed(self):
        for name in ("ra_password", "ra_api_key"):
            with self.subTest(name=name):
                self.assertIn(name, commands.HIDDEN)
                code, out, err = self.run_cmd("config", "set", name, "s3cret")
                self.assertEqual(code, 0)
                self.assertNotIn("s3cret", out + err)

    def test_bool_setting(self):
        code, _, _ = self.run_cmd("config", "set", "ra_offline_proxy", "true")
        self.assertEqual(code, 0)
        self.assertIs(self.read("settings.json")["ra_offline_proxy"], True)
        self.assertEqual(self.run_cmd("config", "set", "ra_offline_proxy", "yes")[0], 2)


if __name__ == "__main__":
    unittest.main()
