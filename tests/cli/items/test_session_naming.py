import os
from pathlib import Path

import pytest

from tasker.core.config import load_config, save_config, tasker_home


@pytest.fixture
def rex_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake `rex` on PATH that logs its arguments, and a Claude Code session id."""
    bin_dir = tmp_path / "rex-bin"
    bin_dir.mkdir()
    log = tmp_path / "rex.log"
    script = bin_dir / "rex"
    script.write_text(f'#!/bin/sh\necho "$*" >> "{log}"\n')
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("REX_BLOCK", "block:test")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    return log


def calls(log: Path) -> list[str]:
    return log.read_text().splitlines() if log.exists() else []


def sessions(ctx) -> list[tuple]:
    return [tuple(row) for row in ctx.conn.execute("SELECT harness, session_id, item_id, name FROM agent_sessions")]


def test_start_renames_tab_and_records_session(run, ctx, rex_log):
    run("add", "task", "Fix login", "-p", "alpha")
    data = run("start", "T-1", "--json").json()
    assert data["session_name"] == "T-1 Fix login"
    assert data["renamed"] == {"via": "rex", "ok": True, "error": None}
    assert data["agent_session"] == {"harness": "claude", "session_id": "s1"}
    assert calls(rex_log) == ["session rename T-1 Fix login"]
    assert sessions(ctx) == [("claude", "s1", 1, "T-1 Fix login")]


def test_start_text_output_says_started(run, rex_log):
    run("add", "task", "Fix login", "-p", "alpha")
    assert run("start", "T-1").stdout.startswith("Started T-1: Fix login")


def test_start_on_current_task_only_names(run, ctx, rex_log):
    run("add", "task", "Fix login", "-p", "alpha", "--current")
    events_before = ctx.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    result = run("start", "T-1")
    assert result.stdout.startswith("T-1 is already current; this session is named after it.")
    assert result.stderr == ""
    assert ctx.conn.execute("SELECT status FROM items WHERE id = 1").fetchone()[0] == "current"
    assert ctx.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == events_before
    assert calls(rex_log) == ["session rename T-1 Fix login", "session rename T-1 Fix login"]


def test_start_on_done_task_still_fails(run, rex_log):
    run("add", "task", "Fix login", "-p", "alpha")
    run("done", "T-1", "--summary", "x")
    run("start", "T-1", code=5)
    assert calls(rex_log) == []


def test_add_task_names_session_only_when_current(run, rex_log):
    plain = run("add", "task", "Plain", "-p", "alpha", "--json").json()
    assert "session_name" not in plain
    assert calls(rex_log) == []
    current = run("add", "task", "Now", "-p", "alpha", "--current", "--json").json()
    assert current["session_name"] == "T-2 Now"
    assert calls(rex_log) == ["session rename T-2 Now"]


def test_to_task_current_names_session(run, rex_log):
    run("add", "idea", "Maybe", "-p", "alpha")
    data = run("to-task", "T-1", "--current", "--json").json()
    assert data["session_name"] == "T-1 Maybe"
    assert calls(rex_log) == ["session rename T-1 Maybe"]


def test_to_task_without_current_does_not_name(run, rex_log):
    run("add", "idea", "Maybe", "-p", "alpha")
    assert "session_name" not in run("to-task", "T-1", "--json").json()
    assert calls(rex_log) == []


def disable_renaming() -> None:
    config = load_config(tasker_home())
    config.session.rename = False
    save_config(config)


def test_rename_disabled_in_config_skips_everything(run, ctx, rex_log):
    disable_renaming()
    run("add", "task", "Fix login", "-p", "alpha")
    data = run("start", "T-1", "--json").json()
    assert data["session_name"] == "T-1 Fix login"
    assert data["renamed"] is None
    assert data["agent_session"] is None
    assert calls(rex_log) == []
    assert sessions(ctx) == []


def test_session_name_command_works_for_idea_and_when_disabled(run, ctx, rex_log):
    disable_renaming()
    run("add", "idea", "Maybe", "-p", "alpha")
    result = run("session", "name", "T-1")
    assert result.stdout.startswith('Session named "T-1 Maybe" (tab renamed via rex)')
    assert calls(rex_log) == ["session rename T-1 Maybe"]
    assert sessions(ctx) == [("claude", "s1", 1, "T-1 Maybe")]
    data = run("session", "name", "T-1", "--json").json()
    assert data["session_name"] == "T-1 Maybe"
    assert data["item"]["id"] == "T-1"


def test_rename_failure_does_not_fail_start(run, tmp_path, rex_log):
    (tmp_path / "rex-bin" / "rex").write_text("#!/bin/sh\necho broken >&2\nexit 1\n")
    run("add", "task", "Fix login", "-p", "alpha")
    result = run("start", "T-1", "--json")
    assert result.stderr == ""
    assert result.json()["renamed"] == {"via": "rex", "ok": False, "error": "broken"}


def test_no_terminal_and_no_agent(run, ctx):
    run("add", "task", "Fix login", "-p", "alpha")
    data = run("start", "T-1", "--json").json()
    assert (data["renamed"], data["agent_session"]) == (None, None)
    assert sessions(ctx) == []
