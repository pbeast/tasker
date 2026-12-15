"""Files that belong to an item: attachments in its folder, plans in the folder's `plans/`.

The folder is named after the item's ID (`<data root>/items/T-<id>/`), so files stay put when the item moves. Every
change is recorded in the item's history as `<kind> added`, `<kind> removed`, or `<kind> moved`.
"""

import os
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tasker.core import files
from tasker.core.context import Context, format_timestamp
from tasker.core.errors import NotFound, UsageError
from tasker.core.items import _event, get_item
from tasker.core.models import Item

KINDS = ("plan", "attachment")
PLANS_FOLDER = "plans"


def folder(ctx: Context, item_id: int, kind: str) -> Path:
    base = files.item_dir(ctx.data_root, item_id)
    return base / PLANS_FOLDER if kind == "plan" else base


def file_name(name: str, kind: str) -> str:
    name = name.strip()
    if not name or name in (".", "..") or "/" in name or "\\" in name or name.startswith("."):
        raise UsageError(f"Invalid {kind} name {name!r}.", hint="Use a plain file name that does not start with a dot.")
    if kind == "attachment" and name == PLANS_FOLDER:
        raise UsageError(f"The name {name!r} is reserved.", hint="Pass another name with --name.")
    return name


def free_name(directory: Path, name: str) -> str:
    """`name`, or the first of NAME-1.ext, NAME-2.ext, … that the folder doesn't hold yet."""
    path = Path(name)
    stem, suffix = (path.stem, path.suffix) if path.stem else (name, "")
    candidate, number = name, 0
    while (directory / candidate).exists():
        number += 1
        candidate = f"{stem}-{number}{suffix}"
    return candidate


def entry(item: Item, kind: str, path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "item": item.ref,
        "kind": kind,
        "name": path.name,
        "path": str(path),
        "size": stat.st_size,
        "modified": format_timestamp(datetime.fromtimestamp(stat.st_mtime, UTC)),
    }


def plain_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(path for path in directory.iterdir() if path.is_file() and not path.name.startswith("."))


def list_files(ctx: Context, item_id: int | str, kind: str) -> list[dict[str, Any]]:
    item = get_item(ctx, item_id)
    return [entry(item, kind, path) for path in plain_files(folder(ctx, item.id, kind))]


def existing(ctx: Context, item: Item, kind: str, name: str) -> Path:
    name = file_name(name, kind)
    path = folder(ctx, item.id, kind) / name
    if not path.is_file():
        raise NotFound(f"No {kind} {name!r} on {item.ref}.", hint=f"Run `tasker {kind} list {item.ref}` to see them.")
    return path


def file_path(ctx: Context, item_id: int | str, kind: str, name: str) -> Path:
    return existing(ctx, get_item(ctx, item_id), kind, name)


def _place(
    ctx: Context,
    item: Item,
    kind: str,
    name: str,
    write: Callable[[Path], None],
    data: dict[str, Any],
    *,
    force: bool = False,
    after: Callable[[], None] | None = None,
) -> Path:
    """Write a file under a free name (or `name` replaced, with `force`) and record `<kind> added` with `data`.

    `write` fills a hidden partial file; the event and the rename happen in one transaction, and `after` runs in it
    once the file is in place (a move removes its source there).
    """
    directory = folder(ctx, item.id, kind)
    replaced = force and (directory / name).exists()
    if not force:
        name = free_name(directory, name)
    target = directory / name
    directory.mkdir(parents=True, exist_ok=True)
    partial = directory / f".{name}.partial"
    try:
        write(partial)
        details = {"name": name, **data}
        if replaced:
            details["replaced"] = True
        with ctx.write() as conn:
            _event(conn, ctx, item.id, f"{kind} added", details)
            os.replace(partial, target)
            if after is not None:
                after()
    finally:
        partial.unlink(missing_ok=True)
    return target


def add_copy(
    ctx: Context, item_id: int | str, kind: str, source: Path, *, name: str | None = None, force: bool = False
) -> dict[str, Any]:
    """Copy a file to the item; a taken name gets the first free number unless `force` replaces it."""
    item = get_item(ctx, item_id)
    name = file_name(source.name if name is None else name, kind)
    target = folder(ctx, item.id, kind) / name
    if force and target.exists() and source.samefile(target):
        raise UsageError(f"{source} is already the {kind} {name!r} of {item.ref}.")
    path = _place(ctx, item, kind, name, lambda partial: shutil.copy2(source, partial), {}, force=force)
    return entry(item, kind, path)


def add_by_moving(ctx: Context, item_id: int | str, kind: str, source: Path, data: dict[str, Any]) -> dict[str, Any]:
    """Move a file to the item under a free name; the source goes only once the event is recorded."""
    item = get_item(ctx, item_id)
    name = file_name(source.name, kind)
    path = _place(ctx, item, kind, name, lambda partial: shutil.copy2(source, partial), data, after=source.unlink)
    return entry(item, kind, path)


def create(ctx: Context, item_id: int | str, kind: str, name: str, text: str) -> dict[str, Any]:
    """Write a new file with `text`; an existing file of that name is an error."""
    item = get_item(ctx, item_id)
    name = file_name(name, kind)
    if (folder(ctx, item.id, kind) / name).exists():
        raise UsageError(f"{item.ref} already has a {kind} {name!r}.")
    path = _place(ctx, item, kind, name, lambda partial: partial.write_text(text, encoding="utf-8"), {})
    return entry(item, kind, path)


def remove(ctx: Context, item_id: int | str, kind: str, name: str) -> dict[str, Any]:
    item = get_item(ctx, item_id)
    path = existing(ctx, item, kind, name)
    found = entry(item, kind, path)
    with ctx.write() as conn:
        _event(conn, ctx, item.id, f"{kind} removed", {"name": path.name})
        path.unlink()
    return found


def move(ctx: Context, item_id: int | str, kind: str, name: str, to_item_id: int | str) -> dict[str, Any]:
    """Move a file to another item; a taken name there gets the first free number. Both items record the move."""
    item = get_item(ctx, item_id)
    target_item = get_item(ctx, to_item_id)
    if target_item.id == item.id:
        raise UsageError(f"The {kind} is already on {item.ref}.")
    source = existing(ctx, item, kind, name)
    directory = folder(ctx, target_item.id, kind)
    new_name = free_name(directory, source.name)
    target = directory / new_name
    directory.mkdir(parents=True, exist_ok=True)
    with ctx.write() as conn:
        _event(conn, ctx, item.id, f"{kind} moved", {"name": source.name, "to": target_item.ref, "as": new_name})
        _event(conn, ctx, target_item.id, f"{kind} moved", {"name": new_name, "from": item.ref, "was": source.name})
        shutil.move(source, target)
    return entry(target_item, kind, target)


def delete_all(ctx: Context, item_id: int | str, kind: str, reason: str) -> list[str]:
    """Delete every file of a kind and record `<kind>s deleted` with their names; returns the names."""
    item = get_item(ctx, item_id)
    paths = plain_files(folder(ctx, item.id, kind))
    if not paths:
        return []
    names = [path.name for path in paths]
    with ctx.write() as conn:
        _event(conn, ctx, item.id, f"{kind}s deleted", {"names": ", ".join(names), "reason": reason})
        for path in paths:
            path.unlink()
    return names


def count(ctx: Context, item_ids: list[int]) -> int:
    return sum(len(plain_files(folder(ctx, item_id, kind))) for item_id in item_ids for kind in KINDS)


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{size} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    raise AssertionError("unreachable")
