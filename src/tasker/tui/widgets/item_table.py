from typing import Any

from textual import events
from textual.binding import Binding
from textual.coordinate import Coordinate
from textual.widgets import DataTable

from tasker.tui.render import COLUMNS, cell, value_style
from tasker.tui.widgets.columns import Column, column_widths, fit


class KeyedTable(DataTable):
    """A row-cursor table whose rows are identified by string keys; reloading keeps the selected key.

    Column widths follow the table's width, so all columns stay visible and long text ends with an ellipsis.
    """

    def __init__(self, columns: list[Column], *, id: str | None = None) -> None:
        super().__init__(cursor_type="row", zebra_stripes=True, id=id)
        self.column_spec = columns
        self._rows: list[tuple[str, list[str]]] = []
        self._laid_out_for = -1

    def on_mount(self) -> None:
        self._render_rows(None)

    def on_resize(self, event: events.Resize) -> None:
        if self._available() != self._laid_out_for:
            self._render_rows(None)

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

    def cell_style(self, key: str, value: str) -> str:
        return ""

    def restyle(self) -> None:
        self._render_rows(None)

    def load_rows(self, rows: list[tuple[str, list[str]]], select: str | None = None) -> None:
        self._rows = rows
        self._render_rows(select)

    def _available(self) -> int:
        scrolls = len(self._rows) + 1 > self.size.height
        return self.size.width - (self.styles.scrollbar_size_vertical if scrolls else 0) if self.size.width else 0

    def _render_rows(self, select: str | None) -> None:
        keep = select or self.selected_key
        position = self.cursor_row
        available = self._available()
        self._laid_out_for = available
        widths = column_widths(self.column_spec, [cells for _, cells in self._rows], available, self.cell_padding)
        self.clear(columns=True)
        for column, width in zip(self.column_spec, widths, strict=True):
            self.add_column(column.label, width=width, key=column.key)
        for key, cells in self._rows:
            fitted = (
                fit(value, width, self.cell_style(column.key, value))
                for column, value, width in zip(self.column_spec, cells, widths, strict=True)
            )
            self.add_row(*fitted, key=key)
        if not (keep and self.select_key(keep)) and self.row_count:
            self.move_cursor(row=min(position, self.row_count - 1))


class ItemTable(KeyedTable):
    def __init__(self, layout: str, *, id: str | None = None) -> None:
        super().__init__(COLUMNS[layout], id=id)
        self.list_layout = layout

    def cell_style(self, key: str, value: str) -> str:
        return value_style(key, value, self.app.current_theme)

    def load(self, entries: list[dict[str, Any]], select: str | None = None) -> None:
        icons = self.app.ctx.config.tui.icons
        rows = [
            (entry["id"], [cell(entry, column.key, self.list_layout, icons) for column in self.column_spec])
            for entry in entries
        ]
        self.load_rows(rows, select)

    def on_data_table_row_selected(self, event: KeyedTable.RowSelected) -> None:
        event.stop()
        self.app.action_work()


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
