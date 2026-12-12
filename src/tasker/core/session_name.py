"""Naming the terminal tab and the agent session after the task being worked on."""

import re
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import IO, Any

from tasker.core.config import SessionSettings
from tasker.core.context import Context
from tasker.core.models import Item

DEFAULT_FORMAT = SessionSettings().name_format
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _format(name_format: str, item: Item, project_slug: str | None) -> str:
    fields = {"ref": item.ref, "id": item.id, "title": item.title, "project": project_slug or ""}
    return name_format.format_map(fields)


def session_name(item: Item, project_slug: str | None, settings: SessionSettings) -> str:
    """The name for the tab and the session; it goes into escape sequences and argv, so it has no control characters."""
    try:
        name = _format(settings.name_format, item, project_slug)
    except (KeyError, ValueError, IndexError, AttributeError):
        name = _format(DEFAULT_FORMAT, item, project_slug)
    name = " ".join(_CONTROL.sub(" ", name).split())
    limit = settings.max_length
    if limit >= 2 and len(name) > limit:
        name = name[: limit - 1].rstrip() + "…"
    return name


@dataclass(frozen=True)
class AgentSession:
    harness: str
    session_id: str


def detect_agent_session(env: Mapping[str, str]) -> AgentSession | None:
    """`TASKER_AGENT_SESSION=<harness>:<id>` (set by harness plugins) wins over Claude Code's own session id."""
    harness, _, session_id = env.get("TASKER_AGENT_SESSION", "").partition(":")
    if harness and session_id:
        return AgentSession(harness, session_id)
    if env.get("CLAUDE_CODE_SESSION_ID"):
        return AgentSession("claude", env["CLAUDE_CODE_SESSION_ID"])
    return None


def record_session(ctx: Context, session: AgentSession, item_id: int, name: str) -> None:
    """Remember which item the session works on; a new name is applied again by the hooks, the same name is not."""
    with ctx.write() as conn:
        conn.execute(
            """
            INSERT INTO agent_sessions (harness, session_id, item_id, name, updated_at) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (harness, session_id) DO UPDATE SET
                item_id = excluded.item_id, name = excluded.name, updated_at = excluded.updated_at
            """,
            (session.harness, session.session_id, item_id, name, ctx.now()),
        )


def _pending(ctx: Context, session: AgentSession, column: str) -> str | None:
    """Read first, without a lock: hooks run on every prompt of every session, and most sessions have no record."""
    key = (session.harness, session.session_id)
    row = ctx.conn.execute(
        f"SELECT name, {column} FROM agent_sessions WHERE harness = ? AND session_id = ?", key
    ).fetchone()
    if row is None or row[column] == row["name"]:
        return None
    with ctx.write() as conn:
        conn.execute(
            f"UPDATE agent_sessions SET {column} = name WHERE harness = ? AND session_id = ? AND {column} IS NOT name",
            key,
        )
    return row["name"]


def pending_title(ctx: Context, session: AgentSession) -> str | None:
    """The session title to apply, once per name, so that a later `/rename` by the user stands."""
    return _pending(ctx, session, "applied_name")


def pending_terminal_title(ctx: Context, session: AgentSession) -> str | None:
    """The terminal title to send, once per name."""
    return _pending(ctx, session, "terminal_sent_name")


RENAME_TIMEOUT = 2


def _terminal_commands(env: Mapping[str, str], name: str) -> list[tuple[str, list[str]]]:
    """Terminals with their own CLI, in detection order: the env var says the tab belongs to that terminal."""
    commands = []
    if env.get("REX_BLOCK"):
        commands.append(("rex", ["rex", "session", "rename", name]))
    if env.get("CMUX_TAB_ID"):
        commands.append(("cmux", ["cmux", "tab", "rename", "--name", name]))
    if env.get("AGTERM_SESSION_ID"):
        commands.append(("agterm", ["agtermctl", "session", "rename", name, "--target", env["AGTERM_SESSION_ID"]]))
    return commands


def _open_tty() -> IO[str] | None:
    try:
        return open("/dev/tty", "w", encoding="utf-8")  # noqa: SIM115 - closed by the caller
    except OSError:
        return None


def _run(command: list[str], env: Mapping[str, str]) -> str | None:
    """Run a rename command; return the error, or None when it worked."""
    try:
        result = subprocess.run(
            command, env=dict(env), capture_output=True, text=True, timeout=RENAME_TIMEOUT, check=False
        )
    except (OSError, subprocess.SubprocessError) as error:
        return str(error)
    if result.returncode != 0:
        return (result.stderr or result.stdout).strip() or f"exit code {result.returncode}"
    return None


def rename_terminal(
    env: Mapping[str, str], name: str, tty: Callable[[], IO[str] | None] | None = None
) -> dict[str, Any] | None:
    """Rename the tab through the terminal's CLI, else with OSC 2 on the controlling terminal; never raises."""
    for via, command in _terminal_commands(env, name):
        if shutil.which(command[0], path=env.get("PATH")) is None:
            continue
        error = _run(command, env)
        return {"via": via, "ok": error is None, "error": error}
    stream = (tty or _open_tty)()
    if stream is None:
        return None
    try:
        stream.write(f"\x1b]2;{name}\x07")
        stream.flush()
    except OSError as error:
        return {"via": "osc", "ok": False, "error": str(error)}
    finally:
        stream.close()
    return {"via": "osc", "ok": True, "error": None}


def _project_slug(ctx: Context, item: Item) -> str | None:
    if item.project_id is None:
        return None
    row = ctx.conn.execute("SELECT slug FROM projects WHERE id = ?", (item.project_id,)).fetchone()
    return row["slug"] if row else None


def name_session(ctx: Context, item: Item, force: bool = False) -> dict[str, Any]:
    """Name the tab and the agent session after the item; `force` ignores `[session] rename = false`."""
    settings = ctx.config.session
    name = session_name(item, _project_slug(ctx, item), settings)
    result: dict[str, Any] = {"session_name": name, "renamed": None, "agent_session": None}
    if not (settings.rename or force):
        return result
    session = detect_agent_session(ctx.env)
    if session is not None:
        record_session(ctx, session, item.id, name)
        result["agent_session"] = {"harness": session.harness, "session_id": session.session_id}
    result["renamed"] = rename_terminal(ctx.env, name)
    return result
