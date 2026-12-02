"""`sync-roms config syncthing-login`: ask for the Syncthing web UI login and save it as settings.json's `syncthing_gui`."""
import getpass
import subprocess
import sys

from . import spruce_syncthing, ui, usersettings

MISSING = ("`htpasswd` isn't installed: it is built into macOS (/usr/sbin/htpasswd) and comes from the apache2-utils "
           "package on Debian/Ubuntu or httpd-tools on Fedora")


def htpasswd_hash(user, password):
    """The bcrypt hash of password (cost 10) from `htpasswd`, which reads it from stdin so it never shows in a process list."""
    try:
        done = subprocess.run(["htpasswd", "-niBC", "10", user], input=password + "\n", capture_output=True, text=True)
    except FileNotFoundError:
        ui.fail(MISSING, 2)
    if done.returncode != 0:
        detail = next((line.strip() for line in done.stderr.splitlines() if line.strip()), "")
        ui.fail(f"htpasswd failed (exit {done.returncode}){f': {detail}' if detail else ''}", 2)
    hashed = done.stdout.partition(":")[2].strip()
    if not spruce_syncthing.PASSWORD_HASH.fullmatch(hashed):
        ui.fail("htpasswd didn't return a bcrypt hash", 2)
    return hashed


def run():
    if not sys.stdin.isatty():
        ui.fail("`config syncthing-login` asks for the password: run it in a terminal", 2)
    current = usersettings.load_settings().get("syncthing_gui")
    saved = current.get("user") if isinstance(current, dict) and isinstance(current.get("user"), str) else ""
    user = input(f"Syncthing web UI user{f' [{saved}]' if saved else ''}: ").strip() or saved
    if not user or ":" in user:
        ui.fail("The user can't be empty or hold a colon", 2)
    if user.startswith("-"):
        ui.fail("The user can't start with a dash (htpasswd would read it as an option)", 2)
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Password again: "):
        ui.fail("The passwords differ; nothing saved", 2)
    if not password or len(password.encode()) > 72:
        ui.fail("The password must be 1 to 72 bytes (bcrypt's limit); nothing saved", 2)
    usersettings.save_setting("syncthing_gui", {"user": user, "password_hash": htpasswd_hash(user, password)})
    print(ui.green(f"💾 Saved the syncthing_gui login for {user}."))
    return 0
