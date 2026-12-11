import difflib

from tasker.core.context import Context
from tasker.core.errors import Ambiguous, NotFound
from tasker.core.models import Project, Repository


def get_project(ctx: Context, slug: str) -> Project:
    row = ctx.conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        slugs = [r["slug"] for r in ctx.conn.execute("SELECT slug FROM projects")]
        close = difflib.get_close_matches(slug, slugs, n=5)
        raise NotFound(
            f"No project {slug!r}.",
            hint="Run `tasker project list` to see projects.",
            candidates=[{"project": s} for s in close],
        )
    return Project.from_row(row)


def get_project_by_id(ctx: Context, project_id: int) -> Project:
    row = ctx.conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise NotFound(f"No project with id {project_id}.")
    return Project.from_row(row)


def find_project_repository(ctx: Context, project_id: int, ref: str) -> Repository:
    """Find a repository of a project by label, canonical remote (or its last segments), or numeric id."""
    rows = [
        Repository.from_row(r)
        for r in ctx.conn.execute("SELECT * FROM repositories WHERE project_id = ?", (project_id,))
    ]
    wanted = ref.strip().lower()
    matches = [
        repo
        for repo in rows
        if repo.label.lower() == wanted
        or str(repo.id) == wanted
        or (repo.canonical_remote and (repo.canonical_remote == wanted or repo.canonical_remote.endswith("/" + wanted)))
    ]
    if len(matches) == 1:
        return matches[0]
    candidates = [{"repository": repo.label, "remote": repo.canonical_remote} for repo in (matches or rows)]
    if not matches:
        raise NotFound(f"No repository {ref!r} in this project.", candidates=candidates)
    raise Ambiguous(f"Repository {ref!r} matches several repositories.", candidates=candidates)
