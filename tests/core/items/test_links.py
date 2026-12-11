import pytest

from tasker.core import files, items
from tasker.core.errors import NotFound, UsageError


@pytest.fixture
def task(ctx, alpha, make_repo):
    repo = make_repo(alpha, "widget", "github.com/Acme/Widget")
    return items.create_item(ctx, "task", "Linked", project_id=alpha, repository_id=repo)


@pytest.mark.parametrize(
    ("kind", "ref", "repo", "number"),
    [
        ("issue", "Acme/Widget#12", "acme/widget", 12),
        ("issue", "https://github.com/acme/widget/issues/12", "acme/widget", 12),
        ("pr", "https://github.com/acme/widget/pull/7/files", "acme/widget", 7),
        ("pr", "https://github.com/acme/widget/pull/7#discussion", "acme/widget", 7),
        ("issue", " #3 ", "acme/widget", 3),
        ("pr", "other-org/my.repo#40", "other-org/my.repo", 40),
    ],
)
def test_add_github_link(ctx, task, kind, ref, repo, number):
    link = items.add_link(ctx, task.id, kind, ref)
    assert (link.kind, link.repo, link.number, link.ref) == (kind, repo, number, None)
    assert link.display == f"{repo}#{number}"
    assert items.list_events(ctx, task.id)[-1].data == {"kind": kind, "ref": f"{repo}#{number}"}


def test_short_ref_needs_github_repository(ctx, alpha, make_repo):
    plain = items.create_item(ctx, "task", "No repo", project_id=alpha)
    with pytest.raises(UsageError, match="owner/repo#N"):
        items.add_link(ctx, plain.id, "issue", "#3")
    other = items.create_item(
        ctx, "task", "GitLab", project_id=alpha, repository_id=make_repo(alpha, "gl", "gitlab.com/a/b")
    )
    with pytest.raises(UsageError):
        items.add_link(ctx, other.id, "issue", "#3")


@pytest.mark.parametrize("ref", ["widget#3", "acme/widget", "https://gitlab.com/a/b/issues/1", "#x", ""])
def test_invalid_github_refs(ctx, task, ref):
    with pytest.raises(UsageError):
        items.add_link(ctx, task.id, "issue", ref)


@pytest.mark.parametrize(("kind", "ref"), [("branch", " feature/login "), ("url", "https://example.com/a")])
def test_add_ref_links(ctx, task, kind, ref):
    link = items.add_link(ctx, task.id, kind, ref)
    assert link.ref == ref.strip()
    with pytest.raises(UsageError, match="already linked"):
        items.add_link(ctx, task.id, kind, ref.strip())


def test_plan_links_store_the_file_name(ctx, task, data_root):
    with pytest.raises(NotFound, match="No plan 'x.md'"):
        items.add_link(ctx, task.id, "plan", "docs/plans/x.md")
    plans = files.project_plans_dir(data_root, "alpha")
    plans.mkdir(parents=True)
    (plans / "x.md").write_text("x")
    assert items.add_link(ctx, task.id, "plan", "docs/plans/x.md").ref == "x.md"
    with pytest.raises(UsageError, match="already linked"):
        items.add_link(ctx, task.id, "plan", "x.md")
    assert items.remove_link(ctx, task.id, "plan", str(plans / "x.md")).ref == "x.md"


def test_empty_ref_rejected(ctx, task):
    with pytest.raises(UsageError, match="must not be empty"):
        items.add_link(ctx, task.id, "branch", "  ")


def test_invalid_link_kind(ctx, task):
    with pytest.raises(UsageError, match="Invalid link kind"):
        items.add_link(ctx, task.id, "jira", "X-1")


def test_duplicate_github_link_in_other_form(ctx, task):
    items.add_link(ctx, task.id, "issue", "#5")
    with pytest.raises(UsageError, match="already linked"):
        items.add_link(ctx, task.id, "issue", "https://github.com/ACME/widget/issues/5")
    items.add_link(ctx, task.id, "pr", "#5")
    assert [link.kind for link in items.list_links(ctx, task.id)] == ["issue", "pr"]


def test_discovered_from_link(ctx, task, alpha):
    other = items.create_item(ctx, "idea", "Other", project_id=alpha)
    link = items.add_link(ctx, other.id, "discovered-from", "T-1")
    assert link.target_item_id == task.id
    assert [item.id for item in items.items_discovered_from(ctx, task.id)] == [other.id]
    with pytest.raises(UsageError, match="already linked"):
        items.add_link(ctx, other.id, "discovered-from", "1")
    with pytest.raises(UsageError, match="itself"):
        items.add_link(ctx, task.id, "discovered-from", "T-1")
    with pytest.raises(NotFound):
        items.add_link(ctx, task.id, "discovered-from", "T-99")


def test_remove_link(ctx, task):
    items.add_link(ctx, task.id, "issue", "acme/widget#5")
    items.add_link(ctx, task.id, "branch", "main")
    removed = items.remove_link(ctx, task.id, "issue", "#5")
    assert removed.number == 5
    assert [link.kind for link in items.list_links(ctx, task.id)] == ["branch"]
    assert items.list_events(ctx, task.id)[-1].action == "unlinked"
    with pytest.raises(NotFound):
        items.remove_link(ctx, task.id, "issue", "#5")


def test_find_items_by_link(ctx, task, alpha):
    other = items.create_item(ctx, "task", "Other", project_id=alpha)
    items.add_link(ctx, task.id, "issue", "#5")
    items.add_link(ctx, other.id, "issue", "acme/widget#5")
    items.add_link(ctx, other.id, "pr", "acme/widget#6")
    assert [item.id for item in items.find_items_by_link(ctx, "issue", "Acme/Widget", 5)] == [task.id, other.id]
    assert items.find_items_by_link(ctx, "issue", "acme/widget", 6) == []


def test_short_ref_uses_current_repository(ctx, alpha, make_git_repo, monkeypatch):
    plain = items.create_item(ctx, "task", "No repo", project_id=alpha)
    clone = make_git_repo("widget", remotes={"origin": "git@github.com:Acme/Widget.git"})
    monkeypatch.setattr(ctx, "cwd", clone)
    assert items.add_link(ctx, plain.id, "issue", "#4").repo == "acme/widget"
