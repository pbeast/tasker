from pathlib import Path
from typing import Any

from textual.widgets import TabbedContent

from tasker.core import plans
from tasker.core.errors import TaskerError
from tasker.core.projects import ensure_context_file
from tasker.core.views import list_view
from tasker.tui.editor import edit_file
from tasker.tui.links import LinkOwner, read_document
from tasker.tui.render import escape_md
from tasker.tui.screens.document import DocumentScreen
from tasker.tui.screens.form import Field, FormScreen
from tasker.tui.widgets.detail import DetailPane
from tasker.tui.widgets.plans_table import PlansTable
from tasker.tui.widgets.sidebar import GLOBAL


def file_stamp(path: Path) -> tuple[int, int] | None:
    """Modification time and size of a file, None when it is gone: a change means the file was edited."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


class PlanActions:
    """Viewing documents; $EDITOR for item bodies, context.md, and plans; marking plans done and linking them."""

    shown_plan: tuple[Path, tuple[int, int] | None] | None = None

    def action_edit_text(self) -> None:
        if isinstance(self.focused, PlansTable):
            self.edit_plan()
        elif self.view == GLOBAL:
            self.edit_body()
        elif self.query_one(TabbedContent).active == "context":
            self.edit_context()
        elif self.query_one(TabbedContent).active == "plans":
            self.edit_plan()
        else:
            self.edit_body()

    def edit_context(self) -> None:
        def edit() -> None:
            project = self.current_project()
            edit_file(self, self.ctx.env, ensure_context_file(self.ctx, project))

        self.perform(edit)

    def plans_table(self) -> PlansTable:
        return self.query_one("#table-idea-plans" if self.view == GLOBAL else "#table-plans", PlansTable)

    def plan_owner(self) -> dict[str, Any]:
        if self.view == GLOBAL:
            return {"item_id": self.selected_ref()}
        return {"project": self.view[1]}

    def selected_plan(self) -> tuple[str, str] | None:
        selected = self.plans_table().selected_plan
        if selected is None:
            self.notify("Select a plan first.", severity="warning")
        return selected

    def view_document(self, path: Path, owner: LinkOwner) -> None:
        """Show a Markdown file read-only; a file that cannot be read gives an error and no viewer.

        A file already open in a viewer is brought back (the viewers above it close) instead of stacking another.
        """
        try:
            text = read_document(path)
        except TaskerError as error:
            self.show_error(error)
            return
        open_viewers = [s for s in self.screen_stack if isinstance(s, DocumentScreen) and s.path == path]
        if open_viewers:
            while self.screen is not open_viewers[0]:
                self.pop_screen()
            self.screen.show_text(text)
            return
        self.push_screen(DocumentScreen(path, owner, text))

    def show_plan_detail(self, detail: DetailPane) -> None:
        """Show the plan selected on the project's Plans tab, and remember its file so that edits show up."""
        selected = self.query_one("#table-plans", PlansTable).selected_plan
        if selected is None:
            detail.show("*No plan selected.*")
            return
        project = self.view[1]
        try:
            path = plans.plan_path(self.ctx, selected[1], project=project)[0]
            self.shown_plan = (path, file_stamp(path))
            text = read_document(path)
        except TaskerError as error:
            detail.show(f"*{escape_md(error.message)}*")
            return
        detail.link_owner = LinkOwner(project=project, base=path.parent)
        detail.show(text)

    def shown_plan_changed(self) -> bool:
        return self.shown_plan is not None and file_stamp(self.shown_plan[0]) != self.shown_plan[1]

    def open_plan(self) -> None:
        """View the selected plan (Enter on the plans list)."""
        selected = self.selected_plan()
        if selected is None:
            return
        owner = self.plan_owner()
        try:
            path = plans.plan_path(self.ctx, selected[1], **owner)[0]
        except TaskerError as error:
            self.show_error(error)
            return
        self.view_document(
            path, LinkOwner(item_id=owner.get("item_id"), project=owner.get("project"), base=path.parent)
        )

    def edit_plan(self) -> None:
        """Open the selected plan in $EDITOR (E on the plans list)."""
        selected = self.selected_plan()
        if selected is not None:
            owner = self.plan_owner()
            self.perform(lambda: edit_file(self, self.ctx.env, plans.plan_path(self.ctx, selected[1], **owner)[0]))

    def plan_done(self) -> None:
        selected = self.selected_plan()
        if selected is None:
            return
        state, name = selected
        if state != "active":
            self.notify(f"{name} is already executed.", severity="warning")
            return
        owner = self.plan_owner()
        self.perform(
            lambda: plans.done_plan(self.ctx, name, **owner),
            lambda path: self.notify(f"Moved {name} to {path.parent}.", markup=False),
        )

    def link_plan(self) -> None:
        selected = self.selected_plan()
        if selected is None:
            return
        name = selected[1]
        if self.view == GLOBAL:
            self._link_plan(self.selected_ref(), name)
            return
        entries = list_view(self.ctx, project=self.current_project())["items"]
        options = [(f"{entry['id']} {entry['title']}", entry["id"]) for entry in entries]
        fields = [Field("item", "Item", "select", self.last_item_ref, options, required=True)]
        screen = FormScreen(
            f"Link {name} to an item",
            fields,
            submit="Link",
            on_submit=lambda values, form: self._link_plan(values["item"], name, form),
        )
        self.push_screen(screen)

    def _link_plan(self, ref: str, name: str, form: FormScreen | None = None) -> None:
        self.perform(
            lambda: plans.link_plan(self.ctx, ref, name),
            lambda link: self.notify(f"Linked {name} to {ref}.", markup=False),
            form=form,
        )
