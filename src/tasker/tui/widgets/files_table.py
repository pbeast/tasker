from typing import Any

from textual import events
from textual.binding import Binding

from tasker.core.item_files import format_size
from tasker.tui.render import file_icon
from tasker.tui.widgets.columns import Column
from tasker.tui.widgets.detail_box import DetailBox
from tasker.tui.widgets.item_table import KeyedTable
from tasker.tui.widgets.resize import Divider, Resizable

EMPTY_HINT = "A attaches a file"
KEYS_HINT = "E edit · m move · x delete · c copy"


def file_key(entry: dict[str, Any]) -> str:
    return f"{entry['kind']}/{entry['name']}"


class FilesTable(Resizable, KeyedTable):
    """The files of the selected item, next to its details: its plans first, then its attachments.

    Enter or a double click opens the selected file; a single click only selects it.
    """

    BINDINGS = [
        Binding("E", "edit_plan", "Edit plan"),
        Binding("m", "move_file", "Move"),
        Binding("x", "delete_file", "Delete"),
        Binding("c", "copy_file_path", "Copy path"),
    ]

    def __init__(self, *, id: str | None = None) -> None:
        columns = [Column("", "kind", limit=2), Column("File", "name"), Column("Size", "size", limit=9)]
        super().__init__(columns, id=id)
        self.item_ref: str | None = None
        self.entries: dict[str, dict[str, Any]] = {}
        self._clicks = 0

    def dividers(self) -> dict[str, Divider]:
        box = self.parent
        assert isinstance(box, DetailBox)
        if box.under_list:
            return {"left": Divider(self, "files_width", -1), **box.outer_divider()}
        return {"top": Divider(self, "files_height", -1), **box.outer_divider()}

    def load(self, item_ref: str | None, entries: list[dict[str, Any]]) -> None:
        self.item_ref = item_ref
        self.entries = {file_key(entry): entry for entry in entries}
        self.border_title = f"Files of {item_ref}" if item_ref else "Files"
        self.border_subtitle = KEYS_HINT if entries else EMPTY_HINT
        icons = self.app.ctx.config.tui.icons
        rows = [
            (file_key(entry), [file_icon(entry["kind"], icons), entry["name"], format_size(entry["size"])])
            for entry in entries
        ]
        self.load_rows(rows)

    @property
    def selected_file(self) -> dict[str, Any] | None:
        key = self.selected_key
        return self.entries.get(key) if key is not None else None

    def _on_click(self, event: events.Click) -> None:
        # Textual runs DataTable's own click handler after this one; a click on the selected row selects it again.
        self._clicks = event.chain

    def on_key(self, event: events.Key) -> None:
        self._clicks = 0

    def on_data_table_row_selected(self, event: KeyedTable.RowSelected) -> None:
        event.stop()
        clicks, self._clicks = self._clicks, 0
        if clicks != 1:
            self.app.open_file()

    def action_edit_plan(self) -> None:
        self.app.edit_plan()

    def action_move_file(self) -> None:
        self.app.move_file()

    def action_delete_file(self) -> None:
        self.app.delete_file()

    def action_copy_file_path(self) -> None:
        self.app.copy_file_path()
