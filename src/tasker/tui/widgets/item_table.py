from typing import Any

from textual.binding import Binding
from textual.coordinate import Coordinate
from textual.widgets import DataTable

from tasker.tui.render import COLUMNS, cell


class KeyedTable(DataTable):
    """A row-cursor table whose rows are identified by string keys; reloading keeps the selected key."""

    def __init__(self, columns: list[tuple[str, str]], *, id: str | None = None) -> None:
        super().__init__(cursor_type="row", zebra_stripes=True, id=id)
        self.column_spec = columns

    def on_mount(self) -> None:
        for label, key in self.column_spec:
            self.add_column(label, key=key)

    @property
    def selected_key(self) -> str | None:
        if not self.row_count:
            return None
        return self.coordinate_to_cell_key(Coordinate(self.cursor_row, 0)).row_key.value

    def keys(self) -> list[str]:
        return [row.key.value for row in self.ordered_rows]

    def select_key(self, key: str) -> bool:
        if key not in self.keys():
            return False
        self.move_cursor(row=self.get_row_index(key))
        return True

    def load_rows(self, rows: list[tuple[str, list[Any]]], select: str | None = None) -> None:
        keep = select or self.selected_key
        position = self.cursor_row
        self.clear()
        for key, cells in rows:
            self.add_row(*cells, key=key)
        if not (keep and self.select_key(keep)) and self.row_count:
            self.move_cursor(row=min(position, self.row_count - 1))


class ItemTable(KeyedTable):
    def __init__(self, layout: str, *, id: str | None = None) -> None:
        super().__init__(COLUMNS[layout], id=id)

    def load(self, entries: list[dict[str, Any]], select: str | None = None) -> None:
        rows = [(entry["id"], [cell(entry, key) for _, key in self.column_spec]) for entry in entries]
        self.load_rows(rows, select)


class DoneTable(ItemTable):
    FILTERS = (("all", ("done", "cancelled", "promoted")), ("done", ("done",)), ("cancelled", ("cancelled",)))
    BINDINGS = [Binding("f", "toggle_filter", "Filter")]

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__("done", id=id)
        self.filter_index = 0
        self.border_title = self._title()

    def _title(self) -> str:
        return f"Showing: {self.filter_name} (f to filter)"

    @property
    def statuses(self) -> list[str]:
        return list(self.FILTERS[self.filter_index][1])

    @property
    def filter_name(self) -> str:
        return self.FILTERS[self.filter_index][0]

    def show_all(self) -> None:
        self.filter_index = 0
        self.border_title = self._title()

    def action_toggle_filter(self) -> None:
        self.filter_index = (self.filter_index + 1) % len(self.FILTERS)
        self.border_title = self._title()
        self.app.reload()
