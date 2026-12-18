import contextlib
import io
import json
import os
import sys
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolate  # noqa: E402,F401
from sync_roms import adb, android, android_emulators as em, store, ui, usersettings  # noqa: E402

EMU = {e["name"]: e for e in em.EMULATORS}
TARGET = android.Target("S", "Model", "V", "card")


class IniSet(unittest.TestCase):
    def test_keeps_other_lines_and_changes_only_the_key(self):
        text = "[A]\nx = 1\n\n[Achievements]\nEnabled=no\nOther = 2\n[B]\ny = 3\n"
        out = em.ini_set(text, "Achievements", {"Enabled": "yes"})
        self.assertEqual(out, "[A]\nx = 1\n\n[Achievements]\nEnabled = yes\nOther = 2\n[B]\ny = 3\n")

    def test_crlf_stays(self):
        out = em.ini_set("[S]\r\nA = 1\r\n", "S", {"A": "2", "B": "3"})
        self.assertEqual(out, "[S]\r\nA = 2\r\nB = 3\r\n")

    def test_missing_key_goes_at_end_of_its_section(self):
        out = em.ini_set("[S]\nA = 1\n\n[T]\nB = 2\n", "S", {"C": "3"})
        self.assertEqual(out, "[S]\nA = 1\nC = 3\n\n[T]\nB = 2\n")

    def test_missing_section_goes_at_end_of_file(self):
        self.assertEqual(em.ini_set("[T]\nB = 2", "S", {"C": "3"}), "[T]\nB = 2\n\n[S]\nC = 3\n")
        self.assertEqual(em.ini_set("", "S", {"C": "3"}), "[S]\nC = 3\n")

    def test_section_names_match_exactly(self):
        text = "[achievements]\nEnabled = no\n"
        self.assertIsNone(em.ini_get(text, "Achievements", "Enabled"))
        self.assertEqual(em.ini_get(text, "achievements", "Enabled"), "no")
        self.assertIn("[Achievements]\nEnabled = yes\n", em.ini_set(text, "Achievements", {"Enabled": "yes"}))


class Plan(unittest.TestCase):
    def values(self, name, text="", token=None, **settings):
        return em.plan(EMU[name], text, token, settings)

    def test_mode_mapping(self):
        for mode, expected in (("Disabled", {"Enabled": "no"}),
                               ("Casual", {"Enabled": "yes", "HardcoreMode": "no"}),
                               ("Softcore", {"Enabled": "yes", "HardcoreMode": "no"}),
                               ("Hardcore", {"Enabled": "yes", "HardcoreMode": "yes"})):
            self.assertEqual(self.values("Flycast", ra_mode=mode)[1], expected, mode)
        self.assertEqual(self.values("PPSSPP", ra_mode="Hardcore")[1],
                         {"AchievementsEnable": "True", "AchievementsChallengeMode": "True"})
        self.assertEqual(self.values("Dolphin", ra_mode="Casual")[1], {"Enabled": "True", "HardcoreEnabled": "False"})

    def test_manual_and_unset_leave_alone(self):
        self.assertEqual(self.values("Flycast", ra_mode="Manual")[0], [])
        self.assertEqual(self.values("Flycast")[0], [])

    def test_armsx2_never_gets_enabled_or_hardcore(self):
        self.assertEqual(self.values("ARMSX2", ra_mode="Hardcore")[0], [])

    def test_unchanged_value_not_written(self):
        entries, values, _ = self.values("Flycast", "[achievements]\nEnabled = YES\nHardcoreMode = no\n", ra_mode="Casual")
        self.assertEqual(values, {})
        self.assertTrue(all(e.old == e.new for e in entries))

    def test_login_unchanged_when_user_matches_and_token_present(self):
        text = "[Achievements]\nUsername = KELSIN\nToken = abc\n"
        entries, _, login = self.values("ARMSX2", text, ra_username="kelsin", ra_password="pw")
        self.assertFalse(login)
        self.assertEqual(entries[0].old, entries[0].new)
        self.assertTrue(entries[0].secret)

    def test_login_changed_without_token_or_other_user(self):
        for text in ("[Achievements]\nUsername = kelsin\nToken =\n", "[Achievements]\nUsername = other\nToken = abc\n", ""):
            entries, _, login = self.values("ARMSX2", text, ra_username="kelsin", ra_password="pw")
            self.assertTrue(login, text)
            self.assertNotEqual(entries[0].old, entries[0].new)

    def test_ppsspp_token_comes_from_its_own_file(self):
        text = "[Achievements]\nAchievementsUserName = kelsin\n"
        self.assertFalse(self.values("PPSSPP", text, "tok", ra_username="kelsin", ra_password="pw")[2])
        self.assertTrue(self.values("PPSSPP", text, "", ra_username="kelsin", ra_password="pw")[2])
        self.assertTrue(self.values("PPSSPP", text, None, ra_username="kelsin", ra_password="pw")[2])

    def test_no_login_without_password(self):
        self.assertEqual(self.values("Dolphin", ra_username="kelsin")[0], [])


