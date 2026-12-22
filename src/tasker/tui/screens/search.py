from collections.abc import Callable
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Input, Label, OptionList
from textual.widgets.option_list import Option

from tasker.core.errors import TaskerError
from tasker.core.search import SNIPPET_MARK

Search = Callable[[str], list[dict[str, Any]]]


def _snippet(text: str) -> list[tuple[str, str]]:
    parts = text.replace("\n", " ").split(SNIPPET_MARK)
    return [(part, "bold" if index % 2 else "dim") for index, part in enumerate(parts) if part]


def result_prompt(entry: dict[str, Any]) -> Content:
    where = entry["project"] or "global"
    snippet = _snippet(entry.get("snippet") or "")
    facts = f"memory, {entry['kind']}" if entry["id"].startswith("M-") else f"{entry['kind']}, {entry['status']}"
    return Content.assemble(
        (f"{entry['id']} ", "bold"),
        entry["title"],
        (f"  {facts}, {where}", "dim"),
        *([("\n  ", ""), *snippet] if snippet else []),
    )


class SearchScreen(ModalScreen[str | None]):
    """Search all items and memories; dismisses with the chosen ID."""

    BINDINGS = [Binding("escape", "cancel", "Cancel"), Binding("down", "focus_results", show=False)]

    def __init__(self, search: Search) -> None:
        super().__init__()
        self.search = search

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog search"):
            yield Label("Search", classes="dialog-title")
            yield Input(placeholder="An item or memory ID, or words in titles, bodies, and summaries", id="query")
            yield Label("", id="search-status")
            yield OptionList(id="results")

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        results = self.query_one("#results", OptionList)
        results.clear_options()
        status = self.query_one("#search-status", Label)
        if not event.value.strip():
            status.update("")
            return
        try:
            found = self.search(event.value)
        except TaskerError as error:
            status.update(error.message)
            return
        results.add_options([Option(result_prompt(entry), id=entry["id"]) for entry in found])
        status.update(f"{len(found)} match{'es' if len(found) != 1 else ''}" if found else "No matches.")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        results = self.query_one("#results", OptionList)
        if results.option_count:
            self.dismiss(results.get_option_at_index(results.highlighted or 0).id)

    def action_focus_results(self) -> None:
        results = self.query_one("#results", OptionList)
        if results.option_count:
            results.focus()
            if results.highlighted is None:
                results.highlighted = 0

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(event.option_id)

    def action_cancel(self) -> None:
        self.dismiss(None)
