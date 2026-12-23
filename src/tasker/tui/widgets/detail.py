from rich.cells import cell_len
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static

from tasker.tui.links import LinkOwner, TaskerMarkdown
from tasker.tui.widgets.detail_box import DetailBox
from tasker.tui.widgets.resize import Divider, Resizable

TITLE = "Details"
LAYOUT_BUTTON = "⇵"
# Border cells around the title: corner, rule, and a space on each side of the title and of the button.
_FRAME_CELLS = 8


class DetailPane(Resizable, VerticalScroll):
    """Rendered Markdown of the selected item or plan; the button at the right of the top border switches the layout.

    `link_owner` says where links in a shown plan resolve; None means the selected item.
    """

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.source = ""
        self.link_owner: LinkOwner | None = None
        self.border_title = TITLE

    def compose(self) -> ComposeResult:
        yield Static(id="detail-header")
        yield TaskerMarkdown()

    def dividers(self) -> dict[str, Divider]:
        box = self.parent
        assert isinstance(box, DetailBox)
        files = box.children[1]
        if not files.display:
            return box.outer_divider()
        if box.under_list:
            return {**box.outer_divider(), "right": Divider(files, "files_width", -1)}
        return {**box.outer_divider(), "bottom": Divider(files, "files_height", -1)}

    def _mark_edge(self, edge: str | None) -> None:
        super()._mark_edge(edge)
        self.update_title()  # it draws most of the top border

    def on_resize(self, event: events.Resize) -> None:
        self.update_title()

    def update_title(self) -> None:
        """Put the layout button at the right end of the top border by filling the gap with the border's rule."""
        fill = self.outer_size.width - cell_len(TITLE) - cell_len(LAYOUT_BUTTON) - _FRAME_CELLS
        if fill < 1:
            self.border_title = TITLE
            return
        color, rule = ("$accent", "━") if self.marked_edge == "top" else ("$primary-darken-2", "─")
        self.border_title = f"{TITLE} [{color}]{rule * fill}[/] [@click=app.toggle_layout]{LAYOUT_BUTTON}[/]"

    def show(self, source: str, header: Text | None = None, body: str | None = None) -> None:
        """Show `source` as Markdown, or a styled `header` above the Markdown `body`; `source` identifies the view."""
        if source == self.source:
            return
        self.source = source
        heading = self.query_one("#detail-header", Static)
        heading.display = header is not None
        heading.update(header or "")
        self.query_one(TaskerMarkdown).update(source if body is None else body)
