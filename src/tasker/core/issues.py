import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tasker.core import items, remotes
from tasker.core.context import Context
from tasker.core.errors import ExternalError, NotFound, UsageError
from tasker.core.ids import format_item_id
from tasker.core.models import Item, Link, Project, Repository
from tasker.core.projects import (
    attach_repository,
    find_repository,
    get_project,
    get_project_by_id,
)
from tasker.core.resolve import suggest_projects

GITHUB_LINK_KINDS = ("issue", "pr")
STATE_MAX_AGE_SECONDS = 600

_FULL_NAME = re.compile(r"^[\w.-]+/[\w.-]+$")


def _cwd_repo(ctx: Context) -> str:
    repo = items.current_github_repo(ctx)
    if repo is None:
        raise UsageError(
            "#N needs a github.com remote on the current repository.",
            hint="Use owner/repo#N or a GitHub URL.",
        )
    return repo


def parse_issue_ref(ctx: Context, ref: str) -> tuple[str, int]:
    """(`owner/repo`, number) from `#N` (repository of the current directory), owner/repo#N, or a GitHub URL."""
    return items.parse_github_ref(ref, lambda: _cwd_repo(ctx))


def parse_full_name(value: str) -> str:
    """`owner/repo` from owner/repo or a github.com URL."""
    text = value.strip().removesuffix(".git")
    if _FULL_NAME.match(text):
        return text
    try:
        repo = remotes.github_repo(remotes.normalize(text))
    except UsageError:
        repo = None
    if repo is None:
        raise UsageError(f"Invalid GitHub repository {value!r}.", hint="Use owner/repo.")
    return repo


def _remote(repo: str) -> str:
    return f"github.com/{repo}"


def _unknown_repository(ctx: Context, repo: str) -> NotFound:
    suggestions = suggest_projects(ctx, [remotes.repo_name(repo)])
    return NotFound(
        f"Repository {repo} is not attached to any project.",
        hint=f"Pass -p <project> to attach {_remote(repo)} to a project, or create one with "
        f"`tasker project new <slug> --repo https://github.com/{repo}`.",
        candidates=[{"project": project.slug, "name": project.name} for project in suggestions],
    )


def add_from_issue(
    ctx: Context,
    ref: str,
    *,
    project_slug: str | None = None,
    type: str | None = None,
    priority: str = "Medium",
    severity: str | None = None,
    group: str | None = None,
    current: bool = False,
    discovered_from: int | str | None = None,
) -> Item:
    repo, number = parse_issue_ref(ctx, ref)
    tracked = items.find_items_by_link(ctx, "issue", repo, number)
    if tracked:
        raise UsageError(
            f"{repo}#{number} is already tracked as {', '.join(item.ref for item in tracked)}.",
            candidates=[{"item": item.ref, "title": item.title, "status": item.status} for item in tracked],
        )
    project = get_project(ctx, project_slug) if project_slug else None
    repository = find_repository(ctx, remote=_remote(repo))
    if repository is None and project is None:
        raise _unknown_repository(ctx, repo)
    if repository is not None and project is not None and repository.project_id != project.id:
        owner = get_project_by_id(ctx, repository.project_id)
        raise UsageError(
            f"Repository {repo} belongs to project {owner.slug!r}, not {project.slug!r}.",
            hint=f"Drop -p, or pass -p {owner.slug}.",
        )

    issue = ctx.gh.issue_view(repo, number)
    if type is None:
        type = "bug" if any(label.lower() == "bug" for label in issue["labels"]) else "feature"
    body = f"Issue: {issue['url']}\n\n{issue['body'].strip()}".strip()
    with ctx.write():
        if repository is None:
            repository = attach_repository(ctx, project, url=f"https://github.com/{repo}")
        item = items.create_item(
            ctx,
            "task",
            issue["title"],
            project_id=repository.project_id,
            body=body,
            type=type,
            severity=severity,
            priority=priority,
            group=group,
            repository_id=repository.id,
            status="current" if current else None,
            discovered_from=discovered_from,
        )
        items.add_link(ctx, item.id, "issue", f"{repo}#{number}")
    return items.get_item(ctx, item.id)


def _project_github_repos(ctx: Context, project_id: int) -> tuple[list[str], list[dict[str, Any]]]:
    rows = ctx.conn.execute(
        "SELECT label, canonical_remote FROM repositories WHERE project_id = ? ORDER BY label", (project_id,)
    ).fetchall()
    repos = [repo for row in rows if row["canonical_remote"] and (repo := remotes.github_repo(row["canonical_remote"]))]
    candidates = [{"repository": row["label"], "remote": row["canonical_remote"]} for row in rows]
    return repos, candidates


def _target_repo(ctx: Context, item: Item) -> str:
    if item.repository_id is not None:
        remote = ctx.conn.execute(
            "SELECT canonical_remote FROM repositories WHERE id = ?", (item.repository_id,)
        ).fetchone()["canonical_remote"]
        repo = remotes.github_repo(remote) if remote else None
        if repo is None:
            raise UsageError(f"The repository of {item.ref} is not on github.com.", hint="Pass --repo owner/repo.")
        return repo
    if item.project_id is None:
        raise UsageError(f"{item.ref} is a global idea; pass the target repository.", hint="Pass --repo owner/repo.")
    repos, candidates = _project_github_repos(ctx, item.project_id)
    if len(repos) == 1:
        return repos[0]
    reason = "has no GitHub repository" if not repos else "has several GitHub repositories"
    raise UsageError(
        f"The project of {item.ref} {reason}; pass the target repository.",
        hint="Pass --repo owner/repo.",
        candidates=candidates,
    )


