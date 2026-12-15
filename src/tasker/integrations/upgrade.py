"""`tasker upgrade`: upgrade the uv tool, then refresh the agent integrations with the new version."""

import json
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field

import tasker
from tasker.core.errors import ExternalError, UsageError
from tasker.integrations.install import detect

UV_TIMEOUT = 600
TASKER_TIMEOUT = 120


@dataclass
class UpgradeResult:
    previous: str
    version: str
    harnesses: list[dict] = field(default_factory=list)
    migration: list[str] = field(default_factory=list)
    migration_error: str | None = None

    @property
    def upgraded(self) -> bool:
        return self.version != self.previous

    def to_dict(self) -> dict:
        return {**asdict(self), "upgraded": self.upgraded}


def _run(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def _new_tasker(*args: str) -> list[str]:
    """The upgraded tasker: same environment as this process, but a fresh interpreter that loads the new code."""
    return [sys.executable, "-m", "tasker", *args]


def _output(result: subprocess.CompletedProcess) -> str:
    return (result.stderr or result.stdout or "").strip()


def upgrade_package() -> None:
    uv = shutil.which("uv")
    if uv is None:
        raise UsageError(
            "uv is not on PATH.", hint="tasker upgrade runs `uv tool upgrade tasker`; install uv or upgrade by hand."
        )
    try:
        result = _run([uv, "tool", "upgrade", "tasker"], UV_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as error:
        raise ExternalError(f"uv tool upgrade tasker failed: {error}") from None
    if result.returncode != 0:
        raise ExternalError(f"uv tool upgrade tasker failed: {_output(result)}")


def installed_version() -> str:
    try:
        result = _run(_new_tasker("--version"), TASKER_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as error:
        raise ExternalError(f"Could not run the upgraded tasker: {error}") from None
    if result.returncode != 0:
        raise ExternalError(f"Could not run the upgraded tasker: {_output(result)}")
    return result.stdout.strip().removeprefix("tasker ").strip()


def refresh_commands() -> list[list[str]]:
    """`tasker install` arguments that refresh what is installed, keeping each harness's copy or link mode.

    Instructions and hooks are only passed where they are present, so the refresh never adds anything new.
    """
    groups: dict[tuple[bool, bool, bool], list[str]] = {}
    for status in detect():
        if status.skill not in ("copy", "link"):
            continue
        key = (status.skill == "link", status.instructions_present, status.hooks not in (None, "none"))
        groups.setdefault(key, []).append(status.name)
    commands = []
    for (link, instructions, hooks), names in groups.items():
        args = ["install", *names]
        if link:
            args.append("--link")
        if not instructions:
            args.append("--no-instructions")
        if not hooks:
            args.append("--no-hooks")
        commands.append([*args, "--json"])
    return commands


def refresh_integrations() -> list[dict]:
    reports = []
    for args in refresh_commands():
        try:
            result = _run(_new_tasker(*args), TASKER_TIMEOUT)
            data = json.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            raise ExternalError(f"Could not refresh the agent integrations: {error}") from None
        if "harnesses" not in data:
            message = data.get("error", {}).get("message") or _output(result)
            raise ExternalError(f"Could not refresh the agent integrations: {message}")
        reports.extend(data["harnesses"])
    return reports


def migrate_data() -> list[str]:
    """Let the upgraded tasker bring the data folder up to its format (`tasker doctor --migrate`); returns its report.

    Doctor exits with 1 when a check fails, which says nothing about the migration, so only the JSON counts.
    """
    try:
        result = _run(_new_tasker("doctor", "--migrate", "--json"), UV_TIMEOUT)
        data = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise ExternalError(f"Could not upgrade the data folder: {error}") from None
    if "migration" not in data:
        message = data.get("error", {}).get("message") or _output(result)
        raise ExternalError(f"Could not upgrade the data folder: {message}")
    return data["migration"]


def upgrade() -> UpgradeResult:
    previous = tasker.__version__
    upgrade_package()
    result = UpgradeResult(previous=previous, version=installed_version())
    result.harnesses = refresh_integrations()
    try:
        result.migration = migrate_data()
    except ExternalError as error:
        result.migration_error = f"{error.message} Run `tasker doctor --migrate` to retry."
    return result
