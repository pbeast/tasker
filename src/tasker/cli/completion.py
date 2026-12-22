"""Shell completion: the scripts printed by `tasker completions` and the callbacks that complete values.

Callbacks run on every Tab press, before any command: they open the database without migrating it, never snapshot,
print update notices, or reach GitHub, and complete nothing rather than fail.
"""

import contextlib
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import typer
from typer.completion import get_completion_script

from tasker.core import db
from tasker.core.attachments import list_attachments
from tasker.core.backup import list_snapshots
from tasker.core.context import Context
from tasker.core.errors import TaskerError, UsageError
from tasker.core.items import get_item
from tasker.core.models import (
    IDEA_STATUSES,
    KINDS,
    LINK_KINDS,
    MEMORY_KINDS,
    MEMORY_PRIORITIES,
    OPEN_STATUSES,
    PRIORITIES,
    SEVERITIES,
    TASK_STATUSES,
    TYPES,
    Project,
)
from tasker.core.plans import inbox_names, list_plans
from tasker.core.projects import get_project_by_id
from tasker.core.resolve import require_project, resolve_project
from tasker.integrations import install
from tasker.integrations.harnesses import harness_names

SHELLS = ("bash", "zsh", "fish", "powershell", "pwsh")
PROG_NAME = "tasker"
COMPLETE_VAR = "_TASKER_COMPLETE"
BUSY_TIMEOUT = 0.5
REOPEN_STATUSES = ("done", "cancelled")
ALL_STATUSES = tuple(dict.fromkeys(TASK_STATUSES + IDEA_STATUSES))
ZSH_COMPINIT = "(( $+functions[compdef] )) || { autoload -Uz compinit && compinit }"

Value = str | tuple[str, str]
Source = Callable[[Context, typer.Context], Iterable[Value]]


def script(shell: str) -> str:
    if shell not in SHELLS:
        raise UsageError(f"Unsupported shell {shell!r}.", hint=f"Use one of: {', '.join(SHELLS)}.")
    text = get_completion_script(prog_name=PROG_NAME, complete_var=COMPLETE_VAR, shell=shell)
    if shell == "zsh":
        text = text.replace("\ncompdef ", f"\n{ZSH_COMPINIT}\ncompdef ", 1)
    return text


def choices(*options: str) -> Callable[[], list[Value]]:
    """Typer keeps the values that start with what was typed, in every callback."""

    def complete() -> list[Value]:
        return list(options)

    return complete


def _completer(source: Source, database: bool = True) -> Callable[[typer.Context], list[Value]]:
    def complete(ctx: typer.Context) -> list[Value]:
        context = None
        try:
            context = Context.create()
            if not context.initialized:
                return []
            if database:
                if not context.config.db_path.is_file():
                    return []
                context.use_connection(db.connect(context.config.db_path, timeout=BUSY_TIMEOUT, upgrade=False))
                if db.schema_version(context.conn) < db.latest_version():
                    return []
            return list(source(context, ctx))
        except Exception:  # noqa: BLE001 - a failed completion completes nothing
            return []
        finally:
            if context is not None:
                with contextlib.suppress(Exception):
                    context.close()

    return complete


def _param(ctx: typer.Context, name: str) -> str | None:
    value = ctx.params.get(name)
    return value if isinstance(value, str) else None


def _cwd_project(context: Context) -> Project | None:
    with contextlib.suppress(TaskerError):
        return resolve_project(context).project
    return None


def _items(statuses: tuple[str, ...]) -> Callable[[typer.Context, str], list[Value]]:
    def source(context: Context, ctx: typer.Context) -> Iterable[Value]:
        marks = ", ".join("?" for _ in statuses)
        sql = f"SELECT id, title FROM items WHERE status IN ({marks})"
        params: list[Any] = list(statuses)
        project = _cwd_project(context)
        if project is not None:
            sql += " AND (project_id = ? OR (project_id IS NULL AND kind = 'idea'))"
            params.append(project.id)
        rows = context.conn.execute(f"{sql} ORDER BY id DESC", params).fetchall()
        return [(str(row["id"]), row["title"]) for row in rows]

    complete = _completer(source)

    def complete_ids(ctx: typer.Context, incomplete: str) -> list[Value]:
        """Bare numbers once a digit is typed, else T-<id>."""
        found = complete(ctx)
        if incomplete[:1].isdigit():
            return found
        return [(f"T-{value}", title) for value, title in found]

    return complete_ids