def issue_draft(ctx: Context, item_id: int | str, repo: str | None = None, labels: Iterable[str] = ()) -> dict:
    item = items.get_item(ctx, item_id)
    target = parse_full_name(repo) if repo else _target_repo(ctx, item)
    cleaned = list(dict.fromkeys(label.strip() for label in labels if label.strip()))
    return {"item": item.ref, "repo": target, "title": item.title, "body": item.body, "labels": cleaned}


def _store_states(ctx: Context, links: list[Link], states: dict[tuple[str, str, int], str | None]) -> None:
    now = ctx.now()
    for link in links:
        link.state = states.get((link.kind, link.repo, link.number))
        link.state_fetched_at = now
    with ctx.write() as conn:
        conn.executemany(
            "UPDATE links SET state = ?, state_fetched_at = ? WHERE id = ?",
            [(link.state, link.state_fetched_at, link.id) for link in links],
        )


def _fetch_states(ctx: Context, links: list[Link]) -> None:
    refs = list(dict.fromkeys((link.kind, link.repo, link.number) for link in links))
    _store_states(ctx, links, ctx.gh.states(refs))


def create_issue(ctx: Context, item_id: int | str, repo: str | None = None, labels: Iterable[str] = ()) -> Link:
    draft = issue_draft(ctx, item_id, repo, labels)
    created = ctx.gh.issue_create(draft["repo"], draft["title"], draft["body"], draft["labels"])
    link = items.add_link(ctx, draft["item"], "issue", f"{draft['repo']}#{created['number']}")
    _store_states(ctx, [link], {(link.kind, link.repo, link.number): "OPEN"})
    return link


def open_issues_to_close(ctx: Context, item_id: int | str) -> list[Link]:
    issue_links = [link for link in items.list_links(ctx, item_id) if link.kind == "issue"]
    if not issue_links:
        return []
    _fetch_states(ctx, issue_links)
    return [link for link in issue_links if link.state == "OPEN"]


def cancel_item(ctx: Context, item_id: int | str, reason: str, close_issues: bool = True) -> dict[str, Any]:
    item = items.get_item(ctx, item_id)
    reason = items.check_cancel(item, reason)
    closed: list[Link] = []
    if close_issues:
        for link in open_issues_to_close(ctx, item.id):
            ctx.gh.issue_close(link.repo, link.number, reason="not planned", comment=reason)
            _store_states(ctx, [link], {(link.kind, link.repo, link.number): "CLOSED"})
            closed.append(link)
    report: dict[str, Any] = {}
    cancelled = items.cancel(ctx, item.id, reason, report=report)
    return {"item": cancelled, "closed_issues": closed, "plans": report}


def _is_stale(ctx: Context, link: Link, max_age_seconds: float) -> bool:
    if link.state_fetched_at is None:
        return True
    fetched = datetime.strptime(link.state_fetched_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return (ctx.clock() - fetched).total_seconds() >= max_age_seconds


def refresh_states(ctx: Context, links: list[Link], max_age_seconds: float = STATE_MAX_AGE_SECONDS) -> list[str]:
    """Refresh cached states of issue and PR links in place; returns warnings instead of raising on gh failures."""
    stale = [link for link in links if link.kind in GITHUB_LINK_KINDS and _is_stale(ctx, link, max_age_seconds)]
    if not stale:
        return []
    try:
        _fetch_states(ctx, stale)
    except ExternalError as error:
        return [f"Could not refresh GitHub states: {error.message}"]
    return []


def hints(ctx: Context, project: Project) -> list[dict[str, str]]:
    rows = ctx.conn.execute(
        "SELECT links.* FROM links JOIN items ON items.id = links.item_id"
        " WHERE items.project_id = ? AND items.kind = 'task' AND items.status IN ('backlog', 'current')"
        " AND links.kind IN ('issue', 'pr') ORDER BY items.id, links.id",
        (project.id,),
    )
    by_item: dict[int, list[Link]] = {}
    for row in rows:
        link = Link.from_row(row)
        by_item.setdefault(link.item_id, []).append(link)
    found = []
    for item_id, links in by_item.items():
        ref = format_item_id(item_id)
        merged = [link.display for link in links if link.kind == "pr" and link.state == "MERGED"]
        issue_links = [link for link in links if link.kind == "issue"]
        if merged:
            message = f"{ref}: {', '.join(merged)} merged — mark done?"
        elif issue_links and all(link.state == "CLOSED" for link in issue_links):
            message = f"{ref}: {', '.join(link.display for link in issue_links)} closed — mark done?"
        else:
            continue
        found.append({"item": ref, "message": message})
    return found


def create_github_repository(
    ctx: Context, project: Project, full_name: str, *, private: bool = True, clone_to: Path | None = None
) -> dict[str, Any]:
    full_name = parse_full_name(full_name)
    if clone_to is not None:
        clone_to = Path(clone_to).expanduser().resolve()
        if clone_to.exists() and (not clone_to.is_dir() or any(clone_to.iterdir())):
            raise UsageError(f"{clone_to} already exists and is not an empty folder.", hint="Choose another folder.")
    url = ctx.gh.repo_create(full_name, private=private)
    repository: Repository = attach_repository(ctx, project, url=url)
    if clone_to is not None:
        ctx.gh.repo_clone(full_name, clone_to)
        repository = attach_repository(ctx, project, path=clone_to)
    return {"url": url, "private": private, "repository": repository, "clone_path": clone_to}
