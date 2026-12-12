from rich.text import Text
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Markdown, Static


class DetailPane(VerticalScroll):
    """Rendered Markdown of the selected item."""

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.source = ""
        self.border_title = "Details"

    def compose(self) -> ComposeResult:
        yield Static(id="detail-header")
        yield Markdown()

    def show(self, source: str, header: Text | None = None, body: str | None = None) -> None:
        """Show `source` as Markdown, or a styled `header` above the Markdown `body`; `source` identifies the view."""
        if source == self.source:
            return
        self.source = source
        heading = self.query_one("#detail-header", Static)
        heading.display = header is not None
        heading.update(header or "")
        self.query_one(Markdown).update(source if body is None else body)
