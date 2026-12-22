import shutil

from tasker.core import backup, files, item_files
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
        " (SELECT count(*) FROM repositories WHERE project_id = :id) AS repositories,"
        " (SELECT count(*) FROM memories WHERE project_id = :id) AS memories",
        {"id": project.id},
    ).fetchone()
    inbox = files.project_plans_dir(ctx.data_root, project.slug)
    item_ids = [row["id"] for row in ctx.conn.execute(_PROJECT_ITEMS, (project.id,))]

    def files_of(kind: str) -> int:
        return sum(len(item_files.plain_files(item_files.folder(ctx, i, kind))) for i in item_ids)

    plans = len(item_files.plain_files(inbox)) + files_of("plan")
    return {
        "tasks": counts["tasks"],
        "ideas": counts["ideas"],
        "plans": plans,
        "attachments": files_of("attachment"),
        "repositories": counts["repositories"],
        "memories": counts["memories"],
        "clones": [str(path) for path in project_paths(ctx, project)],
    }


def summary_markdown(summary: dict) -> str:
    lines = [
        f"- {summary['tasks']} task(s) and {summary['ideas']} idea(s), with their history and links",
        f"- {summary['plans']} plan file(s) and context.md",
        f"- {summary['attachments']} attachment(s) of its items",
        f"- {summary['repositories']} repository(ies)",
        f"- {summary['memories']} memory(ies)",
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
        conn.execute("DELETE FROM memories WHERE project_id = ?", (project.id,))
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
