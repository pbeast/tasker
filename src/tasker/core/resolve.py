import difflib
from dataclasses import dataclass
from pathlib import Path

from tasker.core import git, remotes
from tasker.core.context import Context
from tasker.core.errors import Ambiguous, NotFound
from tasker.core.models import Project, Repository
from tasker.core.projects import (
    canonical_remotes,
    find_repository,
    get_project,
    get_project_by_id,
    match_path,
    record_path,
)

SUGGESTION_LIMIT = 5
SUGGESTION_CUTOFF = 0.6


@dataclass
class Resolution:
    project: Project | None
    rule: str
    repository: Repository | None = None
    detail: str = ""

    def to_dict(self) -> dict:
        return {
            "project": self.project.slug if self.project else None,
            "rule": self.rule,
            "repository": self.repository.label if self.repository else None,
            "detail": self.detail,
        }


def _workspace_project(ctx: Context, workspace: Path) -> tuple[Project, str] | None:
    key = str((ctx.cwd / Path(workspace).expanduser()).resolve())
    row = ctx.conn.execute("SELECT project_id FROM workspaces WHERE path = ?", (key,)).fetchone()
    return (get_project_by_id(ctx, row["project_id"]), key) if row else None


def _by_root_commit(ctx: Context, root: str, has_remotes: bool) -> list[Repository]:
    condition = "root_commit = ? AND canonical_remote IS NULL" if has_remotes else "root_commit = ?"
    rows = ctx.conn.execute(f"SELECT * FROM repositories WHERE {condition} ORDER BY id", (root,))
    return [Repository.from_row(row) for row in rows]


def _found(ctx: Context, repo: Repository, rule: str, detail: str) -> Resolution:
    return Resolution(get_project_by_id(ctx, repo.project_id), rule, repo, detail)


def _resolve_git(ctx: Context, top: Path) -> Resolution | None:
    found = canonical_remotes(git.remotes(top))
    for name, remote in found:
        repo = find_repository(ctx, remote=remote)
        if repo is not None:
            record_path(ctx, repo.id, top)
            return _found(ctx, repo, "remote", f"{name} {remote}")

    root = git.root_commit(top)
    if root is None:
        return None
    matches = _by_root_commit(ctx, root, has_remotes=bool(found))
    if len(matches) > 1:
        raise Ambiguous(
            f"Root commit {root[:12]} of {top} matches several repositories.",
            hint="Pass --project, or attach this repository explicitly.",
            candidates=[{"project": get_project_by_id(ctx, r.project_id).slug, "repository": r.label} for r in matches],
        )
    if not matches:
        return None
    repo = matches[0]
    if found:
        # The repository was registered before it had a remote; adopt this clone's remote as canonical.
        with ctx.write() as conn:
            conn.execute("UPDATE repositories SET canonical_remote = ? WHERE id = ?", (found[0][1], repo.id))
        repo.canonical_remote = found[0][1]
    record_path(ctx, repo.id, top)
    return _found(ctx, repo, "root_commit", f"root commit {root[:12]}")


def resolve_project(ctx: Context, explicit: str | None = None, workspace: Path | None = None) -> Resolution:
    if explicit:
        return Resolution(get_project(ctx, explicit), "option", detail=f"--project {explicit}")
    env_value = ctx.env.get("TASKER_PROJECT")
    if env_value:
        return Resolution(get_project(ctx, env_value), "env", detail=f"TASKER_PROJECT={env_value}")
    if workspace is not None:
        matched_workspace = _workspace_project(ctx, workspace)
        if matched_workspace:
            return Resolution(matched_workspace[0], "workspace", detail=matched_workspace[1])
    return resolve_path(ctx, ctx.cwd)


def resolve_path(ctx: Context, path: Path) -> Resolution:
    """Resolve by the git repository or known path of `path` (rules 4–6)."""
    top = git.toplevel(path)
    if top is not None:
        resolution = _resolve_git(ctx, top)
        if resolution:
            return resolution
    matched_path = match_path(ctx, path)
    if matched_path:
        return _found(ctx, matched_path[0], "path", matched_path[1])
    return Resolution(None, "none", detail=str(path))


def require_project(ctx: Context, explicit: str | None = None, workspace: Path | None = None) -> Project:
    resolution = resolve_project(ctx, explicit, workspace)
    if resolution.project is None:
        raise NotFound(
            f"No project for {ctx.cwd}.",
            hint="Pass --project, attach this repository with `tasker project attach -p <slug>`, "
            "or create a project with `tasker project new <slug>`.",
        )
    return resolution.project


def _names_for_cwd(ctx: Context) -> list[str]:
    top = git.toplevel(ctx.cwd)
    if top is None:
        return [ctx.cwd.name.lower()]
    names = [remotes.repo_name(remote) for _, remote in canonical_remotes(git.remotes(top))[:1]]
    names.append(top.name.lower())
    return list(dict.fromkeys(names))


def suggest_projects(ctx: Context, names: list[str] | None = None) -> list[Project]:
    names = names or _names_for_cwd(ctx)
    projects = [Project.from_row(row) for row in ctx.conn.execute("SELECT * FROM projects ORDER BY slug")]
    scored = []
    for project in projects:
        score = max(
            difflib.SequenceMatcher(None, name, candidate).ratio()
            for name in names
            for candidate in (project.slug, project.name.lower())
        )
        if score >= SUGGESTION_CUTOFF:
            scored.append((score, project))
    scored.sort(key=lambda pair: -pair[0])
    return [project for _, project in scored[:SUGGESTION_LIMIT]]
