from pathlib import Path

import pytest

from tasker.core import issues, items
from tasker.core.errors import ExternalError, NotFound, TransitionNotAllowed, UsageError
from tasker.core.projects import add_alias, get_project, project_details


def test_add_from_issue_known_repository(ctx, fake_gh, alpha, widget):
    fake_gh.add_issue("acme/widget", 132, "Crash on start", "Steps:\n1. run\n", labels=["ui"])
    item = issues.add_from_issue(ctx, "acme/widget#132", priority="High", group="Server", current=True)
    assert (item.kind, item.status, item.project_id, item.repository_id) == ("task", "current", alpha, widget)
    assert (item.title, item.type, item.priority, item.group_name) == ("Crash on start", "feature", "High", "Server")
    assert item.body == "Issue: https://github.com/acme/widget/issues/132\n\nSteps:\n1. run"
    links = items.list_links(ctx, item.id)
    assert [(link.kind, link.display) for link in links] == [("issue", "acme/widget#132")]
    assert fake_gh.calls == [("issue_view", "acme/widget", 132)]


@pytest.mark.parametrize(
    ("labels", "given", "expected"),
    [(["Bug"], None, "bug"), (["bug", "ui"], "chore", "chore"), (["debug"], None, "feature")],
)
def test_add_from_issue_type_from_labels(ctx, fake_gh, widget, labels, given, expected):
    fake_gh.add_issue("acme/widget", 5, labels=labels)
    assert issues.add_from_issue(ctx, "https://github.com/acme/widget/issues/5", type=given).type == expected


def test_add_from_issue_bug_with_severity(ctx, fake_gh, widget):
    fake_gh.add_issue("acme/widget", 5, labels=["bug"])
    item = issues.add_from_issue(ctx, "acme/widget#5", severity="high")
    assert (item.type, item.severity) == ("bug", "High")


def test_add_from_issue_empty_body(ctx, fake_gh, widget):
    fake_gh.add_issue("acme/widget", 5, body="")
    assert issues.add_from_issue(ctx, "acme/widget#5").body == "Issue: https://github.com/acme/widget/issues/5"


def test_add_from_issue_short_ref_uses_current_repository(ctx, fake_gh, widget, make_git_repo):
    ctx.cwd = make_git_repo("clone", {"origin": "git@github.com:Acme/Widget.git"})
    fake_gh.add_issue("acme/widget", 9)
    assert items.list_links(ctx, issues.add_from_issue(ctx, "#9").id)[0].display == "acme/widget#9"


def test_add_from_issue_short_ref_needs_github_remote(ctx, fake_gh, widget, make_git_repo):
    ctx.cwd = make_git_repo("clone", {"origin": "https://gitlab.com/acme/widget.git"})
    with pytest.raises(UsageError, match="#N"):
        issues.add_from_issue(ctx, "#9")
    assert fake_gh.calls == []


def test_add_from_issue_through_alias(ctx, fake_gh, alpha, widget):
    add_alias(ctx, get_project(ctx, "alpha"), "widget", "https://github.com/acme/old-widget")
    fake_gh.add_issue("acme/old-widget", 3)
    assert issues.add_from_issue(ctx, "acme/old-widget#3").repository_id == widget


def test_add_from_issue_unknown_repository(ctx, fake_gh, make_project):
    make_project("gizmo-app")
    make_project("other")
    with pytest.raises(NotFound) as error:
        issues.add_from_issue(ctx, "acme/gizmo#1")
    assert error.value.exit_code == 3
    assert error.value.candidates == [{"project": "gizmo-app", "name": "gizmo-app"}]
    assert "-p" in error.value.hint
    assert fake_gh.calls == []


def test_add_from_issue_unknown_repository_with_project(ctx, fake_gh, alpha):
    fake_gh.add_issue("acme/gizmo", 1, "From gizmo")
    item = issues.add_from_issue(ctx, "acme/gizmo#1", project_slug="alpha")
    details = project_details(ctx, get_project(ctx, "alpha"))
    assert [repo["canonical_remote"] for repo in details["repositories"]] == ["github.com/acme/gizmo"]
    assert item.repository_id == details["repositories"][0]["id"]


def test_add_from_issue_other_project(ctx, fake_gh, widget, beta):
    with pytest.raises(UsageError, match="belongs to project 'alpha'"):
        issues.add_from_issue(ctx, "acme/widget#1", project_slug="beta")
    assert fake_gh.calls == []


