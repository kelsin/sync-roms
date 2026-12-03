"""Open a file of the local play library (a game's play.conf) in the user's editor."""
import os
import shlex
import subprocess
import sys

from . import ui


def editor_command(path: str) -> list[str]:
    """The command that edits path: $VISUAL, else $EDITOR (split as a shell would), else the system's text editor."""
    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    if editor:
        return [*shlex.split(editor), path]
    if sys.platform == "darwin":
        return ["open", "-t", path]
    if sys.platform == "win32":
        return ["notepad", path]
    return ["xdg-open", path]


@ui.uses_terminal
def edit(path: str) -> bool:
    """Edit path, in the terminal (an editor session's list suspended) until the editor exits. False, with a warning,
    when the editor can't be started."""
    try:
        subprocess.run(editor_command(path))
    except OSError as e:
        ui.warn(f"can't open an editor: {e}")
        return False
    return True
