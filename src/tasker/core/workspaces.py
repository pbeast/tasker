import json
import re
from pathlib import Path

from tasker.core import git
from tasker.core.context import Context
from tasker.core.errors import NotFound, TaskerError, UsageError
from tasker.core.links import link_clone, set_no_link
from tasker.core.models import Project
from tasker.core.projects import attach_repository, get_project, get_project_by_id
from tasker.core.resolve import resolve_path

_COMMENTS = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.DOTALL)
_TRAILING_COMMAS = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[\]}])')


def _keep_strings(replacement: str):
    return lambda match: match.group(1) if match.group(1) is not None else replacement


def strip_jsonc(text: str) -> str:
    return _TRAILING_COMMAS.sub(_keep_strings(""), _COMMENTS.sub(_keep_strings(" "), text))


def parse_workspace(file: Path) -> list[Path]:
    file = Path(file).resolve()
    try:
        data = json.loads(strip_jsonc(file.read_text(encoding="utf-8")))
    except FileNotFoundError:
        raise NotFound(f"No workspace file {file}.") from None
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise UsageError(f"{file} is not a valid workspace file: {error}") from None
    folders = data.get("folders") if isinstance(data, dict) else None
    return [
        (file.parent / entry["path"]).resolve()
        for entry in folders or []
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    ]


def _project_from_folders(ctx: Context, folders: list[Path]) -> Project:
    for folder in folders:
        if folder.is_dir() and git.toplevel(folder) is not None:
            project = resolve_path(ctx, folder).project
            if project is None:
                raise UsageError(
                    f"No project for {folder}, the first repository of the workspace.", hint="Pass -p <slug>."
                )
            return project
    raise UsageError("The workspace has no git repository to resolve the project from.", hint="Pass -p <slug>.")


def _require_unbound(ctx: Context, workspace: Path, project: Project) -> None:
    row = ctx.conn.execute("SELECT project_id FROM workspaces WHERE path = ?", (str(workspace),)).fetchone()
    if row is not None and row["project_id"] != project.id:
        owner = get_project_by_id(ctx, row["project_id"])
        raise UsageError(f"Workspace {workspace} already belongs to project {owner.slug!r}.")


def _import_folder(ctx: Context, project: Project, folder: Path, link: bool) -> dict:
    entry: dict = {"path": str(folder)}
    if not folder.is_dir():
        return entry | {"status": "skipped", "reason": "The folder does not exist."}
    top = git.toplevel(folder)
    if top is None:
        return entry | {"status": "skipped", "reason": "Not a git repository."}
    try:
        owner = resolve_path(ctx, top).project
        if owner is not None and owner.id != project.id:
            return entry | {"status": "skipped", "reason": f"Belongs to project {owner.slug!r}.", "project": owner.slug}
        repository = attach_repository(ctx, project, path=top)
    except TaskerError as error:
        return entry | {"status": "skipped", "reason": error.message}
    entry |= {"status": "attached", "repository": repository.label}
    if link:
        try:
            entry["links"] = link_clone(ctx, project, top)
        except TaskerError as error:
            entry["links"] = {"path": str(top), "status": "error", "reason": error.message, "hint": error.hint}
    else:
        set_no_link(ctx, top, True)
    return entry


def import_workspace(ctx: Context, file: Path, project_slug: str | None = None, link: bool = True) -> dict:
    workspace = (ctx.cwd / Path(file).expanduser()).resolve()
    folders = parse_workspace(workspace)
    project = get_project(ctx, project_slug) if project_slug else _project_from_folders(ctx, folders)
    _require_unbound(ctx, workspace, project)
    results = [_import_folder(ctx, project, folder, link) for folder in folders]
    with ctx.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (path, project_id, created_at) VALUES (?, ?, ?) ON CONFLICT (path) DO NOTHING",
            (str(workspace), project.id, ctx.now()),
        )
    return {"workspace": str(workspace), "project": project.slug, "folders": results}
