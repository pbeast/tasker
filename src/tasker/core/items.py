import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from tasker.core import git
from tasker.core.context import Context
from tasker.core.errors import NotFound, TransitionNotAllowed, UsageError
from tasker.core.ids import format_item_id, parse_item_id
from tasker.core.models import (
    IDEA_STATUSES,
    KINDS,
    LINK_KINDS,
    OPEN_STATUSES,
    PRIORITIES,
    SEVERITIES,
    TASK_STATUSES,
    TYPES,
    Event,
    Item,
    Link,
)
from tasker.core.projects import canonical_remotes, get_project_by_id
from tasker.core.remotes import github_repo

if TYPE_CHECKING:
    from tasker.core.plans import Relocation

INITIAL_STATUSES = {"task": ("backlog", "current"), "idea": ("open",)}
EDITABLE_FIELDS = ("title", "body", "type", "severity", "priority", "group", "repository_id")
SCOPES = ("project", "global", "all")

_GITHUB_URL = re.compile(
    r"^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)/(?:issues|pull)/(\d+)(?:[/?#].*)?$", re.IGNORECASE
)
_GITHUB_REF = re.compile(r"^([\w.-]+)/([\w.-]+)#(\d+)$")
_LOCAL_REF = re.compile(r"^#(\d+)$")


def normalize_choice(value: str, options: tuple[str, ...], name: str) -> str:
    for option in options:
        if option.lower() == value.strip().lower():
            return option
    raise UsageError(f"Invalid {name} {value!r}.", hint=f"Use one of: {', '.join(options)}.")


def _clean_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise UsageError("Title must not be empty.")
    return title


def _clean_group(group: str | None) -> str | None:
    if group is None:
        return None
    return group.strip() or None


def _clean_severity(severity: str | None) -> str | None:
    if severity is None or not severity.strip():
        return None
    return normalize_choice(severity, SEVERITIES, "severity")


def _check_severity(type_: str, severity: str | None) -> None:
    if severity is not None and type_ != "bug":
        raise UsageError("Severity is only allowed for bugs.", hint="Use --type bug or drop --severity.")


def _check_repository(ctx: Context, repository_id: int | None, project_id: int | None) -> None:
    if repository_id is None:
        return
    if project_id is None:
        raise UsageError("Global ideas cannot have a repository.")
    row = ctx.conn.execute("SELECT project_id FROM repositories WHERE id = ?", (repository_id,)).fetchone()
    if row is None:
        raise NotFound(f"No repository with id {repository_id}.")
    if row["project_id"] != project_id:
        raise UsageError("The repository does not belong to the item's project.")


def _event(
    conn: sqlite3.Connection, ctx: Context, item_id: int, action: str, data: dict[str, Any] | None = None
) -> None:
    conn.execute(
        "INSERT INTO events (item_id, at, action, data) VALUES (?, ?, ?, ?)",
        (item_id, ctx.now(), action, json.dumps(data or {}, ensure_ascii=False)),
    )


def _update(conn: sqlite3.Connection, ctx: Context, item_id: int, values: dict[str, Any]) -> None:
    values = {**values, "updated_at": ctx.now()}
    assignments = ", ".join(f"{column} = ?" for column in values)
    try:
        conn.execute(f"UPDATE items SET {assignments} WHERE id = ?", (*values.values(), item_id))
    except sqlite3.IntegrityError as error:
        raise UsageError(f"Cannot update {format_item_id(item_id)}: {error}") from error


def _project_slug(ctx: Context, project_id: int | None) -> str | None:
    return get_project_by_id(ctx, project_id).slug if project_id is not None else None


def _require_status(item: Item, action: str, kind: str | None, statuses: tuple[str, ...]) -> None:
    if (kind is not None and item.kind != kind) or item.status not in statuses:
        raise TransitionNotAllowed(
            f"Cannot {action} {item.ref}: it is a {item.kind} with status {item.status}.",
            hint=f"Allowed only for {kind + 's' if kind else 'items'} with status {' or '.join(statuses)}.",
        )


def get_item(ctx: Context, item_id: int | str) -> Item:
    item_id = parse_item_id(item_id)
    row = ctx.conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise NotFound(f"No item {format_item_id(item_id)}.", hint="Run `tasker search <text>` to find items.")
    return Item.from_row(row)