def test_add_from_issue_same_project(ctx, fake_gh, widget):
    fake_gh.add_issue("acme/widget", 1)
    assert issues.add_from_issue(ctx, "acme/widget#1", project_slug="alpha").repository_id == widget


def test_add_from_issue_already_tracked(ctx, fake_gh, alpha, widget):
    tracked = items.create_item(ctx, "task", "Tracked", project_id=alpha)
    items.add_link(ctx, tracked.id, "issue", "acme/widget#15")
    with pytest.raises(UsageError, match="already tracked as T-1") as error:
        issues.add_from_issue(ctx, "https://github.com/acme/widget/issues/15")
    assert error.value.candidates == [{"item": "T-1", "title": "Tracked", "status": "backlog"}]
    assert fake_gh.calls == []


def test_add_from_issue_gh_failure_writes_nothing(ctx, fake_gh, alpha):
    with pytest.raises(ExternalError):
        issues.add_from_issue(ctx, "acme/gizmo#1", project_slug="alpha")
    assert project_details(ctx, get_project(ctx, "alpha"))["repositories"] == []


def test_add_from_issue_invalid_choice_rolls_back(ctx, fake_gh, alpha):
    fake_gh.add_issue("acme/gizmo", 1)
    with pytest.raises(UsageError, match="Severity"):
        issues.add_from_issue(ctx, "acme/gizmo#1", project_slug="alpha", severity="High")
    assert project_details(ctx, get_project(ctx, "alpha"))["repositories"] == []


def test_draft_explicit_repo_and_labels(ctx, alpha, widget):
    item = items.create_item(ctx, "task", "Title", project_id=alpha, body="Body text")
    draft = issues.issue_draft(ctx, item.id, "Acme/Other", [" bug ", "bug", "", "ui"])
    assert draft == {
        "item": "T-1",
        "repo": "Acme/Other",
        "title": "Title",
        "body": "Body text",
        "labels": ["bug", "ui"],
    }
    assert issues.issue_draft(ctx, item.id, "https://github.com/acme/other.git")["repo"] == "acme/other"
    with pytest.raises(UsageError, match="Invalid GitHub repository"):
        issues.issue_draft(ctx, item.id, "gitlab.com/acme/other")


def test_draft_uses_item_repository(ctx, alpha, widget, make_repo):
    make_repo(alpha, "second", "github.com/acme/second")
    item = items.create_item(ctx, "task", "Title", project_id=alpha, repository_id=widget)
    assert issues.issue_draft(ctx, item.id)["repo"] == "acme/widget"


def test_draft_item_repository_not_on_github(ctx, alpha, make_repo):
    repo = make_repo(alpha, "gl", "gitlab.com/acme/widget")
    item = items.create_item(ctx, "task", "Title", project_id=alpha, repository_id=repo)
    with pytest.raises(UsageError, match="not on github.com"):
        issues.issue_draft(ctx, item.id)


def test_draft_uses_only_project_repository(ctx, alpha, widget, make_repo):
    make_repo(alpha, "gl", "gitlab.com/acme/tool")
    make_repo(alpha, "local")
    item = items.create_item(ctx, "idea", "Idea", project_id=alpha)
    assert issues.issue_draft(ctx, item.id)["repo"] == "acme/widget"


def test_draft_several_project_repositories(ctx, alpha, widget, make_repo):
    make_repo(alpha, "second", "github.com/acme/second")
    item = items.create_item(ctx, "task", "Title", project_id=alpha)
    with pytest.raises(UsageError, match="several") as error:
        issues.issue_draft(ctx, item.id)
    assert error.value.candidates == [
        {"repository": "second", "remote": "github.com/acme/second"},
        {"repository": "widget", "remote": "github.com/acme/widget"},
    ]


def test_draft_project_without_github_repository(ctx, alpha):
    item = items.create_item(ctx, "task", "Title", project_id=alpha)
    with pytest.raises(UsageError, match="no GitHub repository"):
        issues.issue_draft(ctx, item.id)


def test_draft_global_idea_needs_repo(ctx):
    item = items.create_item(ctx, "idea", "Global")
    with pytest.raises(UsageError, match="global idea"):
        issues.issue_draft(ctx, item.id)
    assert issues.issue_draft(ctx, item.id, "acme/widget")["repo"] == "acme/widget"


