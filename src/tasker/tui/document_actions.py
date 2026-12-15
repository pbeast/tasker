from pathlib import Path

from textual.widgets import TabbedContent

from tasker.core.errors import TaskerError
from tasker.core.projects import ensure_context_file
from tasker.tui.editor import edit_file
from tasker.tui.links import LinkOwner, read_document
from tasker.tui.screens.document import DocumentScreen
from tasker.tui.widgets.files_table import FilesTable
from tasker.tui.widgets.sidebar import GLOBAL


class DocumentActions:
    """Viewing documents read-only; $EDITOR for item bodies, context.md, and plans."""

    def action_edit_text(self) -> None:
        if isinstance(self.focused, FilesTable):
            self.edit_plan()
        elif self.view != GLOBAL and self.query_one(TabbedContent).active == "context":
            self.edit_context()
        else:
            self.edit_body()

    def edit_context(self) -> None:
        def edit() -> None:
            project = self.current_project()
            edit_file(self, self.ctx.env, ensure_context_file(self.ctx, project))

        self.perform(edit)

    def view_document(self, path: Path, owner: LinkOwner) -> None:
        """Show a Markdown file read-only; a file that cannot be read gives an error and no viewer.

        A file already open in a viewer is brought back (the viewers above it close) instead of stacking another.
        """
        try:
            text = read_document(path)
        except TaskerError as error:
            self.show_error(error)
            return
        open_viewers = [s for s in self.screen_stack if isinstance(s, DocumentScreen) and s.path == path]
        if open_viewers:
            while self.screen is not open_viewers[0]:
                self.pop_screen()
            self.screen.show_text(text)
            return
        self.push_screen(DocumentScreen(path, owner, text))
