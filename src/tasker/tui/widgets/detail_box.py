from textual.containers import Container

from tasker.tui.widgets.resize import Divider


class DetailBox(Container):
    """The details of an item and its files: right of the list, or under it."""

    def __init__(self, *children, id: str | None = None) -> None:
        super().__init__(*children, id=id, classes="detail-box")
        self.under_list = False

    def outer_divider(self) -> dict[str, Divider]:
        """Between the list and this box: a border that both of its panels share."""
        if self.under_list:
            return {"top": Divider(self, "detail_height", -1)}
        return {"left": Divider(self, "detail_width", -1)}