def test_create_issue_links_it(ctx, fake_gh, alpha, widget, clock):
    item = items.create_item(ctx, "task", "Title", project_id=alpha, body="Body")
    link = issues.create_issue(ctx, item.id, labels=["bug"])
    assert fake_gh.calls == [("issue_create", "acme/widget", "Title", "Body", ["bug"])]
    assert (link.kind, link.display, link.state, link.state_fetched_at) == (
        "issue",
        "acme/widget#100",
        "OPEN",
        "2026-12-11T09:00:00Z",
    )
    stored = items.list_links(ctx, item.id)[0]
    assert (stored.display, stored.state) == ("acme/widget#100", "OPEN")


def test_create_issue_failure_links_nothing(ctx, fake_gh, alpha, widget):
    fake_gh.fail.add("issue_create")
    item = items.create_item(ctx, "task", "Title", project_id=alpha)
    with pytest.raises(ExternalError):
        issues.create_issue(ctx, item.id)
    assert items.list_links(ctx, item.id) == []


@pytest.fixture
def linked(ctx, fake_gh, alpha, widget):
    item = items.create_item(ctx, "task", "Linked", project_id=alpha, repository_id=widget)
    for number, state in ((1, "OPEN"), (2, "CLOSED"), (3, "OPEN")):
        fake_gh.add_issue("acme/widget", number, state=state)
        items.add_link(ctx, item.id, "issue", f"#{number}")
    fake_gh.add_pr("acme/widget", 4)
    items.add_link(ctx, item.id, "pr", "#4")
    items.add_link(ctx, item.id, "branch", "feature/x")
    return item


def test_open_issues_to_close(ctx, fake_gh, linked):
    assert [link.display for link in issues.open_issues_to_close(ctx, linked.id)] == ["acme/widget#1", "acme/widget#3"]
    assert fake_gh.calls == [
        ("states", [("issue", "acme/widget", 1), ("issue", "acme/widget", 2), ("issue", "acme/widget", 3)])
    ]


def test_open_issues_to_close_without_issues(ctx, fake_gh, alpha):
    item = items.create_item(ctx, "task", "Plain", project_id=alpha)
    assert issues.open_issues_to_close(ctx, item.id) == []
    assert fake_gh.calls == []


def test_cancel_closes_open_issues(ctx, fake_gh, linked):
    result = issues.cancel_item(ctx, linked.id, " Out of scope ")
    assert (result["item"].status, result["item"].summary) == ("cancelled", "Out of scope")
    assert [link.display for link in result["closed_issues"]] == ["acme/widget#1", "acme/widget#3"]
    closes = [call for call in fake_gh.calls if call[0] == "issue_close"]
    assert closes == [
        ("issue_close", "acme/widget", 1, "not planned", "Out of scope"),
        ("issue_close", "acme/widget", 3, "not planned", "Out of scope"),
    ]
    assert fake_gh.prs[("acme/widget", 4)] == "OPEN"
    assert {link.number: link.state for link in items.list_links(ctx, linked.id) if link.kind == "issue"} == {
        1: "CLOSED",
        2: "CLOSED",
        3: "CLOSED",
    }


def test_cancel_is_repeatable_after_failure(ctx, fake_gh, linked):
    fake_gh.fail.add(("issue_close", "acme/widget", 3))
    with pytest.raises(ExternalError):
        issues.cancel_item(ctx, linked.id, "Dropped")
    assert items.get_item(ctx, linked.id).status == "backlog"
    assert fake_gh.issues[("acme/widget", 1)]["state"] == "CLOSED"

    fake_gh.fail.clear()
    fake_gh.calls.clear()
    result = issues.cancel_item(ctx, linked.id, "Dropped")
    assert result["item"].status == "cancelled"
    assert [link.display for link in result["closed_issues"]] == ["acme/widget#3"]
    assert [call for call in fake_gh.calls if call[0] == "issue_close"] == [
        ("issue_close", "acme/widget", 3, "not planned", "Dropped")
    ]


def test_cancel_keeping_issues(ctx, fake_gh, linked):
    result = issues.cancel_item(ctx, linked.id, "Dropped", close_issues=False)
    assert (result["item"].status, result["closed_issues"]) == ("cancelled", [])
    assert fake_gh.calls == []


