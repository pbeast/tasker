import re
from pathlib import Path
from typing import Annotated

import typer

from tasker.cli import completion
from tasker.cli.commands.plans import PlansOption, relocation_lines
from tasker.cli.common import JsonOption, ProjectOption, TaskerTyper, YesOption, current_context
from tasker.cli.output import confirm, emit, interactive, warn
from tasker.core import git, issues, remotes
from tasker.core.context import Context
from tasker.core.errors import TaskerError, UsageError
from tasker.core.links import link_clone, link_project, relink_renamed, set_no_link
from tasker.core.models import Project, Repository
from tasker.core.project_delete import delete_project, deletion_summary, summary_markdown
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
from tasker.core.promotion import promote_idea
from tasker.core.resolve import require_project, resolve_project, suggest_projects
from tasker.core.workspaces import import_workspace

_SCP_URL = re.compile(r"^[^@/\s]+@[^:/\s]+:")

NameOption = Annotated[str | None, typer.Option("--name", help="Display name.")]
DescriptionOption = Annotated[str | None, typer.Option("--description", help="One-paragraph description.")]
SlugArgument = Annotated[str, typer.Argument(help="Project slug.", autocompletion=completion.projects)]
NewSlugArgument = Annotated[str, typer.Argument(help="Project slug.")]
NoLinkOption = Annotated[
    bool,
    typer.Option(
        "--no-link", help="Do not create the docs/plans and .tasker links in the clone; doctor then skips them."
    ),
]
PublicOption = Annotated[bool, typer.Option("--public", help="Make the repository public (default: private).")]
CloneOption = Annotated[bool, typer.Option("--clone", help="Clone it to <clone_dir>/<name>.")]
CloneDirOption = Annotated[str | None, typer.Option("--clone-dir", help="Clone it to this folder.")]


def _create_repo(
    ctx: Context, project: Project, full_name: str, public: bool, clone: bool, clone_dir: str | None
) -> tuple[dict, list[str]]:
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
        try:
            data["links"] = link_clone(ctx, project, result["clone_path"])
            lines += _links_markdown(data["links"])
        except TaskerError as error:
            data["links"] = {"status": "error", "reason": error.message}
            warn(f"Links not created in {clone_path}: {error.message}")
    return data, lines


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


def _links_markdown(report: dict) -> list[str]:
    if report["status"] != "linked":
        lines = [f"- {report['path']}: {report['status']}: {report['reason']}"]
        return lines + ([f"  {report['hint']}"] if report.get("hint") else [])
    lines = [f"- {report['path']}"]
    lines += [f"  - {link['link']} → {link['target']}: {link['action']}" for link in report["links"]]
    if report["moved"]:
        lines.append("  - moved into the central plans folder: " + ", ".join(report["moved"]))
    if report["exclude_added"]:
        lines.append("  - added to info/exclude: " + ", ".join(report["exclude_added"]))
    if report["tracked"]:
        lines.append(f"  - tracked by git: {', '.join(report['tracked'])}. {report['note']}")
    return lines


def _workspace_markdown(result: dict) -> str:
    lines = [f"Workspace {result['workspace']} → project {result['project']}"]
    for folder in result["folders"]:
        if folder["status"] == "attached":
            lines.append(f"- {folder['path']}: attached as {folder['repository']}")
            if "links" in folder:
                lines += ["  " + line for line in _links_markdown(folder["links"])]
        else:
            lines.append(f"- {folder['path']}: skipped: {folder['reason']}")
    return "\n".join(lines)


def _project_line(project: Project, verb: str) -> str:
    return f"Project {project.slug} ({project.name}) {verb}. Status: {project.status}."


