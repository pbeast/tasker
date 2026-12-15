from typing import Annotated

import typer

from tasker.cli import completion
from tasker.cli.common import AnyItemArgument, JsonOption, TaskerTyper, current_context
from tasker.cli.output import emit
from tasker.core import attachments as core
from tasker.core.items import get_item

NameArgument = Annotated[str, typer.Argument(help="Attachment file name.", autocompletion=completion.attachments)]


def register(app: TaskerTyper) -> None:
    attachment_app = TaskerTyper(
        name="attachment",
        help="Copy files into the folder of an item, list them, and remove them.",
        no_args_is_help=True,
    )
    app.add_typer(attachment_app)

    @attachment_app.command("add")
    def add(
        item_id: AnyItemArgument,
        file: Annotated[str, typer.Argument(help="File to copy; the original stays where it is.")],
        name: Annotated[str | None, typer.Option("--name", help="Name of the copy. Default: the file's name.")] = None,
        force: Annotated[
            bool,
            typer.Option("--force", help="Replace an attachment with the same name instead of numbering the copy."),
        ] = False,
        as_json: JsonOption = False,
    ) -> None:
        """Copy a file into the item's folder; a taken name becomes NAME-1.ext, NAME-2.ext, and so on."""
        entry = core.add_attachment(current_context(), item_id, file, name=name, force=force)
        emit(entry, f"Attached {entry['name']} to {entry['item']}: {entry['path']}", as_json)

    @attachment_app.command("list")
    def list_(item_id: AnyItemArgument, as_json: JsonOption = False) -> None:
        """List the attachments of an item."""
        ctx = current_context()
        item = get_item(ctx, item_id)
        entries = core.list_attachments(ctx, item.id)
        folder = str(core.item_dir(ctx, item.id))
        lines = [f"# Attachments of {item.ref} {item.title}", "", folder, ""]
        lines += [f"- {e['name']} ({core.format_size(e['size'])}) {e['path']}" for e in entries] or ["(none)"]
        emit({"item": item.ref, "folder": folder, "attachments": entries}, "\n".join(lines), as_json)

    @attachment_app.command("remove")
    def remove(item_id: AnyItemArgument, name: NameArgument, as_json: JsonOption = False) -> None:
        """Delete an attachment; this cannot be undone."""
        entry = core.remove_attachment(current_context(), item_id, name)
        emit(entry, f"Removed {entry['name']} from {entry['item']}", as_json)

    @attachment_app.command("move")
    def move(
        item_id: AnyItemArgument,
        name: NameArgument,
        to: Annotated[str, typer.Argument(help="Item to move the attachment to.", autocompletion=completion.any_items)],
        as_json: JsonOption = False,
    ) -> None:
        """Move an attachment to another item; a taken name there gets a number."""
        entry = core.move_attachment(current_context(), item_id, name, to)
        emit(entry, f"Moved {name} to {entry['item']}: {entry['path']}", as_json)

    @attachment_app.command("path")
    def path(item_id: AnyItemArgument, name: NameArgument, as_json: JsonOption = False) -> None:
        """Print the absolute path of an attachment."""
        found = core.attachment_path(current_context(), item_id, name)
        emit({"name": found.name, "path": str(found)}, str(found), as_json)
