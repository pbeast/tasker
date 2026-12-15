import subprocess
import sys
from pathlib import Path
from typing import Any

from tasker.core import attachments, plans
from tasker.core.views import list_view
from tasker.tui.editor import edit_file
from tasker.tui.links import LinkOwner
from tasker.tui.screens.choice import ConfirmScreen
from tasker.tui.screens.form import Field, FormScreen
from tasker.tui.widgets.files_table import FilesTable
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


class FileActions:
    """The files panel of the selected item: its plans and attachments.

    Attaching files; opening, editing plans in $EDITOR, moving to another item, deleting, and copying paths.
    """

    def files_table(self) -> FilesTable:
        return self.query_one("#idea-files" if self.view == GLOBAL else "#detail-files", FilesTable)

    def load_files(self, ref: str | None) -> None:
        table = self.files_table()
        table.display = ref is not None
        entries = plans.list_plans(self.ctx, ref) + attachments.list_attachments(self.ctx, ref) if ref else []
        table.load(ref, entries)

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

    def _selected_file(self) -> tuple[str, dict[str, Any]] | None:
        table = self.files_table()
        entry = table.selected_file
        if table.item_ref is None or entry is None:
            return None
        return table.item_ref, entry

    def open_file(self) -> None:
        """Plans and other Markdown files open in the app's viewer; any other file in the system's app."""
        selected = self._selected_file()
        if selected is None:
            return
        ref, entry = selected
        path = Path(entry["path"])
        if entry["kind"] == plans.KIND or path.suffix.lower() in MARKDOWN_SUFFIXES:
            self.view_document(path, LinkOwner(item_id=ref, base=path.parent))
            return
        try:
            open_with_system(path)
        except OSError as error:
            self.notify(f"Could not open {entry['name']}: {error}", severity="warning", markup=False)

    def edit_plan(self) -> None:
        """Open the selected plan in $EDITOR (E in the files panel)."""
        selected = self._selected_file()
        if selected is None:
            return
        entry = selected[1]
        if entry["kind"] != plans.KIND:
            self.notify("E edits plans; Enter opens an attachment.", severity="warning")
            return
        self.perform(lambda: edit_file(self, self.ctx.env, Path(entry["path"])))

    def move_file(self) -> None:
        """Move the selected file to another open item of the same view (m in the files panel)."""
        selected = self._selected_file()
        if selected is None:
            return
        ref, entry = selected
        project = self.current_project()
        if project is None:
            found = list_view(self.ctx, kind="idea", scope="global")["items"]
        else:
            found = list_view(self.ctx, project=project)["items"]
        options = [(f"{e['id']} {e['title']}", e["id"]) for e in found if e["id"] != ref]
        if not options:
            self.notify("No other open item to move the file to.", severity="warning")
            return
        fields = [Field("item", "Move to", "select", None, options, required=True)]
        kind, name = entry["kind"], entry["name"]
        move = plans.move_plan if kind == plans.KIND else attachments.move_attachment

        def submit(values: dict[str, Any], form: FormScreen) -> None:
            self.perform(
                lambda: move(self.ctx, ref, name, values["item"]),
                lambda moved: self.notify(f"Moved {name} to {moved['item']} as {moved['name']}.", markup=False),
                form=form,
            )

        self.push_screen(FormScreen(f"Move the {kind} {name} of {ref}", fields, submit="Move", on_submit=submit))

    def delete_file(self) -> None:
        selected = self._selected_file()
        if selected is None:
            return
        ref, entry = selected
        kind, name = entry["kind"], entry["name"]
        text = f"`{entry['path']}` is deleted; this cannot be undone."
        screen = ConfirmScreen(f"Delete the {kind} {name} of {ref}?", text, "Delete", destructive=True)
        remove = plans.remove_plan if kind == plans.KIND else attachments.remove_attachment

        def delete(confirmed: bool | None) -> None:
            if confirmed:
                self.perform(lambda: remove(self.ctx, ref, name))

        self.push_screen(screen, delete)

    def copy_file_path(self) -> None:
        selected = self._selected_file()
        if selected is None:
            return
        path = selected[1]["path"]
        self.copy_to_clipboard(path)
        self.notify(f"Copied {path}", markup=False)
