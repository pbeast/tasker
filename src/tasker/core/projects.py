import difflib
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from tasker.core import files, git, remotes
from tasker.core.context import Context
from tasker.core.errors import Ambiguous, NotFound, UsageError
from tasker.core.models import PROJECT_STATUSES, Project, Repository

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
PATH_REFRESH = timedelta(days=1)

_COUNTS_SQL = """
    (SELECT count(*) FROM items i WHERE i.project_id = p.id AND i.kind = 'task' AND i.status = 'current') AS current,
    (SELECT count(*) FROM items i WHERE i.project_id = p.id AND i.kind = 'task' AND i.status = 'backlog') AS backlog,
    (SELECT count(*) FROM items i WHERE i.project_id = p.id AND i.kind = 'idea' AND i.status = 'open') AS ideas
"""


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


def validate_slug(slug: str) -> None:
    if not SLUG.match(slug):
        raise UsageError(
            f"Invalid project slug {slug!r}.",
            hint="Use up to 40 lowercase letters, digits, and dashes, starting with a letter or digit.",
        )


def _require_new_slug(ctx: Context, slug: str) -> None:
    validate_slug(slug)
    if ctx.conn.execute("SELECT 1 FROM projects WHERE slug = ?", (slug,)).fetchone():
        raise UsageError(f"Project {slug!r} already exists.")


def create_project(
    ctx: Context, slug: str, name: str | None = None, description: str = "", created_from_item: int | None = None
) -> Project:
    now = ctx.now()
    with ctx.write() as conn:
        _require_new_slug(ctx, slug)
        project_id = conn.execute(
            "INSERT INTO projects (slug, name, description, created_from_item, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (slug, name or slug, description, created_from_item, now, now),
        ).lastrowid
        plans = files.project_plans_dir(ctx.data_root, slug)
        files.executed_dir(plans).mkdir(parents=True, exist_ok=True)
    return get_project_by_id(ctx, project_id)


def ensure_context_file(ctx: Context, project: Project) -> Path:
    path = files.context_path(ctx.data_root, project.slug)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {project.name}\n\n", encoding="utf-8")
    return path


def _pop_counts(data: dict[str, Any]) -> dict[str, int]:
    return {key: data.pop(key) for key in ("current", "backlog", "ideas")}


def list_projects(ctx: Context, include_archived: bool = False) -> list[dict]:
    rows = ctx.conn.execute(
        f"SELECT p.*, {_COUNTS_SQL} FROM projects p WHERE ? OR p.status <> 'archived' ORDER BY p.slug",
        (include_archived,),
    ).fetchall()
    result = []
    for row in rows:
        data = dict(row)
        counts = _pop_counts(data)
        result.append(Project(**data).to_dict() | {"counts": counts})
    return result


def edit_project(ctx: Context, slug: str, name: str | None = None, description: str | None = None) -> Project:
    project = get_project(ctx, slug)
    if name is None and description is None:
        raise UsageError("Nothing to change.", hint="Pass --name or --description.")
    if name is not None and not name.strip():
        raise UsageError("Project name cannot be empty.")
    with ctx.write() as conn:
        conn.execute(
            "UPDATE projects SET name = coalesce(?, name), description = coalesce(?, description), updated_at = ? "
            "WHERE id = ?",
            (name, description, ctx.now(), project.id),
        )
    return get_project_by_id(ctx, project.id)


def set_project_status(ctx: Context, slug: str, status: str) -> Project:
    if status not in PROJECT_STATUSES:
        raise UsageError(f"Invalid project status {status!r}.", hint=f"Use one of: {', '.join(PROJECT_STATUSES)}.")
    project = get_project(ctx, slug)
    if project.status != status:
        with ctx.write() as conn:
            conn.execute("UPDATE projects SET status = ?, updated_at = ? WHERE id = ?", (status, ctx.now(), project.id))
    return get_project_by_id(ctx, project.id)


def rename_project(ctx: Context, slug: str, new_slug: str) -> Project:
    project = get_project(ctx, slug)
    if new_slug == slug:
        return project
    source = files.project_dir(ctx.data_root, slug)
    target = files.project_dir(ctx.data_root, new_slug)
    with ctx.write() as conn:
        _require_new_slug(ctx, new_slug)
        if target.exists():
            raise UsageError(f"Folder {target} already exists.", hint="Move or remove it first.")
        conn.execute("UPDATE projects SET slug = ?, updated_at = ? WHERE id = ?", (new_slug, ctx.now(), project.id))
        if source.exists():
            source.rename(target)
    return get_project_by_id(ctx, project.id)


