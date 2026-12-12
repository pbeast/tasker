from typing import Any

from rich.text import Text
from textual.binding import Binding

from tasker.tui.widgets.item_table import KeyedTable


class PlansTable(KeyedTable):
    """Active and executed plans of a project or a global idea; Enter opens the selected plan in $EDITOR."""

    BINDINGS = [Binding("d", "plan_done", "Plan done"), Binding("l", "link_plan", "Link to item")]

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__([("Plan", "name"), ("State", "state"), ("Items", "items")], id=id)

    def load(self, listing: dict[str, Any] | None) -> None:
        rows = []
        for state in ("active", "executed"):
            for entry in (listing or {}).get(state, []):
                items = ", ".join(entry["items"]) or "unlinked"
                rows.append((f"{state}/{entry['name']}", [Text(entry["name"]), state, Text(items)]))
        self.load_rows(rows)

    @property
    def selected_plan(self) -> tuple[str, str] | None:
        key = self.selected_key
        if key is None:
            return None
        state, name = key.split("/", 1)
        return state, name

    def on_data_table_row_selected(self, event: KeyedTable.RowSelected) -> None:
        event.stop()
        self.app.open_plan()

    def action_plan_done(self) -> None:
        self.app.plan_done()

    def action_link_plan(self) -> None:
        self.app.link_plan()
