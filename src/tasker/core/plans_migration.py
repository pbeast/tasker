"""The one-time move of plans into item folders (data root format 2).

Before format 2, plans lived in `projects/<slug>/plans/` (and `executed/`) or `ideas/T-<id>/plans/`, owned through
`plan` links. `migrate` runs on the first connection that finds an older data root or leftover plan links:

- a linked plan moves to `items/T-<id>/plans/` of every item that links it (each gets its own copy);
- files left in a global idea's folder move to that idea;
- files no item links, in a project's `plans/` or `plans/executed/`, move to a new "Handle dangling plans" task;
- links to missing files are dropped, and so are all other plan links.

It takes a database snapshot first and is safe to run again: a file already in place is not copied twice.
"""

import filecmp
import re
import shutil
import tomllib
from pathlib import Path

from tasker.core import backup, files, item_files
from tasker.core.context import Context
from tasker.core.items import _event, create_item
from tasker.core.models import Item

FORMAT = files.FORMAT_VERSION
DANGLING_TITLE = "Handle dangling plans"
DANGLING_BODY = (
    "Plans that no item linked when tasker moved plans into item folders. Move each to the item it belongs to "
    "(`tasker plan move <this task> <name> <item>`, or `m` in the TUI's files panel) or delete it, then mark this "
    "task done."
)