def create_item(
    ctx: Context,
    kind: str,
    title: str,
    *,
    project_id: int | None = None,
    body: str = "",
    type: str = "feature",
    severity: str | None = None,
    priority: str = "Medium",
    group: str | None = None,
    repository_id: int | None = None,
    status: str | None = None,
    discovered_from: int | str | None = None,
) -> Item:
    kind = normalize_choice(kind, KINDS, "kind")
    title = _clean_title(title)
    type_ = normalize_choice(type, TYPES, "type")
    severity = _clean_severity(severity)
    _check_severity(type_, severity)
    priority = normalize_choice(priority, PRIORITIES, "priority")
    status = INITIAL_STATUSES[kind][0] if status is None else status
    if status not in INITIAL_STATUSES[kind]:
        raise UsageError(
            f"A new {kind} cannot start in status {status!r}.",
            hint=f"Use one of: {', '.join(INITIAL_STATUSES[kind])}.",
        )
    if kind == "task" and project_id is None:
        raise UsageError("A task needs a project.", hint="Pass --project or run inside a project's repository.")
    if project_id is not None:
        get_project_by_id(ctx, project_id)
    _check_repository(ctx, repository_id, project_id)
    target = get_item(ctx, discovered_from) if discovered_from is not None else None

    now = ctx.now()
    values = (kind, project_id, repository_id, status, type_, severity, priority, _clean_group(group), title, body)
    with ctx.write() as conn:
        try:
            cursor = conn.execute(
                "INSERT INTO items (kind, project_id, repository_id, status, type, severity, priority, group_name,"
                " title, body, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, now, now),
            )
        except sqlite3.IntegrityError as error:
            raise UsageError(f"Cannot create the {kind}: {error}") from error
        item_id = cursor.lastrowid
        _event(conn, ctx, item_id, "created", {"kind": kind, "status": status})
        if target is not None:
            conn.execute(
                "INSERT INTO links (item_id, kind, target_item_id, created_at) VALUES (?, 'discovered-from', ?, ?)",
                (item_id, target.id, now),
            )
            _event(conn, ctx, item_id, "linked", {"kind": "discovered-from", "ref": target.ref})
    return get_item(ctx, item_id)


def edit_item(ctx: Context, item_id: int | str, **fields: Any) -> Item:
    unknown = sorted(set(fields) - set(EDITABLE_FIELDS))
    if unknown:
        raise UsageError(f"Cannot edit field(s): {', '.join(unknown)}.")
    item = get_item(ctx, item_id)
    current = {
        "title": item.title,
        "body": item.body,
        "type": item.type,
        "severity": item.severity,
        "priority": item.priority,
        "group": item.group_name,
        "repository_id": item.repository_id,
    }
    wanted = dict(current)
    if "title" in fields:
        wanted["title"] = _clean_title(fields["title"])
    if "body" in fields:
        wanted["body"] = fields["body"] or ""
    if "type" in fields:
        wanted["type"] = normalize_choice(fields["type"], TYPES, "type")
        if wanted["type"] != "bug" and "severity" not in fields:
            wanted["severity"] = None
    if "severity" in fields:
        wanted["severity"] = _clean_severity(fields["severity"])
    if "priority" in fields:
        wanted["priority"] = normalize_choice(fields["priority"], PRIORITIES, "priority")
    if "group" in fields:
        wanted["group"] = _clean_group(fields["group"])
    if "repository_id" in fields:
        wanted["repository_id"] = fields["repository_id"]
        _check_repository(ctx, wanted["repository_id"], item.project_id)
    _check_severity(wanted["type"], wanted["severity"])

    changed = [name for name in EDITABLE_FIELDS if wanted[name] != current[name]]
    if not changed:
        return item
    columns = {("group_name" if name == "group" else name): wanted[name] for name in changed}
    with ctx.write() as conn:
        _update(conn, ctx, item.id, columns)
        _event(conn, ctx, item.id, "edited", {"fields": changed})
    return get_item(ctx, item.id)


