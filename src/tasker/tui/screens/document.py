from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Label, Static

from tasker.core.errors import TaskerError
from tasker.tui.editor import edit_file
from tasker.tui.links import LinkOwner, TaskerMarkdown, read_document


class DocumentScreen(ModalScreen[None]):
    """A plan or another Markdown document, read-only; e or E opens it in $EDITOR, links open through the app."""

    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("q", "close", show=False),
        Binding("e", "edit", "$EDITOR"),
        Binding("E", "edit", show=False),
    ]

    def __init__(self, path: Path, owner: LinkOwner, text: str) -> None:
        super().__init__()
        self.path = path
        self.owner = owner
        self.text = text

    def compose(self) -> ComposeResult:
        executed = " (executed)" if self.path.parent.name == "executed" else ""
        with Vertical(classes="dialog viewer"):
            yield Label(f"{self.path.name}{executed}", id="document-title", classes="dialog-title", markup=False)
            with VerticalScroll():
                yield TaskerMarkdown(id="document-text")
            yield Static("Esc closes · e opens $EDITOR", classes="dialog-hint")

    def on_mount(self) -> None:
        self.show_text(self.text)

    def show_text(self, text: str) -> None:
        self.text = text
        self.query_one("#document-text", TaskerMarkdown).update(text)

    def refresh_text(self) -> None:
        try:
            self.show_text(read_document(self.path))
        except TaskerError as error:
            self.app.show_error(error)

    def action_close(self) -> None:
        self.dismiss(None)

    def action_edit(self) -> None:
        if not self.path.is_file():
            message = f"{self.path.name} no longer exists here (moved or deleted); close the viewer and reopen it."
            self.app.notify(message, severity="warning", markup=False)
            return
        self.app.perform(lambda: edit_file(self.app, self.app.ctx.env, self.path))
        self.refresh_text()
