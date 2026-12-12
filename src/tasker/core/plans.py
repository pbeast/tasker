import re
import shutil
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tasker.core import files
from tasker.core.context import Context
from tasker.core.errors import Ambiguous, NotFound, UsageError
from tasker.core.items import _event, add_link, get_item, remove_link
from tasker.core.models import CLOSED_STATUSES, Item, Link
from tasker.core.projects import get_project_by_id
from tasker.core.resolve import require_project

RELOCATION_MODES = ("move", "copy")
SLUG_LIMIT = 60


def slugify(title: str) -> str:
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return slug[:SLUG_LIMIT].rstrip("-")


def plans_home(ctx: Context, item: Item) -> Path:
    """Plans folder of an item: its project's, the idea's own for global ideas, or the project it was promoted to."""
    if item.kind == "idea" and item.status == "promoted":
        row = ctx.conn.execute("SELECT slug FROM projects WHERE created_from_item = ?", (item.id,)).fetchone()
        if row is not None:
            return files.project_plans_dir(ctx.data_root, row["slug"])
    if item.project_id is None:
        return files.idea_plans_dir(ctx.data_root, item.id)
    return files.project_plans_dir(ctx.data_root, get_project_by_id(ctx, item.project_id).slug)


def _locate(home: Path, name: str) -> tuple[Path, str] | None:
    for path, state in ((home / name, "active"), (files.executed_dir(home) / name, "executed")):
        if path.is_file():
            return path, state
    return None


def locate_plan(ctx: Context, item: Item, name: str) -> tuple[Path, str] | None:
    return _locate(plans_home(ctx, item), name)


def plan_name(file: str) -> str:
    name = Path(file.strip()).name
    if not name or name in (".", ".."):
        raise UsageError(f"Invalid plan file {file!r}.")
    return name


def _plan_link(ctx: Context, item_id: int, name: str) -> Link | None:
    row = ctx.conn.execute(
        "SELECT * FROM links WHERE item_id = ? AND kind = 'plan' AND ref = ?", (item_id, name)
    ).fetchone()
    return Link.from_row(row) if row else None


def new_plan(ctx: Context, item_id: int | str, title: str) -> Path:
    item = get_item(ctx, item_id)
    title = title.strip()
    if not title:
        raise UsageError("Title must not be empty.")
    name = f"{ctx.clock().strftime('%Y-%m-%d')}-{slugify(title) or 'plan'}.md"
    home = plans_home(ctx, item)
    existing = _locate(home, name)
    if existing is not None:
        raise UsageError(f"Plan {existing[0]} already exists.", hint=f"Link it: `tasker plan link {item.ref} {name}`.")
    home.mkdir(parents=True, exist_ok=True)
    path = home / name
    with path.open("x", encoding="utf-8") as handle:
        handle.write(f"# {title}\n\nItem: {item.ref}\n")
    if _plan_link(ctx, item.id, name) is None:
        add_link(ctx, item.id, "plan", name)
    return path


def require_plan_file(ctx: Context, item: Item, name: str) -> None:
    home = plans_home(ctx, item)
    if _locate(home, name) is None:
        raise NotFound(
            f"No plan {name!r} in the plans folder of {item.ref}.",
            hint=f"Plans of {item.ref} live in {home} (or its executed/ folder).",
        )


def link_plan(ctx: Context, item_id: int | str, file: str) -> Link:
    return add_link(ctx, item_id, "plan", file)


def unlink_plan(ctx: Context, item_id: int | str, file: str) -> Link:
    return remove_link(ctx, item_id, "plan", file)


def _home(ctx: Context, item_id: int | str | None, project: str | None) -> Path:
    if item_id is not None and project is not None:
        raise UsageError("Use either an item or a project, not both.")
    if item_id is not None:
        return plans_home(ctx, get_item(ctx, item_id))
    return files.project_plans_dir(ctx.data_root, require_project(ctx, project).slug)


def plan_path(
    ctx: Context, file: str, *, item_id: int | str | None = None, project: str | None = None
) -> tuple[Path, str]:
    name = plan_name(file)
    home = _home(ctx, item_id, project)
    found = _locate(home, name)
    if found is None:
        raise NotFound(f"No plan {name!r} in {home}.", hint="Run `tasker plan list` to see plans.")
    return found


def done_plan(ctx: Context, file: str, *, item_id: int | str | None = None, project: str | None = None) -> Path:
    name = plan_name(file)
    home = _home(ctx, item_id, project)
    source = home / name
    target = files.executed_dir(home) / name
    if not source.is_file():
        hint = "It is already executed." if target.is_file() else "Run `tasker plan list` to see plans."
        raise NotFound(f"No active plan {name!r} in {home}.", hint=hint)
    if target.exists():
        raise UsageError(f"{target} already exists.", hint="Rename one of the files first.")
    target.parent.mkdir(parents=True, exist_ok=True)
    source.rename(target)
    return target


