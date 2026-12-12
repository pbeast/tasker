from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Label, Static

from tasker.tui.keys import help_text


class HelpScreen(ModalScreen[None]):
    """All keys, grouped by area."""

    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("question_mark", "close", show=False),
        Binding("q", "close", show=False),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog help"):
            yield Label("Keys (Esc closes)", classes="dialog-title")
            with VerticalScroll():
                yield Static(help_text(), id="help-text")

    def action_close(self) -> None:
        self.dismiss(None)
