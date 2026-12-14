from typing import Annotated, Any

import typer

from tasker.cli import completion
from tasker.cli.common import ItemArgument, JsonOption, ProjectOption, TaskerTyper, current_context
from tasker.cli.output import emit, warn
from tasker.core import plans as core
from tasker.core.items import get_item

FileArgument = Annotated[
    str,
    typer.Argument(help="Plan file name, or a path to it (only the name is used).", autocompletion=completion.plans),
]
ItemOption = Annotated[
    str | None, typer.Option("--item", help="Item whose plans folder to use.", autocompletion=completion.open_items)
]
PlansOption = Annotated[
    str | None,
    typer.Option(
        "--plans",
        help="Plans also linked to other items: move them (other links are removed) or copy them.",
    ),
]


def relocation_lines(report: dict[str, Any]) -> list[str]:
    lines = []
    if report.get("moved"):
        lines.append(f"Moved plans to {report['to']}: {', '.join(report['moved'])}")
    if report.get("copied"):
        lines.append(f"Copied plans to {report['to']}: {', '.join(report['copied'])}")
    lines.extend(f"Unlinked {entry['name']} from {entry['item']}" for entry in report.get("unlinked", []))
    for message in report.get("warnings", []):
        warn(message)
    return lines


def execution_lines(report: dict[str, Any]) -> list[str]:
    """Lines about the plans that closing an item moved to executed/ or kept active (warnings: `warn_plans`)."""
    lines = []
    if report.get("executed"):
        lines.append(f"Plans moved to executed/: {', '.join(report['executed'])}")
    lines.extend(
        f"Kept active: {entry['name']} (also linked to {', '.join(entry['items'])})" for entry in report.get("kept", [])
    )
    return lines


def warn_plans(report: dict[str, Any]) -> None:
    for message in report.get("warnings", []):
        warn(message)


def _section(title: str, entries: list[dict[str, Any]]) -> list[str]:
    lines = ["", f"## {title}", ""]
    if not entries:
        return [*lines, "(none)"]
    for entry in entries:
        linked = ", ".join(entry["items"]) if entry["items"] else "unlinked"
        lines.append(f"- {entry['name']} ({linked})")
    return lines


def register(app: TaskerTyper) -> None:
    plan_app = TaskerTyper(name="plan", help="Create, link, and archive plan files.", no_args_is_help=True)
    app.add_typer(plan_app)

    @plan_app.command("new")
    def new(
        title: Annotated[str, typer.Argument(help="Plan title.")],
        item: Annotated[
            str, typer.Option("--item", help="Item to link the plan to.", autocompletion=completion.open_items)
        ],
        as_json: JsonOption = False,
    ) -> None:
        """Create a plan file in the item's plans folder and link it."""
        ctx = current_context()
        path = core.new_plan(ctx, item, title)
        ref = get_item(ctx, item).ref
        emit({"item": ref, "name": path.name, "path": str(path)}, f"Created {path}\nLinked to {ref}", as_json)

    @plan_app.command("list")
    def list_(
        project: ProjectOption = None,
        idea: Annotated[str | None, typer.Option("--idea", help="List the plans of a global idea.")] = None,
        as_json: JsonOption = False,
    ) -> None:
        """List active and executed plans with the items that link them."""
        data = core.list_plans(current_context(), project=project, idea_id=idea)
        owner = data["project"] or data["idea"]
        lines = [f"# Plans of {owner}", "", data["home"]]
        lines += _section("Active", data["active"])
        lines += _section("Executed", data["executed"])
        if data["dangling"]:
            lines += ["", "## Missing files", ""]
            lines += [f"- {entry['name']} (linked by {entry['item']})" for entry in data["dangling"]]
        emit(data, "\n".join(lines), as_json)

    @plan_app.command("link")
    def link(item_id: ItemArgument, file: FileArgument, as_json: JsonOption = False) -> None:
        """Link a plan file from the item's plans folder to the item."""
        ctx = current_context()
        found = core.link_plan(ctx, item_id, file)
        path, state = core.locate_plan(ctx, get_item(ctx, found.item_id), found.ref)
        data = found.to_dict() | {"path": str(path), "state": state}
        emit(data, f"Linked {data['item_id']}: plan {found.ref}", as_json)

    @plan_app.command("unlink")
    def unlink(item_id: ItemArgument, file: FileArgument, as_json: JsonOption = False) -> None:
        """Remove a plan link from an item; the file stays."""
        removed = core.unlink_plan(current_context(), item_id, file)
        data = removed.to_dict()
        emit(data, f"Unlinked {data['item_id']}: plan {removed.ref}", as_json)

    @plan_app.command("done")
    def done(
        file: FileArgument, item: ItemOption = None, project: ProjectOption = None, as_json: JsonOption = False
    ) -> None:
        """Move a plan to executed/; its links stay."""
        path = core.done_plan(current_context(), file, item_id=item, project=project)
        emit({"name": path.name, "path": str(path)}, f"Moved {path.name} to {path.parent}", as_json)

    @plan_app.command("path")
    def path(
        file: FileArgument, item: ItemOption = None, project: ProjectOption = None, as_json: JsonOption = False
    ) -> None:
        """Print the absolute path of a plan file."""
        found, state = core.plan_path(current_context(), file, item_id=item, project=project)
        emit({"name": found.name, "path": str(found), "state": state}, str(found), as_json)
