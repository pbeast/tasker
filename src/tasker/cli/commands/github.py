from typing import Annotated

import typer

from tasker.cli.common import JsonOption, TaskerTyper, YesOption, current_context
from tasker.cli.output import confirm, emit
from tasker.core import issues
from tasker.core.errors import UsageError


def _draft_markdown(draft: dict) -> str:
    lines = [
        f"Repository: {draft['repo']}",
        f"Title: {draft['title']}",
        f"Labels: {', '.join(draft['labels']) or '(none)'}",
    ]
    if draft["body"]:
        lines += ["Body:", "", draft["body"]]
    else:
        lines.append("Body: (empty)")
    return "\n".join(lines)


def register(app: TaskerTyper) -> None:
    issue_app = TaskerTyper(name="issue", help="Create GitHub issues from items.", no_args_is_help=True)
    app.add_typer(issue_app)

    @issue_app.command("create")
    def create(
        item_id: Annotated[str, typer.Argument(help="Item ID, for example T-12 or 12.")],
        repo: Annotated[
            str | None, typer.Option("--repo", help="Target repository (owner/repo). Default: the item's repository.")
        ] = None,
        label: Annotated[list[str] | None, typer.Option("--label", help="Issue label (repeatable).")] = None,
        dry_run: Annotated[bool, typer.Option("--dry-run", help="Print the issue without creating it.")] = False,
        yes: YesOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Create a GitHub issue from an item and link it."""
        ctx = current_context()
        draft = issues.issue_draft(ctx, item_id, repo, label or ())
        if dry_run:
            emit(draft | {"dry_run": True}, _draft_markdown(draft), as_json)
            return
        if not as_json:
            typer.echo(_draft_markdown(draft) + "\n")
        if not confirm(f"Create this issue in {draft['repo']}?", yes):
            raise UsageError("The issue was not created.")
        link = issues.create_issue(ctx, item_id, draft["repo"], draft["labels"])
        url = f"https://github.com/{link.repo}/issues/{link.number}"
        emit(link.to_dict() | {"url": url}, f"Created {link.display} and linked it to {draft['item']}: {url}", as_json)
