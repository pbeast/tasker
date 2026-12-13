import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tasker.cli.app import app
from tasker.core import remotes, session_name
from tasker.core.context import Context
from tasker.core.errors import ExternalError
from tasker.core.init import init_data_root


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("TASKER_HOME", str(home / ".tasker"))
    monkeypatch.setenv("TASKER_NO_UPDATE_CHECK", "1")
    for name in (
        "TASKER_PROJECT",
        "XDG_CONFIG_HOME",
        "CODEX_HOME",
        "COPILOT_HOME",
        "CLAUDE_CONFIG_DIR",
        "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "REX_BLOCK",
        "CMUX_TAB_ID",
        "CMUX_TUI_TERMINAL_ID",
        "AGTERM_SESSION_ID",
        "CLAUDE_CODE_SESSION_ID",
        "TASKER_AGENT_SESSION",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(session_name, "_open_tty", lambda: None)
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("[user]\n\tname = Test\n\temail = test@example.com\n[init]\n\tdefaultBranch = main\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    return home


FAKE_SSH = """#!/bin/sh
case "$3" in
  gh-work) echo "hostname github.com" ;;
  gh443) echo "hostname ssh.github.com" ;;
  broken) exit 255 ;;
  *) echo "hostname $3" ;;
esac
"""


@pytest.fixture(autouse=True)
def fake_ssh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """An `ssh` that knows the aliases gh-work and gh443, so that tests never read the real SSH config."""
    bin_dir = tmp_path / "ssh-bin"
    bin_dir.mkdir()
    ssh = bin_dir / "ssh"
    ssh.write_text(FAKE_SSH)
    ssh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    remotes.ssh_hostname.cache_clear()
    yield
    remotes.ssh_hostname.cache_clear()


@pytest.fixture
def data_root(tmp_path: Path) -> Path:
    return tmp_path / "data"


class FakeClock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 12, 11, 9, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.moment

    def advance(self, **delta: float) -> None:
        self.moment += timedelta(**delta)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def ctx(isolated_env: Path, data_root: Path, clock: FakeClock):
    context = Context.create()
    context.clock = clock
    init_data_root(context, data_root)
    yield context
    context.close()


@dataclass
class CliResult:
    exit_code: int
    stdout: str
    stderr: str

    def json(self):
        return json.loads(self.stdout)


@pytest.fixture
def cli() -> Callable[..., CliResult]:
    runner = CliRunner()

    def run(*args: str, input: str | None = None) -> CliResult:
        result = runner.invoke(app, list(args), input=input, catch_exceptions=False)
        return CliResult(exit_code=result.exit_code, stdout=result.stdout, stderr=result.stderr)

    return run


@pytest.fixture
def initialized(cli, data_root: Path) -> Path:
    result = cli("init", str(data_root))
    assert result.exit_code == 0, result.stderr
    return data_root


def git(path: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def make_git_repo(tmp_path: Path) -> Callable[..., Path]:
    def make(name: str, remotes: dict[str, str] | None = None, commit: bool = True) -> Path:
        path = tmp_path / "repos" / name
        path.mkdir(parents=True)
        git(path, "init", "-q")
        for remote, url in (remotes or {}).items():
            git(path, "remote", "add", remote, url)
        if commit:
            (path / "README.md").write_text(f"# {name}\n")
            git(path, "add", "README.md")
            git(path, "commit", "-q", "-m", "Initial commit")
        return path

    return make


@pytest.fixture
def make_project(ctx: Context) -> Callable[..., int]:
    """Insert a project row directly, for tests that must not depend on tasker.core.projects."""

    def make(slug: str, name: str | None = None) -> int:
        with ctx.write() as conn:
            cursor = conn.execute(
                "INSERT INTO projects (slug, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (slug, name or slug, ctx.now(), ctx.now()),
            )
        return cursor.lastrowid

    return make


class UnavailableGitHub:
    def __getattr__(self, name: str):
        def refuse(*args, **kwargs):
            raise ExternalError("gh is not available in tests.")

        return refuse


@pytest.fixture(autouse=True)
def no_real_github(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Context, "gh", property(lambda self: self.github or UnavailableGitHub()))


class LoggedInGitHub(UnavailableGitHub):
    def auth_status(self) -> tuple[bool, str]:
        return True, "github.com\n  ✓ Logged in to github.com account tester (keyring)"


@pytest.fixture
def logged_in_github(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Context, "gh", property(lambda self: self.github or LoggedInGitHub()))
