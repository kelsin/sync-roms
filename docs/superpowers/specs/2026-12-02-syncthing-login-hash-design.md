# Syncthing GUI login stored as a hash

## Why

v6.0.0 added `syncthing_gui` with a plain password and the `bcrypt` package to hash it. `bcrypt` has no pure-Python wheel, so the Homebrew formula would need Rust to build it, and the tap bump failed `brew audit`. Storing the hash instead removes the dependency and keeps no plain password in `settings.json`.

## Approaches

- **Hash made by `htpasswd` (picked).** `/usr/sbin/htpasswd` ships with macOS (`apache2-utils`/`httpd-tools` on Linux). `htpasswd -niBC 10 USER` reads the password on stdin and prints `USER:$2y$10$...`. Syncthing takes `$2y$` (Go's bcrypt accepts any minor letter; `SetPassword` keeps any value matching `^\$2[aby]\$\d+\$.{50,}` as it is), in `config.xml` and over `PATCH /rest/config/gui`.
- Build bcrypt with Rust in the tap: slower installs, a Rust build dependency.
- Pure-Python bcrypt: too much code.

## Design

- `syncthing_gui` is `{"user": str, "password_hash": str}`; the hash must match `^\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}$`. A setting with a `password` key and no `password_hash` warns (once per run, like other malformed values) to run `sync-roms config syncthing-login`, and is ignored.
- `sync-roms config syncthing-login` asks for the user (default: the saved one) and the password twice (no echo), refuses an empty password, a mismatch or one over 72 bytes, hashes it with `htpasswd -niBC 10 USER` (password on stdin, never in argv), and saves `{"user", "password_hash"}`. Needs a terminal. Missing `htpasswd`: an error naming where to get it. Never prints the password or the hash.
- spruce: the hash is written into `config.xml` as it is; changed only when the user or the hash text differs. Android/SteamOS: compared with `GET /rest/config/gui`'s user and hash, and `PATCH` sends the hash. A device holding the same password under another hash is rewritten once.
- Remove `bcrypt` (`pyproject.toml`, `uv.lock`), `hash_password` and `checkpw`.
- Docs: README (Settings section, Commands table / config usage), CLAUDE.md, `usersettings` docstring, `cli.TOPICS`.
- Ships as `fix(syncthing): ...` (6.0.1): the feature is hours old, so no major bump.

## Left to the builder

Module placement of the command's code and exact messages.
