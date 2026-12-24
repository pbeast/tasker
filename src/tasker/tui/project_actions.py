from collections.abc import Callable
from pathlib import Path
from typing import Any

from tasker.core import issues, remotes
from tasker.core.errors import TaskerError
from tasker.core.links import link_clone, relink_renamed
from tasker.core.models import Project, Repository
from tasker.core.plans import slugify
from tasker.core.project_delete import delete_project, deletion_summary, summary_markdown
from tasker.core.projects import (
    attach_repository,
    create_project,
    detach_repository,
    edit_project,
    get_project,
    list_projects,
    project_details,
    rename_project,
    set_project_status,
)
from tasker.core.resolve import suggest_projects
from tasker.core.workspaces import import_workspace
from tasker.tui.screens.choice import ChoiceScreen, ConfirmScreen
from tasker.tui.screens.form import Field, FormScreen

SLUG_LIMIT = 40
STATUS_ACTIONS = (("active", "Activate"), ("paused", "Pause"), ("archived", "Archive"))


def default_slug(text: str) -> str:
    return slugify(text)[:SLUG_LIMIT].rstrip("-")


class ProjectActions:
    """Project menu of TaskerApp: create and edit projects, attach and detach repositories, workspaces, status."""

    def action_project_menu(self) -> None:
        project = self.current_project()
        options = [("new", "New project…")]
        if self.no_project_for is not None:
            folder = self.no_project_for
            options = [
                ("attach_here", f"Attach {folder} to a project…"),
                ("new_here", f"Create a project for {folder}…"),
                *options,
            ]
        if project is not None:
            options += [
                ("edit", "Edit project…"),
                ("attach", "Attach a repository (path or URL)…"),
                ("detach", "Detach a repository…"),
                ("workspace", "Import a VS Code workspace…"),
                ("create_repo", "Create a GitHub repository…"),
            ]
            options += [(f"status:{status}", label) for status, label in STATUS_ACTIONS if status != project.status]
            options.append(("delete", "Delete project…"))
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

    def _ask_delete(self, project: Project) -> None:
        if project.status == "archived":
            self._confirm_delete(project)
            return
        options = [("archive", "Archive"), ("delete", "Delete anyway"), ("cancel", "Cancel")]
        screen = ChoiceScreen(f"Project {project.slug} is {project.status}. Archive it instead?", options)
        self.push_screen(screen, lambda choice: self._delete_or_archive(project, choice))

    def _delete_or_archive(self, project: Project, choice: str | None) -> None:
        if choice == "archive":
            self._project_choice(project, "status:archived")
        elif choice == "delete":
            self._confirm_delete(project)

    def _confirm_delete(self, project: Project) -> None:
        summary = summary_markdown(deletion_summary(self.ctx, project))
        screen = ConfirmScreen(f"Delete project {project.slug}?", summary, "Delete", destructive=True)
        self.push_screen(screen, lambda confirmed: confirmed and self._delete(project))

    def _delete(self, project: Project) -> None:
        def deleted(result: dict) -> None:
            self.notify(f"Deleted project {project.slug}.")
            for message in result["warnings"]:
                self.notify(message, severity="warning")

        self.perform(lambda: delete_project(self.ctx, project.slug), deleted)

    def _ask_new(self, project: Project | None) -> None:
        fields = [
            Field("slug", "Slug", required=True, placeholder="lowercase-with-dashes"),
            Field("name", "Name"),
            Field("description", "Description"),
        ]
        self.push_screen(FormScreen("New project", fields, submit="Create", on_submit=self._new))

    def _new(self, values: dict[str, Any], form: FormScreen) -> None:
        def created(project: Project) -> None:
            self.notify(f"Created project {project.slug}.")
            self.open_view(("project", project.slug))

        self.perform(
            lambda: create_project(self.ctx, values["slug"], values["name"] or None, values["description"]),
            created,
            form=form,
        )

    def _ask_edit(self, project: Project) -> None:
        fields = [
            Field("name", "Name", value=project.name, required=True),
            Field("slug", "Slug (also renames the project's folder)", value=project.slug, required=True),
            Field("description", "Description", value=project.description),
        ]
        screen = FormScreen(
            f"Edit project {project.slug}",
            fields,
            submit="Save",
            on_submit=lambda values, form: self._edit_project(project, values, form),
        )
        self.push_screen(screen)

    def _edit_project(self, project: Project, values: dict[str, Any], form: FormScreen) -> None:
        def edit() -> Project:
            with self.ctx.write():
                edit_project(self.ctx, project.slug, name=values["name"], description=values["description"])
                return rename_project(self.ctx, project.slug, values["slug"])

        def edited(changed: Project) -> None:
            self.notify(f"Updated project {changed.slug}.")
            if changed.slug != project.slug:
                self.open_view(("project", changed.slug))
                relink_renamed(self.ctx, changed, project.slug)

        self.perform(edit, edited, form=form)

    def _ask_attach_here(self, project: Project | None) -> None:
        suggested = [found.slug for found in suggest_projects(self.ctx)]
        others = [entry["slug"] for entry in list_projects(self.ctx) if entry["slug"] not in suggested]
        options = [(slug, f"{slug} (suggested)") for slug in suggested] + [(slug, slug) for slug in others]
        if not options:
            self.notify("There are no projects yet; create one.", severity="warning")
            return
        screen = ChoiceScreen(f"Attach {self.no_project_for} to", options)
        self.push_screen(screen, lambda slug: slug and self._attach_here(lambda: get_project(self.ctx, slug)))

    def _ask_new_here(self, project: Project | None) -> None:
        folder = self.no_project_for
        fields = [
            Field("slug", "Slug", value=default_slug(folder.name), required=True),
            Field("name", "Name", value=folder.name),
            Field("description", "Description"),
        ]
        self.push_screen(FormScreen(f"New project for {folder}", fields, submit="Create", on_submit=self._new_here))

    def _new_here(self, values: dict[str, Any], form: FormScreen) -> None:
        name = values["name"] or None
        self._attach_here(lambda: create_project(self.ctx, values["slug"], name, values["description"]), form)

    def _attach_here(self, target: Callable[[], Project], form: FormScreen | None = None) -> None:
        """Attach the folder the app was started in to the project `target` returns, in one transaction with it."""

        def attach() -> Project:
            with self.ctx.write():
                project = target()
                self._attach(project, {"target": str(self.no_project_for), "label": None})
            return project

        def attached(project: Project) -> None:
            self.no_project_for = None
            self.open_view(("project", project.slug))

        self.perform(attach, attached, form=form)

    def _ask_attach(self, project: Project) -> None:
        fields = [
            Field("target", "Local path or remote URL", required=True),
            Field("label", "Label (optional)"),
        ]
        screen = FormScreen(
            f"Attach a repository to {project.slug}",
            fields,
            submit="Attach",
            on_submit=lambda values, form: self.perform(lambda: self._attach(project, values), form=form),
        )
        self.push_screen(screen)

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
        screen = FormScreen(
            f"Import a workspace into {project.slug}",
            fields,
            submit="Import",
            on_submit=lambda values, form: self._workspace(project, values["file"], form),
        )
        self.push_screen(screen)

    def _workspace(self, project: Project, file: str, form: FormScreen) -> None:
        def imported(result: dict[str, Any]) -> None:
            lines = [f"Workspace bound to {result['project']}."]
            for folder in result["folders"]:
                outcome = f"attached as {folder['repository']}" if folder["status"] == "attached" else folder["reason"]
                lines.append(f"{folder['path']}: {outcome}")
            self.notify("\n".join(lines), markup=False)

        self.perform(lambda: import_workspace(self.ctx, Path(file).expanduser(), project.slug), imported, form=form)

    def _ask_create_repo(self, project: Project) -> None:
        fields = [
            Field("repo", "Repository", required=True, placeholder="owner/name"),
            Field("private", "Private", "checkbox", True),
            Field("clone", f"Clone it to {self.ctx.config.clone_dir}", "checkbox", False),
        ]
        screen = FormScreen(
            f"Create a GitHub repository for {project.slug}",
            fields,
            submit="Create",
            on_submit=lambda v, form: self.create_repository(project, v["repo"], v["private"], v["clone"], form),
        )
        self.push_screen(screen)

    def create_repository(
        self, project: Project, full_name: str, private: bool, clone: bool, form: FormScreen | None = None
    ) -> None:
        try:
            full_name = issues.parse_full_name(full_name)
        except TaskerError as error:
            self.show_error(error, form)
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
            form=form,
        )