def _set_status(ctx: Context, item: Item, to: str, *, summary: str | None = None, closed: bool = False) -> Item:
    values: dict[str, Any] = {"status": to}
    data: dict[str, Any] = {"from": item.status, "to": to}
    if closed:
        values["closed_at"] = ctx.now()
        values["summary"] = summary
        if summary is not None:
            data["summary"] = summary
    with ctx.write() as conn:
        _update(conn, ctx, item.id, values)
        _event(conn, ctx, item.id, "status", data)
    return get_item(ctx, item.id)


def start(ctx: Context, item_id: int | str, allow_current: bool = False) -> Item:
    """Backlog → current. With `allow_current`, a task that is already current is returned unchanged (the CLI then
    only names the session)."""
    item = get_item(ctx, item_id)
    _require_status(item, "start", "task", ("backlog", "current") if allow_current else ("backlog",))
    if item.status == "current":
        return item
    return _set_status(ctx, item, "current")


def defer(ctx: Context, item_id: int | str) -> Item:
    item = get_item(ctx, item_id)
    _require_status(item, "defer", "task", ("current",))
    return _set_status(ctx, item, "backlog")


def _execute_plans(ctx: Context, item: Item, report: dict[str, Any] | None) -> Item:
    from tasker.core.plans import execute_item_plans  # tasker.core.plans imports this module

    result = execute_item_plans(ctx, item)
    if report is not None:
        report.update(result)
    return item


def check_done(item: Item) -> None:
    _require_status(item, "done", "task", ("backlog", "current"))


def record_event(ctx: Context, item_id: int, action: str, data: dict[str, Any] | None = None) -> None:
    with ctx.write() as conn:
        _event(conn, ctx, item_id, action, data)


def done(ctx: Context, item_id: int | str, summary: str | None = None, report: dict[str, Any] | None = None) -> Item:
    """Mark a task done and move its plans to executed/ (see `tasker.core.plans.execute_item_plans`)."""
    item = get_item(ctx, item_id)
    check_done(item)
    summary = summary.strip() if summary else None
    return _execute_plans(ctx, _set_status(ctx, item, "done", summary=summary or None, closed=True), report)


def check_cancel(item: Item, reason: str) -> str:
    allowed = ("backlog", "current") if item.kind == "task" else ("open",)
    _require_status(item, "cancel", item.kind, allowed)
    reason = (reason or "").strip()
    if not reason:
        raise UsageError("A reason is required to cancel.", hint='Pass --reason "<why>".')
    return reason


def cancel(ctx: Context, item_id: int | str, reason: str, report: dict[str, Any] | None = None) -> Item:
    """Cancel a task or an idea and move its plans to executed/ (see `tasker.core.plans.execute_item_plans`)."""
    item = get_item(ctx, item_id)
    reason = check_cancel(item, reason)
    return _execute_plans(ctx, _set_status(ctx, item, "cancelled", summary=reason, closed=True), report)


def reopen(ctx: Context, item_id: int | str) -> Item:
    item = get_item(ctx, item_id)
    _require_status(item, "reopen", None, ("done", "cancelled"))
    to = "backlog" if item.kind == "task" else "open"
    data: dict[str, Any] = {"from": item.status, "to": to}
    if item.summary is not None:
        data["summary"] = item.summary
    with ctx.write() as conn:
        _update(conn, ctx, item.id, {"status": to, "closed_at": None, "summary": None})
        _event(conn, ctx, item.id, "reopened", data)
    return get_item(ctx, item.id)


def promote(ctx: Context, item_id: int | str) -> Item:
    item = get_item(ctx, item_id)
    _require_status(item, "promote", "idea", ("open",))
    with ctx.write() as conn:
        _update(conn, ctx, item.id, {"status": "promoted", "closed_at": ctx.now()})
        _event(conn, ctx, item.id, "promoted", {"from": "open", "to": "promoted"})
    return get_item(ctx, item.id)


def _moved_event(ctx: Context, conn: sqlite3.Connection, item: Item, project_id: int | None) -> None:
    _event(
        conn,
        ctx,
        item.id,
        "moved",
        {"from_project": _project_slug(ctx, item.project_id), "to_project": _project_slug(ctx, project_id)},
    )


