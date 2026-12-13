from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Input, Label, OptionList
from textual.widgets.option_list import Option

from tasker.core.errors import UsageError
from tasker.core.items import parse_github_ref


def issue_prompt(issue: dict[str, Any]) -> Content:
    labels = ", ".join(issue["labels"])
    tracked = ", ".join(issue["tracked_by"])
    return Content.assemble(
        (f"#{issue['number']} ", "bold"),
        issue["title"],
        *([(f"  {labels}", "dim")] if labels else []),
        *([(f"  · tracked by {tracked}", "dim")] if tracked else []),
    )


def matches(issue: dict[str, Any], words: list[str]) -> bool:
    title = issue["title"].lower()
    number = str(issue["number"])
    return all(word in title or number.startswith(word.lstrip("#")) for word in words)


class IssuePickerScreen(ModalScreen[str | None]):
    """Pick an open issue of a repository, or type a reference; dismisses with `owner/repo#N`."""

    BINDINGS = [Binding("escape", "cancel", "Cancel"), Binding("down", "focus_issues", show=False)]

    def __init__(self, title: str, repo: str, issues: list[dict[str, Any]], limit: int) -> None:
        super().__init__()
        self.title_text = title
        self.repo = repo
        self.issues = issues
        self.limit = limit
        self.typed: str | None = None

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog search"):
            yield Label(self.title_text, classes="dialog-title", markup=False)
            yield Input(placeholder="Filter by number or title, or type #N, owner/repo#N, or a URL", id="filter")
            yield Label("", id="picker-status", markup=False)
            yield OptionList(id="issues")

    def on_mount(self) -> None:
        self._show("")

    def _reference(self, text: str) -> str | None:
        if not any(mark in text for mark in ("#", "/")):
            return None
        try:
            repo, number = parse_github_ref(text, lambda: self.repo)
        except UsageError:
            return None
        return f"{repo}#{number}"

    def _show(self, text: str) -> None:
        words = text.lower().split()
        found = [issue for issue in self.issues if matches(issue, words)]
        options = self.query_one("#issues", OptionList)
        options.clear_options()
        options.add_options([Option(issue_prompt(issue), id=f"{self.repo}#{issue['number']}") for issue in found])
        if found:
            options.highlighted = 0
        self.typed = self._reference(text.strip())
        status = self.query_one("#picker-status", Label)
        if self.typed is not None:
            status.update(f"Enter links {self.typed}")
        elif not self.issues:
            status.update(f"No open issues in {self.repo}. Type #N, owner/repo#N, or a URL.")
        elif not found:
            status.update("No matching open issues. Type #N, owner/repo#N, or a URL.")
        elif len(self.issues) >= self.limit:
            status.update(f"Showing the {self.limit} most recent open issues; type #N for others.")
        else:
            status.update(f"{len(found)} open issue{'s' if len(found) != 1 else ''} in {self.repo}")

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        self._show(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        if self.typed is not None:
            self.dismiss(self.typed)
            return
        options = self.query_one("#issues", OptionList)
        if options.option_count:
            self.dismiss(options.get_option_at_index(options.highlighted or 0).id)

    def action_focus_issues(self) -> None:
        options = self.query_one("#issues", OptionList)
        if options.option_count:
            options.focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(event.option_id)

    def action_cancel(self) -> None:
        self.dismiss(None)
