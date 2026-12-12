from pathlib import Path
from typing import Any

from tasker.core import issues, remotes
from tasker.core.errors import TaskerError
from tasker.core.links import link_clone
from tasker.core.models import Project, Repository
from tasker.core.projects import (
    attach_repository,
    create_project,
    detach_repository,
    project_details,
    set_project_status,
)
from tasker.core.workspaces import import_workspace
from tasker.tui.screens.choice import ChoiceScreen
from tasker.tui.screens.form import Field, FormScreen

STATUS_ACTIONS = (("active", "Activate"), ("paused", "Pause"), ("archived", "Archive"))


class ProjectActions:
    """Project menu of TaskerApp: create projects, attach and detach repositories, workspaces, status."""

    def action_project_menu(self) -> None:
        project = self.current_project()
        options = [("new", "New project…")]
        if project is not None:
            options += [
                ("attach", "Attach a repository (path or URL)…"),
                ("detach", "Detach a repository…"),
                ("workspace", "Import a VS Code workspace…"),
                ("create_repo", "Create a GitHub repository…"),
            ]
            options += [(f"status:{status}", label) for status, label in STATUS_ACTIONS if status != project.status]
        title = f"Project {project.slug}" if project else "Projects"
        self.push_screen(ChoiceScreen(title, options), lambda choice: choice and self._project_choice(project, choice))

    def _project_choice(self, project: Project | None, choice: str) -> None:
        if choice.startswith("status:"):
            status = choice.split(":", 1)[1]
            self.perform(
                lambda: set_project_status(self.ctx, project.slug, status),
                lambda changed: self.notify(f"Project {changed.slug} is now {changed.status}."),
            )
            return
        getattr(self, f"_ask_{choice}")(project)

    def _ask_new(self, project: Project | None) -> None:
        fields = [
            Field("slug", "Slug", required=True, placeholder="lowercase-with-dashes"),
            Field("name", "Name"),
            Field("description", "Description"),
        ]
        screen = FormScreen("New project", fields, submit="Create")
        self.push_screen(screen, lambda values: values and self._new(values))

    def _new(self, values: dict[str, Any]) -> None:
        def created(project: Project) -> None:
            self.notify(f"Created project {project.slug}.")
            self.open_view(("project", project.slug))

        self.perform(
            lambda: create_project(self.ctx, values["slug"], values["name"] or None, values["description"]), created
        )

    def _ask_attach(self, project: Project) -> None:
        fields = [
            Field("target", "Local path or remote URL", required=True),
            Field("label", "Label (optional)"),
        ]
        screen = FormScreen(f"Attach a repository to {project.slug}", fields, submit="Attach")
        self.push_screen(screen, lambda values: values and self.perform(lambda: self._attach(project, values)))

    def _attach(self, project: Project, values: dict[str, Any]) -> None:
        target = values["target"]
        label = values["label"] or None
        path = self.ctx.cwd / Path(target).expanduser()
        if not path.exists():
            repository = attach_repository(self.ctx, project, url=target, label=label)
            self.notify(f"Attached {repository.label} to {project.slug}.")
            return
        repository = attach_repository(self.ctx, project, path=path.resolve(), label=label)
        try:
            link_clone(self.ctx, project, path.resolve())
        except TaskerError as error:
            self.notify(f"Attached {repository.label}; links were not created: {error.message}", severity="warning")
            return
        self.notify(f"Attached {repository.label} to {project.slug} and linked docs/plans and .tasker.")

    def _ask_detach(self, project: Project) -> None:
        repos = project_details(self.ctx, project)["repositories"]
        if not repos:
            self.notify(f"{project.slug} has no repositories.", severity="warning")
            return
        options = [(repo["label"], f"{repo['label']} ({repo['canonical_remote'] or 'no remote'})") for repo in repos]
        screen = ChoiceScreen(f"Detach a repository from {project.slug}", options)
        self.push_screen(screen, lambda label: label and self._detach(project, label))

    def _detach(self, project: Project, label: str) -> None:
        self.perform(
            lambda: detach_repository(self.ctx, project, label),
            lambda repo: self.notify(f"Detached {repo.label} from {project.slug}."),
        )

    def _ask_workspace(self, project: Project) -> None:
        fields = [Field("file", "Workspace file (.code-workspace)", required=True)]
        screen = FormScreen(f"Import a workspace into {project.slug}", fields, submit="Import")
        self.push_screen(screen, lambda values: values and self._workspace(project, values["file"]))

    def _workspace(self, project: Project, file: str) -> None:
        def imported(result: dict[str, Any]) -> None:
            lines = [f"Workspace bound to {result['project']}."]
            for folder in result["folders"]:
                outcome = f"attached as {folder['repository']}" if folder["status"] == "attached" else folder["reason"]
                lines.append(f"{folder['path']}: {outcome}")
            self.notify("\n".join(lines), markup=False)

        self.perform(lambda: import_workspace(self.ctx, Path(file).expanduser(), project.slug), imported)

    def _ask_create_repo(self, project: Project) -> None:
        fields = [
            Field("repo", "Repository", required=True, placeholder="owner/name"),
            Field("private", "Private", "checkbox", True),
            Field("clone", f"Clone it to {self.ctx.config.clone_dir}", "checkbox", False),
        ]
        screen = FormScreen(f"Create a GitHub repository for {project.slug}", fields, submit="Create")
        self.push_screen(screen, lambda v: v and self.create_repository(project, v["repo"], v["private"], v["clone"]))

    def create_repository(self, project: Project, full_name: str, private: bool, clone: bool) -> None:
        try:
            full_name = issues.parse_full_name(full_name)
        except TaskerError as error:
            self.show_error(error)
            return
        clone_to = self.ctx.config.clone_dir / remotes.repo_name(full_name) if clone else None

        def created(result: dict[str, Any]) -> None:
            repository: Repository = result["repository"]
            cloned = f" and cloned to {result['clone_path']}" if result["clone_path"] else ""
            self.notify(f"Created {result['url']}{cloned}; attached as {repository.label}.", markup=False)

        self.in_background(
            lambda ctx: issues.create_github_repository(ctx, project, full_name, private=private, clone_to=clone_to),
            created,
            f"Creating {full_name}",
        )
