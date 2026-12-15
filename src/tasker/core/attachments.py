from pathlib import Path
from typing import Any

from tasker.core import files, item_files
from tasker.core.context import Context
from tasker.core.errors import UsageError
from tasker.core.item_files import format_size
from tasker.core.items import get_item

__all__ = ["format_size"]

KIND = "attachment"


def item_dir(ctx: Context, item_id: int) -> Path:
    return files.item_dir(ctx.data_root, item_id)


def _source_file(ctx: Context, file: str) -> Path:
    source = (ctx.cwd / Path(file).expanduser()).resolve()
    if not source.exists():
        raise UsageError(f"No file {source}.")
    if not source.is_file():
        raise UsageError(f"{source} is not a file.", hint="Only single files can be attached.")
    return source


def list_attachments(ctx: Context, item_id: int | str) -> list[dict[str, Any]]:
    return item_files.list_files(ctx, item_id, KIND)


def add_attachment(
    ctx: Context, item_id: int | str, file: str, *, name: str | None = None, force: bool = False
) -> dict[str, Any]:
    """Copy a file into the item's folder; a taken name gets a number (NAME-1.ext) unless `force` replaces it."""
    item = get_item(ctx, item_id)
    return item_files.add_copy(ctx, item.id, KIND, _source_file(ctx, file), name=name, force=force)


def attachment_path(ctx: Context, item_id: int | str, name: str) -> Path:
    return item_files.file_path(ctx, item_id, KIND, name)


def remove_attachment(ctx: Context, item_id: int | str, name: str) -> dict[str, Any]:
    return item_files.remove(ctx, item_id, KIND, name)


def move_attachment(ctx: Context, item_id: int | str, name: str, to_item_id: int | str) -> dict[str, Any]:
    return item_files.move(ctx, item_id, KIND, name, to_item_id)
