from collections.abc import Sequence
from typing import TYPE_CHECKING

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.geometry import Offset, Region
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label

from tasker.tui import ordering
from tasker.tui.ordering import NONE, Filter, Sort
from tasker.tui.render import ICONS, LETTERS

if TYPE_CHECKING:
    from tasker.tui.widgets.item_table import ItemTable


def choices(key: str, groups: Sequence[str], current: Filter) -> list[str]:
    """The values offered for a column: ranks in order, or the groups (and filtered ones) alphabetically; then blank,
    unless the column always has a value."""
    if key in ordering.RANKS:
        return [*ordering.RANKS[key], *([] if key in ordering.REQUIRED else [NONE])]
    names = {group.casefold(): group for group in groups if group}
    for value in current.get(key, ()):
        if value:
            names.setdefault(value.casefold(), value)
    return [*sorted(names.values(), key=str.casefold), NONE]


SORTS = {"sort-desc": True, "sort-asc": False}


class MenuCheckbox(Checkbox):
    """A checkbox that shows ✓ when checked and nothing otherwise; Textual's X in two shades is hard to tell apart."""

    @property
    def BUTTON_INNER(self) -> str:  # noqa: N802 - overrides Textual's class constant
        return "✓" if self.value else " "


class ColumnMenu(ModalScreen[None]):
    """The menu of an icon (type), Sev, Prio, or Group header: sort by the column, and filter by its values.

    Changes apply at once. It opens right under the header cell (`anchor`); Esc or a click outside closes it.
    """

    BINDINGS = [Binding("escape", "close", "Close")]

    def __init__(self, table: "ItemTable", key: str, anchor: Region) -> None:
        super().__init__()
        self.table = table
        self.key = key
        self.anchor = anchor
        groups = [entry["group"] for entry in table.entries if entry.get("group")]
        self.values = choices(key, groups, table.filter)

    def compose(self) -> ComposeResult:
        accepted = {value.casefold() for value in self.table.filter.get(self.key, ())}
        with Vertical(id="column-menu"):
            yield Label(ordering.NAMES[self.key], classes="menu-title")
            with Horizontal(id="menu-sort"):
                yield Label("Sort", classes="menu-sort-label")
                yield Button("▼", id="sort-desc", compact=True)
                yield Button("▲", id="sort-asc", compact=True)
                yield Button("off", id="sort-off", compact=True)
            if self.key == "group":
                yield Input(placeholder="Type to narrow", id="menu-search", compact=True)
            with VerticalScroll(id="menu-values"):
                for index, value in enumerate(self.values):
                    yield MenuCheckbox(
                        self._label(value), value.casefold() in accepted, id=f"value-{index}", compact=True
                    )

    def _label(self, value: str) -> str:
        """The value; a type follows the icon (or letter) that stands for it in the column."""
        if self.key != "type":
            return ordering.value_label(value)
        symbols = ICONS if self.app.ctx.config.tui.icons else LETTERS
        return f"{symbols[value]} {value}"

    def on_mount(self) -> None:
        self._mark_sort()
        menu = self.query_one("#column-menu")
        menu.styles.offset = (self.anchor.x, self.anchor.bottom)
        self.call_after_refresh(self._keep_on_screen)
        if self.key == "group":
            self.query_one("#menu-search", Input).focus()

    def _keep_on_screen(self) -> None:
        menu = self.query_one("#column-menu")
        x = max(0, min(self.anchor.x, self.size.width - menu.outer_size.width))
        y = max(0, min(self.anchor.bottom, self.size.height - menu.outer_size.height))
        menu.styles.offset = (x, y)

    def _mark_sort(self) -> None:
        sort = self.table.sort
        current = None if sort is None or sort.key != self.key else ("sort-desc" if sort.descending else "sort-asc")
        for button in self.query("#menu-sort Button").results(Button):
            active = button.id == (current or "sort-off")
            button.variant = "primary" if active else "default"

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        button = event.button.id or ""
        self.table.set_sort(Sort(self.key, SORTS[button]) if button in SORTS else None)
        self._mark_sort()

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        event.stop()
        checked = frozenset(
            value for index, value in enumerate(self.values) if self.query_one(f"#value-{index}", Checkbox).value
        )
        flt = dict(self.table.filter)
        if checked:
            flt[self.key] = checked
        else:
            flt.pop(self.key, None)
        if flt != self.table.filter:
            self.table.set_filter(flt)

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        needle = event.value.strip().casefold()
        for checkbox in self.query(Checkbox):
            checkbox.display = needle in checkbox.label.plain.casefold()

    def on_click(self, event: events.Click) -> None:
        if not self.query_one("#column-menu").region.contains_point(Offset(event.screen_x, event.screen_y)):
            self.dismiss()

    def action_close(self) -> None:
        self.dismiss()
