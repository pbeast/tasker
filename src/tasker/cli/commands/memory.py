from typing import Annotated, Any

import typer

from tasker.cli import completion
from tasker.cli.commands.items import _read_body, _table
from tasker.cli.common import JsonOption, ProjectOption, TaskerTyper, YesOption, current_context
from tasker.cli.output import confirm, emit
from tasker.core import memories as core
from tasker.core import memory_seed
from tasker.core.errors import UsageError
from tasker.core.projects import get_project
from tasker.core.resolve import require_project
from tasker.core.views import memory_dicts

MemoryArgument = Annotated[
    str, typer.Argument(help="Memory ID, for example M-12 or 12.", autocompletion=completion.memories)
]
MemoryArguments = Annotated[
    list[str], typer.Argument(help="Memory IDs, for example M-12 or 12.", autocompletion=completion.memories)
]
BodyOption = Annotated[str | None, typer.Option("--body", help="Body text (Markdown).")]
BodyFileOption = Annotated[
    str | None, typer.Option("--body-file", help="Read the body from a file; `-` reads standard input.")
]
KindHelp = "instruction, fact, procedure, exception, decision, reference, or status."
PriorityHelp = "Critical, High, Medium, or Low; Critical and High are loaded at every session start."


def memory_markdown(entry: dict[str, Any]) -> str:
    facts = [f"Kind: {entry['kind']}"]
    if entry["priority"]:
        facts.append(f"Priority: {entry['priority']}")
    facts.append(f"Project: {entry['project']}")
    if entry["item"]:
        facts.append(f"From: {entry['item']}")
    facts.append(f"Updated: {entry['updated_at']}")
    lines = [f"# {entry['id']} {entry['title']}", "", "- " + " · ".join(facts)]
    if entry["body"].strip():
        lines.extend(["", entry["body"].strip()])
    return "\n".join(lines)


