import contextlib
import json
import sys
from typing import Annotated, Any

import typer

from tasker.cli.common import TaskerTyper
from tasker.core import db
from tasker.core.context import Context
from tasker.core.session_name import AgentSession, pending_terminal_title, pending_title

TITLE_EVENTS = {"UserPromptSubmit"}
RESUME_SOURCES = {"resume", "fork"}
BUSY_TIMEOUT = 1.0


def claude_output(ctx: Context, payload: dict[str, Any]) -> dict[str, Any] | None:
    """What the Claude Code hook prints for one event, or None."""
    event = payload.get("hook_event_name")
    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return None
    session = AgentSession("claude", session_id)
    if event == "PostToolUse":
        tool_input = payload.get("tool_input")
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        if not isinstance(command, str) or "tasker" not in command:
            return None
        name = pending_terminal_title(ctx, session)
        return {"terminalSequence": f"\x1b]2;{name}\x07"} if name else None
    if event in TITLE_EVENTS or (event == "SessionStart" and payload.get("source") in RESUME_SOURCES):
        name = pending_title(ctx, session)
        return {"hookSpecificOutput": {"hookEventName": event, "sessionTitle": name}} if name else None
    return None


def run_hook(harness: str, text: str) -> str:
    """Never raises: a hook must not break or block the agent."""
    ctx = None
    try:
        if harness != "claude":
            return ""
        payload = json.loads(text)
        if not isinstance(payload, dict):
            return ""
        ctx = Context.create()
        if not ctx.config.session.rename or not ctx.initialized or not ctx.config.db_path.exists():
            return ""
        conn = db.connect(ctx.config.db_path, timeout=BUSY_TIMEOUT, upgrade=False)
        ctx.use_connection(conn)
        if db.schema_version(conn) < db.latest_version():
            return ""
        output = claude_output(ctx, payload)
        return json.dumps(output) if output else ""
    except Exception:  # noqa: BLE001 - any failure means "do nothing"
        return ""
    finally:
        if ctx is not None:
            with contextlib.suppress(Exception):
                ctx.close()


def register(app: TaskerTyper) -> None:
    @app.command("hook", hidden=True, update_notice=False)
    def hook(harness: Annotated[str, typer.Argument(help="The agent harness that calls the hook: claude.")]) -> None:
        """Agent hook: name the session after the task it works on (installed by `tasker install`)."""
        output = run_hook(harness, sys.stdin.read())
        if output:
            typer.echo(output)
