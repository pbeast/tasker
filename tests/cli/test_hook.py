import json
from pathlib import Path

import pytest

from tasker.core import items
from tasker.core.config import load_config, save_config, tasker_home
from tasker.core.session_name import AgentSession, record_session


@pytest.fixture
def recorded(ctx, make_project):
    item = items.create_item(ctx, "task", "Fix login", project_id=make_project("demo"), status="current")
    record_session(ctx, AgentSession("claude", "s1"), item.id, "T-1 Fix login")
    return item


def hook(cli, payload) -> str:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    result = cli("hook", "claude", input=text)
    assert result.exit_code == 0
    assert result.stderr == ""
    return result.stdout


def prompt(session_id: str = "s1") -> dict:
    return {"hook_event_name": "UserPromptSubmit", "session_id": session_id, "prompt": "hi"}


def bash(command: str, session_id: str = "s1") -> dict:
    return {
        "hook_event_name": "PostToolUse",
        "session_id": session_id,
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }


def test_prompt_submit_sets_title_once(cli, recorded):
    output = json.loads(hook(cli, prompt()))
    assert output == {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "sessionTitle": "T-1 Fix login"}}
    assert hook(cli, prompt()) == ""


def test_post_tool_use_sends_osc_once_for_tasker_commands(cli, recorded):
    assert hook(cli, bash("ls -la")) == ""
    assert json.loads(hook(cli, bash("tasker start 1"))) == {"terminalSequence": "\x1b]2;T-1 Fix login\x07"}
    assert hook(cli, bash("tasker start 1")) == ""


def test_resume_sets_title(cli, recorded):
    payload = {"hook_event_name": "SessionStart", "session_id": "s1", "source": "resume"}
    output = json.loads(hook(cli, payload))
    assert output["hookSpecificOutput"] == {"hookEventName": "SessionStart", "sessionTitle": "T-1 Fix login"}


def test_startup_and_compact_are_ignored(cli, recorded):
    for source in ("startup", "compact", "clear"):
        assert hook(cli, {"hook_event_name": "SessionStart", "session_id": "s1", "source": source}) == ""


def test_unknown_session_prints_nothing(cli, recorded):
    assert hook(cli, prompt("other")) == ""


@pytest.mark.parametrize("payload", ["", "not json", "[1, 2]", '{"hook_event_name": "UserPromptSubmit"}'])
def test_garbage_stdin_exits_zero_silently(cli, recorded, payload):
    assert hook(cli, payload) == ""


def test_not_initialized_exits_zero_and_creates_nothing(cli, isolated_env: Path):
    assert hook(cli, prompt()) == ""
    assert not (isolated_env / ".tasker").exists()


def test_disabled_prints_nothing(cli, recorded):
    config = load_config(tasker_home())
    config.session.rename = False
    save_config(config)
    assert hook(cli, prompt()) == ""
    assert hook(cli, bash("tasker start 1")) == ""


def test_unknown_harness_is_ignored(cli, recorded):
    result = cli("hook", "codex", input=json.dumps(prompt()))
    assert (result.exit_code, result.stdout) == (0, "")


def test_old_schema_is_left_alone(cli, ctx, monkeypatch):
    from tasker.core import db

    path = ctx.config.db_path
    ctx.close()
    conn = db.connect(path)
    conn.execute("DROP TABLE agent_sessions")
    conn.execute("PRAGMA user_version = 2")
    conn.close()
    assert hook(cli, prompt()) == ""
    check = db.sqlite3.connect(path)
    assert check.execute("PRAGMA user_version").fetchone()[0] == 2
    check.close()
