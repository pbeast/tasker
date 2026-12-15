from typing import Any

from textual import events
from textual.binding import Binding

from tasker.core.attachments import format_size
from tasker.tui.widgets.columns import Column
from tasker.tui.widgets.item_table import KeyedTable

EMPTY_HINT = "A attaches a file"
KEYS_HINT = "x delete · c copy path"


class AttachmentsTable(KeyedTable):
    """The files of the selected item, next to its details.

    Enter or a double click opens the selected file in the system's app; a single click only selects it.
    """

    BINDINGS = [
        Binding("x", "delete_attachment", "Delete"),
        Binding("c", "copy_attachment_path", "Copy path"),
    ]

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__([Column("File", "name"), Column("Size", "size", limit=9)], id=id)
        self.item_ref: str | None = None
        self.paths: dict[str, str] = {}
        self._clicks = 0

    def load(self, item_ref: str | None, entries: list[dict[str, Any]]) -> None:
        self.item_ref = item_ref
        self.paths = {entry["name"]: entry["path"] for entry in entries}
        self.border_title = f"Attachments of {item_ref}" if item_ref else "Attachments"
        self.border_subtitle = KEYS_HINT if entries else EMPTY_HINT
        self.load_rows([(entry["name"], [entry["name"], format_size(entry["size"])]) for entry in entries])

    @property
    def selected_path(self) -> str | None:
        key = self.selected_key
        return self.paths.get(key) if key is not None else None

    def _on_click(self, event: events.Click) -> None:
        # Textual runs DataTable's own click handler after this one; a click on the selected row selects it again.
        self._clicks = event.chain

    def on_key(self, event: events.Key) -> None:
        self._clicks = 0

    def on_data_table_row_selected(self, event: KeyedTable.RowSelected) -> None:
        event.stop()
        clicks, self._clicks = self._clicks, 0
        if clicks != 1:
            self.app.open_attachment()

    def action_delete_attachment(self) -> None:
        self.app.delete_attachment()

    def action_copy_attachment_path(self) -> None:
        self.app.copy_attachment_path()
