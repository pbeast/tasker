import os
import shlex
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path

from textual.app import App, SuspendNotSupported

from tasker.core.errors import UsageError


def editor_command(env: Mapping[str, str]) -> list[str]:
    return shlex.split(env.get("VISUAL") or env.get("EDITOR") or "vi")


def edit_file(app: App, env: Mapping[str, str], path: Path) -> None:
    """Suspend the application and open `path` in the user's editor."""
    command = [*editor_command(env), str(path)]
    try:
        with app.suspend():
            result = subprocess.run(command, check=False)
    except FileNotFoundError:
        raise UsageError(f"Editor {command[0]!r} not found.", hint="Set $EDITOR (or $VISUAL).") from None
    except SuspendNotSupported:
        raise UsageError("The editor cannot be opened from this terminal.") from None
    if result.returncode != 0:
        raise UsageError(f"The editor exited with code {result.returncode}; nothing was saved.")


def edit_text(app: App, env: Mapping[str, str], text: str, prefix: str = "tasker-") -> str:
    """Edit `text` in a temporary Markdown file and return the result."""
    handle, name = tempfile.mkstemp(prefix=prefix, suffix=".md")
    path = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
        edit_file(app, env, path)
        return path.read_text(encoding="utf-8")
    finally:
        path.unlink(missing_ok=True)
