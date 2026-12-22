from typing import Any

from tasker.tui.render import SHORT
from tasker.tui.widgets.columns import Column
from tasker.tui.widgets.item_table import KeyedTable

COLUMNS = [
    Column("ID", "id", limit=7),
    Column("Kind", "kind", limit=11),
    Column("Prio", "priority", limit=4),
    Column("Title", "title"),
    Column("Updated", "updated_at", limit=10),
]


class MemoryTable(KeyedTable):
    """The memories of the project; Enter edits the selected one."""

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(COLUMNS, id=id)
        self.entries: dict[str, dict[str, Any]] = {}

    def load(self, entries: list[dict[str, Any]]) -> None:
        self.entries = {entry["id"]: entry for entry in entries}
        rows = [
            (
                entry["id"],
                [
                    entry["id"],
                    entry["kind"],
                    SHORT.get(entry["priority"] or "", entry["priority"] or ""),
                    entry["title"],
                    entry["updated_at"][:10],
                ],
            )
            for entry in entries
        ]
        self.load_rows(rows)

    @property
    def selected_memory(self) -> dict[str, Any] | None:
        key = self.selected_key
        return self.entries.get(key) if key is not None else None

    def on_data_table_row_selected(self, event: KeyedTable.RowSelected) -> None:
        event.stop()
        self.app.action_edit()