def canonical_remotes(urls: dict[str, str]) -> list[tuple[str, str]]:
    """Normalized (name, remote) pairs in the given order, skipping URLs that are not remotes (local paths)."""
    result = []
    for name, url in urls.items():
        try:
            result.append((name, remotes.normalize(url)))
        except UsageError:
            continue
    return result


def _repositories(ctx: Context, where: str, params: tuple) -> list[Repository]:
    return [Repository.from_row(r) for r in ctx.conn.execute(f"SELECT * FROM repositories WHERE {where}", params)]


def _get_repository(ctx: Context, repository_id: int) -> Repository:
    return _repositories(ctx, "id = ?", (repository_id,))[0]


def _find_by_remote(ctx: Context, remote: str) -> Repository | None:
    found = _repositories(
        ctx,
        "canonical_remote = ? OR id IN (SELECT repository_id FROM repo_aliases WHERE remote = ?)",
        (remote, remote),
    )
    return found[0] if found else None


def match_path(ctx: Context, path: Path) -> tuple[Repository, str] | None:
    """The repository whose known path is `path` or its nearest parent, with the matched path."""
    path = Path(path).resolve()
    keys = [str(candidate) for candidate in (path, *path.parents)]
    marks = ", ".join("?" for _ in keys)
    rows = ctx.conn.execute(f"SELECT path, repository_id FROM repo_paths WHERE path IN ({marks})", keys).fetchall()
    if not rows:
        return None
    best = max(rows, key=lambda row: len(row["path"]))
    return _get_repository(ctx, best["repository_id"]), best["path"]


def _repository_candidates(ctx: Context, repos: list[Repository]) -> list[dict]:
    return [
        {
            "project": get_project_by_id(ctx, repo.project_id).slug,
            "repository": repo.label,
            "remote": repo.canonical_remote,
        }
        for repo in repos
    ]


def find_repository(
    ctx: Context, *, remote: str | None = None, root_commit: str | None = None, path: Path | None = None
) -> Repository | None:
    """Look up by canonical remote or alias (`host/owner/repo`), then root commit, then known path."""
    if remote:
        found = _find_by_remote(ctx, remote)
        if found:
            return found
    if root_commit:
        found_by_root = _repositories(ctx, "root_commit = ? ORDER BY id", (root_commit,))
        if len(found_by_root) > 1:
            raise Ambiguous(
                f"Root commit {root_commit[:12]} matches several repositories.",
                candidates=_repository_candidates(ctx, found_by_root),
            )
        if found_by_root:
            return found_by_root[0]
    if path is not None:
        matched = match_path(ctx, path)
        if matched:
            return matched[0]
    return None


