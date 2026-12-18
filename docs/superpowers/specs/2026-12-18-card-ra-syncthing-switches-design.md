# Per-card RetroAchievements and Syncthing switches

## Why

A device given to someone else (a friend's or a family member's) must not get the user's RetroAchievements login or
join the user's Syncthing. Today the `ra_*` settings go to every card, and the card's `syncthing` field is read only on
spruce cards: Android and EmuDeck follow only the global `syncthing` setting.

## Goals

- A card can turn RetroAchievements off: sync and `config apply` then clear the RetroAchievements login on it and turn
  achievements off.
- A card's `syncthing` field works on Android and EmuDeck too, as it does on spruce.
- Both are switched in the card editor's S menu.

## Non-goals and anti-goals

- Syncthing off only skips Syncthing's setup; it removes nothing already on the device.
- Accepted cost (the user's call): with RetroAchievements off, every run also clears a login the device's new owner
  typed in themselves.
- No new global setting; the global `syncthing` setting off still wins everywhere.

## Approaches

- **Clear the login when off (picked by the user).** A device handed on is cleaned by one run; it also wipes a login
  the new owner added there.
- Skip writes when off: keeps the new owner's login, but leaves the user's login on a device that already had it.
  First picked, then changed by the user.
- One combined "not mine" switch: fewer rows, but Syncthing and RetroAchievements are separate choices. Not picked.

## Design

- **`retroachievements` card field**: a bool, on when absent, stored only as `false` (`store.card_flag` /
  `store.set_card_flag`, like `theme` and `raofflineproxy`). Off writes, whatever the `ra_*` settings say:
  - RetroArch (Android and EmuDeck `retroarch.cfg`): `cheevos_enable` `false`, `cheevos_username`, `cheevos_password`
    and `cheevos_token` empty;
  - the standalone emulators (`android_emulators`): enabled off where the emulator has that key (not ARMSX2), user and
    token empty (PPSSPP's token file emptied), no login request; Dolphin's controller binds still run;
  - spruce's RetroAchievements block: `modeToggle` `Disabled`, `username`, `password`, `webApiKey` empty,
    `enableOfflineProxy` `False`; `Saves/cheevos/apikey.txt` removed when present;
  - Knulli: `global.retroachievements=0` and its `username`, `password`, `webapikey` empty.
  Only keys that differ are written, so a clean device sees no change.
  RAOfflineProxy counts as off on a card whose RetroAchievements are off (every place that reads the `raofflineproxy`
  flag: `raofflineproxy.py`, `android_settings` (Obtainium list and access step), the `cards list` column).
- **`syncthing` card field on Android and EmuDeck**: `spruce_syncthing.enabled(card)` (card name) instead of
  `enabled()` in `android_settings.cfg_wanted` (the Syncthing save keys and folders), `android_syncthing.apply`,
  `android_ps2.apply`, `android_n64.apply` and `steamos_syncthing.apply`/`steamos_settings.apply` (the EmuDeck card's
  name from `settings_apply`'s `_mounted`). Default stays `spruce_syncthing.default_on`.
- **Card editor S menu**: a `🎖️ RetroAchievements` row on every card (🏆 stays RAOfflineProxy's); the `🔄 Syncthing` row on spruce, Android
  (`android.is_android`) and `emudeck` cards. `cards list`'s Syncthing column covers the same cards.
- Docs: CLAUDE.md's Card fields table (new `retroachievements` row, `syncthing` row no longer "Android and SteamOS
  follow only the setting") and the wiki pages that describe the S menu and card fields. Tests for each switch.

## Left to the builder

Where exactly each gate sits inside the writers, helper names, and test layout.
