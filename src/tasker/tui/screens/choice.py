from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Button, Label, OptionList, Static
from textual.widgets.option_list import Option

from tasker.tui.links import TaskerMarkdown


class ChoiceScreen(ModalScreen[str | None]):
    """Pick one of several options; dismisses with the option ID, or None when cancelled."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, title: str, options: list[tuple[str, str]], note: str = "", selected: str | None = None) -> None:
        super().__init__()
        self.title_text = title
        self.options = options
        self.note = note
        self.selected = selected

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.title_text, classes="dialog-title", markup=False)
            if self.note:
                yield Static(self.note, classes="dialog-note", markup=False)
            yield OptionList(*(Option(Content(label), id=key) for key, label in self.options), id="choices")

    def on_mount(self) -> None:
        keys = [key for key, _ in self.options]
        if self.selected in keys:
            self.query_one(OptionList).highlighted = keys.index(self.selected)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(event.option_id)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmScreen(ModalScreen[bool]):
    """Show Markdown and ask for confirmation."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, title: str, markdown: str, confirm: str = "Confirm", *, destructive: bool = False) -> None:
        super().__init__()
        self.title_text = title
        self.markdown = markdown
        self.confirm_label = confirm
        self.destructive = destructive

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(self.title_text, classes="dialog-title", markup=False)
            with VerticalScroll(classes="dialog-body"):
                yield TaskerMarkdown(self.markdown)
            with Horizontal(classes="dialog-buttons"):
                yield Button(self.confirm_label, variant="error" if self.destructive else "primary", id="confirm")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#cancel" if self.destructive else "#confirm", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss(event.button.id == "confirm")

    def action_cancel(self) -> None:
        self.dismiss(False)