def _parse_timestamp(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def record_path(ctx: Context, repository_id: int, path: Path) -> None:
    key = str(Path(path).resolve())
    row = ctx.conn.execute("SELECT repository_id, last_seen FROM repo_paths WHERE path = ?", (key,)).fetchone()
    if (
        row is not None
        and row["repository_id"] == repository_id
        and ctx.clock() - _parse_timestamp(row["last_seen"]) < PATH_REFRESH
    ):
        return
    with ctx.write() as conn:
        conn.execute(
            "INSERT INTO repo_paths (path, repository_id, last_seen) VALUES (?, ?, ?) "
            "ON CONFLICT (path) DO UPDATE SET repository_id = excluded.repository_id, last_seen = excluded.last_seen",
            (key, repository_id, ctx.now()),
        )


def _unique_label(ctx: Context, project_id: int, base: str) -> str:
    taken = {
        r["label"].lower()
        for r in ctx.conn.execute("SELECT label FROM repositories WHERE project_id = ?", (project_id,))
    }
    label = base
    suffix = 2
    while label.lower() in taken:
        label = f"{base}-{suffix}"
        suffix += 1
    return label


def _check_label(ctx: Context, project_id: int, label: str) -> str:
    label = label.strip()
    if not label:
        raise UsageError("Repository label cannot be empty.")
    if ctx.conn.execute(
        "SELECT 1 FROM repositories WHERE project_id = ? AND lower(label) = lower(?)", (project_id, label)
    ).fetchone():
        raise UsageError(f"Label {label!r} is already used by another repository of this project.")
    return label


def _ensure_same_project(ctx: Context, project: Project, repo: Repository) -> None:
    if repo.project_id != project.id:
        owner = get_project_by_id(ctx, repo.project_id)
        raise UsageError(
            f"Repository {repo.canonical_remote or repo.label} belongs to project {owner.slug!r}.",
            hint=f"Detach it there first: `tasker project detach {repo.label} -p {owner.slug}`.",
        )


def _same_root_in_project(ctx: Context, project: Project, root: str, *, remote_less_only: bool) -> Repository | None:
    found = _repositories(
        ctx,
        "project_id = ? AND root_commit = ? ORDER BY canonical_remote IS NOT NULL, id",
        (project.id, root),
    )
    if remote_less_only:
        found = [repo for repo in found if repo.canonical_remote is None]
    if not found:
        return None
    if len(found) == 1 or found[0].canonical_remote is None:
        return found[0]
    raise Ambiguous(
        f"Root commit {root[:12]} matches several repositories of {project.slug!r}.",
        hint="Attach by URL or add a remote to this clone.",
        candidates=_repository_candidates(ctx, found),
    )


def attach_repository(
    ctx: Context, project: Project, *, path: Path | None = None, url: str | None = None, label: str | None = None
) -> Repository:
    if (path is None) == (url is None):
        raise UsageError("Pass either a path or a URL.")
    top = root = None
    if url is not None:
        canonical: str | None = remotes.normalize(url)
    else:
        top = git.toplevel(Path(path))
        if top is None:
            raise UsageError(f"{path} is not inside a git repository.")
        found = canonical_remotes(git.remotes(top))
        canonical = found[0][1] if found else None
        root = git.root_commit(top)
        if canonical is None and root is None:
            raise UsageError(
                f"{top} has no remote and no commits, so it cannot be identified.",
                hint="Add a remote or make the first commit, then attach again.",
            )

    with ctx.write() as conn:
        existing = _find_by_remote(ctx, canonical) if canonical else None
        if existing is None and root is not None:
            existing = _same_root_in_project(ctx, project, root, remote_less_only=canonical is not None)
            if existing is not None and canonical is not None:
                conn.execute("UPDATE repositories SET canonical_remote = ? WHERE id = ?", (canonical, existing.id))
        if existing is not None:
            _ensure_same_project(ctx, project, existing)
            repository_id = existing.id
        else:
            if label is None:
                label = _unique_label(ctx, project.id, remotes.repo_name(canonical) if canonical else top.name)
            else:
                label = _check_label(ctx, project.id, label)
            repository_id = conn.execute(
                "INSERT INTO repositories (project_id, canonical_remote, root_commit, label, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (project.id, canonical, root, label, ctx.now()),
            ).lastrowid
        if top is not None:
            record_path(ctx, repository_id, top)
    return _get_repository(ctx, repository_id)


def detach_repository(ctx: Context, project: Project, ref: str) -> Repository:
    repo = find_project_repository(ctx, project.id, ref)
    with ctx.write() as conn:
        conn.execute("UPDATE items SET repository_id = NULL WHERE repository_id = ?", (repo.id,))
        conn.execute("DELETE FROM repositories WHERE id = ?", (repo.id,))
    return repo


def add_alias(ctx: Context, project: Project, ref: str, remote: str) -> Repository:
    repo = find_project_repository(ctx, project.id, ref)
    alias = remotes.normalize(remote)
    with ctx.write() as conn:
        existing = _find_by_remote(ctx, alias)
        if existing is not None and existing.id != repo.id:
            owner = get_project_by_id(ctx, existing.project_id)
            raise UsageError(f"Remote {alias} already belongs to repository {existing.label!r} of {owner.slug!r}.")
        if existing is None:
            conn.execute("INSERT INTO repo_aliases (remote, repository_id) VALUES (?, ?)", (alias, repo.id))
    return repo


def repository_details(ctx: Context, repo: Repository) -> dict:
    aliases = [
        r["remote"]
        for r in ctx.conn.execute("SELECT remote FROM repo_aliases WHERE repository_id = ? ORDER BY remote", (repo.id,))
    ]
    paths = [
        r["path"]
        for r in ctx.conn.execute("SELECT path FROM repo_paths WHERE repository_id = ? ORDER BY path", (repo.id,))
    ]
    return repo.to_dict() | {"aliases": aliases, "paths": paths}


def project_details(ctx: Context, project: Project) -> dict:
    repos = _repositories(ctx, "project_id = ? ORDER BY label", (project.id,))
    workspaces = [
        r["path"]
        for r in ctx.conn.execute("SELECT path FROM workspaces WHERE project_id = ? ORDER BY path", (project.id,))
    ]
    counts = ctx.conn.execute(f"SELECT {_COUNTS_SQL} FROM projects p WHERE p.id = ?", (project.id,)).fetchone()
    return {
        "project": project.to_dict(),
        "repositories": [repository_details(ctx, repo) for repo in repos],
        "workspaces": workspaces,
        "counts": _pop_counts(dict(counts)),
    }
