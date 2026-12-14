from typing import Any

from tasker.core.context import Context
from tasker.core.errors import UsageError
from tasker.core.ids import parse_item_id
from tasker.core.items import normalize_choice
from tasker.core.models import KINDS, OPEN_STATUSES, Item

SNIPPET_MARK = "**"


def fts_query(text: str) -> str:
    terms = text.split()
    if not terms:
        raise UsageError("Search text must not be empty.")
    quoted = ['"' + term.replace('"', '""') + '"' for term in terms]
    quoted[-1] += "*"
    return " ".join(quoted)


def _item_id(text: str) -> int | None:
    try:
        return parse_item_id(text)
    except UsageError:
        return None


def search_items(
    ctx: Context,
    text: str,
    *,
    kind: str | None = None,
    project_id: int | None = None,
    include_closed: bool = True,
    limit: int = 50,
) -> list[tuple[Item, str]]:
    query = fts_query(text)
    open_list = ", ".join(f"'{status}'" for status in OPEN_STATUSES)
    conditions = ["items_fts MATCH ?"]
    params: list[Any] = [query]
    if kind is not None:
        conditions.append("items.kind = ?")
        params.append(normalize_choice(kind, KINDS, "kind"))
    if project_id is not None:
        conditions.append("items.project_id = ?")
        params.append(project_id)
    if not include_closed:
        conditions.append(f"items.status IN ({open_list})")
    results: list[tuple[Item, str]] = []
    item_id = _item_id(text)
    if item_id is not None:
        row = ctx.conn.execute(
            f"SELECT items.* FROM items WHERE items.id = ? AND {' AND '.join(conditions[1:]) or '1'}",
            [item_id, *params[1:]],
        ).fetchone()
        if row is not None:
            results.append((Item(**dict(row)), ""))
            conditions.append("items.id != ?")
            params.append(item_id)
    params.append(max(limit - len(results), 0))
    rows = ctx.conn.execute(
        "SELECT items.*, snippet(items_fts, -1, ?, ?, '…', 12) AS snippet FROM items_fts"
        " JOIN items ON items.id = items_fts.rowid"
        f" WHERE {' AND '.join(conditions)}"
        f" ORDER BY items.status IN ({open_list}) DESC, bm25(items_fts), items.id DESC LIMIT ?",
        [SNIPPET_MARK, SNIPPET_MARK, *params],
    )
    for row in rows:
        values = dict(row)
        snippet = values.pop("snippet")
        results.append((Item(**values), snippet))
    return results