def test_cancel_checks_transition_first(ctx, fake_gh, linked):
    items.done(ctx, linked.id)
    with pytest.raises(TransitionNotAllowed):
        issues.cancel_item(ctx, linked.id, "Dropped")
    with pytest.raises(UsageError, match="reason"):
        issues.cancel_item(ctx, items.create_item(ctx, "idea", "Idea").id, " ")
    assert fake_gh.calls == []


def test_cancel_idea_closes_issues(ctx, fake_gh, alpha):
    idea = items.create_item(ctx, "idea", "Idea")
    fake_gh.add_issue("acme/widget", 8)
    items.add_link(ctx, idea.id, "issue", "acme/widget#8")
    assert [link.display for link in issues.cancel_item(ctx, idea.id, "No")["closed_issues"]] == ["acme/widget#8"]


def test_refresh_states_caches(ctx, fake_gh, linked, clock):
    links = items.list_links(ctx, linked.id)
    assert issues.refresh_states(ctx, links) == []
    assert [(link.display, link.state) for link in links] == [
        ("acme/widget#1", "OPEN"),
        ("acme/widget#2", "CLOSED"),
        ("acme/widget#3", "OPEN"),
        ("acme/widget#4", "OPEN"),
        ("feature/x", None),
    ]
    assert fake_gh.names() == ["states"]
    assert len(fake_gh.calls[0][1]) == 4
    stored = items.list_links(ctx, linked.id)
    assert [link.state_fetched_at for link in stored] == ["2026-12-11T09:00:00Z"] * 4 + [None]

    clock.advance(minutes=9)
    assert issues.refresh_states(ctx, stored) == []
    assert fake_gh.names() == ["states"]

    fake_gh.prs[("acme/widget", 4)] = "MERGED"
    clock.advance(minutes=1)
    issues.refresh_states(ctx, stored)
    assert fake_gh.names() == ["states", "states"]
    assert items.list_links(ctx, linked.id)[3].state == "MERGED"


def test_refresh_states_only_stale_links(ctx, fake_gh, linked, clock):
    issues.refresh_states(ctx, items.list_links(ctx, linked.id)[:2])
    clock.advance(minutes=5)
    issues.refresh_states(ctx, items.list_links(ctx, linked.id))
    assert [len(call[1]) for call in fake_gh.calls] == [2, 2]


def test_refresh_states_unknown_number(ctx, fake_gh, alpha):
    item = items.create_item(ctx, "task", "Gone", project_id=alpha)
    items.add_link(ctx, item.id, "issue", "acme/widget#77")
    links = items.list_links(ctx, item.id)
    assert issues.refresh_states(ctx, links) == []
    assert (links[0].state, links[0].state_fetched_at) == (None, "2026-12-11T09:00:00Z")


def test_refresh_states_failure_keeps_state(ctx, fake_gh, linked, clock):
    issues.refresh_states(ctx, items.list_links(ctx, linked.id))
    fake_gh.issues[("acme/widget", 1)]["state"] = "CLOSED"
    fake_gh.fail.add("states")
    clock.advance(hours=1)
    links = items.list_links(ctx, linked.id)
    warnings = issues.refresh_states(ctx, links)
    assert warnings == ["Could not refresh GitHub states: gh states failed"]
    assert links[0].state == "OPEN"
    stored = items.list_links(ctx, linked.id)[0]
    assert (stored.state, stored.state_fetched_at) == ("OPEN", "2026-12-11T09:00:00Z")


def make_task(ctx, project_id, title, links, status="backlog"):
    item = items.create_item(
        ctx, "task", title, project_id=project_id, status="current" if status == "current" else None
    )
    for kind, ref, state in links:
        link = items.add_link(ctx, item.id, kind, ref)
        with ctx.write() as conn:
            conn.execute("UPDATE links SET state = ? WHERE id = ?", (state, link.id))
    if status == "done":
        items.done(ctx, item.id)
    return item


