# Syncthing GUI login

## Why

One Syncthing GUI username and password on every device sync-roms sets Syncthing up on, and no spruce card left with spruceOS's public default login (`spruce`/`happygaming`) on a GUI that listens on `0.0.0.0:8384`.

## Goals

- A hand-edited `syncthing_gui` setting in `settings.json`: `{"user": str, "password": str}`, both non-empty; malformed warns once and is ignored (like `syncthing_server`).
- spruce cards (sync and `config apply`), Android Syncthing-Fork and SteamOS (`config apply`) get that login.
- Changed only when it differs: the user differs, or `bcrypt.checkpw(password, stored hash)` fails (a stored value that isn't a bcrypt hash counts as different).
- The password is never printed: entries are secret (`applied.Entry(..., secret=True)`), dry runs say the login would be set without the value.

## Non-goals

- No login when `syncthing_gui` is unset: behaviour stays as today (spruce's fresh config keeps `spruce`/`happygaming`).
- No change to the GUI address, TLS or API key.
- Not settable through `config set` (hand-edited, like `syncthing_server`, so the password stays out of shell history).

## Approaches

- **A. `bcrypt` dependency (picked).** Plain password in settings; hashed (`bcrypt.hashpw`, cost 10, `$2a$`-compatible) for spruce's `config.xml`; plain password sent over REST (Syncthing hashes it); `checkpw` against the device's hash decides whether anything changes, so dry runs are exact.
- B. User stores a bcrypt hash made by hand; no dependency, but a hand step and a rewrite every run on a device whose hash differs for the same password.
- C. Pure-Python bcrypt: too much code.

## Design

- `uv add bcrypt`. `spruce_syncthing.gui_login()` returns the validated `(user, password)` or None.
- **spruce** (`spruce_syncthing`): the login is applied whenever Syncthing is on for the card and the device has WiFi, with or without `syncthing_server`. `merge_config` takes the login: sets `<gui><user>` and `<gui><password>` (creating `<gui>` when missing) when they differ; a fresh config uses it instead of the default. With no `config.xml`, no server and a login, a fresh config is written with the login only (spruceOS then skips its own `generate`, which is fine: `_fresh_root` already holds what its repair step forces). `_config_entries` lists `gui user` and `gui password` (secret).
- **Android / SteamOS** (`android_syncthing.configure`, used by both): `GET /rest/config/gui`; when it differs, `PATCH /rest/config/gui` `{"user", "password"}`; entries as above. The export/REST step runs when `syncthing_server` or `syncthing_gui` is set (today only with the server). SteamOS never installs Syncthing for the login alone.
- `config push` copies `syncthing_gui` like any other setting.
- Docs: README Settings section and `usersettings.load_settings` docstring; CLAUDE.md's `settings.json` list and the spruce Syncthing bullet.
- Tests: validation, spruce merge (existing default login replaced, already-right login untouched, missing `<gui>`, fresh config with and without a server), REST plan (differs / same), password absent from printed output.

## Left to the builder

Exact helper names and where the REST GUI call sits inside `configure`.
