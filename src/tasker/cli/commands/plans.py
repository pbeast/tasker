from typing import Annotated, Any

import typer

from tasker.cli import completion
from tasker.cli.common import AnyItemArgument, JsonOption, ProjectOption, TaskerTyper, current_context
from tasker.cli.output import emit
from tasker.core import plans as core
from tasker.core.item_files import format_size
from tasker.core.items import get_item

NameArgument = Annotated[str, typer.Argument(help="Plan file name.", autocompletion=completion.plans)]
ToArgument = Annotated[str, typer.Argument(help="Item to move the plan to.", autocompletion=completion.any_items)]


def plan_lines(entries: list[dict[str, Any]]) -> list[str]:
    return [f"- {e['name']} ({format_size(e['size'])}) {e['path']}" for e in entries]


def register(app: TaskerTyper) -> None:
    plan_app = TaskerTyper(
        name="plan", help="Create, file, list, move, and remove the plans of an item.", no_args_is_help=True
    )
    app.add_typer(plan_app)

    @plan_app.command("new")
    def new(
        title: Annotated[str, typer.Argument(help="Plan title.")],
        item: Annotated[
            str, typer.Option("--item", help="Item the plan belongs to.", autocompletion=completion.open_items)
        ],
        as_json: JsonOption = False,
    ) -> None:
        """Create a plan file in the item's plans folder."""
        entry = core.new_plan(current_context(), item, title)
        emit(entry, f"Created {entry['path']}\nPlan of {entry['item']}", as_json)

    @plan_app.command("link")
    def link(
        item_id: AnyItemArgument,
        file: Annotated[
            str,
            typer.Argument(
                help="Plan in the project's inbox (docs/plans in a clone): its name, or a path to it.",
                autocompletion=completion.plans,
            ),
        ],
        as_json: JsonOption = False,
    ) -> None:
        """Move a plan from the project's inbox (docs/plans) to the item; a taken name gets a number."""
        entry = core.link_plan(current_context(), item_id, file)
        emit(entry, f"Moved {entry['name']} to the plans of {entry['item']}: {entry['path']}", as_json)

    @plan_app.command("list")
    def list_(
        item_id: Annotated[
            str | None,
            typer.Argument(
                help="Item whose plans to list. Default: the project's inbox.", autocompletion=completion.any_items
            ),
        ] = None,
        project: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """List an item's plans, or the plans waiting in the project's inbox (docs/plans) for an item."""
        ctx = current_context()
        if item_id is not None:
            item = get_item(ctx, item_id)
            entries = core.list_plans(ctx, item.id)
            folder = str(core.plans_dir(ctx, item.id))
            lines = [f"# Plans of {item.ref} {item.title}", "", folder, "", *(plan_lines(entries) or ["(none)"])]
            emit({"item": item.ref, "folder": folder, "plans": entries}, "\n".join(lines), as_json)
            return
        data = core.list_inbox(ctx, project)
        lines = [f"# Plans inbox of {data['project']}", "", data["inbox"], ""]
        lines += [f"- {entry['name']}" for entry in data["files"]] or ["(empty)"]
        if data["files"]:
            lines += ["", "Move each to its item: `tasker plan link <id> <file>`."]
        emit(data, "\n".join(lines), as_json)

    @plan_app.command("path")
    def path(item_id: AnyItemArgument, name: NameArgument, as_json: JsonOption = False) -> None:
        """Print the absolute path of an item's plan."""
        found = core.plan_path(current_context(), item_id, name)
        emit({"name": found.name, "path": str(found)}, str(found), as_json)

    @plan_app.command("move")
    def move(item_id: AnyItemArgument, name: NameArgument, to: ToArgument, as_json: JsonOption = False) -> None:
        """Move a plan to another item; a taken name there gets a number."""
        entry = core.move_plan(current_context(), item_id, name, to)
        emit(entry, f"Moved {name} to {entry['item']}: {entry['path']}", as_json)

    @plan_app.command("remove")
    def remove(item_id: AnyItemArgument, name: NameArgument, as_json: JsonOption = False) -> None:
        """Delete a plan; this cannot be undone."""
        entry = core.remove_plan(current_context(), item_id, name)
        emit(entry, f"Removed plan {entry['name']} from {entry['item']}", as_json)
