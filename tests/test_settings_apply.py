import json
import os
import shutil
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
import helpers  # noqa: E402
from sync_roms import adb, android, android_settings, quests_history, settings_apply, spruce_settings, spruce_wifi, steamos_settings, store, ui, usersettings  # noqa: E402

CATALOG = {"layouts": {"esde": {"roms_dir": "ROMs"}, "spruce": {"roms_dir": "Roms"}, "onion": {"roms_dir": "Roms"},
                       "emudeck": {"roms_dir": "Emulation/roms"}},
           "systems": {}, "devices": []}


class Apply(helpers.Cmd):
    def setUp(self):
        super().setUp()
        self.cards = {}
        self.root = os.path.join(self.tmp.name, "mnt")
        os.makedirs(self.root)
        for p in (mock.patch.object(store, "load_catalog", lambda: CATALOG),
                  mock.patch.object(ui, "has_terminal", lambda: True),
                  mock.patch.object(adb, "require", lambda mounted=False: "adb")):
            self.enterContext(p)
        self.resolve = self.enterContext(mock.patch.object(android, "resolve"))
        self.apply = self.enterContext(mock.patch.object(android_settings, "apply", return_value=0))
        self.enterContext(mock.patch("sync_roms.picker.saved_setup", lambda saved, d, layouts, name=None: (None, saved["layout"])))

    def card(self, name, layout, device="full"):
        self.cards[name] = {"device": device, "layout": layout}
        helpers.write_json(self.path("cards.json"), self.cards)
        base = os.path.join(self.root, name)
        os.makedirs(os.path.join(base, "Saves", "spruce"), exist_ok=True)
        return base

    def spruce(self, name="s", value="Casual"):
        base = self.card(name, "spruce")
        cfg = os.path.join(base, "Saves", "spruce", "spruce-config.json")
        with open(cfg, "w") as f:
            json.dump({"menuOptions": {"RetroAchievements Settings": {"modeToggle": {"selected": value}}}}, f)
        usersettings.save_settings({"ra_mode": "Casual", "syncthing": False})
        return base, cfg

    def mode(self, cfg):
        with open(cfg) as f:
            return json.load(f)["menuOptions"]["RetroAchievements Settings"]["modeToggle"]["selected"]

    def test_apply_spruce_card_by_name(self):
        _, cfg = self.spruce(value="Disabled")
        with mock.patch.object(store, "card_folder", lambda n: os.path.join(self.root, n)):
            code, _, _ = self.run_cmd("config", "apply", "s")
        self.assertEqual(code, 0)
        self.assertEqual(self.mode(cfg), "Casual")

    def test_apply_spruce_from_cwd(self):
        base, cfg = self.spruce(value="Disabled")
        old = os.getcwd()
        os.chdir(base)
        self.addCleanup(os.chdir, old)
        code, _, _ = self.run_cmd("config", "apply")
        self.assertEqual(code, 0)
        self.assertEqual(self.mode(cfg), "Casual")

    def history(self, base):
        with open(os.path.join(base, "Saves", "quests-history.jsonl"), "w") as f:
            f.write(json.dumps({"v": 2, "id": "x", "completed_at": 1}) + "\n")

    def test_apply_spruce_imports_quests_history(self):
        base, _ = self.spruce()
        self.history(base)
        code, _, _ = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 0)
        self.assertEqual([r["id"] for r in quests_history.load()], ["x"])

    def test_apply_spruce_dry_run_skips_quests_history(self):
        base, _ = self.spruce()
        self.history(base)
        code, _, _ = self.run_cmd("config", "apply", base, "--dry-run")
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(quests_history.PATH()))

    def test_apply_spruce_dry_run_lists_all(self):
        base, cfg = self.spruce(value="Casual")
        with open(cfg) as f:
            before = f.read()
        code, out, _ = self.run_cmd("config", "apply", base, "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("already set", out)
        with open(cfg) as f:
            self.assertEqual(f.read(), before)

    def test_apply_spruce_dry_run_lists_quit_hotkey(self):
        base, _ = self.spruce(value="Casual")
        for path, text in ((("spruce", "scripts", "platform", "tina-stock", "Brick.cfg"), 'RA_HOTKEY_LINE="input_enable_hotkey_btn"\nRA_START_VAL="6"\n'),
                           (("Saves", "ra-configs", "retroarch-Brick.cfg"), 'input_exit_emulator_btn = "0"\n')):
            full = os.path.join(base, *path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(text)
        code, out, _ = self.run_cmd("config", "apply", base, "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("input_exit_emulator_btn", out)

    STEPS = ("Spruce settings", "WiFi networks", "Syncthing", "Quit hotkey", "RetroArch settings", "DOSBox Pure options", "Quests history")

    def full_spruce(self):
        """A spruce card every step has something to write to: a WiFi network, a RetroArch config, RetroArch/ and a Quests history."""
        base, cfg = self.spruce(value="Disabled")
        usersettings.save_settings({"ra_mode": "Casual", "syncthing": False, "wifi_networks": [{"ssid": "home", "psk": "password1"}]})
        for path, text in ((("spruce", "scripts", "platform", "tina-stock", "Brick.cfg"), 'RA_HOTKEY_LINE="input_enable_hotkey_btn"\nRA_START_VAL="6"\n'),
                           (("Saves", "ra-configs", "retroarch-Brick.cfg"), 'input_exit_emulator_btn = "0"\n')):
            full = os.path.join(base, *path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(text)
        os.makedirs(os.path.join(base, "RetroArch"))
        self.history(base)
        return base, cfg

    def test_spruce_lists_every_step(self):
        base, _ = self.full_spruce()
        code, out, _ = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 0)
        for title in self.STEPS:
            self.assertIn(f"▸ {title}\n", out)
        self.assertLess(out.index("▸ Spruce settings"), out.index("▸ Quests history"))
        self.assertIn("Summary", out)
        self.assertIn("✅ changed", out)
        self.assertIn("⏭  skipped: Syncthing is off for this card", out)

    def test_spruce_second_run_is_all_noop(self):
        base, _ = self.full_spruce()
        self.assertEqual(self.run_cmd("config", "apply", base)[0], 0)
        code, out, _ = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 0)
        summary = out.split("Summary")[1]
        self.assertNotIn("changed", summary)
        self.assertNotIn("failed", summary)
        for title in ("Spruce settings", "WiFi networks", "Quit hotkey", "RetroArch settings", "DOSBox Pure options"):
            self.assertRegex(out, rf"▸ {title}\n(?:.*\n)*?   · \d+ already set")
        self.assertRegex(out, r"▸ Quests history\n(?:.*\n)*?   · nothing to do\n")

    def test_spruce_warning_is_the_skip_reason(self):
        base, _ = self.spruce()
        full = os.path.join(base, "Saves", "ra-configs", "retroarch-Brick.cfg")  # no spruce/scripts/platform/*/Brick.cfg
        os.makedirs(os.path.dirname(full))
        with open(full, "w") as f:
            f.write('input_exit_emulator_btn = "0"\n')
        code, out, _ = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 0)
        self.assertRegex(out, r"▸ Quit hotkey\n   ⏭  skipped: Saves/ra-configs/retroarch-Brick.cfg: spruce's Start button "
                              r"for Brick wasn't found; quit left on its default\n")

    def test_spruce_skip_reason(self):
        base, _ = self.spruce()
        shutil.rmtree(os.path.join(base, "Saves"))
        code, out, _ = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 0)
        self.assertRegex(out, r"▸ Spruce settings\n(?:.*\n)*?   ⏭  skipped: Saves/spruce/spruce-config.json is missing")
        self.assertIn("⏭  skipped: no wifi_networks in settings.json", out)
        self.assertIn("⏭  skipped: no RetroArch configs on the card", out)
        self.assertIn("⏭  skipped: RetroArch/ isn't on the card", out)
        self.assertIn("⏭  skipped: no file on the card", out)

    def test_spruce_dry_run_headers(self):
        base, cfg = self.full_spruce()
        with open(cfg) as f:
            before = f.read()
        code, out, _ = self.run_cmd("config", "apply", base, "--dry-run")
        self.assertEqual(code, 0)
        for title in self.STEPS:
            self.assertIn(f"▸ {title}\n", out)
        self.assertIn("would change", out.split("Summary")[1])
        self.assertIn("   would set   input_exit_emulator_btn", out)
        with open(cfg) as f:
            self.assertEqual(f.read(), before)

    def test_knulli_step(self):
        base = self.card("k", "knulli")
        conf = os.path.join(base, "system", "knulli.conf")
        os.makedirs(os.path.dirname(conf))
        with open(conf, "w") as f:
            f.write("a=1\n")
        usersettings.save_settings({"ra_username": "bob"})
        code, out, _ = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 0)
        self.assertIn("▸ Knulli settings\n", out)
        self.assertIn("✅ changed", out)
        self.assertIn("Summary", out)
        code, out, _ = self.run_cmd("config", "apply", base)
        self.assertRegex(out, r"   · \d+ already set\n")

    def test_knulli_missing_file_skipped(self):
        base = self.card("k", "knulli")
        code, out, _ = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 0)
        self.assertIn("⏭  skipped: system/knulli.conf is missing", out)

    def test_apply_other_layout_cwd_refused(self):
        base = self.card("o", "onion")
        old = os.getcwd()
        os.chdir(base)
        self.addCleanup(os.chdir, old)
        code, _, err = self.run_cmd("config", "apply")
        self.assertEqual(code, 2)
        self.assertIn("config apply supports spruce, Knulli and EmuDeck cards and Android devices, not onion", err)
        self.resolve.assert_not_called()

    def test_knulli_card_applies_knulli_conf(self):
        base = self.card("k", "knulli")
        conf = os.path.join(base, "system", "knulli.conf")
        os.makedirs(os.path.dirname(conf))
        with open(conf, "w") as f:
            f.write("a=1\n")
        usersettings.save_settings({"ra_username": "bob"})
        code, out, _ = self.run_cmd("config", "apply", base, "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("would set", out)
        with open(conf) as f:
            self.assertEqual(f.read(), "a=1\n")
        code, _, _ = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 0)
        with open(conf) as f:
            self.assertIn("global.retroachievements.username=bob\n", f.read())

    def test_apply_mounted_android_refused(self):
        base = self.card("a", "esde", "retroid-pocket-5")
        code, _, err = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 2)
        self.assertIn("Android cards are applied over adb: run `sync-roms config apply a` without a folder", err)
        self.resolve.assert_not_called()

    def _target(self, card="a"):
        self.resolve.return_value = mock.Mock(card=card)

    def test_apply_no_card_opens_device_picker(self):
        self.card("a", "esde", "retroid-pocket-5")
        self._target()
        code, _, _ = self.run_cmd("config", "apply")
        self.assertEqual(code, 0)
        self.assertIsNone(self.resolve.call_args[0][0])
        self.assertEqual(self.apply.call_args[0][3], False)

    def test_apply_android_card_name_resolves_it(self):
        self.card("a", "esde", "retroid-pocket-5")
        self._target()
        code, _, _ = self.run_cmd("config", "apply", "a", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(self.resolve.call_args[0][0], "a")
        self.assertEqual(self.apply.call_args[0][3], True)

    def test_apply_lost_device_exits_1(self):
        self.card("a", "esde", "retroid-pocket-5")
        self._target()
        self.apply.side_effect = adb.AdbError("gone")
        code, _, err = self.run_cmd("config", "apply", "a")
        self.assertEqual(code, 1)
        self.assertIn("Lost the connection to the device: gone", err)

    def test_apply_guest_spruce_card_refused(self):
        base, cfg = self.spruce(value="Disabled")
        self.cards["s"]["guest"] = True
        helpers.write_json(self.path("cards.json"), self.cards)
        with mock.patch.object(spruce_settings, "install") as ss, mock.patch.object(spruce_wifi, "install") as sw:
            for extra in ((), ("--dry-run",)):
                code, _, err = self.run_cmd("config", "apply", base, *extra)
                self.assertEqual(code, 2)
                self.assertIn("is a guest card", err)
        ss.assert_not_called()
        sw.assert_not_called()
        self.assertEqual(self.mode(cfg), "Disabled")

    def test_apply_guest_android_card_refused(self):
        self.card("a", "esde", "retroid-pocket-5")
        self.cards["a"]["guest"] = True
        helpers.write_json(self.path("cards.json"), self.cards)
        self._target()
        code, _, err = self.run_cmd("config", "apply", "a")
        self.assertEqual(code, 2)
        self.assertIn("is a guest card", err)
        self.apply.assert_not_called()

    def test_apply_unsaved_card_refused(self):
        code, _, err = self.run_cmd("config", "apply", "nope")
        self.assertEqual(code, 2)
        self.assertIn("No card named 'nope'", err)

    def test_apply_card_without_layout_refused(self):
        base = self.card("n", "spruce")
        self.cards["n"] = {"device": "full"}
        helpers.write_json(self.path("cards.json"), self.cards)
        code, _, err = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 2)
        self.assertIn("has no layout", err)

    def test_emudeck_routes_to_steamos(self):
        base = self.card("deck", "emudeck", "steam-deck")
        os.makedirs(os.path.join(base, "Emulation"))
        with mock.patch.object(steamos_settings, "apply", return_value=0) as apply:
            code, _, _ = self.run_cmd("config", "apply", base, "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(apply.call_args[0], (base, CATALOG["layouts"]["emudeck"], CATALOG["systems"], True, "deck"))
        self.resolve.assert_not_called()

    def test_emudeck_prints_summary(self):
        base = self.card("deck", "emudeck", "steam-deck")
        os.makedirs(os.path.join(base, "Emulation"))

        def apply(*args):
            with settings_apply.report.step("RetroArch settings"):
                settings_apply.report.unchanged(2)
            return 0
        with mock.patch.object(steamos_settings, "apply", side_effect=apply):
            code, out, _ = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 0)
        self.assertIn("Summary", out)

    def test_emudeck_failure_exits_1(self):
        base = self.card("deck", "emudeck", "steam-deck")
        os.makedirs(os.path.join(base, "Emulation"))
        with mock.patch.object(steamos_settings, "apply", return_value=1):
            self.assertEqual(self.run_cmd("config", "apply", base)[0], 1)

    def test_emudeck_without_emulation_refused(self):
        base = self.card("deck", "emudeck", "steam-deck")
        with mock.patch.object(steamos_settings, "apply") as apply:
            code, _, err = self.run_cmd("config", "apply", base)
        self.assertEqual(code, 2)
        self.assertIn("the folder that holds Emulation/", err)
        apply.assert_not_called()

    def test_emudeck_bare_name_hints_folder(self):
        self.card("deck", "emudeck", "steam-deck")
        with mock.patch.object(store, "card_folder", lambda n: os.path.join(self.tmp.name, "none", n)), \
                mock.patch.object(steamos_settings, "apply") as apply:
            code, _, err = self.run_cmd("config", "apply", "deck")
        self.assertEqual(code, 2)
        self.assertIn("the folder that holds Emulation/", err)
        apply.assert_not_called()

    def test_show_dry_run_still_refused(self):
        self.assertEqual(self.run_cmd("config", "show", "--dry-run")[0], 2)

    def test_parser(self):
        for argv in (("config", "apply"), ("config", "apply", "c")):
            with mock.patch("sync_roms.settings_apply.run", return_value=0) as r:
                self.assertEqual(self.run_cmd(*argv)[0], 0)
                self.assertEqual(r.call_args[0], (argv[2] if len(argv) > 2 else None, False))
        self.assertEqual(self.run_cmd("config", "apply", "a", "b")[0], 2)


if __name__ == "__main__":
    unittest.main()