def _plan_relocation(ctx: Context, item: Item, after: Item, mode: str | None) -> "Relocation":
    from tasker.core.plans import plans_home, prepare_relocation  # tasker.core.plans imports this module

    return prepare_relocation(ctx, item, plans_home(ctx, item), plans_home(ctx, after), mode)


def _finish_relocation(relocation: "Relocation", report: dict[str, Any] | None) -> None:
    result = relocation.apply()
    if report is not None:
        report.update(result)


def to_task(
    ctx: Context,
    item_id: int | str,
    project_id: int,
    current: bool = False,
    plans: str | None = None,
    report: dict[str, Any] | None = None,
) -> Item:
    """Turn an idea into a task; its plan files follow it (see `move` for `plans` and `report`)."""
    item = get_item(ctx, item_id)
    _require_status(item, "turn into a task", "idea", ("open",))
    if project_id is None:
        raise UsageError("A task needs a project.", hint="Pass --project.")
    get_project_by_id(ctx, project_id)
    repository_id = item.repository_id if item.project_id == project_id else None
    status = "current" if current else "backlog"
    values = {"kind": "task", "status": status, "project_id": project_id, "repository_id": repository_id}
    relocation = _plan_relocation(ctx, item, replace(item, **values), plans)
    with ctx.write() as conn:
        _update(conn, ctx, item.id, values)
        _event(conn, ctx, item.id, "kind", {"from": "idea", "to": "task", "status": status})
        if item.project_id != project_id:
            _moved_event(ctx, conn, item, project_id)
        relocation.record(conn)
    _finish_relocation(relocation, report)
    return get_item(ctx, item.id)


def to_idea(
    ctx: Context,
    item_id: int | str,
    make_global: bool = False,
    plans: str | None = None,
    report: dict[str, Any] | None = None,
) -> Item:
    """Turn a task into an idea, or with `make_global` also make an open project idea global.

    Plan files follow the item (see `move` for `plans` and `report`).
    """
    item = get_item(ctx, item_id)
    if item.kind == "idea":
        _check_idea_to_global(item, make_global)
        values: dict[str, Any] = {"project_id": None, "repository_id": None}
    else:
        _require_status(item, "turn into an idea", "task", ("backlog", "current"))
        values = {"kind": "idea", "status": "open"}
        if make_global:
            values.update(project_id=None, repository_id=None)
    relocation = _plan_relocation(ctx, item, replace(item, **values), plans)
    with ctx.write() as conn:
        _update(conn, ctx, item.id, values)
        if item.kind == "task":
            _event(conn, ctx, item.id, "kind", {"from": "task", "to": "idea", "status": "open"})
        if make_global:
            _moved_event(ctx, conn, item, None)
        relocation.record(conn)
    _finish_relocation(relocation, report)
    return get_item(ctx, item.id)


def _check_idea_to_global(item: Item, make_global: bool) -> None:
    if not make_global:
        raise TransitionNotAllowed(
            f"{item.ref} is already an idea (status {item.status}).",
            hint="Pass --global to make a project idea global.",
        )
    if item.project_id is None:
        raise TransitionNotAllowed(f"{item.ref} is already a global idea (status {item.status}).")
    if item.status != "open":
        raise TransitionNotAllowed(
            f"Cannot make {item.ref} global: it is an idea with status {item.status}.",
            hint="Only open ideas can be made global; reopen it first.",
        )


def move(
    ctx: Context,
    item_id: int | str,
    project_id: int,
    repository_id: int | None = None,
    plans: str | None = None,
    report: dict[str, Any] | None = None,
) -> Item:
    """Move an item to another project with its plan files.

    `plans` (`move` or `copy`) decides what happens to plans that other items link too; without it such plans raise
    Ambiguous. If `report` is given, it is filled with the relocation result of `tasker.core.plans.Relocation.apply`.
    """
    item = get_item(ctx, item_id)
    _require_status(item, "move", None, OPEN_STATUSES)
    get_project_by_id(ctx, project_id)
    if item.project_id == project_id:
        raise UsageError(f"{item.ref} is already in this project.")
    _check_repository(ctx, repository_id, project_id)
    values = {"project_id": project_id, "repository_id": repository_id}
    relocation = _plan_relocation(ctx, item, replace(item, **values), plans)
    with ctx.write() as conn:
        _update(conn, ctx, item.id, values)
        _moved_event(ctx, conn, item, project_id)
        relocation.record(conn)
    _finish_relocation(relocation, report)
    return get_item(ctx, item.id)


