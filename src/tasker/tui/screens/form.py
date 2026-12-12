from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, Select, Static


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
    """A dialog of text inputs, selects, and checkboxes; dismisses with the values, or None when cancelled."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, title: str, fields: list[Field], note: str = "", submit: str = "OK") -> None:
        super().__init__()
        self.title_text = title
        self.fields = fields
        self.note = note
        self.submit_label = submit

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="dialog"):
            yield Label(self.title_text, classes="dialog-title", markup=False)
            if self.note:
                yield Static(self.note, classes="dialog-note", markup=False)
            for field in self.fields:
                yield from self._field(field)
            yield Static("", id="form-error", classes="dialog-error")
            with Horizontal(classes="dialog-buttons"):
                yield Button(self.submit_label, variant="primary", id="submit")
                yield Button("Cancel", id="cancel")

    def _field(self, field: Field) -> ComposeResult:
        widget_id = f"field-{field.name}"
        if field.kind == "checkbox":
            yield Checkbox(field.label, bool(field.value), id=widget_id, compact=True)
            return
        yield Label(field.label + (" *" if field.required else ""))
        if field.kind == "select":
            value = field.value if any(field.value == option for _, option in field.options) else Select.NULL
            yield Select(field.options, value=value, allow_blank=not field.required, id=widget_id, compact=True)
        else:
            yield Input(value=field.value or "", placeholder=field.placeholder, id=widget_id, compact=True)

    def on_mount(self) -> None:
        inputs = self.query(Input)
        if inputs:
            inputs.first().focus()

    def values(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for field in self.fields:
            widget = self.query_one(f"#field-{field.name}")
            if isinstance(widget, Input):
                result[field.name] = widget.value.strip()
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
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "submit":
            self.action_submit()
        else:
            self.action_cancel()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.action_submit()
