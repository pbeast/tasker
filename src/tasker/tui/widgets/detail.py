from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Markdown


class DetailPane(VerticalScroll):
    """Rendered Markdown of the selected item."""

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.source = ""
        self.border_title = "Details"

    def compose(self) -> ComposeResult:
        yield Markdown()

    def show(self, markdown: str) -> None:
        if markdown == self.source:
            return
        self.source = markdown
        self.query_one(Markdown).update(markdown)