def _memories(context: Context, ctx: typer.Context) -> Iterable[Value]:
    project = _cwd_project(context)
    sql, params = "SELECT id, title FROM memories", []
    if project is not None:
        sql, params = sql + " WHERE project_id = ?", [project.id]
    return [(f"M-{row['id']}", row["title"]) for row in context.conn.execute(f"{sql} ORDER BY id DESC", params)]


def _projects(context: Context, ctx: typer.Context) -> Iterable[Value]:
    rows = context.conn.execute("SELECT slug, name FROM projects ORDER BY slug")
    return [(row["slug"], row["name"]) for row in rows]


def _project(context: Context, ctx: typer.Context) -> Project:
    return require_project(context, _param(ctx, "project"))


def _groups(context: Context, ctx: typer.Context) -> Iterable[Value]:
    rows = context.conn.execute(
        "SELECT DISTINCT group_name FROM items WHERE project_id = ? AND group_name IS NOT NULL ORDER BY group_name",
        (_project(context, ctx).id,),
    )
    return [row["group_name"] for row in rows]


def _repositories(context: Context, ctx: typer.Context) -> Iterable[Value]:
    rows = context.conn.execute(
        "SELECT label FROM repositories WHERE project_id = ? ORDER BY label", (_project(context, ctx).id,)
    )
    return [row["label"] for row in rows]


def _plans(context: Context, ctx: typer.Context) -> Iterable[Value]:
    """The item's plans, or for `plan link` the files waiting in the inbox of its project (or the current one)."""
    item_ref = _param(ctx, "item_id")
    if ctx.command.name != "link":
        return [entry["name"] for entry in list_plans(context, item_ref)] if item_ref else []
    item = get_item(context, item_ref) if item_ref else None
    if item is not None and item.project_id is not None:
        slug = get_project_by_id(context, item.project_id).slug
    else:
        slug = _project(context, ctx).slug
    return inbox_names(context, slug)


def _attachments(context: Context, ctx: typer.Context) -> Iterable[Value]:
    item = _param(ctx, "item_id")
    if item is None:
        return []
    return [entry["name"] for entry in list_attachments(context, item)]


def _snapshots(context: Context, ctx: typer.Context) -> Iterable[Value]:
    return [snapshot.name for snapshot in list_snapshots(context.data_root)]


def harnesses() -> list[Value]:
    return list(harness_names())


def topics() -> list[Value]:
    return list(install.topics())


def default_shell(env_shell: str | None) -> str:
    name = Path(env_shell).name if env_shell else ""
    if name not in SHELLS:
        raise UsageError("Cannot tell which shell this is.", hint=f"Name it: one of {', '.join(SHELLS)}.")
    return name


open_items = _items(OPEN_STATUSES)
any_items = _items(ALL_STATUSES)
closed_items = _items(REOPEN_STATUSES)
projects = _completer(_projects)
groups = _completer(_groups)
repositories = _completer(_repositories)
plans = _completer(_plans)
attachments = _completer(_attachments)
snapshots = _completer(_snapshots, database=False)
shells = choices(*SHELLS)
kinds = choices(*KINDS)
types = choices(*TYPES)
priorities = choices(*PRIORITIES)
severities = choices(*SEVERITIES)
statuses = choices(*ALL_STATUSES)
link_kinds = choices(*LINK_KINDS)
memories = _completer(_memories)
memory_kinds = choices(*MEMORY_KINDS)
memory_priorities = choices(*MEMORY_PRIORITIES)