def _linked_names(ctx: Context, item: Item) -> list[str]:
    rows = ctx.conn.execute("SELECT ref FROM links WHERE item_id = ? AND kind = 'plan' ORDER BY id", (item.id,))
    return [row["ref"] for row in rows]


def _execute_plan(ctx: Context, item: Item, home: Path, name: str, report: dict[str, Any]) -> None:
    found = _locate(home, name)
    if found is None or found[1] != "active":
        return
    others = [
        other.ref
        for other in _links_in_home(ctx, home, [name]).get(name, [])
        if other.id != item.id and other.status not in CLOSED_STATUSES
    ]
    if others:
        report["kept"].append({"name": name, "items": others})
        return
    target = files.executed_dir(home) / name
    if target.exists():
        report["warnings"].append(f"{name} stays active: {target} already exists.")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    found[0].rename(target)
    report["executed"].append(name)


def execute_item_plans(ctx: Context, item: Item) -> dict[str, Any]:
    """Move the active plans linked to a closed item to executed/, except plans another open item still links."""
    report: dict[str, Any] = {"executed": [], "kept": [], "warnings": []}
    home = plans_home(ctx, item)
    for name in _linked_names(ctx, item):
        try:
            _execute_plan(ctx, item, home, name, report)
        except OSError as error:
            report["warnings"].append(f"{name} stays active: {error}")
    return report


def executed_plan_names(ctx: Context, item: Item) -> list[str]:
    home = plans_home(ctx, item)
    return [name for name in _linked_names(ctx, item) if (found := _locate(home, name)) and found[1] == "executed"]


def _plan_links(ctx: Context, names: list[str] | None = None) -> list[tuple[Item, str]]:
    sql = (
        "SELECT items.*, links.ref AS plan_ref FROM links JOIN items ON items.id = links.item_id"
        " WHERE links.kind = 'plan'"
    )
    params: list[Any] = []
    if names is not None:
        if not names:
            return []
        sql += f" AND links.ref IN ({', '.join('?' for _ in names)})"
        params.extend(names)
    rows = ctx.conn.execute(sql + " ORDER BY items.id, links.id", params).fetchall()
    result = []
    for row in rows:
        data = dict(row)
        ref = data.pop("plan_ref")
        result.append((Item(**data), ref))
    return result


def _links_in_home(ctx: Context, home: Path, names: list[str] | None = None) -> dict[str, list[Item]]:
    found: dict[str, list[Item]] = {}
    for item, name in _plan_links(ctx, names):
        if plans_home(ctx, item) == home:
            found.setdefault(name, []).append(item)
    return found


def _files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.is_file() and not path.name.startswith("."))


def active_plan_names(ctx: Context, slug: str) -> list[str]:
    return [path.name for path in _files(files.project_plans_dir(ctx.data_root, slug))]


def list_plans(ctx: Context, *, project: str | None = None, idea_id: int | str | None = None) -> dict[str, Any]:
    if project is not None and idea_id is not None:
        raise UsageError("Use either a project or an idea, not both.")
    if idea_id is not None:
        idea = get_item(ctx, idea_id)
        home = plans_home(ctx, idea)
        slug = None if home == files.idea_plans_dir(ctx.data_root, idea.id) else home.parent.name
        idea_ref = idea.ref if slug is None else None
    else:
        slug = require_project(ctx, project).slug
        home = files.project_plans_dir(ctx.data_root, slug)
        idea_ref = None
    linked = _links_in_home(ctx, home)

    def entries(folder: Path) -> list[dict[str, Any]]:
        result = []
        for path in _files(folder):
            refs = [item.ref for item in linked.get(path.name, [])]
            result.append({"name": path.name, "path": str(path), "items": refs, "unlinked": not refs})
        return result

    dangling = [
        {"item": item.ref, "name": name}
        for name, linking in sorted(linked.items())
        if _locate(home, name) is None
        for item in linking
    ]
    return {
        "project": slug,
        "idea": idea_ref,
        "home": str(home),
        "active": entries(home),
        "executed": entries(files.executed_dir(home)),
        "dangling": dangling,
    }


@dataclass
class _Step:
    name: str
    source: Path
    target: Path
    action: str
    others: list[Item] = field(default_factory=list)