def register(app: TaskerTyper) -> None:
    @app.command("where")
    def where(
        workspace: Annotated[
            Path | None, typer.Option("--workspace", help="VS Code workspace file the caller has open.")
        ] = None,
        as_json: JsonOption = False,
    ) -> None:
        """Show the project resolved for the current directory and the rule that matched."""
        ctx = current_context()
        resolution = resolve_project(ctx, workspace=workspace)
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
        slug: NewSlugArgument,
        name: NameOption = None,
        description: DescriptionOption = None,
        repo: Annotated[str | None, typer.Option("--repo", help="Repository URL to attach.")] = None,
        from_idea: Annotated[
            str | None, typer.Option("--from-idea", help="Open idea to promote; its plans move to the project.")
        ] = None,
        plans: PlansOption = None,
        create_repo: Annotated[
            str | None, typer.Option("--create-repo", help="Create this GitHub repository (owner/name) and attach it.")
        ] = None,
        public: PublicOption = False,
        clone: CloneOption = False,
        clone_dir: CloneDirOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Create a project, optionally from an idea and with a new GitHub repository."""
        ctx = current_context()
        if repo is not None and create_repo is not None:
            raise UsageError("Use either --repo or --create-repo.")
        if create_repo is None and (public or clone or clone_dir):
            raise UsageError("--public, --clone, and --clone-dir apply only with --create-repo.")
        if create_repo is not None:
            issues.parse_full_name(create_repo)
        if from_idea is None:
            if plans is not None:
                raise UsageError("--plans applies only with --from-idea.")
            with ctx.write():
                project = create_project(ctx, slug, name=name, description=description or "")
                if repo is not None:
                    _attach(ctx, project, repo, None)
            data = project_details(ctx, project)
            lines = [_details_markdown(data)]
        else:

            def attach_repo(created: Project) -> None:
                if repo is not None:
                    _attach(ctx, created, repo, None)

            report: dict = {}
            project = promote_idea(
                ctx,
                from_idea,
                slug,
                name,
                description=description,
                plans=plans,
                report=report,
                on_created=attach_repo,
            )
            data = project_details(ctx, project) | {"plans": report}
            lines = [_details_markdown(data), "", f"Promoted {project.to_dict()['created_from_item']} to this project."]
            lines += relocation_lines(report)

        if create_repo is not None:
            try:
                repo_data, repo_lines = _create_repo(ctx, project, create_repo, public, clone, clone_dir)
            except TaskerError as error:
                data["repository_error"] = error.to_dict()["error"]
                lines += [
                    "",
                    f"The project was created, but the repository was not: {error.message}",
                    f"Retry with `tasker project create-repo {create_repo} -p {project.slug}`.",
                ]
                emit(data, "\n".join(lines), as_json)
                raise typer.Exit(error.exit_code) from None
            data["created_repository"] = repo_data
            lines += [""] + repo_lines
        emit(data, "\n".join(lines), as_json)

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
        slug: Annotated[
            str | None,
            typer.Argument(help="Project slug. Default: the resolved project.", autocompletion=completion.projects),
        ] = None,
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
        """Change the slug of a project, rename its folder, and repoint the links in its clones."""
        ctx = current_context()
        project = rename_project(ctx, slug, new_slug)
        relinked = relink_renamed(ctx, project, slug)
        lines = [f"Project {slug} renamed to {project.slug}."]
        lines += [f"- {report['path']}: relinked {', '.join(report['relinked'])}" for report in relinked]
        emit(project.to_dict() | {"relinked": relinked}, "\n".join(lines), as_json)

    @project_app.command("delete")
    def delete(slug: SlugArgument, yes: YesOption = False, as_json: JsonOption = False) -> None:
        """Permanently delete a project with its items, plans, and repositories; offers to archive it instead."""
        ctx = current_context()
        project = get_project(ctx, slug)
        question = f"Project {slug} is {project.status}. Archive it instead of deleting it?"
        if project.status != "archived" and not yes and interactive() and confirm(question, yes):
            archived = set_project_status(ctx, slug, "archived")
            emit(archived.to_dict(), _project_line(archived, "archived"), as_json)
            return
        if not (as_json and yes):
            typer.echo(
                f"Project {slug} will be deleted with:\n{summary_markdown(deletion_summary(ctx, project))}", err=True
            )
        if not confirm(f"Delete project {slug} and all of its data?", yes):
            typer.echo("Nothing deleted.", err=True)
            raise typer.Exit(1)
        result = delete_project(ctx, slug)
        for message in result["warnings"]:
            warn(message)
        summary = result["summary"]
        lines = [
            f"Deleted project {slug}: {summary['tasks']} task(s), {summary['ideas']} idea(s), "
            f"{summary['plans']} plan(s), {summary['repositories']} repository(ies).",
            f"Database snapshot: {result['snapshot']}",
        ]
        lines += [f"- {entry['path']}: removed {', '.join(entry['links'])}" for entry in result["unlinked"]]
        emit(result, "\n".join(lines), as_json)

    @project_app.command("attach")
    def attach(
        target: Annotated[
            str | None, typer.Argument(help="Repository path or remote URL. Default: the current directory.")
        ] = None,
        project_slug: ProjectOption = None,
        label: Annotated[str | None, typer.Option("--label", help="Short name of the repository.")] = None,
        no_link: NoLinkOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Attach a repository to a project and, for a local clone, link docs/plans and .tasker to its folders."""
        ctx = current_context()
        project = get_project(ctx, project_slug) if project_slug else require_project(ctx)
        details = repository_details(ctx, _attach(ctx, project, target, label))
        lines = [f"Attached to {project.slug}:"] + _repository_markdown(details)
        clone = None if target is not None and _is_url(target) else (ctx.cwd / Path(target or ".").expanduser())
        if clone is not None and no_link:
            set_no_link(ctx, git.toplevel(clone), True)
        elif clone is not None:
            clone = clone.resolve()
            try:
                report = link_clone(ctx, project, clone)
            except TaskerError as error:
                report = {"path": str(clone), "status": "error", "reason": error.message, "hint": error.hint}
                warn(f"links were not created: {error.message}")
            details["links"] = report
            lines += ["", "Links:"] + _links_markdown(report)
        emit(details, "\n".join(lines), as_json)

    @project_app.command("detach")
    def detach(
        repo: Annotated[
            str, typer.Argument(help="Repository label or remote.", autocompletion=completion.repositories)
        ],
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
        repo: Annotated[
            str, typer.Argument(help="Repository label or remote.", autocompletion=completion.repositories)
        ],
        remote: Annotated[str, typer.Argument(help="Another remote URL (or host/owner/repo) of the same repository.")],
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
        public: PublicOption = False,
        clone: CloneOption = False,
        clone_dir: CloneDirOption = None,
        as_json: JsonOption = False,
    ) -> None:
        """Create a GitHub repository, attach it to a project, and optionally clone it."""
        ctx = current_context()
        project = get_project(ctx, project_slug) if project_slug else require_project(ctx)
        data, lines = _create_repo(ctx, project, full_name, public, clone, clone_dir)
        emit(data, "\n".join(lines), as_json)

    @project_app.command("link-dirs")
    def link_dirs(project_slug: ProjectOption = None, as_json: JsonOption = False) -> None:
        """Link docs/plans and .tasker to the project's folders in every known clone.

        A real docs/plans directory is moved into the central plans folder first. Exits with 1 when a clone could
        not be linked.
        """
        ctx = current_context()
        project = get_project(ctx, project_slug) if project_slug else require_project(ctx)
        reports = link_project(ctx, project)
        lines = [f"Clones of {project.slug}:"]
        for report in reports:
            lines += _links_markdown(report)
        if not reports:
            lines.append(f"None known. Attach one with `tasker project attach -p {project.slug} PATH`.")
        emit({"project": project.slug, "clones": reports}, "\n".join(lines), as_json)
        if any(report["status"] == "error" for report in reports):
            raise typer.Exit(1)

    @project_app.command("import-workspace")
    def import_workspace_command(
        file: Annotated[Path, typer.Argument(help="VS Code .code-workspace file.")],
        project_slug: Annotated[
            str | None,
            typer.Option(
                "--project",
                "-p",
                help="Project slug. Default: resolved from the first repository folder.",
                autocompletion=completion.projects,
            ),
        ] = None,
        no_link: NoLinkOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Attach the repositories of a VS Code workspace to a project and bind the workspace to it."""
        result = import_workspace(current_context(), file, project_slug, link=not no_link)
        emit(result, _workspace_markdown(result), as_json)
