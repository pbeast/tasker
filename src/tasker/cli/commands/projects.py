import re
from pathlib import Path
from typing import Annotated

import typer

from tasker.cli.common import JsonOption, ProjectOption, TaskerTyper, current_context
from tasker.cli.output import emit
from tasker.core import issues, remotes
from tasker.core.context import Context
from tasker.core.models import Project, Repository
from tasker.core.projects import (
    add_alias,
    attach_repository,
    create_project,
    detach_repository,
    edit_project,
    get_project,
    list_projects,
    project_details,
    rename_project,
    repository_details,
    set_project_status,
)
from tasker.core.resolve import require_project, resolve_project, suggest_projects

_SCP_URL = re.compile(r"^[^@/\s]+@[^:/\s]+:")

NameOption = Annotated[str | None, typer.Option("--name", help="Display name.")]
DescriptionOption = Annotated[str | None, typer.Option("--description", help="One-paragraph description.")]
SlugArgument = Annotated[str, typer.Argument(help="Project slug.")]


def _is_url(value: str) -> bool:
    return "://" in value or bool(_SCP_URL.match(value))


def _attach(ctx: Context, project: Project, target: str | None, label: str | None) -> Repository:
    if target is not None and _is_url(target):
        return attach_repository(ctx, project, url=target, label=label)
    path = ctx.cwd / Path(target).expanduser() if target else ctx.cwd
    return attach_repository(ctx, project, path=path.resolve(), label=label)


def _repository_markdown(repo: dict) -> list[str]:
    identity = repo["canonical_remote"] or "no remote"
    if repo["root_commit"]:
        identity += f", root {repo['root_commit'][:12]}"
    lines = [f"- {repo['label']} ({identity})"]
    lines += [f"  - alias: {alias}" for alias in repo["aliases"]]
    lines += [f"  - path: {path}" for path in repo["paths"]]
    return lines


def _counts_markdown(counts: dict) -> str:
    return f"current {counts['current']}, backlog {counts['backlog']}, open ideas {counts['ideas']}"


def _details_markdown(details: dict) -> str:
    project = details["project"]
    lines = [f"# {project['name']} ({project['slug']})", f"Status: {project['status']}"]
    if project["description"]:
        lines += ["", project["description"]]
    lines += ["", "## Repositories"]
    for repo in details["repositories"]:
        lines += _repository_markdown(repo)
    if not details["repositories"]:
        lines.append(f"None. Attach one with `tasker project attach -p {project['slug']} [PATH|URL]`.")
    if details["workspaces"]:
        lines += ["", "## Workspaces"] + [f"- {path}" for path in details["workspaces"]]
    lines += ["", "## Items", _counts_markdown(details["counts"])]
    return "\n".join(lines)


def _project_line(project: Project, verb: str) -> str:
    return f"Project {project.slug} ({project.name}) {verb}. Status: {project.status}."