def data_root_format(root: Path) -> int:
    try:
        data = tomllib.loads(files.marker_path(root).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return FORMAT
    return int(data.get("format", 0))


def _set_format(root: Path) -> None:
    marker = files.marker_path(root)
    text = marker.read_text(encoding="utf-8")
    if re.search(r"^format\s*=", text, re.MULTILINE):
        text = re.sub(r"^format\s*=.*$", f"format = {FORMAT}", text, count=1, flags=re.MULTILINE)
    else:
        text = f"format = {FORMAT}\n{text}"
    marker.write_text(text, encoding="utf-8")


MISMATCH = (
    "The data folder is older than the database (was one restored without the other?), so its plans were not "
    "migrated. Restore both from the same time: the database with `tasker restore`, or the data folder to match it."
)


def database_format(ctx: Context) -> int:
    """The data format the database was migrated to; databases migrated before it was recorded have migration events."""
    row = ctx.conn.execute("SELECT value FROM meta WHERE key = 'data_format'").fetchone()
    if row is not None:
        return int(row["value"])
    migrated = ctx.conn.execute(
        "SELECT 1 FROM events WHERE action = 'plan added' AND json_extract(data, '$.source') = 'migration' LIMIT 1"
    ).fetchone()
    return FORMAT if migrated is not None else 1


def mismatched(ctx: Context) -> bool:
    """The data folder is at an older format than a database that was already migrated: moving would misfile plans."""
    return data_root_format(ctx.data_root) < database_format(ctx)


def _has_plan_links(ctx: Context) -> bool:
    return ctx.conn.execute("SELECT 1 FROM links WHERE kind = 'plan' LIMIT 1").fetchone() is not None


def needed(ctx: Context) -> bool:
    return data_root_format(ctx.data_root) < FORMAT or _has_plan_links(ctx)


def _legacy_home(ctx: Context, item: Item) -> Path:
    """Where an item's plans lived: its project's folder, a promoted idea's project, or a global idea's own."""
    root = ctx.data_root
    if item.kind == "idea" and item.status == "promoted":
        row = ctx.conn.execute("SELECT slug FROM projects WHERE created_from_item = ?", (item.id,)).fetchone()
        if row is not None:
            return files.project_plans_dir(root, row["slug"])
    if item.project_id is None:
        return files.idea_plans_dir(root, item.id)
    row = ctx.conn.execute("SELECT slug FROM projects WHERE id = ?", (item.project_id,)).fetchone()
    return files.project_plans_dir(root, row["slug"])


def _locate(home: Path, name: str) -> Path | None:
    for path in (home / name, files.executed_dir(home) / name):
        if path.is_file():
            return path
    return None


def _copy_in(ctx: Context, item_id: int, source: Path) -> str | None:
    """Copy `source` into the item's plans; None when the same file is already there."""
    folder = item_files.folder(ctx, item_id, "plan")
    same = folder / source.name
    if same.is_file() and filecmp.cmp(source, same, shallow=False):
        return None
    folder.mkdir(parents=True, exist_ok=True)
    name = item_files.free_name(folder, source.name)
    shutil.copy2(source, folder / name)
    return name


def _items(ctx: Context, sql: str, params: tuple = ()) -> list[Item]:
    return [Item.from_row(row) for row in ctx.conn.execute(sql, params)]


def migrate(ctx: Context) -> list[str]:
    """Move plans into item folders; returns lines that say what happened (empty when there was nothing to do)."""
    if mismatched(ctx):
        return [MISMATCH]
    root = ctx.data_root
    sweep = data_root_format(root) < FORMAT
    report: list[str] = []
    added: list[tuple[int, str]] = []
    missing: list[str] = []
    snapshot = backup.snapshot(ctx)

    links = ctx.conn.execute("SELECT item_id, ref FROM links WHERE kind = 'plan' ORDER BY id").fetchall()
    owners: dict[Path, list[int]] = {}
    for row in links:
        item = Item.from_row(ctx.conn.execute("SELECT * FROM items WHERE id = ?", (row["item_id"],)).fetchone())
        source = _locate(_legacy_home(ctx, item), row["ref"])
        if source is None:
            if not (item_files.folder(ctx, item.id, "plan") / row["ref"]).is_file():
                missing.append(f"{item.ref} {row['ref']}")
            continue
        owners.setdefault(source, []).append(item.id)
    for source, item_ids in owners.items():
        for item_id in item_ids:
            name = _copy_in(ctx, item_id, source)
            if name is not None:
                added.append((item_id, name))
        source.unlink()
        if len(item_ids) > 1:
            report.append(f"Copied {source.name} to each item that linked it: " + ", ".join(f"T-{i}" for i in item_ids))

    if sweep:
        added += _sweep_ideas(ctx, report)
        added += _sweep_projects(ctx, report)

    with ctx.write() as conn:
        for item_id, name in added:
            _event(conn, ctx, item_id, "plan added", {"name": name, "source": "migration"})
        conn.execute("DELETE FROM links WHERE kind = 'plan'")
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('data_format', ?)", (str(FORMAT),))
    if sweep:
        _set_format(root)

    moved = len(added)
    if moved or missing or report:
        report.insert(0, f"Moved {moved} plan(s) into item folders (items/T-<id>/plans/).")
        if missing:
            report.append("Dropped links to missing plans: " + ", ".join(missing))
        if snapshot is not None:
            report.append(f"Database snapshot taken first: {snapshot}")
    return report


def _sweep_ideas(ctx: Context, report: list[str]) -> list[tuple[int, str]]:
    added = []
    ideas = files.ideas_dir(ctx.data_root)
    if not ideas.is_dir():
        return added
    known = {item.id for item in _items(ctx, "SELECT * FROM items")}
    for folder in sorted(ideas.iterdir()):
        match = re.fullmatch(r"T-(\d+)", folder.name)
        if not folder.is_dir() or match is None:
            continue
        item_id = int(match.group(1))
        plans = files.idea_plans_dir(ctx.data_root, item_id)
        leftovers = item_files.plain_files(plans) + item_files.plain_files(files.executed_dir(plans))
        if item_id not in known:
            if leftovers:
                report.append(f"{folder} belongs to no item; it was left in place.")
            continue
        for source in leftovers:
            name = _copy_in(ctx, item_id, source)
            if name is not None:
                added.append((item_id, name))
            source.unlink()
        _remove_empty(folder)
    return added


def _sweep_projects(ctx: Context, report: list[str]) -> list[tuple[int, str]]:
    added = []
    for row in ctx.conn.execute("SELECT id, slug FROM projects ORDER BY slug").fetchall():
        inbox = files.project_plans_dir(ctx.data_root, row["slug"])
        executed = files.executed_dir(inbox)
        leftovers = item_files.plain_files(inbox) + item_files.plain_files(executed)
        if leftovers:
            task = create_item(
                ctx, "task", DANGLING_TITLE, project_id=row["id"], body=DANGLING_BODY, type="chore", priority="Low"
            )
            for source in leftovers:
                name = _copy_in(ctx, task.id, source)
                if name is not None:
                    added.append((task.id, name))
                source.unlink()
            names = ", ".join(source.name for source in leftovers)
            report.append(f"Created {task.ref} {DANGLING_TITLE!r} in {row['slug']} for plans no item linked: {names}")
        _remove_empty(executed)
    return added


def _remove_empty(folder: Path) -> None:
    """Remove a folder that holds nothing but empty folders and system files (.DS_Store)."""
    if not folder.is_dir():
        return
    if any(path.is_file() and not path.name.startswith(".") for path in folder.rglob("*")):
        return
    shutil.rmtree(folder, ignore_errors=True)