class PlanOff(unittest.TestCase):
    def off(self, name, text="", token=None):
        return em.plan(EMU[name], text, token, {"ra_mode": "Hardcore", "ra_username": "kelsin", "ra_password": "pw"}, off=True)

    def test_plan_off_clears_dolphin(self):
        entries, values, login = self.off("Dolphin", "[Achievements]\nEnabled = True\nUsername = kelsin\nApiToken = t\n")
        self.assertEqual(values, {"Enabled": "False", "Username": "", "ApiToken": ""})
        self.assertFalse(login)
        self.assertTrue([e for e in entries if e.key == "login"][0].secret)

    def test_plan_off_armsx2_only_login(self):
        _, values, _ = self.off("ARMSX2", "[Achievements]\nUsername = kelsin\nToken = t\n")
        self.assertEqual(values, {"Username": "", "Token": ""})

    def test_plan_off_flycast_words(self):
        _, values, _ = self.off("Flycast", "[achievements]\nEnabled = yes\n")
        self.assertEqual(values["Enabled"], "no")

    def test_plan_off_absent_enabled_key_is_left_alone(self):
        for text in ("", "[Achievements]\nUsername =\n"):
            entries, values, _ = self.off("Dolphin", text)
            self.assertEqual(values, {}, text)
            self.assertFalse(any(e.old != e.new for e in entries), text)

    def test_plan_off_never_adds_an_absent_user_key(self):
        _, values, _ = self.off("Dolphin", "[Achievements]\nApiToken = t\n")
        self.assertEqual(values, {"ApiToken": ""})

    def test_plan_off_already_clean(self):
        entries, values, login = self.off("Dolphin", "[Achievements]\nEnabled = False\nUsername =\nApiToken =\n")
        self.assertEqual(values, {})
        self.assertFalse(login)
        self.assertFalse(any(e.old != e.new for e in entries))


class Token(unittest.TestCase):
    def reply(self, body):
        response = mock.MagicMock()
        response.__enter__.return_value = io.BytesIO(json.dumps(body).encode())
        return response

    def run_token(self, **kw):
        err = io.StringIO()
        with mock.patch("urllib.request.urlopen", **kw) as urlopen, contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(err):
            token = em.ra_token("u", "p w")
        return token, urlopen, err.getvalue()

    def test_success(self):
        token, urlopen, _ = self.run_token(return_value=self.reply({"Success": True, "User": "u", "Token": "T"}))
        self.assertEqual(token, "T")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.data, b"r=login2&u=u&p=p+w")
        self.assertTrue(request.get_header("User-agent").startswith("sync-roms/"))
        self.assertEqual(urlopen.call_args[1]["timeout"], 30)

    def test_failure_reply_warns(self):
        token, _, err = self.run_token(return_value=self.reply({"Success": False, "Error": "Invalid password"}))
        self.assertIsNone(token)
        self.assertIn("RetroAchievements login failed: Invalid password", err)

    def test_network_error_warns(self):
        token, _, err = self.run_token(side_effect=urllib.error.URLError("down"))
        self.assertIsNone(token)
        self.assertIn("RetroAchievements login failed", err)


    def test_non_string_or_empty_token_is_a_failed_login(self):
        for token in (123, "", None, ["T"]):
            result, _, err = self.run_token(return_value=self.reply({"Success": True, "Token": token}))
            self.assertIsNone(result, token)
            self.assertIn("RetroAchievements login failed: no token returned", err)

    def test_http_error_uses_the_error_in_its_body(self):
        body = io.BytesIO(json.dumps({"Success": False, "Error": "Invalid password"}).encode())
        error = urllib.error.HTTPError("https://x", 401, "Unauthorized", {}, body)
        self.addCleanup(error.close)
        token, _, err = self.run_token(side_effect=error)
        self.assertIsNone(token)
        self.assertIn("RetroAchievements login failed: Invalid password", err)
        self.assertNotIn("p w", err)

    def test_http_error_without_json_body_uses_the_exception(self):
        error = urllib.error.HTTPError("https://x", 500, "Server Error", {}, io.BytesIO(b"<html>"))
        self.addCleanup(error.close)
        token, _, err = self.run_token(side_effect=error)
        self.assertIsNone(token)
        self.assertIn("RetroAchievements login failed: HTTP Error 500", err)


