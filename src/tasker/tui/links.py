"""Links in the TUI's Markdown: plan links, local documents, and web URLs."""

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from markdown_it import MarkdownIt
from textual.widgets import Markdown

from tasker.core import plans
from tasker.core.context import Context
from tasker.core.errors import NotFound, TaskerError, UsageError

PLAN_SCHEME = "tasker-plan:"
WEB_SCHEMES = ("http:", "https:", "mailto:")
MAX_DOCUMENT_BYTES = 1_048_576
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)


@dataclass(frozen=True)
class LinkOwner:
    """Where a link sits: the item whose plans it may name (else the project, whose inbox it may name), and the
    folder of its document."""

    item_id: int | str | None = None
    project: str | None = None
    base: Path | None = None


@dataclass(frozen=True)
class Target:
    """What a link opens: a web URL or a local file."""

    url: str | None = None
    path: Path | None = None


def plan_href(name: str) -> str:
    return PLAN_SCHEME + quote(name)


def parser() -> MarkdownIt:
    """GitHub-like Markdown that links explicit URLs only, so `name.md` stays text."""
    md = MarkdownIt("gfm-like")
    md.linkify.set({"fuzzy_link": False, "fuzzy_email": False})
    return md


class TaskerMarkdown(Markdown):
    """Markdown whose links the app opens (see TaskerApp.on_markdown_link_clicked)."""

    def __init__(self, markdown: str | None = None, *, id: str | None = None) -> None:
        super().__init__(markdown, id=id, parser_factory=parser, open_links=False)


def _find_plan(ctx: Context, name: str, owner: LinkOwner) -> Path | None:
    """The item's plan `name`; for a project's document (context.md), the plan waiting in the project's inbox."""
    if owner.item_id is not None:
        return plans.plan_path(ctx, owner.item_id, name)
    if owner.project is not None:
        path = plans.inbox_dir(ctx, owner.project) / Path(name).name
        if not path.is_file():
            raise NotFound(f"No plan {name!r} in the plans inbox of {owner.project}.")
        return path
    return None


def resolve_href(ctx: Context, href: str, owner: LinkOwner, cwd: Path) -> Target:
    """Resolve a clicked link; raises NotFound for a missing file and UsageError for an unsupported link.

    `href` is already percent-decoded: Textual's Markdown.LinkClicked decodes it.
    """
    if href.lower().startswith(WEB_SCHEMES):
        return Target(url=href)
    if href.startswith(PLAN_SCHEME):
        name = href.removeprefix(PLAN_SCHEME)
        path = _find_plan(ctx, name, owner)
        if path is None:
            raise NotFound(f"No plan {name!r}: no item or project to look in.")
        return Target(path=path)
    local = href.removeprefix("file://") if href.startswith("file://") else href
    if _SCHEME.match(local):
        raise UsageError(f"Cannot open {href}.")
    local = local.split("#", 1)[0]
    if not local:
        raise NotFound(f"No file {href}.")
    relative = Path(local).expanduser()
    if relative.is_absolute():
        candidates = [relative]
    else:
        candidates = [owner.base / relative] if owner.base else []
        try:
            plan = _find_plan(ctx, relative.name, owner)
        except TaskerError:
            plan = None
        candidates += [plan] if plan else []
        candidates.append(cwd / relative)
    for candidate in candidates:
        if candidate.is_file():
            return Target(path=candidate)
    raise NotFound(f"No file {href}.")


def read_document(path: Path) -> str:
    """Text of a document for the viewer; refuses files over 1 MiB and files that are not UTF-8."""
    try:
        if path.stat().st_size > MAX_DOCUMENT_BYTES:
            raise UsageError(f"{path.name} is larger than 1 MiB.", hint="Open it in $EDITOR with E.")
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise UsageError(f"{path.name} is not UTF-8 text.") from None
    except OSError as error:
        raise NotFound(f"Cannot read {path}: {error.strerror}.") from None