def test_hints(ctx, alpha, beta):
    make_task(ctx, alpha, "All closed", [("issue", "acme/w#1", "CLOSED"), ("issue", "acme/w#2", "CLOSED")], "current")
    make_task(ctx, alpha, "One open", [("issue", "acme/w#3", "CLOSED"), ("issue", "acme/w#4", "OPEN")])
    make_task(ctx, alpha, "Merged", [("issue", "acme/w#5", "OPEN"), ("pr", "acme/w#6", "MERGED")])
    make_task(ctx, alpha, "Closed PR", [("pr", "acme/w#7", "CLOSED")])
    make_task(ctx, alpha, "Unknown", [("issue", "acme/w#8", None)])
    make_task(ctx, alpha, "Done", [("issue", "acme/w#9", "CLOSED")], "done")
    make_task(ctx, beta, "Other project", [("issue", "acme/w#10", "CLOSED")])
    idea = items.create_item(ctx, "idea", "Idea", project_id=alpha)
    items.add_link(ctx, idea.id, "issue", "acme/w#11")
    assert issues.hints(ctx, get_project(ctx, "alpha")) == [
        {"item": "T-1", "message": "T-1: acme/w#1, acme/w#2 closed — mark done?"},
        {"item": "T-3", "message": "T-3: acme/w#6 merged — mark done?"},
    ]


def test_create_repository_without_clone(ctx, fake_gh, alpha):
    result = issues.create_github_repository(ctx, get_project(ctx, "alpha"), "Acme/New")
    assert fake_gh.calls == [("repo_create", "Acme/New", True)]
    assert result["url"] == "https://github.com/Acme/New"
    assert (result["repository"].canonical_remote, result["repository"].label) == ("github.com/acme/new", "new")
    assert (result["private"], result["clone_path"]) == (True, None)


def test_create_repository_with_clone(ctx, fake_gh, alpha, tmp_path: Path):
    target = tmp_path / "clones" / "new"
    result = issues.create_github_repository(ctx, get_project(ctx, "alpha"), "acme/new", private=False, clone_to=target)
    assert fake_gh.names() == ["repo_create", "repo_clone"]
    assert fake_gh.created_repos == [("acme/new", False)]
    assert result["clone_path"] == target.resolve()
    details = project_details(ctx, get_project(ctx, "alpha"))["repositories"]
    assert [(repo["canonical_remote"], repo["paths"]) for repo in details] == [
        ("github.com/acme/new", [str(target.resolve())])
    ]


def test_create_repository_refuses_non_empty_folder(ctx, fake_gh, alpha, tmp_path: Path):
    target = tmp_path / "busy"
    target.mkdir()
    (target / "file").write_text("x")
    with pytest.raises(UsageError, match="not an empty folder"):
        issues.create_github_repository(ctx, get_project(ctx, "alpha"), "acme/new", clone_to=target)
    with pytest.raises(UsageError, match="Invalid GitHub repository"):
        issues.create_github_repository(ctx, get_project(ctx, "alpha"), "new")
    assert fake_gh.calls == []


def test_link_existing_stores_the_link_and_its_state(ctx, fake_gh, alpha, widget):
    item = items.create_item(ctx, "task", "Work", project_id=alpha, repository_id=widget)
    fake_gh.add_issue("acme/widget", 12)
    result = issues.link_existing(ctx, item.id, "issue", "#12")
    assert (result["link"].display, result["link"].state, result["also_tracked_by"]) == ("acme/widget#12", "OPEN", [])
    assert [(link.display, link.state) for link in items.list_links(ctx, item.id)] == [("acme/widget#12", "OPEN")]
    assert fake_gh.names() == ["states"]


def test_link_existing_pull_request(ctx, fake_gh, alpha, widget):
    item = items.create_item(ctx, "task", "Work", project_id=alpha, repository_id=widget)
    fake_gh.add_pr("acme/widget", 3, "MERGED")
    link = issues.link_existing(ctx, item.id, "pr", "https://github.com/acme/widget/pull/3")["link"]
    assert (link.kind, link.display, link.state) == ("pr", "acme/widget#3", "MERGED")


def test_link_existing_refuses_unknown_issues(ctx, fake_gh, alpha, widget):
    item = items.create_item(ctx, "task", "Work", project_id=alpha, repository_id=widget)
    with pytest.raises(NotFound, match="acme/widget#99 was not found on GitHub"):
        issues.link_existing(ctx, item.id, "issue", "acme/widget#99")
    assert items.list_links(ctx, item.id) == []


def test_link_existing_refuses_a_duplicate_without_asking_github(ctx, fake_gh, alpha, widget):
    item = items.create_item(ctx, "task", "Work", project_id=alpha, repository_id=widget)
    items.add_link(ctx, item.id, "issue", "acme/widget#12")
    with pytest.raises(UsageError, match="already linked"):
        issues.link_existing(ctx, item.id, "issue", "#12")
    assert fake_gh.calls == []