class Apply(unittest.TestCase):
    def setUp(self):
        self.out, self.err = io.StringIO(), io.StringIO()
        quiet = contextlib.ExitStack()
        quiet.enter_context(contextlib.redirect_stdout(self.out))
        quiet.enter_context(contextlib.redirect_stderr(self.err))
        self.addCleanup(quiet.close)
        store.write_cards({})
        self.packages, self.remote, self.dirs = [], {}, set()
        self.pushed, self.shells, self.running = {}, [], False
        self.settings = {}
        self.token_calls = []
        self.assume_yes, self.terminal, self.answer = False, True, False
        patches = (
            (adb, "shell", self.shell), (adb, "pull", self.pull), (adb, "push", self.push),
            (adb, "is_file", lambda s, p: p in self.remote), (adb, "is_dir", lambda s, p: p in self.dirs),
            (android, "running", lambda s, pkg: self.running),
            (usersettings, "load_settings", lambda: self.settings),
            (em, "ra_token", self.ra_token),
            (ui, "has_terminal", lambda: self.terminal),
            (ui, "confirm", lambda *a, **k: self.answer),
        )
        for target, name, value in patches:
            self.enterContext(mock.patch.object(target, name, value))

    def ra_token(self, user, password):
        self.token_calls.append(user)
        return "TOK"

    def shell(self, serial, *words, check=True):
        self.shells.append(words)
        if words[:3] == ("pm", "list", "packages"):
            return "\n".join("package:" + p for p in self.packages)
        return ""

    def pull(self, serial, remote, local):
        with open(local, "w", encoding="utf-8", newline="") as f:
            f.write(self.remote[remote])

    def push(self, serial, local, remote):
        with open(local, encoding="utf-8", newline="") as f:
            self.pushed[remote] = f.read()

    def run_apply(self, dry_run=False):
        failed = []
        with mock.patch.object(ui, "ASSUME_YES", self.assume_yes):
            em.apply("S", TARGET, dry_run, failed)
        return failed

    def test_not_installed_does_nothing(self):
        self.settings = {"ra_mode": "Hardcore"}
        self.run_apply()
        self.assertEqual(self.pushed, {})
        self.assertEqual(self.out.getvalue(), "")

    def test_ppsspp_without_ini_reminds_and_writes_nothing(self):
        self.packages = ["org.ppsspp.ppsspp"]
        self.settings = {"ra_mode": "Hardcore"}
        self.run_apply()
        self.assertIn("📱 In PPSSPP, set Settings > System > Memory Stick folder to the SD card's root (/storage/V)",
                      self.out.getvalue())
        self.assertEqual(self.pushed, {})

    def test_ppsspp_gold_wins_and_dat_has_no_newline(self):
        self.packages = ["org.ppsspp.ppsspp", "org.ppsspp.ppssppgold"]
        self.remote["/storage/V/PSP/SYSTEM/ppsspp.ini"] = "[Achievements]\r\nAchievementsEnable = False\r\n"
        self.settings = {"ra_mode": "Casual", "ra_username": "kelsin", "ra_password": "pw"}
        self.run_apply()
        self.assertEqual(self.pushed["/storage/V/PSP/SYSTEM/ppsspp.ini"],
                         "[Achievements]\r\nAchievementsEnable = True\r\nAchievementsChallengeMode = False\r\n"
                         "AchievementsUserName = kelsin\r\n")
        self.assertEqual(self.pushed["/storage/V/PSP/SYSTEM/ppsspp_retroachievements.dat"], "TOK")
        self.assertNotIn("TOK", self.out.getvalue())

    def test_flycast_without_emu_cfg_notes(self):
        self.packages = ["com.flycast.emulator"]
        self.settings = {"ra_mode": "Hardcore"}
        self.run_apply()
        self.assertIn("Flycast: open it once, keeping its default folder", self.out.getvalue())
        self.assertEqual(self.pushed, {})

    def test_dolphin_without_config_folder_notes_and_missing_ini_starts_empty(self):
        self.packages = ["org.dolphinemu.dolphinemu"]
        self.settings = {"ra_mode": "Hardcore"}
        self.run_apply()
        self.assertIn("Dolphin: open it once, then run config apply again", self.out.getvalue())
        self.assertEqual(self.pushed, {})
        self.dirs.add("/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config")
        self.run_apply()
        self.assertEqual(list(self.pushed.values()), ["[Achievements]\nEnabled = True\nHardcoreEnabled = True\n"])

    def test_dry_run_pushes_nothing_stops_nothing_no_request(self):
        self.packages = ["com.flycast.emulator"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_mode": "Hardcore", "ra_username": "kelsin", "ra_password": "pw"}
        self.running = True
        self.run_apply(dry_run=True)
        self.assertEqual(self.pushed, {})
        self.assertEqual(self.token_calls, [])
        self.assertFalse(any(w[0] == "am" for w in self.shells))
        self.assertIn("would set   enabled = yes (was no)", self.out.getvalue())

    def test_running_emulator_with_yes_warned_and_skipped(self):
        self.packages = ["com.flycast.emulator"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_mode": "Casual"}
        self.running, self.assume_yes = True, True
        failed = self.run_apply()
        self.assertEqual(failed, [])
        self.assertEqual(self.pushed, {})
        self.assertIn("Flycast is open on the device: its settings weren't written", self.err.getvalue())

    def test_open_emulator_makes_no_login_request(self):
        self.packages = ["com.flycast.emulator"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_username": "kelsin", "ra_password": "pw"}
        self.running, self.assume_yes = True, True
        self.run_apply()
        self.assertEqual(self.token_calls, [])
        self.assertEqual(self.pushed, {})

    def test_running_emulator_stopped_when_confirmed(self):
        self.packages = ["com.flycast.emulator"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_mode": "Casual"}
        self.running, self.answer = True, True
        self.run_apply()
        self.assertIn(("am", "force-stop", "com.flycast.emulator"), self.shells)
        self.assertEqual(len(self.pushed), 1)

    def test_running_emulator_declined_not_written(self):
        self.packages = ["com.flycast.emulator"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_mode": "Casual"}
        self.running = True
        self.run_apply()
        self.assertEqual(self.pushed, {})
        self.assertFalse(any(w[0] == "am" for w in self.shells))

    def test_token_fetched_once_for_several_emulators(self):
        self.packages = ["com.flycast.emulator", "org.dolphinemu.dolphinemu", "com.armsx2"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = yes\n"
        self.dirs.add("/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config")
        self.settings = {"ra_username": "kelsin", "ra_password": "pw"}
        self.run_apply()
        self.assertEqual(self.token_calls, ["kelsin"])
        self.assertEqual(self.pushed["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"],
                         "[achievements]\nEnabled = yes\nUserName = kelsin\nToken = TOK\n")
        self.assertIn("[Achievements]\nUsername = kelsin\nApiToken = TOK\n", "".join(self.pushed.values()))
        self.assertEqual(self.pushed["/storage/V/PS2/achievements.ini"], "[Achievements]\nUsername = kelsin\nToken = TOK\n")
        self.assertIn(("mkdir", "-p", "/storage/V/PS2"), self.shells)
        self.assertNotIn("TOK", self.out.getvalue())

    def test_failed_token_skips_login_but_writes_the_rest(self):
        self.packages = ["com.flycast.emulator"]
        path = "/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"
        self.remote[path] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_mode": "Casual", "ra_username": "kelsin", "ra_password": "pw"}
        with mock.patch.object(em, "ra_token", lambda u, p: None):
            self.run_apply()
        self.assertEqual(self.pushed[path], "[achievements]\nEnabled = yes\nHardcoreMode = no\n")

    def test_armsx2_reminder_shows_until_its_ini_exists(self):
        self.packages = ["com.armsx2"]
        self.run_apply(dry_run=True)
        self.assertIn("set the data folder to Custom → /storage/V/PS2", self.out.getvalue())
        self.assertIn("mcd002.ps2", self.out.getvalue())
        self.out.truncate(0)
        self.out.seek(0)
        self.remote["/storage/V/PS2/PCSX2-Android.ini"] = ""
        self.run_apply(dry_run=True)
        self.assertNotIn("set the data folder", self.out.getvalue())

    def test_adb_error_counts_for_that_emulator_only(self):
        self.packages = ["com.flycast.emulator", "org.dolphinemu.dolphinemu"]
        self.settings = {"ra_mode": "Casual"}
        self.dirs.add("/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config")
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = ""

        def pull(serial, remote, local):
            raise adb.AdbError("gone")
        with mock.patch.object(adb, "pull", pull):
            failed = self.run_apply()
        self.assertEqual(failed, ["Flycast"])
        self.assertEqual(len(self.pushed), 1)

    def test_undecodable_config_counts_for_that_emulator_only(self):
        self.packages = ["com.flycast.emulator", "org.dolphinemu.dolphinemu"]
        self.settings = {"ra_mode": "Casual"}
        self.dirs.add("/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config")
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = ""
        real = self.pull

        def pull(serial, remote, local):
            if remote.endswith("emu.cfg"):
                with open(local, "wb") as f:
                    f.write(b"[achievements]\n\xff\xfe\n")
            else:
                real(serial, remote, local)
        with mock.patch.object(adb, "pull", pull):
            failed = self.run_apply()
        self.assertEqual(failed, ["Flycast"])
        self.assertEqual(len(self.pushed), 1)

    def test_skipped_emulator_lists_nothing_as_set(self):
        self.packages = ["com.flycast.emulator"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_mode": "Casual"}
        self.running, self.assume_yes = True, True
        self.run_apply()
        self.assertNotIn("Enabled", self.out.getvalue())
        self.assertNotIn("enabled", self.out.getvalue())

    def test_failed_login_lists_no_login_entry(self):
        self.packages = ["com.flycast.emulator"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_mode": "Casual", "ra_username": "kelsin", "ra_password": "pw"}
        with mock.patch.object(em, "ra_token", lambda u, p: None):
            self.run_apply()
        self.assertIn("enabled = yes", self.out.getvalue())
        self.assertNotIn("login", self.out.getvalue())

    def test_dry_run_lists_every_entry_even_for_an_open_emulator(self):
        self.packages = ["com.flycast.emulator"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_mode": "Casual", "ra_username": "kelsin", "ra_password": "pw"}
        self.running = True
        self.run_apply(dry_run=True)
        self.assertIn("login", self.out.getvalue())
        self.assertIn("hardcore", self.out.getvalue())

    def test_file_is_read_again_after_stopping_the_emulator(self):
        self.packages = ["com.flycast.emulator"]
        path = "/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"
        self.remote[path] = "[achievements]\nEnabled = no\n"
        self.settings = {"ra_mode": "Casual"}
        self.running, self.answer = True, True
        real = self.shell

        def shell(serial, *words, check=True):
            if words[:2] == ("am", "force-stop"):
                self.remote[path] = "[achievements]\nEnabled = no\n[saved]\nin_game = 1\n"
            return real(serial, *words, check=check)
        with mock.patch.object(adb, "shell", shell):
            self.run_apply()
        self.assertEqual(self.pushed[path], "[achievements]\nEnabled = yes\nHardcoreMode = no\n[saved]\nin_game = 1\n")

    def test_dolphin_controls_pushed_on_retroid_only(self):
        self.packages = ["org.dolphinemu.dolphinemu"]
        config = "/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config"
        self.dirs.add(config)
        self.run_apply()
        self.assertEqual(self.pushed, {})
        failed = []
        em.apply("S", TARGET, False, failed, "retroid-pocket-nova")
        self.assertEqual(failed, [])
        self.assertEqual(sorted(self.pushed), [config + "/GCPadNew.ini", config + "/Profiles/Wiimote/Classic Controller.ini",
                                               config + "/Profiles/Wiimote/Wii Remote + Nunchuk.ini",
                                               config + "/Profiles/Wiimote/Wii Remote Sideways.ini", config + "/WiimoteNew.ini"])
        self.assertIn(("mkdir", "-p", config + "/Profiles/Wiimote"), self.shells)
        self.assertTrue(self.pushed[config + "/GCPadNew.ini"].startswith("[GCPad1]\nDevice = Android/1/Retroid Pocket Controller\n"))
        self.assertIn("Wii Remote 1", self.out.getvalue())

    def test_dolphin_controls_dry_run_pushes_nothing_and_open_dolphin_is_skipped(self):
        self.packages = ["org.dolphinemu.dolphinemu"]
        self.dirs.add("/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config")
        em.apply("S", TARGET, True, [], "retroid-pocket-nova")
        self.assertEqual(self.pushed, {})
        self.assertIn("GameCube controller 1", self.out.getvalue())
        self.running, self.assume_yes = True, True
        with mock.patch.object(ui, "ASSUME_YES", True):
            em.apply("S", TARGET, False, [], "retroid-pocket-nova")
        self.assertEqual(self.pushed, {})
        self.assertIn("Dolphin is open on the device: its settings weren't written", self.err.getvalue())

    def test_armsx2_reminder_shows_even_when_its_file_cannot_be_read(self):
        self.packages = ["com.armsx2"]
        self.remote["/storage/V/PS2/achievements.ini"] = ""

        def pull(serial, remote, local):
            raise adb.AdbError("gone")
        with mock.patch.object(adb, "pull", pull):
            failed = self.run_apply(dry_run=True)
        self.assertEqual(failed, ["ARMSX2"])
        self.assertIn("set the data folder to Custom → /storage/V/PS2", self.out.getvalue())


    PPSSPP_INI = "/storage/V/PSP/SYSTEM/ppsspp.ini"
    PPSSPP_DAT = "/storage/V/PSP/SYSTEM/ppsspp_retroachievements.dat"

    def card_off(self):
        store.write_cards({"card": {"retroachievements": False}})
        self.settings = {"ra_mode": "Hardcore", "ra_username": "kelsin", "ra_password": "pw"}

    def test_one_off_ppsspp_empties_token_file(self):
        self.card_off()
        self.packages = ["org.ppsspp.ppsspp"]
        self.remote[self.PPSSPP_INI] = "[Achievements]\nAchievementsEnable = True\nAchievementsUserName = kelsin\n"
        self.remote[self.PPSSPP_DAT] = "t"
        self.run_apply()
        self.assertEqual(self.pushed[self.PPSSPP_DAT], "")
        self.assertIn("AchievementsUserName =", self.pushed[self.PPSSPP_INI])
        self.assertIn("AchievementsEnable = False", self.pushed[self.PPSSPP_INI])

    def test_one_off_ppsspp_without_token_file_creates_none(self):
        self.card_off()
        self.packages = ["org.ppsspp.ppsspp"]
        self.remote[self.PPSSPP_INI] = "[Achievements]\nAchievementsEnable = True\nAchievementsUserName = kelsin\n"
        self.run_apply()
        self.assertIn(self.PPSSPP_INI, self.pushed)
        self.assertNotIn(self.PPSSPP_DAT, self.pushed)

    def test_apply_off_never_fetches_token(self):
        self.card_off()
        self.packages = ["com.flycast.emulator", "org.dolphinemu.dolphinemu"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = yes\n"
        self.dirs.add("/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config")
        self.run_apply()
        self.assertEqual(self.token_calls, [])
        self.assertEqual(len(self.pushed), 1)

    def test_one_off_fresh_dolphin_writes_nothing_and_stops_nothing(self):
        self.card_off()
        self.packages = ["org.dolphinemu.dolphinemu"]
        self.dirs.add("/storage/emulated/0/Android/data/org.dolphinemu.dolphinemu/files/Config")
        self.running, self.assume_yes = True, True
        with mock.patch.object(em, "_may_write", side_effect=AssertionError("asked")):
            self.run_apply()
        self.assertEqual(self.pushed, {})

    def test_one_off_clean_device_does_not_stop_emulator(self):
        self.card_off()
        self.packages = ["com.flycast.emulator"]
        self.remote["/storage/emulated/0/Android/data/com.flycast.emulator/files/emu.cfg"] = "[achievements]\nEnabled = no\nUserName =\nToken =\n"
        self.running, self.assume_yes = True, True
        with mock.patch.object(em, "_may_write", side_effect=AssertionError("asked")):
            self.run_apply()
        self.assertEqual(self.pushed, {})


if __name__ == "__main__":
    unittest.main()
