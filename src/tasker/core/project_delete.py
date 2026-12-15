import shutil

from tasker.core import backup, files
from tasker.core.attachments import count_attachments
from tasker.core.context import Context
from tasker.core.errors import TaskerError
from tasker.core.links import project_paths, unlink_clone
from tasker.core.models import Project
from tasker.core.projects import get_project

_PROJECT_ITEMS = "SELECT id FROM items WHERE project_id = ?"


def deletion_summary(ctx: Context, project: Project) -> dict:
    counts = ctx.conn.execute(
        "SELECT"
        " (SELECT count(*) FROM items WHERE project_id = :id AND kind = 'task') AS tasks,"
        " (SELECT count(*) FROM items WHERE project_id = :id AND kind = 'idea') AS ideas,"
        " (SELECT count(*) FROM repositories WHERE project_id = :id) AS repositories",
        {"id": project.id},
    ).fetchone()
    plans_dir = files.project_plans_dir(ctx.data_root, project.slug)
    plans = sum(1 for _ in plans_dir.rglob("*.md")) if plans_dir.is_dir() else 0
    item_ids = [row["id"] for row in ctx.conn.execute(_PROJECT_ITEMS, (project.id,))]
    return {
        "tasks": counts["tasks"],
        "ideas": counts["ideas"],
        "plans": plans,
        "attachments": count_attachments(ctx, item_ids),
        "repositories": counts["repositories"],
        "clones": [str(path) for path in project_paths(ctx, project)],
    }


def summary_markdown(summary: dict) -> str:
    lines = [
        f"- {summary['tasks']} task(s) and {summary['ideas']} idea(s), with their history and links",
        f"- {summary['plans']} plan file(s) and context.md",
        f"- {summary['attachments']} attachment(s) of its items",
        f"- {summary['repositories']} repository(ies)",
    ]
    lines += [f"- tasker links in {clone}" for clone in summary["clones"]]
    lines.append("A database snapshot is taken first; plan files and attachments cannot be restored.")
    return "\n".join(lines)


def delete_project(ctx: Context, slug: str) -> dict:
    """Delete a project with its items, repositories, plans, attachments, context, and clone links.

    A database snapshot is taken first; if it fails, nothing changes. Files are removed after the commit, and
    failures there are returned as warnings.
    """
    project = get_project(ctx, slug)
    summary = deletion_summary(ctx, project)
    clones = project_paths(ctx, project)
    item_ids = [row["id"] for row in ctx.conn.execute(_PROJECT_ITEMS, (project.id,))]
    snapshot = backup.snapshot(ctx)
    with ctx.write() as conn:
        # The idea this project was promoted from keeps plan links to files in the project's folder.
        conn.execute(
            "DELETE FROM links WHERE kind = 'plan' AND item_id = (SELECT created_from_item FROM projects WHERE id = ?)",
            (project.id,),
        )
        conn.execute(f"DELETE FROM links WHERE target_item_id IN ({_PROJECT_ITEMS})", (project.id,))
        conn.execute(
            f"UPDATE projects SET created_from_item = NULL WHERE created_from_item IN ({_PROJECT_ITEMS})", (project.id,)
        )
        conn.execute("DELETE FROM items WHERE project_id = ?", (project.id,))
        conn.execute("DELETE FROM repositories WHERE project_id = ?", (project.id,))
        conn.execute("DELETE FROM projects WHERE id = ?", (project.id,))

    unlinked, warnings = [], []
    for clone in clones:
        try:
            removed = unlink_clone(ctx, project, clone)
        except (OSError, TaskerError) as error:
            warnings.append(f"{clone}: links were not removed: {error}")
            continue
        if removed:
            unlinked.append({"path": str(clone), "links": removed})
    folders = [files.project_dir(ctx.data_root, project.slug)]
    folders += [files.idea_dir(ctx.data_root, item_id) for item_id in item_ids]
    folders += [files.item_dir(ctx.data_root, item_id) for item_id in item_ids]
    for folder in folders:
        try:
            if folder.exists():
                shutil.rmtree(folder)
        except OSError as error:
            warnings.append(f"{folder} was not removed: {error}")
    return {
        "project": project.to_dict(),
        "summary": summary,
        "snapshot": str(snapshot) if snapshot else None,
        "unlinked": unlinked,
        "warnings": warnings,
    }