def current_github_repo(ctx: Context) -> str | None:
    """`owner/repo` of the first remote of the repository at the current directory, if it is on github.com."""
    top = git.toplevel(ctx.cwd)
    found = canonical_remotes(git.remotes(top)) if top else []
    return github_repo(found[0][1]) if found else None


def item_github_repo(ctx: Context, item: Item) -> str:
    if item.repository_id is not None:
        row = ctx.conn.execute(
            "SELECT canonical_remote FROM repositories WHERE id = ?", (item.repository_id,)
        ).fetchone()
        remote = row["canonical_remote"] if row else None
        repo = github_repo(remote.lower()) if remote else None
    else:
        repo = current_github_repo(ctx)
    if repo is None:
        raise UsageError(
            f"Cannot tell the GitHub repository of {item.ref}; use owner/repo#N or a GitHub URL.",
            hint="#N needs a github.com remote on the item's repository, or on the current repository.",
        )
    return repo


def parse_github_ref(ref: str, local_repo: Callable[[], str]) -> tuple[str, int]:
    """(`owner/repo`, number) from owner/repo#N or a GitHub URL; `#N` takes the repository from `local_repo()`."""
    text = ref.strip()
    for pattern in (_GITHUB_URL, _GITHUB_REF):
        match = pattern.match(text)
        if match:
            owner, name, number = match.groups()
            return f"{owner}/{name.removesuffix('.git')}".lower(), int(number)
    match = _LOCAL_REF.match(text)
    if match:
        return local_repo(), int(match.group(1))
    raise UsageError(
        f"Invalid GitHub reference {ref!r}.",
        hint="Use owner/repo#N, #N, or https://github.com/owner/repo/issues/N (or /pull/N).",
    )


def _link_values(ctx: Context, item: Item, kind: str, ref: str) -> dict[str, Any]:
    kind = normalize_choice(kind, LINK_KINDS, "link kind")
    if kind in ("issue", "pr"):
        repo, number = parse_github_ref(ref, lambda: item_github_repo(ctx, item))
        return {"kind": kind, "repo": repo, "number": number, "ref": None, "target_item_id": None}
    if kind == "discovered-from":
        target = get_item(ctx, ref)
        if target.id == item.id:
            raise UsageError("An item cannot be discovered from itself.")
        return {"kind": kind, "repo": None, "number": None, "ref": None, "target_item_id": target.id}
    text = ref.strip()
    if not text:
        raise UsageError(f"The {kind} reference must not be empty.")
    if kind == "plan":
        from tasker.core.plans import plan_name  # tasker.core.plans imports this module

        text = plan_name(text)
    return {"kind": kind, "repo": None, "number": None, "ref": text, "target_item_id": None}


def _find_link(ctx: Context, item_id: int, values: dict[str, Any]) -> Link | None:
    row = ctx.conn.execute(
        "SELECT * FROM links WHERE item_id = ? AND kind = ? AND repo IS ? AND number IS ? AND ref IS ?"
        " AND target_item_id IS ?",
        (item_id, values["kind"], values["repo"], values["number"], values["ref"], values["target_item_id"]),
    ).fetchone()
    return Link.from_row(row) if row else None


def _event_ref(link: Link) -> dict[str, Any]:
    return {"kind": link.kind, "ref": link.display}


def add_link(ctx: Context, item_id: int | str, kind: str, ref: str) -> Link:
    item = get_item(ctx, item_id)
    values = _link_values(ctx, item, kind, ref)
    if values["kind"] == "plan":
        from tasker.core.plans import require_plan_file

        require_plan_file(ctx, item, values["ref"])
    existing = _find_link(ctx, item.id, values)
    if existing is not None:
        raise UsageError(f"{item.ref} is already linked to {values['kind']} {existing.display}.")
    with ctx.write() as conn:
        try:
            cursor = conn.execute(
                "INSERT INTO links (item_id, kind, repo, number, ref, target_item_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    item.id,
                    values["kind"],
                    values["repo"],
                    values["number"],
                    values["ref"],
                    values["target_item_id"],
                    ctx.now(),
                ),
            )
        except sqlite3.IntegrityError as error:
            raise UsageError(f"Cannot link {item.ref}: {error}") from error
        link = Link.from_row(conn.execute("SELECT * FROM links WHERE id = ?", (cursor.lastrowid,)).fetchone())
        _event(conn, ctx, item.id, "linked", _event_ref(link))
    return link


