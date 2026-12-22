from typing import Any, Final

from tasker.core import files
from tasker.core.context import Context
from tasker.core.errors import NotFound, UsageError
from tasker.core.ids import format_memory_id, parse_memory_id
from tasker.core.items import get_item, normalize_choice
from tasker.core.models import MEMORY_KINDS, MEMORY_PRIORITIES, Memory, Project
from tasker.core.search import SNIPPET_MARK, fts_query


class _Unset:
    pass


UNSET: Final = _Unset()
ALWAYS_LOADED = ("Critical", "High")
INDEX_LIMIT = 60
OPTIMIZE_THRESHOLD = 50
CONVERT_TITLE = "Ask the user whether to convert context.md into memories"

_KIND_ORDER = "CASE kind " + " ".join(f"WHEN '{kind}' THEN {i}" for i, kind in enumerate(MEMORY_KINDS)) + " END"


def _clean_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise UsageError("Title must not be empty.")
    return title


def _clean_priority(priority: str | None) -> str | None:
    if priority is None or not priority.strip():
        return None
    return normalize_choice(priority, MEMORY_PRIORITIES, "priority")


def get_memory(ctx: Context, memory_id: int | str) -> Memory:
    memory_id = parse_memory_id(memory_id)
    row = ctx.conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
    if row is None:
        raise NotFound(f"No memory {format_memory_id(memory_id)}.", hint="Run `tasker memory search <text>`.")
    return Memory.from_row(row)


def add_memory(
    ctx: Context,
    project_id: int,
    title: str,
    *,
    body: str = "",
    kind: str = "fact",
    priority: str | None = None,
    item_id: int | str | None = None,
) -> Memory:
    title = _clean_title(title)
    kind = normalize_choice(kind, MEMORY_KINDS, "kind")
    priority = _clean_priority(priority)
    source = get_item(ctx, item_id).id if item_id is not None else None
    now = ctx.now()
    with ctx.write() as conn:
        memory_id = conn.execute(
            "INSERT INTO memories (project_id, title, body, kind, priority, item_id, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (project_id, title, body, kind, priority, source, now, now),
        ).lastrowid
    return get_memory(ctx, memory_id)


def edit_memory(
    ctx: Context,
    memory_id: int | str,
    *,
    title: str | None = None,
    body: str | None = None,
    kind: str | None = None,
    priority: str | None | _Unset = UNSET,
) -> Memory:
    """Change the given fields; `priority=None` clears the priority, leaving it out keeps it."""
    memory = get_memory(ctx, memory_id)
    values: dict[str, Any] = {}
    if title is not None:
        values["title"] = _clean_title(title)
    if body is not None:
        values["body"] = body
    if kind is not None:
        values["kind"] = normalize_choice(kind, MEMORY_KINDS, "kind")
    if not isinstance(priority, _Unset):
        values["priority"] = _clean_priority(priority)
    if not values:
        return memory
    values["updated_at"] = ctx.now()
    assignments = ", ".join(f"{column} = ?" for column in values)
    with ctx.write() as conn:
        conn.execute(f"UPDATE memories SET {assignments} WHERE id = ?", (*values.values(), memory.id))
    return get_memory(ctx, memory.id)


def delete_memories(ctx: Context, memory_ids: list[int | str]) -> list[Memory]:
    """Delete all the memories, or none when one of them does not exist."""
    found: dict[int, Memory] = {}
    for memory_id in memory_ids:
        memory = get_memory(ctx, memory_id)
        found[memory.id] = memory
    with ctx.write() as conn:
        conn.executemany("DELETE FROM memories WHERE id = ?", [(memory_id,) for memory_id in found])
    return list(found.values())


def list_memories(ctx: Context, project_id: int) -> list[Memory]:
    rows = ctx.conn.execute(
        f"SELECT * FROM memories WHERE project_id = ? ORDER BY {_KIND_ORDER}, updated_at DESC, id", (project_id,)
    )
    return [Memory.from_row(row) for row in rows]


def _memory_id(text: str) -> int | None:
    try:
        return parse_memory_id(text) if text.strip().upper().startswith("M-") else None
    except UsageError:
        return None


def search_memories(
    ctx: Context, text: str, *, project_id: int | None = None, limit: int = 50
) -> list[tuple[Memory, str]]:
    query = fts_query(text)
    scope = "" if project_id is None else " AND memories.project_id = ?"
    scope_params: list[Any] = [] if project_id is None else [project_id]
    results: list[tuple[Memory, str]] = []
    memory_id = _memory_id(text)
    if memory_id is not None:
        row = ctx.conn.execute(f"SELECT * FROM memories WHERE id = ?{scope}", [memory_id, *scope_params]).fetchone()
        if row is not None:
            results.append((Memory.from_row(row), ""))
    exclude = "" if not results else " AND memories.id != ?"
    exclude_params = [] if not results else [results[0][0].id]
    rows = ctx.conn.execute(
        "SELECT memories.*, snippet(memories_fts, -1, ?, ?, '…', 12) AS snippet FROM memories_fts"
        " JOIN memories ON memories.id = memories_fts.rowid"
        f" WHERE memories_fts MATCH ?{scope}{exclude} ORDER BY bm25(memories_fts), memories.id DESC LIMIT ?",
        [SNIPPET_MARK, SNIPPET_MARK, query, *scope_params, *exclude_params, max(limit - len(results), 0)],
    )
    for row in rows:
        values = dict(row)
        snippet = values.pop("snippet")
        results.append((Memory(**values), snippet))
    return results


def without_title(text: str) -> str:
    """Drop a leading level-1 heading (context.md started with the project's name)."""
    text = text.strip()
    if text.startswith("# "):
        text = text.partition("\n")[2].strip()
    return text


def context_file_text(ctx: Context, project: Project) -> str | None:
    """The text of the project's context.md without its title; None when it is missing, unreadable, or blank."""
    path = files.context_path(ctx.data_root, project.slug)
    try:
        text = without_title(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return text or None


def conversion_memory(ctx: Context, project: Project) -> int | None:
    row = ctx.conn.execute(
        "SELECT id FROM memories WHERE project_id = ? AND title = ? ORDER BY id LIMIT 1", (project.id, CONVERT_TITLE)
    ).fetchone()
    return row["id"] if row else None


def legacy_context(ctx: Context, project: Project) -> str | None:
    """The text of the project's context.md while it waits for conversion (its conversion memory exists).

    Once that memory is gone (converted, or the user declined), the project counts as converted even if the file
    stays.
    """
    if conversion_memory(ctx, project) is None:
        return None
    return context_file_text(ctx, project)


def overview(ctx: Context, project: Project) -> dict[str, Any]:
    """What a session starts with: Critical and High memories in full, an index of the most recently updated rest."""
    memories = list_memories(ctx, project.id)
    rank = {priority: index for index, priority in enumerate(ALWAYS_LOADED)}
    always = sorted(
        (m for m in memories if m.priority in rank),
        key=lambda m: (rank[m.priority or ""], m.kind != "instruction", m.id),
    )
    rest = [m for m in memories if m.priority not in rank]
    recent = {m.id for m in sorted(rest, key=lambda m: (m.updated_at, m.id), reverse=True)[:INDEX_LIMIT]}
    return {
        "always": always,
        "index": [m for m in rest if m.id in recent],
        "total": len(memories),
        "optimize": len(memories) > OPTIMIZE_THRESHOLD,
        "all": memories,
    }
