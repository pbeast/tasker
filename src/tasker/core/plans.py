"""Plans: Markdown files in an item's `plans/` folder (see `tasker.core.item_files`).

Each project also has an inbox, `projects/<slug>/plans/`, which clones see as `docs/plans/`: agents write plans
there, and `link_plan` moves them to their item.
"""

import re
import unicodedata
from pathlib import Path
from typing import Any

from tasker.core import files, item_files
from tasker.core.context import Context
from tasker.core.errors import NotFound, UsageError
from tasker.core.items import get_item
from tasker.core.models import Item
from tasker.core.projects import get_project_by_id
from tasker.core.resolve import require_project

KIND = "plan"
SLUG_LIMIT = 60


def slugify(title: str) -> str:
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return slug[:SLUG_LIMIT].rstrip("-")


def plans_dir(ctx: Context, item_id: int) -> Path:
    return item_files.folder(ctx, item_id, KIND)


def inbox_dir(ctx: Context, slug: str) -> Path:
    return files.project_plans_dir(ctx.data_root, slug)


def new_plan(ctx: Context, item_id: int | str, title: str) -> dict[str, Any]:
    item = get_item(ctx, item_id)
    title = title.strip()
    if not title:
        raise UsageError("Title must not be empty.")
    name = f"{ctx.clock().strftime('%Y-%m-%d')}-{slugify(title) or 'plan'}.md"
    return item_files.create(ctx, item.id, KIND, name, f"# {title}\n\nItem: {item.ref}\n")


def _inbox_file(ctx: Context, item: Item, file: str) -> Path:
    if item.project_id is None:
        raise UsageError(
            f"{item.ref} is a global idea; global ideas have no plans inbox.",
            hint=f"Create the plan with `tasker plan new <title> --item {item.ref}`.",
        )
    inbox = inbox_dir(ctx, get_project_by_id(ctx, item.project_id).slug)
    given = Path(file.strip()).expanduser()
    if given.name in ("", ".", ".."):
        raise UsageError(f"Invalid plan file {file!r}.")
    candidates = [inbox / given.name]
    if len(given.parts) > 1:
        resolved = (ctx.cwd / given).resolve()
        if resolved.parent == inbox.resolve():
            candidates = [resolved]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise NotFound(
        f"No plan {given.name!r} in the plans inbox of {item.ref}'s project.",
        hint=f"The inbox is {inbox} (docs/plans in a linked clone); `tasker plan list` lists it.",
    )


def link_plan(ctx: Context, item_id: int | str, file: str) -> dict[str, Any]:
    """Move a plan from the project's inbox to the item; a taken name gets a number (NAME-1.md)."""
    item = get_item(ctx, item_id)
    source = _inbox_file(ctx, item, file)
    return item_files.add_by_moving(ctx, item.id, KIND, source, {"source": "inbox"})


def list_plans(ctx: Context, item_id: int | str) -> list[dict[str, Any]]:
    return item_files.list_files(ctx, item_id, KIND)


def plan_path(ctx: Context, item_id: int | str, name: str) -> Path:
    return item_files.file_path(ctx, item_id, KIND, Path(name.strip()).name)


def remove_plan(ctx: Context, item_id: int | str, name: str) -> dict[str, Any]:
    return item_files.remove(ctx, item_id, KIND, name)


def move_plan(ctx: Context, item_id: int | str, name: str, to_item_id: int | str) -> dict[str, Any]:
    return item_files.move(ctx, item_id, KIND, name, to_item_id)


def inbox_names(ctx: Context, slug: str) -> list[str]:
    return [path.name for path in item_files.plain_files(inbox_dir(ctx, slug))]


def list_inbox(ctx: Context, project: str | None = None) -> dict[str, Any]:
    slug = require_project(ctx, project).slug
    inbox = inbox_dir(ctx, slug)
    entries = [{"name": path.name, "path": str(path)} for path in item_files.plain_files(inbox)]
    return {"project": slug, "inbox": str(inbox), "files": entries}
