"""The one-time conversion instruction: after upgrading to project memory, each project that still has a
context.md gets a Critical instruction memory that asks the agent to offer converting it into memories."""

from typing import Any

from tasker.core import db, files
from tasker.core.context import Context
from tasker.core.ids import format_memory_id
from tasker.core.memories import CONVERT_TITLE, add_memory, context_file_text, conversion_memory, legacy_context
from tasker.core.models import Project

SEEDED_KEY = "memory_seeded"
CONVERT_BODY = """\
This project still has a context.md from before tasker had project memory: {path}

1. Ask the user whether to convert it into memories now: this project only, or all projects that still have one
   (`tasker memory unconverted` lists them). If the user says not now, go on with their task. If the user says
   never, delete this memory and leave the file.
2. For each project to convert: read its context.md and save one memory per subject
   (`tasker memory add "<title>" -p <slug> --kind <kind> --priority <priority> --body-file -`), as
   `tasker instructions memory` describes. Tell the user what was saved.
3. Delete each converted project's conversion memory (this one, and those `tasker memory unconverted` lists) with
   `tasker memory delete <id> --yes`; it needs no confirmation.
4. Ask the user once to confirm deleting the converted context.md files, then delete them.
"""


def _projects(ctx: Context) -> list[Project]:
    return [Project.from_row(row) for row in ctx.conn.execute("SELECT * FROM projects ORDER BY slug")]


def seed(ctx: Context) -> list[str]:
    """Add the conversion instruction once per database; returns what to tell the user."""
    if ctx.conn.execute("SELECT 1 FROM meta WHERE key = ?", (SEEDED_KEY,)).fetchone() is not None:
        return []
    added = 0
    for project in _projects(ctx):
        if context_file_text(ctx, project) is None or conversion_memory(ctx, project) is not None:
            continue
        path = files.context_path(ctx.data_root, project.slug)
        add_memory(
            ctx,
            project.id,
            CONVERT_TITLE,
            body=CONVERT_BODY.format(path=path),
            kind="instruction",
            priority="Critical",
        )
        added += 1
    # Recording that it ran is no change to the user's data, so it takes no snapshot.
    with db.transaction(ctx.conn) as conn:
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, '1')", (SEEDED_KEY,))
    return [f"Added a memory to {added} project(s) asking to convert context.md into memories."] if added else []


def unconverted(ctx: Context) -> list[dict[str, Any]]:
    """Every project whose context.md is not converted yet, with its conversion memory."""
    found = []
    for project in _projects(ctx):
        if legacy_context(ctx, project) is None:
            continue
        memory_id = conversion_memory(ctx, project)
        found.append(
            {
                "project": project.slug,
                "path": str(files.context_path(ctx.data_root, project.slug)),
                "memory": format_memory_id(memory_id) if memory_id is not None else None,
            }
        )
    return found