def test_link_existing_reports_other_items_tracking_the_issue(ctx, fake_gh, alpha, widget):
    first = items.create_item(ctx, "task", "First", project_id=alpha, repository_id=widget)
    second = items.create_item(ctx, "task", "Second", project_id=alpha, repository_id=widget)
    fake_gh.add_issue("acme/widget", 12)
    issues.link_existing(ctx, first.id, "issue", "#12")
    assert issues.link_existing(ctx, second.id, "issue", "#12")["also_tracked_by"] == [first.ref]


def test_link_existing_only_takes_issues_and_pull_requests(ctx, fake_gh, alpha):
    item = items.create_item(ctx, "task", "Work", project_id=alpha)
    with pytest.raises(UsageError, match="issue or pr"):
        issues.link_existing(ctx, item.id, "branch", "feature/x")
    assert fake_gh.calls == []


def test_link_urls(ctx, alpha):
    item = items.create_item(ctx, "task", "Work", project_id=alpha)
    issue = items.add_link(ctx, item.id, "issue", "acme/widget#12")
    pr = items.add_link(ctx, item.id, "pr", "acme/widget#3")
    branch = items.add_link(ctx, item.id, "branch", "feature/x")
    assert issue.url == "https://github.com/acme/widget/issues/12"
    assert pr.to_dict()["url"] == "https://github.com/acme/widget/pull/3"
    assert branch.url is None and "url" not in branch.to_dict()


def test_open_issues_for_linking(ctx, fake_gh, alpha, widget):
    tracked = items.create_item(ctx, "task", "Tracked", project_id=alpha, repository_id=widget)
    target = items.create_item(ctx, "task", "Target", project_id=alpha, repository_id=widget)
    for number in (1, 2, 3):
        fake_gh.add_issue("acme/widget", number, f"Issue {number}", labels=["ui"] if number == 1 else [])
    items.add_link(ctx, tracked.id, "issue", "acme/widget#1")
    items.add_link(ctx, target.id, "issue", "acme/widget#2")
    found = issues.open_issues_for_linking(ctx, target.id, "acme/widget")
    assert [(entry["number"], entry["title"], entry["labels"], entry["tracked_by"]) for entry in found] == [
        (3, "Issue 3", [], []),
        (1, "Issue 1", ["ui"], [tracked.ref]),
    ]
    assert fake_gh.calls == [("issue_list", "acme/widget", 200)]


def test_done_closes_open_issues_as_completed(ctx, fake_gh, linked):
    result = issues.done_item(ctx, linked.id, " Fixed the crash ")
    assert (result["item"].status, result["item"].summary) == ("done", "Fixed the crash")
    assert [link.display for link in result["closed_issues"]] == ["acme/widget#1", "acme/widget#3"]
    assert [call for call in fake_gh.calls if call[0] == "issue_close"] == [
        ("issue_close", "acme/widget", 1, "completed", "Fixed the crash"),
        ("issue_close", "acme/widget", 3, "completed", "Fixed the crash"),
    ]
    assert fake_gh.prs[("acme/widget", 4)] == "OPEN"


def test_done_without_summary_closes_without_comment(ctx, fake_gh, linked):
    issues.done_item(ctx, linked.id)
    assert ("issue_close", "acme/widget", 1, "completed", None) in fake_gh.calls


def test_done_keeping_issues(ctx, fake_gh, linked):
    result = issues.done_item(ctx, linked.id, "Done", close_issues=False)
    assert (result["item"].status, result["closed_issues"]) == ("done", [])
    assert fake_gh.calls == []


def test_done_is_repeatable_after_failure(ctx, fake_gh, linked):
    fake_gh.fail.add(("issue_close", "acme/widget", 3))
    with pytest.raises(ExternalError):
        issues.done_item(ctx, linked.id, "Fixed")
    assert items.get_item(ctx, linked.id).status == "backlog"
    fake_gh.fail.clear()
    fake_gh.calls.clear()
    assert [link.display for link in issues.done_item(ctx, linked.id, "Fixed")["closed_issues"]] == ["acme/widget#3"]


