from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any, TypeVar

from rich.cells import cell_len
from textual import events
from textual.app import App, ComposeResult, SystemCommand
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import (
    Button,
    ContentSwitcher,
    Footer,
    Header,
    Markdown,
    Static,
    Tab,
    TabbedContent,
    TabPane,
    Tree,
)

from tasker.core.config import save_config
from tasker.core.context import Context
from tasker.core.db import data_version
from tasker.core.errors import Ambiguous, NotFound, TaskerError
from tasker.core.items import get_item
from tasker.core.models import Project
from tasker.core.plans import list_plans
from tasker.core.projects import get_project, get_project_by_id, list_projects
from tasker.core.updates import UpdateChecker
from tasker.core.views import context_view, list_view, show_view
from tasker.tui.attachment_actions import AttachmentActions
from tasker.tui.item_actions import ItemActions
from tasker.tui.keys import TABS, bindings
from tasker.tui.links import LinkOwner, TaskerMarkdown, resolve_href
from tasker.tui.plan_actions import PlanActions
from tasker.tui.project_actions import ProjectActions
from tasker.tui.render import detail_header, detail_markdown
from tasker.tui.screens.choice import ChoiceScreen
from tasker.tui.screens.document import DocumentScreen
from tasker.tui.screens.form import FormScreen
from tasker.tui.screens.help import HelpScreen
from tasker.tui.widgets.attachments_table import AttachmentsTable
from tasker.tui.widgets.detail import DetailPane
from tasker.tui.widgets.item_table import DoneTable, ItemTable, KeyedTable
from tasker.tui.widgets.plans_table import PlansTable
from tasker.tui.widgets.sidebar import GLOBAL, Sidebar, View
from tasker.tui.work_actions import WorkActions

T = TypeVar("T")

ITEM_TABS = ("current", "backlog", "ideas", "done")
RESET_LABEL = "✕ Reset filter"
POLL_SECONDS = 1.0


def reset_button(id: str) -> Button:
    """A mouse shortcut for clearing a list's filter; it never takes focus, so the list keeps its keys."""
    button = Button(RESET_LABEL, id=id, compact=True)
    button.can_focus = False
    return button