def remove_link(ctx: Context, item_id: int | str, kind: str, ref: str) -> Link:
    item = get_item(ctx, item_id)
    values = _link_values(ctx, item, kind, ref)
    link = _find_link(ctx, item.id, values)
    if link is None:
        raise NotFound(f"{item.ref} has no {values['kind']} link {ref.strip()!r}.")
    with ctx.write() as conn:
        conn.execute("DELETE FROM links WHERE id = ?", (link.id,))
        _event(conn, ctx, item.id, "unlinked", _event_ref(link))
    return link


def list_links(ctx: Context, item_id: int | str) -> list[Link]:
    item = get_item(ctx, item_id)
    rows = ctx.conn.execute("SELECT * FROM links WHERE item_id = ? ORDER BY id", (item.id,))
    return [Link.from_row(row) for row in rows]


def items_discovered_from(ctx: Context, item_id: int | str) -> list[Item]:
    item = get_item(ctx, item_id)
    rows = ctx.conn.execute(
        "SELECT items.* FROM links JOIN items ON items.id = links.item_id"
        " WHERE links.kind = 'discovered-from' AND links.target_item_id = ? ORDER BY items.id",
        (item.id,),
    )
    return [Item.from_row(row) for row in rows]


def list_events(ctx: Context, item_id: int | str) -> list[Event]:
    item = get_item(ctx, item_id)
    rows = ctx.conn.execute("SELECT * FROM events WHERE item_id = ? ORDER BY at, id", (item.id,))
    return [Event.from_row(row) for row in rows]


def find_items_by_link(ctx: Context, kind: str, repo: str, number: int) -> list[Item]:
    rows = ctx.conn.execute(
        "SELECT DISTINCT items.* FROM links JOIN items ON items.id = links.item_id"
        " WHERE links.kind = ? AND links.repo = ? AND links.number = ? ORDER BY items.id",
        (kind, repo.strip().lower(), number),
    )
    return [Item.from_row(row) for row in rows]


_STATUS_ORDER = ("current", "backlog", "open", "done", "cancelled", "promoted")


def _order_case(column: str, values: tuple[str, ...]) -> str:
    whens = " ".join(f"WHEN '{value}' THEN {rank}" for rank, value in enumerate(values))
    return f"CASE {column} {whens} ELSE {len(values)} END"


def list_items(
    ctx: Context,
    *,
    kind: str | None = None,
    statuses: list[str] | tuple[str, ...] | None = None,
    project_id: int | None = None,
    scope: str = "project",
    group: str | None = None,
) -> list[Item]:
    scope = normalize_choice(scope, SCOPES, "scope")
    conditions: list[str] = []
    params: list[Any] = []
    if scope == "project":
        if project_id is None:
            raise UsageError("A project is required to list its items.")
        conditions.append("project_id = ?")
        params.append(project_id)
    elif scope == "global":
        conditions.append("project_id IS NULL")
    if kind is not None:
        conditions.append("kind = ?")
        params.append(normalize_choice(kind, KINDS, "kind"))
    known = tuple(dict.fromkeys(TASK_STATUSES + IDEA_STATUSES))
    wanted = [normalize_choice(status, known, "status") for status in (statuses or OPEN_STATUSES)]
    conditions.append(f"status IN ({', '.join('?' for _ in wanted)})")
    params.extend(wanted)
    if group is not None:
        conditions.append("group_name = ? COLLATE NOCASE")
        params.append(group.strip())
    order = ", ".join(
        [
            _order_case("status", _STATUS_ORDER),
            _order_case("priority", PRIORITIES),
            _order_case("severity", SEVERITIES),
            "id",
        ]
    )
    rows = ctx.conn.execute(f"SELECT * FROM items WHERE {' AND '.join(conditions)} ORDER BY {order}", params)
    return [Item.from_row(row) for row in rows]