def test_done_checks_transition_first(ctx, fake_gh, linked):
    idea = items.create_item(ctx, "idea", "Idea")
    items.add_link(ctx, idea.id, "issue", "acme/widget#1")
    with pytest.raises(TransitionNotAllowed):
        issues.done_item(ctx, idea.id)
    assert fake_gh.calls == []


def test_close_offline_tracks_dangling_issues(ctx, fake_gh, linked):
    issues.refresh_states(ctx, items.list_links(ctx, linked.id))
    fake_gh.calls.clear()
    result = issues.close_offline(ctx, linked.id, "done", "Fixed", "gh: connection refused")
    assert (result["item"].status, result["item"].summary) == ("done", "Fixed")
    assert [link.display for link in result["left_open"]] == ["acme/widget#1", "acme/widget#3"]
    dangling = result["dangling"]
    assert (dangling.kind, dangling.status, dangling.title, dangling.type, dangling.project_id) == (
        "task",
        "backlog",
        "Close dangling issues",
        "chore",
        linked.project_id,
    )
    assert [(link.kind, link.display) for link in items.list_links(ctx, dangling.id)] == [
        ("issue", "acme/widget#1"),
        ("issue", "acme/widget#3"),
        ("discovered-from", linked.ref),
    ]
    event = items.list_events(ctx, linked.id)[-1]
    assert (event.action, event.data) == (
        "issues_left_open",
        {
            "issues": "acme/widget#1, acme/widget#3",
            "reason": "GitHub unreachable: gh: connection refused",
            "tracked_in": dangling.ref,
        },
    )
    assert fake_gh.calls == []


def test_close_offline_reuses_the_open_dangling_task(ctx, fake_gh, alpha, widget):
    first = items.create_item(ctx, "task", "First", project_id=alpha, repository_id=widget)
    second = items.create_item(ctx, "task", "Second", project_id=alpha, repository_id=widget)
    items.add_link(ctx, first.id, "issue", "acme/widget#1")
    items.add_link(ctx, second.id, "issue", "acme/widget#1")
    items.add_link(ctx, second.id, "issue", "acme/widget#2")
    dangling = issues.close_offline(ctx, first.id, "done", "", "offline")["dangling"]
    again = issues.close_offline(ctx, second.id, "cancel", "Dropped", "offline")
    assert again["item"].status == "cancelled"
    assert again["dangling"].id == dangling.id
    assert [link.display for link in items.list_links(ctx, dangling.id)] == [
        "acme/widget#1",
        first.ref,
        "acme/widget#2",
        second.ref,
    ]
    items.done(ctx, dangling.id)
    third = items.create_item(ctx, "task", "Third", project_id=alpha)
    items.add_link(ctx, third.id, "issue", "acme/widget#5")
    assert issues.close_offline(ctx, third.id, "done", "", "offline")["dangling"].id not in (dangling.id, None)


def test_close_offline_without_open_issues_tracks_nothing(ctx, fake_gh, alpha):
    item = items.create_item(ctx, "task", "Work", project_id=alpha)
    items.add_link(ctx, item.id, "pr", "acme/widget#4")
    result = issues.close_offline(ctx, item.id, "done", "", "offline")
    assert (result["item"].status, result["left_open"], result["dangling"]) == ("done", [], None)
    assert items.list_events(ctx, item.id)[-1].action == "status"


def test_close_offline_global_idea_records_the_issues_only(ctx, fake_gh):
    idea = items.create_item(ctx, "idea", "Idea")
    items.add_link(ctx, idea.id, "issue", "acme/widget#8")
    result = issues.close_offline(ctx, idea.id, "cancel", "No", "offline")
    assert (result["item"].status, result["dangling"]) == ("cancelled", None)
    event = items.list_events(ctx, idea.id)[-1]
    assert (event.action, event.data) == (
        "issues_left_open",
        {"issues": "acme/widget#8", "reason": "GitHub unreachable: offline"},
    )


def test_close_offline_checks_the_transition(ctx, fake_gh, alpha):
    item = items.create_item(ctx, "task", "Work", project_id=alpha)
    items.add_link(ctx, item.id, "issue", "acme/widget#1")
    with pytest.raises(UsageError, match="reason"):
        issues.close_offline(ctx, item.id, "cancel", " ", "offline")
    assert items.list_links(ctx, item.id)[0].display == "acme/widget#1"
    assert items.list_items(ctx, project_id=alpha) == [items.get_item(ctx, item.id)]
