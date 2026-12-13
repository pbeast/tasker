from pathlib import Path

import pytest

from tasker.cli.commands import work as work_command
from tasker.core.config import load_config, save_config, tasker_home


@pytest.fixture
def tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Only fake `claude` and `rex` on PATH; `rex` logs one argument per line."""
    bin_dir = tmp_path / "tools"
    bin_dir.mkdir()
    log = tmp_path / "rex.log"
    for name, script in (("claude", ""), ("rex", f'for a in "$@"; do printf "%s\\n" "$a" >> "{log}"; done\n')):
        path = bin_dir / name
        path.write_text("#!/bin/sh\n" + script)
        path.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    return log


@pytest.fixture
def execs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Path, list[str]]]:
    calls: list[tuple[Path, list[str]]] = []
    monkeypatch.setattr(work_command, "exec_agent", lambda folder, argv: calls.append((folder, argv)))
    return calls


def add_idea(cli) -> str:
    result = cli("add", "idea", "Think about it", "--global", "--json")
    assert result.exit_code == 0, result.stderr
    return result.json()["id"]


def test_work_opens_rex_tab(cli, initialized, tools, execs, monkeypatch):
    monkeypatch.setenv("REX_BLOCK", "block:test")
    ref = add_idea(cli)
    result = cli("work", ref, "--json")
    assert result.exit_code == 0, result.stderr
    data = result.json()
    assert data["launcher"] == "rex"
    assert data["harness"] == "claude"
    assert data["folder"] == str(Path.cwd().resolve())
    assert data["session_name"].startswith(ref)
    assert tools.read_text().splitlines()[:2] == ["window", "new"]
    assert execs == []
    assert load_config(tasker_home()).work.last_harness == "claude"


def test_work_text_output(cli, initialized, tools, execs, monkeypatch):
    monkeypatch.setenv("REX_BLOCK", "block:test")
    ref = add_idea(cli)
    result = cli("work", ref)
    assert result.exit_code == 0, result.stderr
    assert result.stdout.startswith(f"Opened {ref} in a new Rex tab with Claude Code (")


def test_work_here_execs_agent(cli, initialized, tools, execs, monkeypatch):
    monkeypatch.setenv("REX_BLOCK", "block:test")
    ref = add_idea(cli)
    result = cli("work", ref, "--here")
    assert result.exit_code == 0, result.stderr
    assert tools.read_text().splitlines()[:2] == ["session", "rename"]
    [(folder, argv)] = execs
    assert folder == Path.cwd().resolve()
    assert argv[0] == "claude"
    assert f"tasker show {ref}" in argv[1]


def test_work_without_terminal_runs_here(cli, initialized, tools, execs):
    ref = add_idea(cli)
    assert cli("work", ref).exit_code == 0
    assert len(execs) == 1


def test_work_cancelled_item_exit_code_2(cli, initialized, tools, execs):
    ref = add_idea(cli)
    assert cli("cancel", ref, "--reason", "no").exit_code == 0
    result = cli("work", ref)
    assert result.exit_code == 2
    assert f"tasker reopen {ref}" in result.stderr
    assert execs == []


def test_work_here_keeps_tab_name_when_renaming_is_off(cli, initialized, tools, execs, monkeypatch):
    monkeypatch.setenv("REX_BLOCK", "block:test")
    home = tasker_home()
    config = load_config(home)
    config.session.rename = False
    save_config(config)
    ref = add_idea(cli)
    assert cli("work", ref, "--here").exit_code == 0
    assert not tools.exists()
    assert len(execs) == 1
