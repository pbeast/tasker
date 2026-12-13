"""Opening a coding agent in a new tab of the terminal tasker runs in: Rex or cmux; elsewhere it runs in place."""

import json
import shutil
import subprocess
from collections.abc import Mapping
from typing import TYPE_CHECKING

from tasker.core.errors import ExternalError

if TYPE_CHECKING:
    from tasker.core.work import WorkLaunch

TIMEOUT = 10
_LABELS = {"rex": "a new Rex tab", "cmux": "a new cmux tab", "here": "this terminal"}
_ENV = {"rex": ("REX_BLOCK",), "cmux": ("CMUX_TAB_ID", "CMUX_TUI_TERMINAL_ID")}


def detect_launcher(env: Mapping[str, str]) -> str:
    """The terminal whose env var is set and whose CLI is on PATH, in the order tab renaming uses; else "here"."""
    for launcher, names in _ENV.items():
        if any(env.get(name) for name in names) and shutil.which(launcher, path=env.get("PATH")):
            return launcher
    return "here"


def launcher_label(launcher: str) -> str:
    return _LABELS[launcher]


def _run(command: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, env=dict(env), capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL, check=False
    )


def _cmux_pane(env: Mapping[str, str]) -> str | None:
    """The pane tasker runs in (`cmux --json identify`), so the agent opens as a tab there instead of a split."""
    try:
        result = _run(["cmux", "--json", "identify"], env)
        caller = json.loads(result.stdout).get("caller") or {}
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return None
    pane = caller.get("pane") if result.returncode == 0 and caller.get("found") else None
    return pane if isinstance(pane, str) and pane else None


def tab_command(launcher: str, launch: "WorkLaunch", env: Mapping[str, str]) -> list[str]:
    if launcher == "rex":
        return ["rex", "window", "new", launch.name, "-c", str(launch.folder), "--", *launch.argv]
    harness = launch.harness
    command = ["cmux", "agent", "start", launch.name, "--cwd", str(launch.folder)]
    command += ["--harness", harness.name, "--cmd", harness.command]
    pane = _cmux_pane(env)
    if pane:
        command += ["--pane", pane]
    return [*command, "--focus", "--no-wait", "--", *launch.argv[1:]]


def open_tab(launcher: str, launch: "WorkLaunch", env: Mapping[str, str]) -> None:
    """Open the agent in a new, focused tab; raises ExternalError when the terminal's CLI fails."""
    command = tab_command(launcher, launch, env)
    try:
        result = _run(command, env)
    except (OSError, subprocess.SubprocessError) as error:
        raise ExternalError(f"Could not open {launcher_label(launcher)}: {error}") from None
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip() or f"exit code {result.returncode}"
        raise ExternalError(f"Could not open {launcher_label(launcher)}: {detail}")
