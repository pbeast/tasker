from pathlib import Path

import pytest

from tasker.core import items as core_items
from tasker.core.config import Config, SessionSettings, load_config, save_config
from tasker.core.models import Item
from tasker.core.session_name import (
    AgentSession,
    detect_agent_session,
    pending_terminal_title,
    pending_title,
    record_session,
    session_name,
)


def make_item(title: str = "Fix login", item_id: int = 7) -> Item:
    return Item(
        id=item_id,
        kind="task",
        project_id=1,
        repository_id=None,
        status="current",
        type="feature",
        severity=None,
        priority="Medium",
        group_name=None,
        title=title,
        body="",
        summary=None,
        created_at="2026-12-12T00:00:00Z",
        updated_at="2026-12-12T00:00:00Z",
        closed_at=None,
    )


def test_default_name_is_ref_and_title():
    assert session_name(make_item(), "tasker", SessionSettings()) == "T-7 Fix login"


def test_long_name_is_cut_with_ellipsis():
    name = session_name(make_item("Rename the agent session and terminal tab"), "tasker", SessionSettings())
    assert len(name) <= 30
    assert name.endswith("…")
    assert name.startswith("T-7 Rename the agent")


def test_control_characters_are_removed():
    name = session_name(make_item("a\x1b]2;x\x07b\nc\x7fd"), None, SessionSettings())
    assert not any(ord(char) < 32 or ord(char) == 127 for char in name)
    assert name == "T-7 a ]2;x b c d"


def test_custom_format_fields():
    settings = SessionSettings(name_format="{project}: {id} {title}")
    assert session_name(make_item(), "tasker", settings) == "tasker: 7 Fix login"


def test_unknown_format_field_falls_back_to_default():
    for name_format in ("{nope}", "{", "{title!z}"):
        assert session_name(make_item(), "tasker", SessionSettings(name_format=name_format)) == "T-7 Fix login"


def test_global_item_has_empty_project():
    assert session_name(make_item(), None, SessionSettings(name_format="{project}|{ref}")) == "|T-7"


def test_config_round_trip_session_section(tmp_path: Path):
    config = Config(home=tmp_path)
    config.session.rename = False
    config.session.max_length = 20
    save_config(config)
    text = config.path.read_text()
    assert "[session]" in text
    assert "name_format" not in text
    loaded = load_config(tmp_path)
    assert loaded.session == SessionSettings(rename=False, max_length=20)


def test_default_config_has_no_session_section(tmp_path: Path):
    config = Config(home=tmp_path)
    save_config(config)
    assert "[session]" not in config.path.read_text()
    assert load_config(tmp_path).session == SessionSettings()


CLAUDE = AgentSession("claude", "s1")


def test_detect_prefers_tasker_agent_session():
    env = {"TASKER_AGENT_SESSION": "opencode:abc", "CLAUDE_CODE_SESSION_ID": "xyz"}
    assert detect_agent_session(env) == AgentSession("opencode", "abc")


def test_detect_claude_session():
    assert detect_agent_session({"CLAUDE_CODE_SESSION_ID": "xyz"}) == AgentSession("claude", "xyz")


@pytest.mark.parametrize("value", ["nocolon", ":id", "harness:", ""])
def test_detect_none_and_malformed(value):
    assert detect_agent_session({}) is None
    assert detect_agent_session({"TASKER_AGENT_SESSION": value}) is None


@pytest.fixture
def two_items(ctx, make_project):
    project_id = make_project("demo")
    first = core_items.create_item(ctx, "task", "A", project_id=project_id)
    second = core_items.create_item(ctx, "task", "B", project_id=project_id)
    return first, second


def test_pending_title_is_returned_once(ctx, two_items):
    record_session(ctx, CLAUDE, two_items[0].id, "T-1 A")
    assert pending_title(ctx, CLAUDE) == "T-1 A"
    assert pending_title(ctx, CLAUDE) is None


def test_new_name_is_pending_again(ctx, two_items):
    record_session(ctx, CLAUDE, two_items[0].id, "T-1 A")
    pending_title(ctx, CLAUDE)
    record_session(ctx, CLAUDE, two_items[1].id, "T-2 B")
    assert pending_title(ctx, CLAUDE) == "T-2 B"


def test_same_name_recorded_again_stays_applied(ctx, two_items):
    record_session(ctx, CLAUDE, two_items[0].id, "T-1 A")
    pending_title(ctx, CLAUDE)
    record_session(ctx, CLAUDE, two_items[0].id, "T-1 A")
    assert pending_title(ctx, CLAUDE) is None


def test_terminal_and_title_are_tracked_separately(ctx, two_items):
    record_session(ctx, CLAUDE, two_items[0].id, "T-1 A")
    assert pending_terminal_title(ctx, CLAUDE) == "T-1 A"
    assert pending_terminal_title(ctx, CLAUDE) is None
    assert pending_title(ctx, CLAUDE) == "T-1 A"


def test_sessions_are_kept_apart(ctx, two_items):
    other = AgentSession("claude", "s2")
    record_session(ctx, CLAUDE, two_items[0].id, "T-1 A")
    record_session(ctx, other, two_items[1].id, "T-2 B")
    assert pending_title(ctx, CLAUDE) == "T-1 A"
    assert pending_title(ctx, other) == "T-2 B"
    assert pending_title(ctx, AgentSession("claude", "unknown")) is None


def test_deleting_item_removes_record(ctx, two_items):
    record_session(ctx, CLAUDE, two_items[0].id, "T-1 A")
    with ctx.write() as conn:
        conn.execute("DELETE FROM items WHERE id = ?", (two_items[0].id,))
    assert ctx.conn.execute("SELECT COUNT(*) FROM agent_sessions").fetchone()[0] == 0


def test_pending_title_for_unknown_session_takes_no_write_lock(ctx, two_items):
    import sqlite3

    other = sqlite3.connect(ctx.config.db_path, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    try:
        ctx.conn.execute("PRAGMA busy_timeout = 50")
        assert pending_title(ctx, AgentSession("claude", "nobody")) is None
    finally:
        other.execute("ROLLBACK")
        other.close()
