import sys
from pathlib import Path
from typing import Annotated, Any

import typer

from tasker.cli import completion
from tasker.cli.common import (
    AnyItemArgument,
    ClosedItemArgument,
    ItemArgument,
    JsonOption,
    ProjectOption,
    TaskerTyper,
    YesOption,
    current_context,
)
from tasker.cli.output import confirm, emit, warn
from tasker.core import files, issues
from tasker.core import items as core
from tasker.core.attachments import format_size
from tasker.core.context import Context
from tasker.core.errors import ExternalError, NotFound, UsageError
from tasker.core.memories import without_title
from tasker.core.models import KINDS, Item, Link
from tasker.core.projects import find_project_repository, get_project
from tasker.core.resolve import require_project, resolve_project
from tasker.core.session_name import name_session
from tasker.core.updates import UpdateChecker
from tasker.core.views import context_view, item_dicts, list_view, search_view, show_view

BodyOption = Annotated[str | None, typer.Option("--body", help="Body text (Markdown).")]
BodyFileOption = Annotated[
    str | None, typer.Option("--body-file", help="Read the body from a file; `-` reads standard input.")
]
TypeOption = Annotated[
    str | None, typer.Option("--type", help="bug, feature, improvement, or chore.", autocompletion=completion.types)
]
SeverityOption = Annotated[
    str | None,
    typer.Option(
        "--severity", help="Critical, High, Medium, or Low (bugs only).", autocompletion=completion.severities
    ),
]
PriorityOption = Annotated[
    str | None, typer.Option("--priority", help="High, Medium, or Low.", autocompletion=completion.priorities)
]
GroupOption = Annotated[
    str | None, typer.Option("--group", help="Group within the project.", autocompletion=completion.groups)
]
RepoOption = Annotated[
    str | None,
    typer.Option("--repo", help="Repository of the project (label or remote).", autocompletion=completion.repositories),
]
OfflineOption = Annotated[bool, typer.Option("--offline", help="Do not fetch issue and PR states from GitHub.")]


def _read_body(body: str | None, body_file: str | None) -> str | None:
    if body is not None and body_file is not None:
        raise UsageError("Use either --body or --body-file, not both.")
    if body_file is None:
        return body
    if body_file == "-":
        return sys.stdin.read()
    path = Path(body_file).expanduser()
    if not path.is_file():
        raise UsageError(f"Cannot read body file {body_file}.")
    return path.read_text(encoding="utf-8")