def register(app: TaskerTyper) -> None:
    @app.command("where")
    def where(as_json: JsonOption = False) -> None:
        """Show the project resolved for the current directory and the rule that matched."""
        ctx = current_context()
        resolution = resolve_project(ctx)
        data = resolution.to_dict()
        if resolution.project is not None:
            lines = [
                f"Project: {resolution.project.slug} ({resolution.project.name})",
                f"Rule: {resolution.rule} ({resolution.detail})",
            ]
            if resolution.repository is not None:
                lines.append(f"Repository: {resolution.repository.label}")
        else:
            suggestions = [project.slug for project in suggest_projects(ctx)]
            data["suggestions"] = suggestions
            lines = [f"No project for {ctx.cwd}."]
            if suggestions:
                lines.append("Similar projects: " + ", ".join(suggestions))
            lines += [
                "Attach this repository to a project: `tasker project attach -p <slug>`",
                "Create a project: `tasker project new <slug>`",
            ]
        emit(data, "\n".join(lines), as_json)

    project_app = TaskerTyper(name="project", help="Manage projects and their repositories.", no_args_is_help=True)
    app.add_typer(project_app)

    @project_app.command("new")
    def new(
        slug: SlugArgument,
        name: NameOption = None,
        description: DescriptionOption = None,
        repo: Annotated[str | None, typer.Option("--repo", help="Repository URL to attach.")] = None,
        as_json: JsonOption = False,
    ) -> None:
        """Create a project."""
        ctx = current_context()
        with ctx.write():
            project = create_project(ctx, slug, name=name, description=description or "")
            if repo is not None:
                _attach(ctx, project, repo, None)
        details = project_details(ctx, project)
        emit(details, _details_markdown(details), as_json)

    @project_app.command("list")
    def list_(
        include_all: Annotated[bool, typer.Option("--all", help="Include archived projects.")] = False,
        as_json: JsonOption = False,
    ) -> None:
        """List projects with their item counts."""
        projects = list_projects(current_context(), include_archived=include_all)
        lines = [
            f"- {p['slug']} ({p['name']}){'' if p['status'] == 'active' else ' [' + p['status'] + ']'}: "
            + _counts_markdown(p["counts"])
            for p in projects
        ]
        emit(
            {"projects": projects},
            "\n".join(lines) or "No projects. Create one with `tasker project new <slug>`.",
            as_json,
        )

    @project_app.command("show")
    def show(
        slug: Annotated[str | None, typer.Argument(help="Project slug. Default: the resolved project.")] = None,
        as_json: JsonOption = False,
    ) -> None:
        """Show a project with its repositories, workspaces, and item counts."""
        ctx = current_context()
        project = get_project(ctx, slug) if slug else require_project(ctx)
        details = project_details(ctx, project)
        emit(details, _details_markdown(details), as_json)

    @project_app.command("edit")
    def edit(
        slug: SlugArgument, name: NameOption = None, description: DescriptionOption = None, as_json: JsonOption = False
    ) -> None:
        """Change the name or description of a project."""
        project = edit_project(current_context(), slug, name=name, description=description)
        emit(project.to_dict(), _project_line(project, "updated"), as_json)

    def _status_command(command: str, status: str, verb: str, help_text: str) -> None:
        def change(slug: SlugArgument, as_json: JsonOption = False) -> None:
            project = set_project_status(current_context(), slug, status)
            emit(project.to_dict(), _project_line(project, verb), as_json)

        change.__doc__ = help_text
        project_app.command(command)(change)

    _status_command("archive", "archived", "archived", "Archive a project (hidden from lists).")
    _status_command("pause", "paused", "paused", "Pause a project.")
    _status_command("activate", "active", "activated", "Make a paused or archived project active again.")

    @project_app.command("rename")
    def rename(
        slug: SlugArgument,
        new_slug: Annotated[str, typer.Argument(help="New project slug.")],
        as_json: JsonOption = False,
    ) -> None:
        """Change the slug of a project and rename its folder."""
        project = rename_project(current_context(), slug, new_slug)
        emit(project.to_dict(), f"Project {slug} renamed to {project.slug}.", as_json)

    @project_app.command("attach")
    def attach(
        target: Annotated[
            str | None, typer.Argument(help="Repository path or remote URL. Default: the current directory.")
        ] = None,
        project_slug: ProjectOption = None,
        label: Annotated[str | None, typer.Option("--label", help="Short name of the repository.")] = None,
        as_json: JsonOption = False,
    ) -> None:
        """Attach a repository to a project."""
        ctx = current_context()
        project = get_project(ctx, project_slug) if project_slug else require_project(ctx)
        details = repository_details(ctx, _attach(ctx, project, target, label))
        lines = [f"Attached to {project.slug}:"] + _repository_markdown(details)
        emit(details, "\n".join(lines), as_json)

    @project_app.command("detach")
    def detach(
        repo: Annotated[str, typer.Argument(help="Repository label or remote.")],
        project_slug: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Detach a repository from a project; its items keep the project."""
        ctx = current_context()
        project = get_project(ctx, project_slug) if project_slug else require_project(ctx)
        detached = detach_repository(ctx, project, repo)
        emit(detached.to_dict(), f"Detached {detached.label} from {project.slug}.", as_json)

    @project_app.command("alias")
    def alias(
        repo: Annotated[str, typer.Argument(help="Repository label or remote.")],
        remote: Annotated[str, typer.Argument(help="Another remote URL of the same repository.")],
        project_slug: ProjectOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Add another remote URL that resolves to a repository."""
        ctx = current_context()
        project = get_project(ctx, project_slug) if project_slug else require_project(ctx)
        details = repository_details(ctx, add_alias(ctx, project, repo, remote))
        emit(details, "\n".join([f"Repository of {project.slug}:"] + _repository_markdown(details)), as_json)

    @project_app.command("create-repo")
    def create_repo(
        full_name: Annotated[str, typer.Argument(help="New GitHub repository, owner/name.")],
        project_slug: ProjectOption = None,
        public: Annotated[
            bool, typer.Option("--public", help="Make the repository public (default: private).")
        ] = False,
        clone: Annotated[bool, typer.Option("--clone", help="Clone it to <clone_dir>/<name>.")] = False,
        clone_dir: Annotated[str | None, typer.Option("--clone-dir", help="Clone it to this folder.")] = None,
        as_json: JsonOption = False,
    ) -> None:
        """Create a GitHub repository, attach it to a project, and optionally clone it."""
        ctx = current_context()
        project = get_project(ctx, project_slug) if project_slug else require_project(ctx)
        target = None
        if clone_dir is not None:
            target = ctx.cwd / Path(clone_dir).expanduser()
        elif clone:
            target = ctx.config.clone_dir / remotes.repo_name(issues.parse_full_name(full_name))
        result = issues.create_github_repository(ctx, project, full_name, private=not public, clone_to=target)
        details = repository_details(ctx, result["repository"])
        clone_path = str(result["clone_path"]) if result["clone_path"] else None
        data = {"url": result["url"], "private": result["private"], "repository": details, "clone_path": clone_path}
        visibility = "private" if result["private"] else "public"
        lines = [f"Created {result['url']} ({visibility}).", f"Attached to {project.slug}:"]
        lines += _repository_markdown(details)
        if clone_path:
            lines.append(f"Cloned to {clone_path}.")
        emit(data, "\n".join(lines), as_json)
