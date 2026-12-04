"""Add each device's Syncthing web UI address as a website of the user's 1Password item for that login, through the `op` CLI."""
import json
import shutil
import subprocess
import urllib.parse

from . import ui, usersettings

SETTING = "syncthing_gui_1password"  # the item's 1Password private link
PORT = 8384  # Syncthing's web UI port
_NO_OP = set()  # holds "op" once its absence was warned about this run


def parse_link(text):
    """(account, vault, item) from a 1Password private link (`https://start.1password.com/open/i?a=...&v=...&i=...`), None when it lacks one."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(text).query)
    ids = tuple(query.get(key, [""])[0] for key in ("a", "v", "i"))
    return ids if all(ids) else None


def website(host):
    return f"https://{host}.local:{PORT}"


def _norm(href):
    return href.strip().rstrip("/").lower()


def _has_passkey(data):
    """Whether the item JSON shows a passkey anywhere (a key, or a `type`, naming one): editing with a JSON template overwrites passkeys."""
    if isinstance(data, dict):
        return any("passkey" in key.lower() or (key == "type" and isinstance(value, str) and "passkey" in value.lower())
                   or _has_passkey(value) for key, value in data.items())
    return isinstance(data, list) and any(_has_passkey(value) for value in data)


def _failed(what, result):
    ui.warn(f"1Password: couldn't {what} the item, websites not added: {(result.stderr or '').strip() or f'op exited {result.returncode}'}")
    return False


def add_websites(hosts):
    """Add `https://<host>.local:8384` for each host missing from the `syncthing_gui_1password` item: one `op item get`, and one
    `op item edit` (the item's JSON on stdin) only when one is missing. True when done or nothing is set; False, warned, when it
    failed. Never raises, never prints the item or a field's value."""
    link = usersettings.load_settings().get(SETTING)
    if not link:
        return True
    ids = parse_link(link) if isinstance(link, str) else None
    if not ids:
        ui.warn(f"1Password: {SETTING} isn't an item's private link (Copy private link in 1Password), websites not added")
        return False
    if not shutil.which("op"):
        if "op" not in _NO_OP:
            _NO_OP.add("op")
            ui.warn("1Password: the op CLI isn't installed (`brew install 1password-cli`), websites not added")
        return False
    account, vault, item = ids
    where = [item, "--vault", vault, "--account", account]
    wanted = [website(host) for host in dict.fromkeys(hosts)]
    try:
        got = subprocess.run(["op", "item", "get", *where, "--format", "json"], capture_output=True, text=True)
        if got.returncode:
            return _failed("read", got)
        data = json.loads(got.stdout)
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        urls = data.get("urls") or []
        have = {_norm(u["href"]) for u in urls if isinstance(u, dict) and isinstance(u.get("href"), str)}
        missing = [url for url in wanted if _norm(url) not in have]
        title = data.get("title") or "the item"
        present = len(wanted) - len(missing)
        if present == 1 and len(wanted) == 1:
            print(ui.dim(f"{wanted[0]} is already a website of {title} in 1Password"))
        elif present:
            print(ui.dim(f"{present} website(s) already in {title} in 1Password"))
        if not missing:
            return True
        if _has_passkey(data):
            ui.warn(f"1Password: {title} holds a passkey, which editing it from op would overwrite: add {', '.join(missing)} by hand")
            return False
        data["urls"] = urls + [{"label": "website", "href": url} for url in missing]
        edit = subprocess.run(["op", "item", "edit", *where], input=json.dumps(data), capture_output=True, text=True)
        if edit.returncode:
            return _failed("update", edit)
    except OSError as e:
        ui.warn(f"1Password: op couldn't run, websites not added: {e}")
        return False
    except ValueError as e:
        ui.warn(f"1Password: op's answer couldn't be read, websites not added: {e}")
        return False
    for url in missing:
        print(ui.green(f"🔑 Added {url} to {title} in 1Password"))
    return True