class TaskerApp(ItemActions, PlanActions, AttachmentActions, ProjectActions, WorkActions, App[None]):
    TITLE = "tasker"
    CSS_PATH = Path(__file__).with_name("tasker.tcss")
    BINDINGS = bindings()
    MAIN_ACTIONS = frozenset(binding.action.split("(")[0] for binding in BINDINGS)

    def __init__(self, ctx: Context, project: str | None = None, unresolved: Path | None = None) -> None:
        """Open `project`, or global ideas; `unresolved` is a folder that resolved to no project, shown in a banner."""
        super().__init__()
        self.ctx = ctx
        self.view: View = ("project", project) if project else GLOBAL
        self.no_project_for = unresolved
        self.last_item_ref: str | None = None
        self._data_version: int | None = None
        self._context_text: str | None = None
        if ctx.config.tui.theme in self.available_themes:
            self.theme = ctx.config.tui.theme

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="body"):
            yield Sidebar(id="sidebar")
            with ContentSwitcher(id="views", initial="project-view"):
                with Container(id="project-view"):
                    with Container(id="project-tabs-box"):
                        with Horizontal(id="project-filter-bar", classes="filter-bar"):
                            yield Static(classes="filter-bar-spacer")
                            yield reset_button("reset-filter-strip")
                        with TabbedContent(id="project-tabs"):
                            with TabPane("Current", id="current"):
                                yield ItemTable("current", id="table-current")
                            with TabPane("Backlog", id="backlog"):
                                yield ItemTable("backlog", id="table-backlog")
                            with TabPane("Ideas", id="ideas"):
                                yield ItemTable("ideas", id="table-ideas")
                            with TabPane("Done", id="done"):
                                yield DoneTable(id="table-done")
                            with TabPane("Context", id="context"), VerticalScroll():
                                yield TaskerMarkdown(id="context-text")
                            with TabPane("Plans", id="plans"):
                                yield PlansTable(id="table-plans")
                        yield reset_button("reset-filter")
                    with Container(id="detail-box", classes="detail-box"):
                        yield DetailPane(id="detail")
                        yield AttachmentsTable(id="detail-files")
                with Vertical(id="global-view"):
                    yield Static("", id="no-project", markup=False)
                    with Horizontal(id="global-filter-bar", classes="filter-bar"):
                        yield Static(classes="filter-bar-spacer")
                        yield reset_button("reset-filter-global")
                    with Container(id="global-grid"):
                        yield ItemTable("global", id="table-global")
                        with Container(id="idea-detail-box", classes="detail-box"):
                            yield DetailPane(id="idea-detail")
                            yield AttachmentsTable(id="idea-files")
                        yield PlansTable(id="table-idea-plans")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#table-idea-plans", PlansTable).border_title = "Plans of the selected idea"
        self.apply_layout()
        self._size_side_column(self.size.width)
        self.reload()
        self.focus_view()
        self.set_interval(POLL_SECONDS, self.poll_changes)
        self.run_worker(self._check_updates, name="update check", group="updates", thread=True, exit_on_error=False)

    def _check_updates(self) -> None:
        update = UpdateChecker.for_context(self.ctx).check()
        if update is not None:
            message = f"tasker {update.latest} is available (you have {update.current}).\nUpgrade: {update.command}"
            self.call_from_thread(self.notify, message, title="Update", markup=False, timeout=15)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return not (action in self.MAIN_ACTIONS and isinstance(self.screen, ModalScreen))

    def current_project(self) -> Project | None:
        return get_project(self.ctx, self.view[1]) if self.view[0] == "project" else None

    def active_tab(self) -> str | None:
        return self.query_one(TabbedContent).active if self.view != GLOBAL else None

    def item_table(self) -> ItemTable | None:
        if self.view == GLOBAL:
            return self.query_one("#table-global", ItemTable)
        tab = self.active_tab()
        return self.query_one(f"#table-{tab}", ItemTable) if tab in ITEM_TABS else None

    def selected_ref(self) -> str | None:
        table = self.item_table()
        return table.selected_key if table else None

    def reload(self) -> None:
        try:
            self._reload()
        except TaskerError as error:
            self.show_error(error)
        self._data_version = data_version(self.ctx.conn)

    def _reload(self) -> None:
        ctx = self.ctx
        projects = list_projects(ctx, include_archived=True)
        if self.view != GLOBAL and self.view[1] not in {p["slug"] for p in projects}:
            self.view = GLOBAL
        global_ideas = list_view(ctx, kind="idea", scope="global")["items"]
        self.query_one(Sidebar).load(len(global_ideas), projects, self.view)
        switcher = self.query_one(ContentSwitcher)
        banner = self.query_one("#no-project", Static)
        banner.display = self.no_project_for is not None
        if self.no_project_for is not None:
            banner.update(
                f"No project for {self.no_project_for}. Press p to attach this folder to a project or create one."
            )
        if self.view == GLOBAL:
            switcher.current = "global-view"
            self.sub_title = "Global ideas"
            self.query_one("#table-global", ItemTable).load(global_ideas)
        else:
            switcher.current = "project-view"
            project = get_project(ctx, self.view[1])
            self.sub_title = f"{project.name} ({project.slug}, {project.status})"
            self._load_project(project)
        self.update_detail()
        self.update_reset_buttons()

    def _load_project(self, project: Project) -> None:
        ctx = self.ctx
        data = context_view(ctx, project, offline=True)
        self.query_one("#table-current", ItemTable).load(
            [entry for group in data["current"] for entry in group["items"]]
        )
        self.query_one("#table-backlog", ItemTable).load(data["backlog"])
        self.query_one("#table-ideas", ItemTable).load(list_view(ctx, kind="idea", project=project)["items"])
        done_table = self.query_one("#table-done", DoneTable)
        closed = list_view(ctx, statuses=done_table.statuses, project=project)["items"]
        done_table.load(sorted(closed, key=lambda entry: entry["closed_at"] or "", reverse=True))
        text = data["context"].strip() or "*No context yet. Press `E` to write `context.md`.*"
        if text != self._context_text:
            self._context_text = text
            self.query_one("#context-text", TaskerMarkdown).update(text)
        self.query_one("#table-plans", PlansTable).load(list_plans(ctx, project=project.slug))

    def detail_pane(self) -> DetailPane:
        return self.query_one("#idea-detail" if self.view == GLOBAL else "#detail", DetailPane)

    def apply_layout(self) -> None:
        """Place the details right of or under the views, as configured; global ideas have their own setting."""
        settings = self.ctx.config.tui
        self.query_one("#project-view").set_class(settings.detail == "bottom", "-detail-bottom")
        grid = self.query_one("#global-grid")
        grid.set_class(settings.idea_detail == "bottom", "-detail-bottom")
        side = "#table-idea-plans" if settings.idea_detail == "bottom" else "#idea-detail-box"
        grid.move_child(self.query_one(side), after=self.query_one("#table-global"))

    def on_resize(self, event: events.Resize) -> None:
        self._size_side_column(event.size.width)
        self.call_after_refresh(self.update_reset_buttons)

    def _size_side_column(self, screen_width: int) -> None:
        """Size the side column of global ideas like the details of a project: 28% of the screen, 30 to 60 cells."""
        width = min(max(round(screen_width * 0.28), 30), 60)
        self.query_one("#global-grid").styles.grid_columns = f"1fr {width}"

    def action_toggle_layout(self) -> None:
        settings = self.ctx.config.tui
        name = "idea_detail" if self.view == GLOBAL else "detail"
        position = "right" if getattr(settings, name) == "bottom" else "bottom"
        setattr(settings, name, position)
        self.apply_layout()
        self._save_config("The layout")

    def get_system_commands(self, screen: Screen) -> Iterable[SystemCommand]:
        yield from super().get_system_commands(screen)
        yield SystemCommand(
            "Details layout", "Show the details right of or under the list (L)", self.action_toggle_layout
        )

    def update_detail(self) -> None:
        detail = self.detail_pane()
        detail.link_owner = None
        self.shown_plan = None
        if self.active_tab() == "plans":
            self.load_files(None)
            self.show_plan_detail(detail)
            return
        ref = self.selected_ref()
        idea_plans = None
        files_ref = None
        if ref is None:
            detail.show("*No item selected.*")
        else:
            try:
                view = show_view(self.ctx, ref, offline=True)
                detail.show(
                    detail_markdown(view),
                    detail_header(view, self.current_theme),
                    detail_markdown(view, header=False),
                )
            except NotFound:
                detail.show("*The item no longer exists.*")
            else:
                self.last_item_ref = ref
                files_ref = view["item"]["id"]
                if self.view == GLOBAL:
                    idea_plans = list_plans(self.ctx, idea_id=ref)
        self.load_files(files_ref)
        if self.view == GLOBAL:
            self.query_one("#table-idea-plans", PlansTable).load(idea_plans)

    def poll_changes(self) -> None:
        if data_version(self.ctx.conn) != self._data_version:
            self.reload()
        elif self.shown_plan_changed():
            self.update_detail()

    def open_view(self, view: View, tab: str | None = None, select: str | None = None) -> None:
        self.view = view
        if tab is not None:
            self.query_one(TabbedContent).active = tab
        self.reload()
        if select is not None:
            table = self.item_table()
            if table is not None and table.select_key(select):
                self.update_detail()
        self.query_one(Sidebar).highlight(view)

    def focus_view(self) -> None:
        table = self.item_table()
        if table is None and self.active_tab() == "plans":
            table = self.query_one("#table-plans", PlansTable)
        if table is not None:
            table.focus()

    def jump_to(self, ref: str) -> None:
        item = get_item(self.ctx, ref)
        if item.project_id is None:
            if not item.is_open:
                self.notify(f"{item.ref} is a {item.status} global idea; closed global ideas are not listed.")
            self.open_view(GLOBAL, select=item.ref)
        else:
            slug = get_project_by_id(self.ctx, item.project_id).slug
            tab = {"current": "current", "backlog": "backlog", "open": "ideas"}.get(item.status, "done")
            if tab == "done":
                self.query_one("#table-done", DoneTable).show_all()
            self.open_view(("project", slug), tab=tab, select=item.ref)
        self.focus_view()

    def on_tree_node_highlighted(self, event: Tree.NodeHighlighted) -> None:
        view = event.node.data
        if self.query_one(Sidebar).has_focus and view and view[0] in ("global", "project") and view != self.view:
            self.open_view(view)

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        view = event.node.data
        if view and view[0] in ("global", "project"):
            if view != self.view:
                self.open_view(view)
            self.focus_view()

    def on_data_table_row_highlighted(self, event: ItemTable.RowHighlighted) -> None:
        table = event.data_table
        if table is self.item_table() or (table.id == "table-plans" and self.active_tab() == "plans"):
            self.update_detail()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        # The context is no item, so its tab gets the details' room too.
        self.query_one("#detail-box").display = event.pane.id != "context"
        self.update_detail()
        self.refresh_bindings()
        self.update_reset_buttons()

    def update_reset_buttons(self) -> None:
        """Show a reset button only while its table (the active tab's, or the global ideas) has a filter.

        In a project the button floats at the right end of the tab row; when the tabs leave no room for it, it moves
        to a strip above them instead of covering a tab.
        """
        table = self.item_table() if self.view != GLOBAL else None
        filtered = bool(table and table.filter)
        fits = self._reset_fits_tab_row()
        self.query_one("#reset-filter", Button).display = filtered and fits
        self.query_one("#project-filter-bar").display = filtered and not fits
        self.query_one("#reset-filter-strip", Button).display = filtered and not fits
        filtered_global = bool(self.query_one("#table-global", ItemTable).filter)
        self.query_one("#global-filter-bar").display = filtered_global
        self.query_one("#reset-filter-global", Button).display = filtered_global

    def _reset_fits_tab_row(self) -> bool:
        box = self.query_one("#project-tabs-box").region
        tabs = [tab.region for tab in self.query_one("#project-tabs").query(Tab)]
        if not box.width or not tabs:
            return True
        used = max(tab.right for tab in tabs) - box.x
        return box.width - used >= cell_len(RESET_LABEL) + 3  # the button's padding and a gap after the last tab

    def on_item_table_view_changed(self, event: ItemTable.ViewChanged) -> None:
        self.update_reset_buttons()
        self.update_detail()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "reset-filter-global":
            table: ItemTable | None = self.query_one("#table-global", ItemTable)
        elif event.button.id in ("reset-filter", "reset-filter-strip"):
            table = self.item_table()
        else:
            return
        if table is not None:
            table.set_filter({})
            table.focus()

    def watch_theme(self, theme: str) -> None:
        self._remember_theme(theme)
        if not self.screen_stack:
            return
        for table in self.query(KeyedTable):
            table.restyle()
        for detail in self.query(DetailPane):
            detail.source = ""
            self.update_detail()

    def _remember_theme(self, theme: str) -> None:
        config = self.ctx.config
        if config.tui.theme == theme:
            return
        config.tui.theme = theme
        self._save_config("The theme")

    def _save_config(self, what: str) -> None:
        try:
            save_config(self.ctx.config)
        except OSError as error:
            self.notify(f"{what} was not saved: {error}", severity="warning")

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_tab(self, tab: str) -> None:
        if self.view == GLOBAL:
            return
        self.query_one(TabbedContent).active = tab
        self.focus_view()

    def action_next_tab(self) -> None:
        current = self.active_tab()
        if current is not None:
            self.action_tab(TABS[(TABS.index(current) + 1) % len(TABS)])

    def open_link(self, href: str, owner: LinkOwner) -> None:
        """Open a clicked link: web URLs in the browser, plans and local documents in the viewer."""
        try:
            target = resolve_href(self.ctx, href, owner, Path.cwd())
        except TaskerError as error:
            message = error.message + (f"\n{error.hint}" if error.hint else "")
            self.notify(message, severity="warning", markup=False)
            return
        if target.url is not None:
            self.open_url(target.url)
        elif target.path is not None:
            self.view_document(target.path, replace(owner, base=target.path.parent))

    def on_markdown_link_clicked(self, event: Markdown.LinkClicked) -> None:
        event.stop()
        if event.href.startswith("#"):
            event.markdown.goto_anchor(event.href[1:])
            return
        if isinstance(self.screen, DocumentScreen):
            owner = self.screen.owner
        elif event.markdown.id == "context-text":
            project = self.current_project()
            owner = LinkOwner(project=project.slug if project else None)
        else:
            pane = next((node for node in event.markdown.ancestors if isinstance(node, DetailPane)), None)
            owner = pane and pane.link_owner or LinkOwner(item_id=self.selected_ref() or self.last_item_ref)
        self.open_link(event.href, owner)

    def show_error(self, error: BaseException, form: FormScreen | None = None) -> None:
        """Show the error in `form` while it is open, so the user can fix the values; otherwise as a notification."""
        if isinstance(error, TaskerError):
            message = error.message + (f"\n{error.hint}" if error.hint else "")
        else:
            message = f"{type(error).__name__}: {error}"
        if form is not None and form in self.screen_stack:
            form.fail(message)
            return
        self.notify(message, title="Error", severity="error", markup=False, timeout=10)

    def close_form(self, form: FormScreen | None) -> None:
        """Close `form` after its operation succeeded (unless the user already closed it)."""
        if form is not None and self.screen is form:
            form.dismiss(None)

    def after_write(self) -> None:
        ctx = self.ctx
        if not ctx.wrote:
            return
        try:
            for hook in ctx.after_write:
                hook(ctx)
        except Exception as error:
            self.show_error(error)
        finally:
            ctx.wrote = False

    def perform(
        self,
        operation: Callable[..., T],
        on_success: Callable[[T], None] | None = None,
        *,
        plans: str | None = None,
        form: FormScreen | None = None,
    ) -> None:
        """Run a core operation on the app's connection, then the write hooks, then reload.

        An Ambiguous error that offers options (shared plans) asks for one and runs the operation again with it
        as the `plans` argument. With `form` (the form the operation was submitted from), the form closes when the
        operation succeeds, before `on_success`, and shows the error when it fails.
        """
        try:
            try:
                result = operation() if plans is None else operation(plans=plans)
            except Ambiguous as error:
                options = [entry for entry in error.candidates if "option" in entry]
                if not options or plans is not None:
                    self.show_error(error, form)
                    return

                def retry(choice: str) -> None:
                    self.perform(operation, on_success, plans=choice, form=form)

                self._ask_option(error, options, retry)
                return
            except Exception as error:
                self.show_error(error, form)
                return
            self.close_form(form)
            if on_success is not None:
                on_success(result)
        except Exception as error:
            self.show_error(error)
        finally:
            self.after_write()
            self.reload()

    def _ask_option(self, error: Ambiguous, options: list[dict], retry: Callable[[str], None]) -> None:
        details = [
            ", ".join(f"{key}: {value}" for key, value in entry.items())
            for entry in error.candidates
            if "option" not in entry
        ]
        note = "\n".join([error.message, *details])
        choices = [(entry["option"], f"{entry['option']}: {entry.get('effect', '')}") for entry in options]
        self.push_screen(ChoiceScreen("Choose how to continue", choices, note), lambda c: c and retry(c))

    def in_background(
        self,
        operation: Callable[[Context], T],
        on_success: Callable[[T], None] | None = None,
        name: str = "",
        *,
        form: FormScreen | None = None,
    ) -> None:
        """Run a GitHub operation in a worker thread on its own connection; the UI stays responsive.

        With `form`, the form shows the progress and stays open until the operation succeeds; it shows the error if
        the operation fails.
        """
        main = self.ctx
        github = main.gh

        def work() -> None:
            ctx = Context(
                config=main.config,
                cwd=main.cwd,
                env=main.env,
                clock=main.clock,
                github=github,
                after_write=list(main.after_write),
            )
            try:
                result = operation(ctx)
            except Exception as error:
                self.call_from_thread(self.show_error, error, form)
                return
            finally:
                try:
                    ctx.finish()
                except Exception as error:
                    self.call_from_thread(self.show_error, error)
            self.call_from_thread(self._background_done, on_success, result, form)

        status = f"{name}…" if name else "Working…"
        if form is not None:
            form.working(status)
        else:
            self.notify(status, timeout=3)
        self.run_worker(work, name=name, group="github", thread=True, exit_on_error=False)

    def _background_done(self, on_success: Callable[[Any], None] | None, result: Any, form: FormScreen | None) -> None:
        self.close_form(form)
        if on_success is not None:
            try:
                on_success(result)
            except Exception as error:
                self.show_error(error)
        self.reload()
