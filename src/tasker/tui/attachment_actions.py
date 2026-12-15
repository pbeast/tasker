import subprocess
import sys
from pathlib import Path
from typing import Any

from tasker.core import attachments
from tasker.tui.links import LinkOwner
from tasker.tui.screens.choice import ConfirmScreen
from tasker.tui.screens.form import Field, FormScreen
from tasker.tui.widgets.attachments_table import AttachmentsTable
from tasker.tui.widgets.sidebar import GLOBAL

MARKDOWN_SUFFIXES = (".md", ".markdown")


def open_with_system(path: Path) -> None:
    """Open a file in the app the system chooses for it, without waiting for that app."""
    command = ["open", str(path)] if sys.platform == "darwin" else ["xdg-open", str(path)]
    subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


class AttachmentActions:
    """Attaching files to the selected item, and opening, deleting, and copying the paths of its attachments."""

    def files_table(self) -> AttachmentsTable:
        return self.query_one("#idea-files" if self.view == GLOBAL else "#detail-files", AttachmentsTable)

    def load_files(self, ref: str | None) -> None:
        table = self.files_table()
        table.display = ref is not None
        table.load(ref, attachments.list_attachments(self.ctx, ref) if ref is not None else [])

    def action_attach(self) -> None:
        ref = self.selected_ref()
        if ref is None:
            self.notify("Select an item to attach a file to.", severity="warning")
            return
        fields = [
            Field("file", "File", required=True, placeholder="~/Downloads/mockup.png"),
            Field("name", "Name", placeholder="blank keeps the file's name"),
            Field("force", "Replace an attachment with the same name (else the copy gets a number)", kind="checkbox"),
        ]

        def submit(values: dict[str, Any], form: FormScreen) -> None:
            def attach() -> dict[str, Any]:
                return attachments.add_attachment(
                    self.ctx, ref, values["file"], name=values["name"] or None, force=bool(values["force"])
                )

            self.perform(attach, lambda entry: self.notify(f"Attached {entry['name']} to {ref}."), form=form)

        self.push_screen(FormScreen(f"Attach a file to {ref}", fields, submit="Attach", on_submit=submit))

    def _selected_attachment(self) -> tuple[str, str, str] | None:
        table = self.files_table()
        path = table.selected_path
        if table.item_ref is None or path is None:
            return None
        return table.item_ref, Path(path).name, path

    def open_attachment(self) -> None:
        """Markdown files open in the app's viewer, like plans; any other file in the system's app."""
        selected = self._selected_attachment()
        if selected is None:
            return
        path = Path(selected[2])
        if path.suffix.lower() in MARKDOWN_SUFFIXES:
            self.view_document(path, LinkOwner(item_id=selected[0], base=path.parent))
            return
        try:
            open_with_system(Path(selected[2]))
        except OSError as error:
            self.notify(f"Could not open {selected[1]}: {error}", severity="warning", markup=False)

    def delete_attachment(self) -> None:
        selected = self._selected_attachment()
        if selected is None:
            return
        ref, name, path = selected
        text = f"`{path}` is deleted; this cannot be undone."
        screen = ConfirmScreen(f"Delete {name} from {ref}?", text, "Delete", destructive=True)

        def delete(confirmed: bool | None) -> None:
            if confirmed:
                self.perform(lambda: attachments.remove_attachment(self.ctx, ref, name))

        self.push_screen(screen, delete)

    def copy_attachment_path(self) -> None:
        selected = self._selected_attachment()
        if selected is None:
            return
        self.copy_to_clipboard(selected[2])
        self.notify(f"Copied {selected[2]}", markup=False)
