from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, Select, Static, TextArea

from tasker.core.errors import UsageError
from tasker.tui.editor import edit_text
from tasker.tui.screens.choice import ConfirmScreen


@dataclass
class Field:
    name: str
    label: str
    kind: str = "text"
    value: Any = None
    options: Sequence[tuple[str, Any]] = ()
    required: bool = False
    placeholder: str = ""


class FormScreen(ModalScreen[dict[str, Any] | None]):
    """A dialog of text inputs, text areas, selects, and checkboxes; dismisses with the values, or None when cancelled.

    With `env`, each text area gets a button (next to Save) that opens its text in the user's editor.
    """

    BINDINGS = [Binding("escape", "cancel", "Cancel"), Binding("ctrl+s", "submit", "Save", priority=True)]

    def __init__(
        self,
        title: str,
        fields: list[Field],
        note: str = "",
        submit: str = "OK",
        env: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__()
        self.title_text = title
        self.fields = fields
        self.note = note
        self.submit_label = submit
        self.env = env

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="dialog"):
            yield Label(self.title_text, classes="dialog-title", markup=False)
            if self.note:
                yield Static(self.note, classes="dialog-note", markup=False)
            for field in self.fields:
                yield from self._field(field)
            yield Static("", id="form-error", classes="dialog-error")
            with Horizontal(classes="dialog-buttons"):
                if self.env is not None:
                    for field in self.fields:
                        if field.kind == "textarea":
                            yield Button("Open in Editor", id=f"editor-{field.name}")
                yield Static(classes="dialog-spacer")
                yield Button(self.submit_label, variant="primary", id="submit")
                yield Button("Cancel", id="cancel")

    def _field(self, field: Field) -> ComposeResult:
        widget_id = f"field-{field.name}"
        if field.kind == "checkbox":
            yield Checkbox(field.label, bool(field.value), id=widget_id, compact=True, classes="form-label")
            return
        yield Label(field.label + (" *" if field.required else ""), classes="form-label")
        if field.kind == "select":
            value = field.value if any(field.value == option for _, option in field.options) else Select.NULL
            yield Select(field.options, value=value, allow_blank=not field.required, id=widget_id, compact=True)
        elif field.kind == "textarea":
            language = "markdown" if "markdown" in TextArea().available_languages else None
            yield TextArea(field.value or "", language=language, soft_wrap=True, id=widget_id, classes="form-textarea")
        else:
            yield Input(value=field.value or "", placeholder=field.placeholder, id=widget_id, compact=True)

    def on_mount(self) -> None:
        self.initial = self.values()
        inputs = self.query(Input)
        if inputs:
            inputs.first().focus()

    def values(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for field in self.fields:
            widget = self.query_one(f"#field-{field.name}")
            if isinstance(widget, Input):
                result[field.name] = widget.value.strip()
            elif isinstance(widget, TextArea):
                result[field.name] = widget.text
            elif isinstance(widget, Select):
                result[field.name] = None if widget.value is Select.NULL else widget.value
            else:
                result[field.name] = widget.value
        return result

    def action_submit(self) -> None:
        values = self.values()
        missing = [field.label for field in self.fields if field.required and values[field.name] in ("", None)]
        if missing:
            self.query_one("#form-error", Static).update(f"Required: {', '.join(missing)}")
            return
        self.dismiss(values)

    def action_cancel(self) -> None:
        """Close without saving; ask first when the user changed something."""
        if self.values() == self.initial:
            self.dismiss(None)
            return

        def close(discard: bool | None) -> None:
            if discard:
                self.dismiss(None)

        confirm = ConfirmScreen(
            "Discard changes?", "Your changes in this form will be lost.", "Discard", destructive=True
        )
        self.app.push_screen(confirm, close)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        button = event.button.id or ""
        if button == "submit":
            self.action_submit()
        elif button.startswith("editor-"):
            self.edit_externally(button.removeprefix("editor-"))
        else:
            self.action_cancel()

    def edit_externally(self, name: str) -> None:
        """Replace the text area's text with what the user's editor returns; nothing is saved yet."""
        area = self.query_one(f"#field-{name}", TextArea)
        try:
            area.text = edit_text(self.app, self.env or {}, area.text)
        except UsageError as error:
            self.query_one("#form-error", Static).update(str(error))
            return
        self.query_one("#form-error", Static).update("")
        area.focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.action_submit()