def _cell(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines.extend("| " + " | ".join(_cell(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def _tags(data: dict[str, Any]) -> str:
    tags = [data["type"]]
    if data.get("severity"):
        tags.append(f"sev {data['severity']}")
    tags.append(f"prio {data['priority']}")
    return "[" + ", ".join(tags) + "]"


def _item_data(ctx: Context, item: Item) -> dict[str, Any]:
    return item_dicts(ctx, [item])[0]


def _naming(ctx: Context, item: Item) -> dict[str, Any]:
    """Name the tab and the agent session when the item was just made current work."""
    return name_session(ctx, item) if item.status == "current" else {}


def _where(data: dict[str, Any]) -> str:
    return f"project {data['project']}" if data["project"] else "global"


def _emit_item(
    ctx: Context,
    item: Item,
    headline: str,
    as_json: bool,
    extra: list[str] | None = None,
    extra_data: dict[str, Any] | None = None,
) -> None:
    data = _item_data(ctx, item) | (extra_data or {})
    lines = [f"{headline}: {data['title']}", f"({data['kind']}, {data['status']}, {_where(data)})"]
    if data.get("summary") and not item.is_open:
        lines.append(f"Summary: {data['summary']}")
    lines.extend(extra or [])
    emit(data, "\n".join(lines), as_json)


def _repository_id(ctx: Context, project_id: int | None, repo: str | None) -> int | None:
    if repo is None:
        return None
    if project_id is None:
        raise UsageError("Global ideas cannot have a repository.")
    return find_project_repository(ctx, project_id, repo).id


def _link_text(link: dict[str, Any]) -> str:
    state = f" ({link['state'].lower()})" if link.get("state") else ""
    return f"{link['kind']} {link['display']}{state}"


def _warn_all(data: dict[str, Any], as_json: bool) -> None:
    if not as_json:
        for message in data.get("warnings", []):
            warn(message)


def _check_from_issue(kind: str, title: str | None, conflicting: dict[str, Any]) -> None:
    if kind != "task":
        raise UsageError("--from-issue creates tasks only.", hint="Use `tasker add task --from-issue <ref>`.")
    if title is not None:
        raise UsageError("The title comes from the issue; drop the TITLE argument.")
    used = [name for name, value in conflicting.items() if value]
    if used:
        raise UsageError(f"{', '.join(used)} cannot be combined with --from-issue.")


def _link_line(link: dict[str, Any]) -> str:
    """A link as `show` lists it: issues and pull requests end with their GitHub URL."""
    return _link_text(link) + (f" {link['url']}" if link.get("url") else "")


DeleteAttachmentsOption = Annotated[
    bool, typer.Option("--delete-attachments", help="Delete the item's attachments; its plans stay.")
]
KeepIssuesOption = Annotated[
    bool, typer.Option("--keep-issues", help="Do not close linked open GitHub issues (and do not ask GitHub).")
]


def _confirm_closing(ctx: Context, item: Item, verb: str, past: str, reason: str, keep: bool, yes: bool) -> None:
    """Ask before closing the item's linked open issues; fail when GitHub cannot be asked."""
    if keep:
        return
    try:
        to_close = issues.open_issues_to_close(ctx, item.id)
    except ExternalError as error:
        raise ExternalError(
            f"Could not check the linked issues of {item.ref} on GitHub: {error.message}",
            hint=f"Pass --keep-issues to close {item.ref} without closing its linked issues.",
        ) from error
    names = ", ".join(link.display for link in to_close)
    if to_close and not confirm(f"{verb} {item.ref} and close {names} as {reason}?", yes):
        raise UsageError(f"{item.ref} was not {past}.")


def attachment_lines(report: dict[str, Any]) -> list[str]:
    if report.get("deleted"):
        return [f"Deleted attachments: {', '.join(report['deleted'])}"]
    if report.get("kept"):
        return [f"Kept attachments: {', '.join(report['kept'])} (pass --delete-attachments to delete them)"]
    return []


def _emit_closed(ctx: Context, result: dict[str, Any], verb: str, reason: str, as_json: bool) -> None:
    item = result["item"]
    closed = [link.display for link in result["closed_issues"]]
    extra = [f"Closed as {reason}: {', '.join(closed)}"] if closed else []
    extra += attachment_lines(result["attachments"])
    _emit_item(
        ctx,
        item,
        f"{verb} {item.ref}",
        as_json,
        extra=extra,
        extra_data={"closed_issues": closed, "attachments": result["attachments"]},
    )


def _emit_link(link: Link, verb: str, as_json: bool, extra: dict[str, Any] | None = None) -> None:
    data = link.to_dict() | (extra or {})
    emit(data, f"{verb} {data['item_id']}: {_link_line(data)}", as_json)


def _memory_lines(data: dict[str, Any]) -> list[str]:
    memory = data["memory"]
    lines = ["## Memory"]
    if not memory["total"]:
        return [*lines, "", "(none yet: see `tasker instructions memory`)"]
    for entry in memory["always"]:
        lines.extend(["", f"### {entry['id']} {entry['title']} ({entry['kind']}, {entry['priority']})"])
        if entry["body"].strip():
            lines.extend(["", entry["body"].strip()])
    if memory["index"]:
        lines.extend(["", "### Index", ""])
        lines.extend(f"- {e['id']} {e['kind']}: {e['title']}" for e in memory["index"])
    shown = len(memory["always"]) + len(memory["index"])
    count = f"{shown} of {memory['total']} memories; " if shown < memory["total"] else ""
    lines.extend(["", f"({count}`tasker memory show <id>` for one, `tasker memory search <text>` to search)"])
    if memory["optimize"]:
        lines.extend(
            [
                "",
                f"Suggest optimizing this project's memory to the user: it has {memory['total']} memories "
                "(see `tasker instructions memory`).",
            ]
        )
    return lines


def register(app: TaskerTyper) -> None:
    @app.command("add")
    def add(
        kind: Annotated[str, typer.Argument(help="task or idea.", autocompletion=completion.kinds)],
        title: Annotated[str | None, typer.Argument(help="Title (not with --from-issue).")] = None,
        body: BodyOption = None,
        body_file: BodyFileOption = None,
        type_: TypeOption = None,
        severity: SeverityOption = None,
        priority: PriorityOption = None,
        group: GroupOption = None,
        repo: RepoOption = None,
        current: Annotated[bool, typer.Option("--current", help="Start the task right away.")] = False,
        global_: Annotated[bool, typer.Option("--global", help="Create a global idea (no project).")] = False,
        discovered_from: Annotated[
            str | None,
            typer.Option(
                "--from", help="Item this work was discovered while doing.", autocompletion=completion.open_items
            ),
        ] = None,
        from_issue: Annotated[
            str | None,
            typer.Option("--from-issue", help="Create the task from a GitHub issue: #N, owner/repo#N, or a URL."),
        ] = None,
        project: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Add a task or an idea."""
        ctx = current_context()
        kind = core.normalize_choice(kind, KINDS, "kind")
        if from_issue is not None:
            _check_from_issue(
                kind,
                title,
                {
                    "--body": body,
                    "--body-file": body_file,
                    "--repo": repo,
                    "--global": global_,
                },
            )
            item = issues.add_from_issue(
                ctx,
                from_issue,
                project_slug=project,
                type=type_,
                priority=priority or "Medium",
                severity=severity,
                group=group,
                current=current,
                discovered_from=discovered_from,
            )
            _emit_item(ctx, item, f"Created {item.ref}", as_json, extra_data=_naming(ctx, item))
            return
        if title is None:
            raise UsageError("Missing the title.", hint=f'Run `tasker add {kind} "<title>"`.')
        text = _read_body(body, body_file) or ""
        if global_ and kind == "task":
            raise UsageError("Tasks always belong to a project; --global is only for ideas.")
        if global_ and project:
            raise UsageError("Use either --global or --project, not both.")
        if current and kind == "idea":
            raise UsageError("--current applies to tasks only.")
        if kind == "task":
            target = require_project(ctx, project)
        else:
            target = None if global_ else resolve_project(ctx, project).project
        project_id = target.id if target else None
        item = core.create_item(
            ctx,
            kind,
            title,
            project_id=project_id,
            body=text,
            type=type_ or "feature",
            severity=severity,
            priority=priority or "Medium",
            group=group,
            repository_id=_repository_id(ctx, project_id, repo),
            status="current" if current else None,
            discovered_from=discovered_from,
        )
        _emit_item(ctx, item, f"Created {item.ref}", as_json, extra_data=_naming(ctx, item))

    @app.command("edit")
    def edit(
        item_id: ItemArgument,
        title: Annotated[str | None, typer.Option("--title", help="New title.")] = None,
        body: BodyOption = None,
        body_file: BodyFileOption = None,
        type_: TypeOption = None,
        severity: Annotated[
            str | None,
            typer.Option(
                "--severity",
                help="Critical, High, Medium, or Low; empty clears it.",
                autocompletion=completion.severities,
            ),
        ] = None,
        priority: PriorityOption = None,
        group: Annotated[
            str | None,
            typer.Option(
                "--group", help="Group within the project; empty clears it.", autocompletion=completion.groups
            ),
        ] = None,
        repo: RepoOption = None,
        no_repo: Annotated[bool, typer.Option("--no-repo", help="Clear the repository.")] = False,
        as_json: JsonOption = False,
    ) -> None:
        """Change fields of an item."""
        ctx = current_context()
        if repo is not None and no_repo:
            raise UsageError("Use either --repo or --no-repo, not both.")
        item = core.get_item(ctx, item_id)
        fields: dict[str, Any] = {}
        text = _read_body(body, body_file)
        for name, value in (
            ("title", title),
            ("body", text),
            ("type", type_),
            ("severity", severity),
            ("priority", priority),
            ("group", group),
        ):
            if value is not None:
                fields[name] = value
        if no_repo:
            fields["repository_id"] = None
        elif repo is not None:
            fields["repository_id"] = _repository_id(ctx, item.project_id, repo)
        if not fields:
            raise UsageError("Nothing to change.", hint="Pass at least one option, see `tasker edit --help`.")
        updated = core.edit_item(ctx, item.id, **fields)
        _emit_item(ctx, updated, f"Updated {updated.ref}", as_json)

    @app.command("start")
    def start(item_id: ItemArgument, as_json: JsonOption = False) -> None:
        """Move a task from the backlog to current work and name the terminal tab and agent session after it.

        On a task that is already current, only names the tab and the session.
        """
        ctx = current_context()
        already = core.get_item(ctx, item_id).status == "current"
        item = core.start(ctx, item_id, allow_current=True)
        naming = name_session(ctx, item)
        if already:
            emit(
                _item_data(ctx, item) | naming,
                f"{item.ref} is already current; this session is named after it.",
                as_json,
            )
            return
        _emit_item(ctx, item, f"Started {item.ref}", as_json, extra_data=naming)

    @app.command("defer")
    def defer(item_id: ItemArgument, as_json: JsonOption = False) -> None:
        """Move a current task back to the backlog."""
        ctx = current_context()
        item = core.defer(ctx, item_id)
        _emit_item(ctx, item, f"Deferred {item.ref}", as_json)

    @app.command("reopen")
    def reopen(item_id: ClosedItemArgument, as_json: JsonOption = False) -> None:
        """Reopen a done or cancelled item."""
        ctx = current_context()
        item = core.reopen(ctx, item_id)
        _emit_item(ctx, item, f"Reopened {item.ref}", as_json)

    @app.command("done")
    def done(
        item_id: ItemArgument,
        summary: Annotated[str | None, typer.Option("--summary", help="What was done.")] = None,
        keep_issues: KeepIssuesOption = False,
        delete_attachments: DeleteAttachmentsOption = False,
        yes: YesOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Mark a task as done and close its open GitHub issues as completed; its attachments stay unless deleted."""
        ctx = current_context()
        item = core.get_item(ctx, item_id)
        core.check_done(item)
        _confirm_closing(ctx, item, "Done", "done", "completed", keep_issues, yes)
        result = issues.done_item(
            ctx, item.id, summary, close_issues=not keep_issues, delete_attachments=delete_attachments
        )
        _emit_closed(ctx, result, "Done", "completed", as_json)

    @app.command("cancel")
    def cancel(
        item_id: ItemArgument,
        reason: Annotated[str, typer.Option("--reason", help="Why the item is cancelled.")],
        keep_issues: KeepIssuesOption = False,
        delete_attachments: DeleteAttachmentsOption = False,
        yes: YesOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Cancel a task or an idea and close its open GitHub issues as not planned; attachments stay unless deleted."""
        ctx = current_context()
        item = core.get_item(ctx, item_id)
        core.check_cancel(item, reason)
        _confirm_closing(ctx, item, "Cancel", "cancelled", "not planned", keep_issues, yes)
        result = issues.cancel_item(
            ctx, item.id, reason, close_issues=not keep_issues, delete_attachments=delete_attachments
        )
        _emit_closed(ctx, result, "Cancelled", "not planned", as_json)

    @app.command("to-task")
    def to_task(
        item_id: ItemArgument,
        current: Annotated[bool, typer.Option("--current", help="Start the task right away.")] = False,
        project: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Turn an idea into a task."""
        ctx = current_context()
        item = core.get_item(ctx, item_id)
        if project:
            project_id = get_project(ctx, project).id
        elif item.project_id is not None:
            project_id = item.project_id
        else:
            resolved = resolve_project(ctx).project
            project_id = resolved.id if resolved else None
        updated = core.to_task(ctx, item.id, project_id, current=current)
        _emit_item(ctx, updated, f"{updated.ref} is now a task", as_json, extra_data=_naming(ctx, updated))

    @app.command("to-idea")
    def to_idea(
        item_id: ItemArgument,
        global_: Annotated[
            bool, typer.Option("--global", help="Make it a global idea (no project); also for open project ideas.")
        ] = False,
        as_json: JsonOption = False,
    ) -> None:
        """Turn a task into an idea, or make a task or an open project idea global with --global."""
        ctx = current_context()
        item = core.to_idea(ctx, item_id, make_global=global_)
        headline = f"{item.ref} is now a global idea" if global_ else f"{item.ref} is now an idea"
        _emit_item(ctx, item, headline, as_json)

    @app.command("move")
    def move(
        item_id: ItemArgument,
        repo: RepoOption = None,
        project: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Move an open item to another project."""
        ctx = current_context()
        if not project:
            raise UsageError("Pass the target project with --project.")
        target = get_project(ctx, project)
        item = core.move(ctx, item_id, target.id, _repository_id(ctx, target.id, repo))
        _emit_item(ctx, item, f"Moved {item.ref}", as_json)

    @app.command("link")
    def link(
        item_id: ItemArgument,
        kind: Annotated[
            str,
            typer.Argument(help="issue, pr, branch, url, or discovered-from.", autocompletion=completion.link_kinds),
        ],
        ref: Annotated[str, typer.Argument(help="owner/repo#N, #N, a GitHub URL, a branch, a path, a URL, or an ID.")],
        as_json: JsonOption = False,
    ) -> None:
        """Link an item to an issue, PR, branch, URL, or item; issues and PRs must exist on GitHub."""
        ctx = current_context()
        if kind.strip().lower() not in issues.GITHUB_LINK_KINDS:
            _emit_link(core.add_link(ctx, item_id, kind, ref), "Linked", as_json)
            return
        result = issues.link_existing(ctx, item_id, kind, ref)
        others = result["also_tracked_by"]
        if others and not as_json:
            warn(f"{result['link'].display} is also tracked by {', '.join(others)}.")
        _emit_link(result["link"], "Linked", as_json, {"also_tracked_by": others})

    @app.command("unlink")
    def unlink(
        item_id: ItemArgument,
        kind: Annotated[
            str,
            typer.Argument(help="issue, pr, branch, url, or discovered-from.", autocompletion=completion.link_kinds),
        ],
        ref: Annotated[str, typer.Argument(help="The reference that was linked.")],
        as_json: JsonOption = False,
    ) -> None:
        """Remove a link from an item."""
        _emit_link(core.remove_link(current_context(), item_id, kind, ref), "Unlinked", as_json)

    @app.command("list")
    def list_(
        kind: Annotated[
            str | None, typer.Argument(help="task or idea; default: both.", autocompletion=completion.kinds)
        ] = None,
        status: Annotated[
            list[str] | None,
            typer.Option(
                "--status",
                help="Status to include (repeatable); default: open ones.",
                autocompletion=completion.statuses,
            ),
        ] = None,
        global_: Annotated[bool, typer.Option("--global", help="Global ideas only.")] = False,
        all_: Annotated[bool, typer.Option("--all", help="Items of all projects and global ideas.")] = False,
        group: GroupOption = None,
        project: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """List tasks and ideas."""
        ctx = current_context()
        if sum([bool(project), global_, all_]) > 1:
            raise UsageError("Use only one of --project, --global, and --all.")
        note = None
        target = None
        if all_:
            scope = "all"
        elif global_:
            scope = "global"
        else:
            resolution = resolve_project(ctx, project)
            target = resolution.project
            scope = "project" if target else "global"
            if target is None:
                note = "No project resolved; showing global ideas. Use --project, or --all for everything."
        data = list_view(ctx, kind=kind, statuses=status, project=target, scope=scope, group=group)
        if note:
            data["note"] = note

        title = {"project": f"# Items of {data['project']}", "global": "# Global ideas", "all": "# All items"}[scope]
        lines = [title, ""]
        if data["items"]:
            headers = ["ID", "Kind", "Status", "Title", "Type", "Sev", "Prio", "Group"]
            if scope == "all":
                headers.insert(3, "Project")
            rows = []
            for entry in data["items"]:
                row = [
                    entry["id"],
                    entry["kind"],
                    entry["status"],
                    entry["title"],
                    entry["type"],
                    entry["severity"],
                    entry["priority"],
                    entry["group"],
                ]
                if scope == "all":
                    row.insert(3, entry["project"] or "(global)")
                rows.append(row)
            lines.append(_table(headers, rows))
        else:
            lines.append("(none)")
        if note:
            lines.extend(["", note])
        emit(data, "\n".join(lines), as_json)

    @app.command("search")
    def search(
        text: Annotated[str, typer.Argument(help="An item ID, or words to look for in titles, bodies, and summaries.")],
        kind: Annotated[
            str | None, typer.Option("--kind", help="task or idea.", autocompletion=completion.kinds)
        ] = None,
        limit: Annotated[int, typer.Option("--limit", help="Maximum number of results.")] = 50,
        project: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Search items and memories in all projects (or one with --project)."""
        ctx = current_context()
        target = get_project(ctx, project) if project else None
        data = search_view(ctx, text, kind=kind, project=target, limit=limit)
        if kind is not None:
            data["memories"] = []
        if not data["results"] and not data["memories"]:
            emit(data, "No matches.", as_json)
            return
        lines = []
        if data["results"]:
            rows = [
                [e["id"], e["kind"], e["status"], e["project"] or "(global)", e["title"], e["snippet"]]
                for e in data["results"]
            ]
            lines.append(_table(["ID", "Kind", "Status", "Project", "Title", "Match"], rows))
        if data["memories"]:
            rows = [[e["id"], e["kind"], e["project"], e["title"], e["snippet"]] for e in data["memories"]]
            lines.extend(["", "## Memories", "", _table(["ID", "Kind", "Project", "Title", "Match"], rows)])
        emit(data, "\n".join(lines).lstrip("\n"), as_json)

    @app.command("show")
    def show(item_id: AnyItemArgument, offline: OfflineOption = False, as_json: JsonOption = False) -> None:
        """Show an item with its links and history."""
        ctx = current_context()
        data = show_view(ctx, item_id, offline=offline)
        _warn_all(data, as_json)
        item = data["item"]
        facts = [f"Kind: {item['kind']}", f"Status: {item['status']}", f"Type: {item['type']}"]
        if item["severity"]:
            facts.append(f"Severity: {item['severity']}")
        facts.append(f"Priority: {item['priority']}")
        place = [f"Project: {item['project'] or '(global)'}"]
        if item["repository"]:
            place.append(f"Repository: {item['repository']}")
        if item["group"]:
            place.append(f"Group: {item['group']}")
        times = [f"Created: {item['created_at']}", f"Updated: {item['updated_at']}"]
        if item["closed_at"]:
            times.append(f"Closed: {item['closed_at']}")
        lines = [f"# {item['id']} {item['title']}", "", *(f"- {' · '.join(p)}" for p in (facts, place, times))]
        if item["body"].strip():
            lines.extend(["", item["body"].strip()])
        if item["summary"]:
            lines.extend(["", "## Summary", "", item["summary"]])
        if data["links"]:
            lines.extend(["", "## Links", ""])
            for entry in data["links"]:
                suffix = f" {entry['target_title']}" if entry.get("target_title") else ""
                lines.append(f"- {_link_line(entry)}{suffix}")
        if data["plans"]:
            lines.extend(["", "## Plans", ""])
            lines.extend(f"- {e['name']} ({format_size(e['size'])}) {e['path']}" for e in data["plans"])
        if data["attachments"]:
            lines.extend(["", "## Attachments", ""])
            lines.extend(f"- {e['name']} ({format_size(e['size'])}) {e['path']}" for e in data["attachments"])
        if data["discovered"]:
            lines.extend(["", "## Discovered from this item", ""])
            lines.extend(f"- {e['id']} {e['title']} ({e['kind']}, {e['status']})" for e in data["discovered"])
        lines.extend(["", "## History", ""])
        for event in data["events"]:
            details = ", ".join(f"{key}={value}" for key, value in event["data"].items())
            lines.append(f"- {event['at']} {event['action']}" + (f" ({details})" if details else ""))
        emit(data, "\n".join(lines), as_json)

    @app.command("context")
    def context(
        project: ProjectOption = None,
        path: Annotated[
            bool,
            typer.Option("--path", help="Print the path of the project's context.md while it is not converted yet."),
        ] = False,
        offline: OfflineOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Show a project's memory, current work, backlog, open ideas, unlinked plans, and issue hints."""
        ctx = current_context()
        if path:
            target = require_project(ctx, project)
            context_file = files.context_path(ctx.data_root, target.slug)
            if not context_file.is_file():
                raise NotFound(
                    "This project has no context.md; its context is in tasker memory.",
                    hint="Run `tasker memory list` (see `tasker instructions memory`).",
                )
            emit({"project": target.slug, "path": str(context_file)}, str(context_file), as_json)
            return
        data = context_view(ctx, require_project(ctx, project), offline=offline)
        checker = UpdateChecker.for_context(ctx)
        update = None if offline else checker.check()
        data["update"] = update.to_dict() if update else None
        if update:
            checker.mark_notified()
        _warn_all(data, as_json)
        info = data["project"]
        lines = [f"# {info['name']} ({info['slug']})", "", *_memory_lines(data)]
        if "context_path" in data:
            lines.extend(["", "## context.md (not converted yet)", "", without_title(data["context"])])
        lines.extend(["", "## Current", ""])
        if not data["current"]:
            lines.append("(none)")
        show_headings = any(section["group"] for section in data["current"])
        for section in data["current"]:
            if show_headings:
                lines.extend([f"### {section['group'] or 'Other'}", ""])
            for entry in section["items"]:
                links = ", ".join(_link_text(link) for link in entry["links"])
                line = f"- {entry['id']} {entry['title']} {_tags(entry)}" + (f" — {links}" if links else "")
                lines.append(line)
            if show_headings:
                lines.append("")
        if lines[-1] == "":
            lines.pop()
        lines.extend(["", "## Backlog", ""])
        if data["backlog"]:
            rows = [[e["id"], e["title"], e["type"], e["severity"], e["priority"], e["group"]] for e in data["backlog"]]
            lines.append(_table(["ID", "Title", "Type", "Sev", "Prio", "Group"], rows))
        else:
            lines.append("(none)")
        if data["unlinked_plans"]:
            lines.extend(["", "## Plans in docs/plans that belong to no item", ""])
            lines.extend(f"- {name}" for name in data["unlinked_plans"])
            lines.extend(["", "Move each to its item: `tasker plan link <id> <file>`."])
        if data["ideas_open"]:
            lines.extend(["", f"## Ideas: {data['ideas_open']} open (`tasker list idea`)"])
        if data["hints"]:
            lines.extend(["", "## Hints", ""])
            lines.extend(f"- {hint['message']}" for hint in data["hints"])
        if update:
            lines.extend(["", "## tasker update", "", update.notice.removeprefix("notice: ")])
        emit(data, "\n".join(lines), as_json)
