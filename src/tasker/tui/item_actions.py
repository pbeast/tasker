import webbrowser
from collections.abc import Callable
from functools import partial
from typing import Any

from tasker.core import issues, items
from tasker.core.errors import ExternalError, TaskerError
from tasker.core.models import PRIORITIES, SEVERITIES, TYPES, Item, Link, Project
from tasker.core.projects import get_project, list_projects, project_details
from tasker.core.promotion import promote_idea
from tasker.core.views import search_view
from tasker.tui.editor import edit_text
from tasker.tui.project_actions import default_slug
from tasker.tui.render import draft_markdown
from tasker.tui.screens.choice import ChoiceScreen, ConfirmScreen
from tasker.tui.screens.form import Field, FormScreen
from tasker.tui.screens.search import SearchScreen


def _choices(values: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(value, value) for value in values]


def relocation_text(report: dict[str, Any]) -> str:
    lines = []
    if report.get("moved"):
        lines.append(f"Moved plans: {', '.join(report['moved'])}")
    if report.get("copied"):
        lines.append(f"Copied plans: {', '.join(report['copied'])}")
    lines += [f"Unlinked {entry['name']} from {entry['item']}" for entry in report.get("unlinked", [])]
    lines += report.get("warnings", [])
    return "\n".join(lines)


def execution_text(report: dict[str, Any]) -> str:
    lines = []
    if report.get("executed"):
        lines.append(f"Plans moved to executed/: {', '.join(report['executed'])}")
    lines += [
        f"Kept active: {entry['name']} (also linked to {', '.join(entry['items'])})" for entry in report.get("kept", [])
    ]
    return "\n".join(lines)


def link_url(link: Link) -> str:
    return f"https://github.com/{link.repo}/{'issues' if link.kind == 'issue' else 'pull'}/{link.number}"