@dataclass
class Relocation:
    """Plan files of an item that change folders; checked on creation, recorded in the database, then applied."""

    ctx: Context
    item: Item
    old_home: Path
    new_home: Path
    steps: list[_Step] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def record(self, conn: sqlite3.Connection) -> None:
        if not self.steps:
            return
        unlinked = []
        for step in self.steps:
            if step.action != "move":
                continue
            for other in step.others:
                conn.execute("DELETE FROM links WHERE item_id = ? AND kind = 'plan' AND ref = ?", (other.id, step.name))
                reason = f"plan moved with {self.item.ref} to {self.new_home}"
                _event(conn, self.ctx, other.id, "unlinked", {"kind": "plan", "ref": step.name, "reason": reason})
                unlinked.append({"item": other.ref, "name": step.name})
        data = {
            "from": str(self.old_home),
            "to": str(self.new_home),
            "moved": [step.name for step in self.steps if step.action == "move"],
            "copied": [step.name for step in self.steps if step.action == "copy"],
            "unlinked": unlinked,
        }
        _event(conn, self.ctx, self.item.id, "plans", data)

    def apply(self) -> dict[str, Any]:
        report: dict[str, Any] = {
            "from": str(self.old_home),
            "to": str(self.new_home),
            "moved": [],
            "copied": [],
            "unlinked": [],
            "missing": list(self.missing),
            "warnings": [],
        }
        for step in self.steps:
            try:
                step.target.parent.mkdir(parents=True, exist_ok=True)
                if step.action == "copy":
                    shutil.copy2(step.source, step.target)
                else:
                    shutil.move(step.source, step.target)
            except OSError as error:
                report["warnings"].append(f"Could not {step.action} {step.source} to {step.target}: {error}")
                continue
            report["copied" if step.action == "copy" else "moved"].append(step.name)
            if step.action == "move":
                report["unlinked"].extend({"item": other.ref, "name": step.name} for other in step.others)
        self._remove_idea_folder(report)
        return report

    def _remove_idea_folder(self, report: dict[str, Any]) -> None:
        if not _leaves_idea_home(self.ctx, self.item, self.old_home, self.new_home):
            return
        folder = files.idea_dir(self.ctx.data_root, self.item.id)
        if not folder.is_dir():
            return
        if any((path.is_file() or path.is_symlink()) and not path.name.startswith(".") for path in folder.rglob("*")):
            report["warnings"].append(f"{folder} still holds files; it was left in place.")
            return
        try:
            shutil.rmtree(folder)
        except OSError as error:
            report["warnings"].append(f"Could not remove {folder}: {error}")


def _leaves_idea_home(ctx: Context, item: Item, old_home: Path, new_home: Path) -> bool:
    return old_home == files.idea_plans_dir(ctx.data_root, item.id) and old_home != new_home


def prepare_relocation(ctx: Context, item: Item, old_home: Path, new_home: Path, mode: str | None = None) -> Relocation:
    if mode is not None and mode not in RELOCATION_MODES:
        raise UsageError(f"Invalid plans mode {mode!r}.", hint="Use move or copy.")
    relocation = Relocation(ctx, item, old_home, new_home)
    if old_home == new_home:
        return relocation
    names = [
        row["ref"]
        for row in ctx.conn.execute("SELECT ref FROM links WHERE item_id = ? AND kind = 'plan' ORDER BY id", (item.id,))
    ]
    sharing = _links_in_home(ctx, old_home, names)
    collisions = []
    shared = []
    for name in names:
        found = _locate(old_home, name)
        if found is None:
            relocation.missing.append(name)
            continue
        source, state = found
        target = (new_home if state == "active" else files.executed_dir(new_home)) / name
        if _locate(new_home, name) is not None:
            collisions.append(str(target.parent / name))
        others = [other for other in sharing.get(name, []) if other.id != item.id]
        if others:
            shared.append((name, others))
        action = "copy" if others and mode == "copy" else "move"
        relocation.steps.append(_Step(name, source, target, action, others))
    if _leaves_idea_home(ctx, item, old_home, new_home):
        # Everything in a global idea's own folder belongs to the idea, linked or not.
        taken = {step.source for step in relocation.steps}
        for folder, target_folder in (
            (old_home, new_home),
            (files.executed_dir(old_home), files.executed_dir(new_home)),
        ):
            for source in _files(folder):
                if source in taken:
                    continue
                if _locate(new_home, source.name) is not None:
                    collisions.append(str(target_folder / source.name))
                relocation.steps.append(_Step(source.name, source, target_folder / source.name, "move"))
    if collisions:
        raise UsageError(
            f"Cannot relocate plans of {item.ref}: files with the same name already exist: {', '.join(collisions)}.",
            hint="Rename or remove the files first.",
        )
    if shared and mode is None:
        raise Ambiguous(
            f"Plans of {item.ref} are also linked to other items: {', '.join(name for name, _ in shared)}.",
            hint="Re-run with --plans move (other items lose their links) or --plans copy (each keeps its own copy).",
            candidates=[
                {"plan": name, "also_linked_by": ", ".join(other.ref for other in others)} for name, others in shared
            ]
            + [
                {"option": "move", "effect": "move the files; other items' links to them are removed"},
                {"option": "copy", "effect": "copy the files; other items keep the originals"},
            ],
        )
    return relocation


def relocate_plans(ctx: Context, item: Item, old_home: Path, new_home: Path, mode: str | None = None) -> dict[str, Any]:
    relocation = prepare_relocation(ctx, item, old_home, new_home, mode)
    with ctx.write() as conn:
        relocation.record(conn)
    return relocation.apply()
