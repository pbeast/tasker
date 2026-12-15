import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tasker.core import files
from tasker.core.context import Context, format_timestamp
from tasker.core.errors import NotFound, UsageError
from tasker.core.items import _event, get_item
from tasker.core.models import Item

RESERVED_NAMES = ("plans",)


def item_dir(ctx: Context, item_id: int) -> Path:
    return files.item_dir(ctx.data_root, item_id)


def attachment_name(name: str) -> str:
    name = name.strip()
    if not name or name in (".", "..") or "/" in name or "\\" in name or name.startswith("."):
        raise UsageError(
            f"Invalid attachment name {name!r}.", hint="Use a plain file name that does not start with a dot."
        )
    if name in RESERVED_NAMES:
        raise UsageError(f"The name {name!r} is reserved.", hint="Pass another name with --name.")
    return name


def _entry(item: Item, path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "item": item.ref,
        "name": path.name,
        "path": str(path),
        "size": stat.st_size,
        "modified": format_timestamp(datetime.fromtimestamp(stat.st_mtime, UTC)),
    }


def _attachment_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.is_file() and not path.name.startswith("."))


def list_attachments(ctx: Context, item_id: int | str) -> list[dict[str, Any]]:
    item = get_item(ctx, item_id)
    return [_entry(item, path) for path in _attachment_files(item_dir(ctx, item.id))]


def _source_file(ctx: Context, file: str) -> Path:
    source = (ctx.cwd / Path(file).expanduser()).resolve()
    if not source.exists():
        raise UsageError(f"No file {source}.")
    if not source.is_file():
        raise UsageError(f"{source} is not a file.", hint="Only single files can be attached.")
    return source


def free_name(folder: Path, name: str) -> str:
    """`name`, or the first of NAME-1.ext, NAME-2.ext, … that the folder doesn't hold yet."""
    path = Path(name)
    stem, suffix = (path.stem, path.suffix) if path.stem else (name, "")
    candidate, number = name, 0
    while (folder / candidate).exists():
        number += 1
        candidate = f"{stem}-{number}{suffix}"
    return candidate


def add_attachment(
    ctx: Context, item_id: int | str, file: str, *, name: str | None = None, force: bool = False
) -> dict[str, Any]:
    """Copy a file into the item's folder and record an event.

    A taken name gets the first free number (NAME-1.ext, NAME-2.ext, …); `force` replaces the attachment instead.
    """
    item = get_item(ctx, item_id)
    source = _source_file(ctx, file)
    name = attachment_name(source.name if name is None else name)
    folder = item_dir(ctx, item.id)
    replaced = force and (folder / name).exists()
    if replaced and source.samefile(folder / name):
        raise UsageError(f"{source} is already the attachment {name!r} of {item.ref}.")
    if not force:
        name = free_name(folder, name)
    target = folder / name
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / f".{name}.partial"
    try:
        shutil.copy2(source, partial)
        data: dict[str, Any] = {"name": name}
        if replaced:
            data["replaced"] = True
        with ctx.write() as conn:
            _event(conn, ctx, item.id, "attachment added", data)
            os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)
    return _entry(item, target)


def _existing(ctx: Context, item: Item, name: str) -> Path:
    name = attachment_name(name)
    path = item_dir(ctx, item.id) / name
    if not path.is_file():
        raise NotFound(
            f"No attachment {name!r} on {item.ref}.", hint=f"Run `tasker attachment list {item.ref}` to see them."
        )
    return path


def attachment_path(ctx: Context, item_id: int | str, name: str) -> Path:
    item = get_item(ctx, item_id)
    return _existing(ctx, item, name)


def remove_attachment(ctx: Context, item_id: int | str, name: str) -> dict[str, Any]:
    item = get_item(ctx, item_id)
    path = _existing(ctx, item, name)
    entry = _entry(item, path)
    with ctx.write() as conn:
        _event(conn, ctx, item.id, "attachment removed", {"name": path.name})
        path.unlink()
    return entry


def count_attachments(ctx: Context, item_ids: list[int]) -> int:
    return sum(len(_attachment_files(item_dir(ctx, item_id))) for item_id in item_ids)


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{size} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    raise AssertionError("unreachable")