class ItemActions:
    """Item actions of TaskerApp: add, edit, transitions, kind changes, moves, issues, and search."""

    def current_item(self) -> Item | None:
        ref = self.selected_ref()
        if ref is None:
            self.notify("Select an item first.", severity="warning")
            return None
        try:
            return items.get_item(self.ctx, ref)
        except TaskerError as error:
            self.show_error(error)
            return None

    def repository_options(self, project: Project | None) -> list[tuple[str, int]]:
        if project is None:
            return []
        return [(repo["label"], repo["id"]) for repo in project_details(self.ctx, project)["repositories"]]

    def project_options(self, exclude: int | None = None) -> list[tuple[str, str]]:
        return [(p["slug"], p["slug"]) for p in list_projects(self.ctx) if p["id"] != exclude]

    def report_item(self, verb: str, details: str = "") -> Callable[[Item], None]:
        def report(item: Item) -> None:
            self.notify("\n".join(filter(None, [f"{verb} {item.ref}: {item.title}", details])), markup=False)

        return report

    def warn_plans(self, report: dict[str, Any]) -> None:
        for message in report.get("warnings", []):
            self.notify(message, severity="warning", markup=False)

    def action_search(self) -> None:
        screen = SearchScreen(lambda text: search_view(self.ctx, text)["results"])
        self.push_screen(screen, lambda ref: ref and self.perform(lambda: self.jump_to(ref)))

    def action_add(self) -> None:
        project = self.current_project()
        tab = self.active_tab()
        kind = "idea" if project is None or tab == "ideas" else "task"
        status = "current" if tab == "current" else "backlog"
        fields = [
            Field("kind", "Kind", "select", kind, _choices(("task", "idea")), required=True),
            Field("title", "Title", required=True),
            Field("type", "Type", "select", "feature", _choices(TYPES), required=True),
            Field("severity", "Severity (bugs only)", "select", None, _choices(SEVERITIES)),
            Field("priority", "Priority", "select", "Medium", _choices(PRIORITIES), required=True),
            Field("group", "Group"),
            Field("repository", "Repository", "select", None, self.repository_options(project)),
            Field("status", "A task starts in", "select", status, _choices(("backlog", "current")), required=True),
            Field("body", "Body", "textarea", ""),
            Field("global", "Global idea (no project)", "checkbox", project is None),
        ]
        where = project.slug if project else "global ideas"
        screen = FormScreen(f"Add to {where}", fields, submit="Add", env=self.ctx.env)
        self.push_screen(screen, lambda values: values and self._add(project, values))

    def _add(self, project: Project | None, values: dict[str, Any]) -> None:
        is_global = values["global"] or project is None
        is_task = values["kind"] == "task"

        def create() -> Item:
            return items.create_item(
                self.ctx,
                values["kind"],
                values["title"],
                project_id=None if is_global else project.id,
                type=values["type"],
                severity=values["severity"],
                priority=values["priority"],
                group=values["group"],
                repository_id=None if is_global else values["repository"],
                status="current" if is_task and values["status"] == "current" else None,
                body=values["body"],
            )

        def created(item: Item) -> None:
            self.report_item("Created")(item)
            self.jump_to(item.ref)

        self.perform(create, created)

    def action_edit(self) -> None:
        item = self.current_item()
        if item is None:
            return
        project = self.current_project()
        fields = [
            Field("title", "Title", value=item.title, required=True),
            Field("type", "Type", "select", item.type, _choices(TYPES), required=True),
            Field("severity", "Severity (bugs only)", "select", item.severity, _choices(SEVERITIES)),
            Field("priority", "Priority", "select", item.priority, _choices(PRIORITIES), required=True),
            Field("group", "Group", value=item.group_name or ""),
        ]
        if item.project_id is not None:
            options = self.repository_options(project if project and project.id == item.project_id else None)
            fields.append(Field("repository", "Repository", "select", item.repository_id, options))
        fields.append(Field("body", "Body", "textarea", item.body))
        screen = FormScreen(f"Edit {item.ref}", fields, submit="Save", env=self.ctx.env)
        self.push_screen(screen, lambda values: values and self._edit(item, values))

    def _edit(self, item: Item, values: dict[str, Any]) -> None:
        fields = {
            "title": values["title"],
            "type": values["type"],
            "severity": values["severity"] if values["type"] == "bug" else None,
            "priority": values["priority"],
            "group": values["group"],
        }
        if "repository" in values:
            fields["repository_id"] = values["repository"]
        if values["body"] != item.body:
            fields["body"] = values["body"]
        self.perform(lambda: items.edit_item(self.ctx, item.id, **fields), self.report_item("Updated"))

    def edit_body(self) -> None:
        item = self.current_item()
        if item is None:
            return

        def edit() -> Item | None:
            body = edit_text(self, self.ctx.env, item.body, prefix=f"tasker-{item.ref}-")
            return items.edit_item(self.ctx, item.id, body=body) if body != item.body else None

        self.perform(edit, lambda updated: updated and self.report_item("Updated the body of")(updated))

    def _transition(self, operation: Any, verb: str) -> None:
        item = self.current_item()
        if item is not None:
            self.perform(lambda: operation(self.ctx, item.id), self.report_item(verb))

    def action_start(self) -> None:
        self._transition(items.start, "Started")

    def action_defer(self) -> None:
        self._transition(items.defer, "Deferred")

    def action_reopen(self) -> None:
        self._transition(items.reopen, "Reopened")

    def action_done(self) -> None:
        item = self.current_item()
        if item is None:
            return
        fields = [Field("summary", "Summary: what was done")]
        screen = FormScreen(f"Done {item.ref}: {item.title}", fields, submit="Done")
        self.push_screen(screen, lambda values: values and self._done(item, values["summary"]))

    def _done(self, item: Item, summary: str) -> None:
        report: dict[str, Any] = {}

        def finished(done: Item) -> None:
            self.report_item("Done", execution_text(report))(done)
            self.warn_plans(report)

        self.perform(lambda: items.done(self.ctx, item.id, summary or None, report=report), finished)

    def action_cancel(self) -> None:
        item = self.current_item()
        if item is None:
            return
        if not any(link.kind == "issue" for link in items.list_links(self.ctx, item.id)):
            self._ask_cancel(item, [])
            return

        def check(ctx: Any) -> list[Link] | str:
            try:
                return issues.open_issues_to_close(ctx, item.id)
            except ExternalError as error:
                return error.message

        self.in_background(check, lambda found: self._ask_cancel(item, found), "Checking linked issues")

    def _ask_cancel(self, item: Item, found: list[Link] | str) -> None:
        fields = [Field("reason", "Reason", required=True)]
        if isinstance(found, str):
            note = f"Could not check linked issues; they stay open. {found}"
            found = []
        elif found:
            note = f"This will close {', '.join(link.display for link in found)} on GitHub as not planned."
            fields.append(Field("keep_issues", "Keep the issues open", "checkbox", False))
        else:
            note = ""
        screen = FormScreen(f"Cancel {item.ref}: {item.title}", fields, note=note, submit="Cancel item")
        self.push_screen(screen, lambda values: values and self._cancel(item, found, values))

    def _cancel(self, item: Item, found: list[Link], values: dict[str, Any]) -> None:
        def report(result: dict[str, Any]) -> None:
            closed = ", ".join(link.display for link in result["closed_issues"])
            details = [f"Closed as not planned: {closed}" if closed else "", execution_text(result["plans"])]
            self.report_item("Cancelled", "\n".join(filter(None, details)))(result["item"])
            self.warn_plans(result["plans"])

        reason = values["reason"]
        if found and not values.get("keep_issues"):
            self.in_background(lambda ctx: issues.cancel_item(ctx, item.id, reason), report, "Cancelling")
        else:
            self.perform(lambda: issues.cancel_item(self.ctx, item.id, reason, close_issues=False), report)

    def _relocate(self, operation: Callable[..., Item], verb: str, details: str = "") -> None:
        report: dict[str, Any] = {}

        def relocated(item: Item) -> None:
            self.report_item(verb, "\n".join(filter(None, [details, relocation_text(report)])))(item)

        self.perform(lambda plans=None: operation(plans=plans, report=report), relocated)

    def action_move(self) -> None:
        item = self.current_item()
        if item is None:
            return
        fields = [Field("project", "Target project", "select", None, self.project_options(item.project_id), True)]
        self.push_screen(FormScreen(f"Move {item.ref}", fields, submit="Next"), lambda v: v and self._move_to(item, v))

    def _move_to(self, item: Item, values: dict[str, Any]) -> None:
        try:
            target = get_project(self.ctx, values["project"])
            options = self.repository_options(target)
        except TaskerError as error:
            self.show_error(error)
            return

        def move(repository_id: int | None) -> None:
            operation = partial(items.move, self.ctx, item.id, target.id, repository_id)
            self._relocate(operation, "Moved", f"Now in project {target.slug}.")

        if not options:
            move(None)
            return
        fields = [Field("repository", "Repository (optional)", "select", None, options)]
        screen = FormScreen(f"Move {item.ref} to {target.slug}", fields, submit="Move")
        self.push_screen(screen, lambda v: v is not None and move(v["repository"]))

    def action_to_task(self) -> None:
        item = self.current_item()
        if item is None:
            return
        current = self.current_project()
        default = current.slug if current and item.project_id in (None, current.id) else None
        fields = [
            Field("project", "Project", "select", default, self.project_options(), required=True),
            Field("current", "Start it now (current)", "checkbox", False),
        ]
        self.push_screen(FormScreen(f"Turn {item.ref} into a task", fields), lambda v: v and self._to_task(item, v))

    def _to_task(self, item: Item, values: dict[str, Any]) -> None:
        def operation(**kw: Any) -> Item:
            project = get_project(self.ctx, values["project"])
            return items.to_task(self.ctx, item.id, project.id, current=values["current"], **kw)

        self._relocate(operation, "Turned into a task", f"Now in project {values['project']}.")

    def action_to_global(self) -> None:
        item = self.current_item()
        if item is not None:
            self._relocate(partial(items.to_idea, self.ctx, item.id, make_global=True), "Turned into a global idea")

    def action_promote(self) -> None:
        item = self.current_item()
        if item is None:
            return
        fields = [
            Field("slug", "Project slug", value=default_slug(item.title), required=True),
            Field("name", "Name", value=item.title, required=True),
            Field("repo", "Create a GitHub repository (optional)", placeholder="owner/name"),
            Field("private", "Private repository", "checkbox", True),
            Field("clone", f"Clone it to {self.ctx.config.clone_dir}", "checkbox", False),
        ]
        screen = FormScreen(f"Promote {item.ref} to a project", fields, submit="Promote")
        self.push_screen(screen, lambda values: values and self._promote(item, values))

    def _promote(self, item: Item, values: dict[str, Any]) -> None:
        report: dict[str, Any] = {}
        full_name = values["repo"]

        def operation(**kw: Any) -> Project:
            if full_name:
                issues.parse_full_name(full_name)
            return promote_idea(self.ctx, item.id, values["slug"], values["name"], report=report, **kw)

        def promoted(project: Project) -> None:
            lines = [f"Promoted {item.ref} to project {project.slug}.", relocation_text(report)]
            self.notify("\n".join(filter(None, lines)), markup=False)
            self.open_view(("project", project.slug))
            if full_name:
                self.create_repository(project, full_name, values["private"], values["clone"])

        self.perform(operation, promoted)

    def action_issue(self) -> None:
        item = self.current_item()
        if item is None:
            return
        links = [link for link in items.list_links(self.ctx, item.id) if link.kind in issues.GITHUB_LINK_KINDS]
        options = [("create", "Create a GitHub issue from this item…")]
        options += [(f"open:{index}", f"Open {link.kind} {link.display}") for index, link in enumerate(links)]
        screen = ChoiceScreen(f"Issues of {item.ref}", options)
        self.push_screen(screen, lambda choice: choice and self._issue_choice(item, links, choice))

    def _issue_choice(self, item: Item, links: list[Link], choice: str) -> None:
        if choice == "create":
            self._ask_issue(item)
        else:
            webbrowser.open(link_url(links[int(choice.split(":", 1)[1])]))

    def _ask_issue(self, item: Item) -> None:
        try:
            repo = issues.issue_draft(self.ctx, item.id)["repo"]
        except TaskerError:
            repo = ""
        fields = [
            Field("repo", "Repository", value=repo, required=True, placeholder="owner/repo"),
            Field("labels", "Labels (comma-separated)"),
        ]
        screen = FormScreen(f"Create an issue from {item.ref}", fields, submit="Preview")
        self.push_screen(screen, lambda values: values and self._preview_issue(item, values))

    def _preview_issue(self, item: Item, values: dict[str, Any]) -> None:
        labels = [label.strip() for label in values["labels"].split(",") if label.strip()]
        try:
            draft = issues.issue_draft(self.ctx, item.id, values["repo"], labels)
        except TaskerError as error:
            self.show_error(error)
            return

        def create(confirmed: bool) -> None:
            if confirmed:
                self.in_background(
                    lambda ctx: issues.create_issue(ctx, item.id, draft["repo"], draft["labels"]),
                    lambda link: self.notify(f"Created {link.display} and linked it to {item.ref}."),
                    "Creating the issue",
                )

        screen = ConfirmScreen(f"Create this issue in {draft['repo']}?", draft_markdown(draft), "Create issue")
        self.push_screen(screen, create)

    def action_refresh_github(self) -> None:
        project = self.current_project()

        def refresh(ctx: Any) -> tuple[int, list[str]]:
            if project is None:
                found = items.list_items(ctx, kind="idea", scope="global")
            else:
                found = items.list_items(ctx, project_id=project.id)
            links = [link for item in found for link in items.list_links(ctx, item.id)]
            github = [link for link in links if link.kind in issues.GITHUB_LINK_KINDS]
            return len(github), issues.refresh_states(ctx, github, max_age_seconds=0)

        def refreshed(result: tuple[int, list[str]]) -> None:
            count, warnings = result
            for warning in warnings:
                self.notify(warning, severity="warning", markup=False)
            if not warnings:
                self.notify(f"Refreshed {count} GitHub link{'s' if count != 1 else ''}.")

        self.in_background(refresh, refreshed, "Refreshing GitHub states")