def register(app: TaskerTyper) -> None:
    memory = TaskerTyper(
        name="memory",
        help="Project memory: what is known about a project (facts, procedures, exceptions, decisions, instructions).",
        no_args_is_help=True,
    )
    app.add_typer(memory)

    @memory.command("add")
    def add(
        title: Annotated[str, typer.Argument(help="A short, self-contained title.")],
        kind: Annotated[str, typer.Option("--kind", help=KindHelp, autocompletion=completion.memory_kinds)] = "fact",
        priority: Annotated[
            str | None, typer.Option("--priority", help=PriorityHelp, autocompletion=completion.memory_priorities)
        ] = None,
        source: Annotated[
            str | None,
            typer.Option("--from", help="The item this was learned from.", autocompletion=completion.any_items),
        ] = None,
        body: BodyOption = None,
        body_file: BodyFileOption = None,
        project: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Save a memory in the project."""
        ctx = current_context()
        target = require_project(ctx, project)
        text = _read_body(body, body_file) or ""
        saved = core.add_memory(ctx, target.id, title, body=text, kind=kind, priority=priority, item_id=source)
        entry = memory_dicts(ctx, [saved])[0]
        emit(entry, f"Saved {entry['id']}: {entry['title']} ({entry['kind']}, project {entry['project']})", as_json)

    @memory.command("edit")
    def edit(
        memory_id: MemoryArgument,
        title: Annotated[str | None, typer.Option("--title", help="New title.")] = None,
        kind: Annotated[
            str | None, typer.Option("--kind", help=KindHelp, autocompletion=completion.memory_kinds)
        ] = None,
        priority: Annotated[
            str | None,
            typer.Option(
                "--priority", help=PriorityHelp + " `none` clears it.", autocompletion=completion.memory_priorities
            ),
        ] = None,
        body: BodyOption = None,
        body_file: BodyFileOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Change a memory's title, kind, priority, or body."""
        ctx = current_context()
        changes: dict[str, Any] = {"title": title, "kind": kind, "body": _read_body(body, body_file)}
        if priority is not None:
            changes["priority"] = None if priority.strip().lower() == "none" else priority
        if all(value is None for value in changes.values()) and priority is None:
            raise UsageError("Nothing to change.", hint="Pass --title, --kind, --priority, --body, or --body-file.")
        saved = core.edit_memory(ctx, memory_id, **changes)
        entry = memory_dicts(ctx, [saved])[0]
        emit(entry, f"Updated {entry['id']}: {entry['title']}", as_json)

    @memory.command("delete")
    def delete(memory_ids: MemoryArguments, yes: YesOption = False, as_json: JsonOption = False) -> None:
        """Delete memories; this cannot be undone."""
        ctx = current_context()
        found = [core.get_memory(ctx, memory_id) for memory_id in memory_ids]
        names = ", ".join(f"{memory.ref} {memory.title!r}" for memory in found)
        if not confirm(f"Delete {names}?", yes):
            raise UsageError("Nothing was deleted.")
        entries = memory_dicts(ctx, core.delete_memories(ctx, [memory.id for memory in found]))
        emit({"deleted": entries}, "\n".join(f"Deleted {e['id']}: {e['title']}" for e in entries), as_json)

    @memory.command("show")
    def show(memory_ids: MemoryArguments, as_json: JsonOption = False) -> None:
        """Show memories in full."""
        ctx = current_context()
        entries = memory_dicts(ctx, [core.get_memory(ctx, memory_id) for memory_id in memory_ids])
        emit({"memories": entries}, "\n\n".join(memory_markdown(entry) for entry in entries), as_json)

    @memory.command("list")
    def list_(
        full: Annotated[bool, typer.Option("--full", help="Print every memory with its body.")] = False,
        project: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """List a project's memories."""
        ctx = current_context()
        target = require_project(ctx, project)
        entries = memory_dicts(ctx, core.list_memories(ctx, target.id))
        lines = [f"# Memory of {target.name} ({target.slug})", ""]
        if not entries:
            lines.append("(none)")
        elif full:
            lines.append("\n\n".join(memory_markdown(entry) for entry in entries))
        else:
            rows = [[e["id"], e["kind"], e["priority"], e["title"], e["updated_at"]] for e in entries]
            lines.append(_table(["ID", "Kind", "Prio", "Title", "Updated"], rows))
        emit({"project": target.slug, "memories": entries}, "\n".join(lines), as_json)

    @memory.command("search")
    def search(
        text: Annotated[str, typer.Argument(help="A memory ID, or words to look for in titles and bodies.")],
        all_projects: Annotated[bool, typer.Option("--all", help="Search the memories of every project.")] = False,
        limit: Annotated[int, typer.Option("--limit", help="Maximum number of results.")] = 50,
        project: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Search the project's memories (or every project's with --all)."""
        ctx = current_context()
        if all_projects and project:
            raise UsageError("Use either --project or --all, not both.")
        target = None if all_projects else (get_project(ctx, project) if project else require_project(ctx))
        found = core.search_memories(ctx, text, project_id=target.id if target else None, limit=limit)
        entries = memory_dicts(ctx, [memory for memory, _ in found])
        for entry, (_, snippet) in zip(entries, found, strict=True):
            entry["snippet"] = snippet
        data = {"query": text, "project": target.slug if target else None, "memories": entries}
        if not entries:
            emit(data, "No matches.", as_json)
            return
        rows = [[e["id"], e["kind"], e["project"], e["title"], e["snippet"]] for e in entries]
        emit(data, _table(["ID", "Kind", "Project", "Title", "Match"], rows), as_json)

    @memory.command("unconverted")
    def unconverted(as_json: JsonOption = False) -> None:
        """List the projects whose context.md is not converted into memories yet."""
        entries = memory_seed.unconverted(current_context())
        if not entries:
            emit({"projects": []}, "Every project's context.md is converted.", as_json)
            return
        rows = [[e["project"], e["path"], e["memory"]] for e in entries]
        emit({"projects": entries}, _table(["Project", "context.md", "Memory"], rows), as_json)
