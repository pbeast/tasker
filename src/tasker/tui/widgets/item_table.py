from typing import Any

from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.coordinate import Coordinate
from textual.geometry import Region
from textual.message import Message
from textual.widgets import DataTable

from tasker.core.config import TUI_TABLES
from tasker.tui import ordering
from tasker.tui.ordering import Filter, Sort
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

    def column_label(self, column: Column) -> str | Text:
        return column.label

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
        labels = [self.column_label(column) for column in self.column_spec]
        widths = column_widths(
            self.column_spec, [cells for _, cells in self._rows], available, self.cell_padding, labels
        )
        self.clear(columns=True)
        for column, label, width in zip(self.column_spec, labels, widths, strict=True):
            self.add_column(label, width=width, key=column.key)
        for key, cells in self._rows:
            fitted = (
                fit(value, width, self.cell_style(column.key, value))
                for column, value, width in zip(self.column_spec, cells, widths, strict=True)
            )
            self.add_row(*fitted, key=key)
        if not (keep and self.select_key(keep)) and self.row_count:
            self.move_cursor(row=min(position, self.row_count - 1))


# The column the default order of a list follows (most urgent first); Current is grouped by Group in the order the
# groups first appeared, so it has none.
DEFAULT_ORDER = {"backlog": "priority", "ideas": "priority", "global": "priority"}


class ItemTable(KeyedTable):
    """An item list; Current, Backlog, Ideas, and Global ideas can be sorted and filtered by Sev, Prio, and Group,
    Current and Backlog also by type (the icon column)."""

    class ViewChanged(Message):
        """The sort or the filter of `table` changed."""

        def __init__(self, table: "ItemTable") -> None:
            super().__init__()
            self.table = table

    def __init__(self, layout: str, *, id: str | None = None) -> None:
        super().__init__(COLUMNS[layout], id=id)
        self.list_layout = layout
        self.sortable = layout in TUI_TABLES
        present = {column.key for column in self.column_spec}
        self.keys_available = tuple(key for key in ordering.COLUMN_KEYS if key in present)
        self.entries: list[dict[str, Any]] = []

    def on_mount(self) -> None:
        """Runs before KeyedTable.on_mount (Textual calls the handler of every class in the MRO)."""
        self._update_title()

    @property
    def sort(self) -> Sort | None:
        if not self.sortable:
            return None
        return ordering.parse_sort(getattr(self.app.ctx.config.tui, f"sort_{self.list_layout}"), self.keys_available)

    @property
    def filter(self) -> Filter:
        if not self.sortable:
            return {}
        text = getattr(self.app.ctx.config.tui, f"filter_{self.list_layout}")
        return ordering.parse_filter(text, self.keys_available)

    def set_sort(self, sort: Sort | None) -> None:
        setattr(self.app.ctx.config.tui, f"sort_{self.list_layout}", ordering.format_sort(sort))
        self.app._save_config("The sort")
        self._changed()

    def set_filter(self, flt: Filter) -> None:
        setattr(self.app.ctx.config.tui, f"filter_{self.list_layout}", ordering.format_filter(flt))
        self.app._save_config("The filter")
        self._changed()

    def _changed(self) -> None:
        self._update_title()
        self.load(self.entries)
        self.post_message(self.ViewChanged(self))

    def _update_title(self) -> None:
        if self.sortable:
            self.border_title = ordering.filter_title(self.filter)

    def column_label(self, column: Column) -> str | Text:
        if not self.sortable or column.key not in self.keys_available:
            return column.label
        return ordering.header_label(
            column.label, column.key, self.sort, self.filter, DEFAULT_ORDER.get(self.list_layout)
        )

    def cell_style(self, key: str, value: str) -> str:
        return value_style(key, value, self.app.current_theme)

    def load(self, entries: list[dict[str, Any]], select: str | None = None) -> None:
        self.entries = entries
        if self.sortable:
            entries = ordering.apply(entries, self.sort, self.filter)
        icons = self.app.ctx.config.tui.icons
        rows = [
            (entry["id"], [cell(entry, column.key, self.list_layout, icons) for column in self.column_spec])
            for entry in entries
        ]
        self.load_rows(rows, select)

    def header_region(self, key: str) -> Region:
        """The screen region of the header cell of the column `key`."""
        x = self.content_region.x - round(self.scroll_x)
        for column in self.ordered_columns:
            width = column.get_render_width(self)
            if column.key.value == key:
                return Region(x, self.content_region.y, width, self.header_height)
            x += width
        raise KeyError(key)

    def on_data_table_header_selected(self, event: DataTable.HeaderSelected) -> None:
        event.stop()
        key = event.column_key.value
        if self.sortable and key in self.keys_available:
            from tasker.tui.screens.column_menu import ColumnMenu

            self.app.push_screen(ColumnMenu(self, key, self.header_region(key)))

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
