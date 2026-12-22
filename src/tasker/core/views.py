from typing import Any

from tasker.core import files
from tasker.core.attachments import list_attachments
from tasker.core.context import Context
from tasker.core.issues import hints, refresh_states
from tasker.core.items import get_item, items_discovered_from, list_events, list_items, list_links
from tasker.core.memories import legacy_context, overview, search_memories
from tasker.core.models import PRIORITY_RANK, SEVERITY_RANK, Item, Link, Memory, Project
from tasker.core.plans import inbox_names, list_plans
from tasker.core.search import search_items


def _labels(ctx: Context) -> tuple[dict[int, str], dict[int, str]]:
    slugs = {row["id"]: row["slug"] for row in ctx.conn.execute("SELECT id, slug FROM projects")}
    labels = {row["id"]: row["label"] for row in ctx.conn.execute("SELECT id, label FROM repositories")}
    return slugs, labels


def item_dicts(ctx: Context, items: list[Item]) -> list[dict[str, Any]]:
    slugs, labels = _labels(ctx)
    result = []
    for item in items:
        data = item.to_dict()
        data["project"] = slugs.get(item.project_id) if item.project_id is not None else None
        data["repository"] = labels.get(item.repository_id) if item.repository_id is not None else None
        result.append(data)
    return result


def memory_dicts(ctx: Context, memories: list[Memory]) -> list[dict[str, Any]]:
    slugs = {row["id"]: row["slug"] for row in ctx.conn.execute("SELECT id, slug FROM projects")}
    return [memory.to_dict(slugs.get(memory.project_id)) for memory in memories]


def _links_by_item(ctx: Context, item_ids: list[int]) -> dict[int, list[Link]]:
    found: dict[int, list[Link]] = {item_id: [] for item_id in item_ids}
    if not item_ids:
        return found
    placeholders = ", ".join("?" for _ in item_ids)
    rows = ctx.conn.execute(f"SELECT * FROM links WHERE item_id IN ({placeholders}) ORDER BY id", item_ids)
    for row in rows:
        link = Link.from_row(row)
        found[link.item_id].append(link)
    return found


def _with_links(ctx: Context, items: list[Item]) -> list[dict[str, Any]]:
    links = _links_by_item(ctx, [item.id for item in items])
    data = item_dicts(ctx, items)
    for item, entry in zip(items, data, strict=True):
        entry["links"] = [link.to_dict() for link in links[item.id]]
    return data


def backlog_sort_key(item: Item) -> tuple:
    severity = SEVERITY_RANK.get(item.severity or "", len(SEVERITY_RANK))
    return PRIORITY_RANK.get(item.priority, len(PRIORITY_RANK)), severity, item.created_at, item.id


def _group_order(ctx: Context, project_id: int) -> dict[str, int]:
    rows = ctx.conn.execute(
        "SELECT group_name, MIN(id) AS first FROM items WHERE project_id = ? AND group_name IS NOT NULL"
        " GROUP BY group_name",
        (project_id,),
    )
    return {row["group_name"]: row["first"] for row in rows}


def context_view(ctx: Context, project: Project, offline: bool = False) -> dict[str, Any]:
    path = files.context_path(ctx.data_root, project.slug)
    unconverted = legacy_context(ctx, project) is not None
    memory = overview(ctx, project)
    memories = memory_dicts(ctx, memory.pop("all"))

    current = list_items(ctx, kind="task", statuses=["current"], project_id=project.id)
    backlog = list_items(ctx, kind="task", statuses=["backlog"], project_id=project.id)
    warnings = []
    if not offline:
        links = _links_by_item(ctx, [item.id for item in current + backlog])
        warnings = refresh_states(ctx, [link for item_links in links.values() for link in item_links])

    order = _group_order(ctx, project.id)
    groups: dict[str | None, list[Item]] = {}
    for item in sorted(current, key=lambda i: (i.group_name is None, order.get(i.group_name or "", 0), i.id)):
        groups.setdefault(item.group_name, []).append(item)

    backlog = sorted(backlog, key=backlog_sort_key)
    ideas_open = ctx.conn.execute(
        "SELECT COUNT(*) FROM items WHERE kind = 'idea' AND status = 'open' AND project_id = ?", (project.id,)
    ).fetchone()[0]
    view = {
        "project": project.to_dict(),
        "context": path.read_text(encoding="utf-8") if unconverted else memories,
        "current": [{"group": group, "items": _with_links(ctx, items)} for group, items in groups.items()],
        "backlog": _with_links(ctx, backlog),
        "ideas_open": ideas_open,
        "unlinked_plans": inbox_names(ctx, project.slug),
        "hints": hints(ctx, project),
        "memory": {
            "always": memory_dicts(ctx, memory["always"]),
            "index": memory_dicts(ctx, memory["index"]),
            "total": memory["total"],
            "optimize": memory["optimize"],
        },
    }
    if unconverted:
        view["context_path"] = str(path)
        view["memories"] = memories
    if warnings:
        view["warnings"] = warnings
    return view


def show_view(ctx: Context, item_id: int | str, offline: bool = False) -> dict[str, Any]:
    item = get_item(ctx, item_id)
    data = item_dicts(ctx, [item])[0]
    links = list_links(ctx, item.id)
    warnings = [] if offline else refresh_states(ctx, links)
    titles = {
        row["id"]: row["title"]
        for row in ctx.conn.execute(
            "SELECT items.id, items.title FROM links JOIN items ON items.id = links.target_item_id"
            " WHERE links.item_id = ?",
            (item.id,),
        )
    }
    link_dicts = []
    for link in links:
        entry = link.to_dict()
        if link.target_item_id is not None:
            entry["target_title"] = titles.get(link.target_item_id)
        link_dicts.append(entry)
    view = {
        "item": data,
        "project": data["project"],
        "repository": data["repository"],
        "links": link_dicts,
        "discovered": item_dicts(ctx, items_discovered_from(ctx, item.id)),
        "events": [event.to_dict() for event in list_events(ctx, item.id)],
        "plans": list_plans(ctx, item.id),
        "attachments": list_attachments(ctx, item.id),
    }
    if warnings:
        view["warnings"] = warnings
    return view


def list_view(
    ctx: Context,
    *,
    kind: str | None = None,
    statuses: list[str] | None = None,
    project: Project | None = None,
    scope: str = "project",
    group: str | None = None,
) -> dict[str, Any]:
    items = list_items(
        ctx,
        kind=kind,
        statuses=statuses,
        project_id=project.id if project else None,
        scope=scope,
        group=group,
    )
    return {"scope": scope, "project": project.slug if project else None, "items": item_dicts(ctx, items)}


def search_view(
    ctx: Context, text: str, *, kind: str | None = None, project: Project | None = None, limit: int = 50
) -> dict[str, Any]:
    results = search_items(ctx, text, kind=kind, project_id=project.id if project else None, limit=limit)
    entries = item_dicts(ctx, [item for item, _ in results])
    for entry, (_, snippet) in zip(entries, results, strict=True):
        entry["snippet"] = snippet
    found = search_memories(ctx, text, project_id=project.id if project else None, limit=limit)
    memories = memory_dicts(ctx, [memory for memory, _ in found])
    for entry, (_, snippet) in zip(memories, found, strict=True):
        entry["snippet"] = snippet
    return {"query": text, "project": project.slug if project else None, "results": entries, "memories": memories}
