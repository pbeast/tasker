from tasker.core import items
from tasker.core.projects import get_project
from tasker.core.views import context_view, show_view


def test_views_without_github_links_do_not_call_gh(ctx, fake_gh, alpha):
    task = items.create_item(ctx, "task", "Plain", project_id=alpha, status="current")
    items.add_link(ctx, task.id, "branch", "feature/x")
    view = context_view(ctx, get_project(ctx, "alpha"))
    assert (view["hints"], "warnings" in view) == ([], False)
    show_view(ctx, task.id)
    assert fake_gh.calls == []


def test_context_view_refreshes_states_and_hints(ctx, fake_gh, alpha, widget):
    current = items.create_item(ctx, "task", "Current", project_id=alpha, status="current")
    backlog = items.create_item(ctx, "task", "Later", project_id=alpha)
    done = items.create_item(ctx, "task", "Done", project_id=alpha)
    fake_gh.add_issue("acme/widget", 1, state="CLOSED")
    fake_gh.add_pr("acme/widget", 2, state="OPEN")
    fake_gh.add_issue("acme/widget", 3, state="CLOSED")
    items.add_link(ctx, current.id, "issue", "acme/widget#1")
    items.add_link(ctx, backlog.id, "pr", "acme/widget#2")
    items.add_link(ctx, done.id, "issue", "acme/widget#3")
    items.done(ctx, done.id)

    view = context_view(ctx, get_project(ctx, "alpha"))
    assert fake_gh.calls == [("states", [("issue", "acme/widget", 1), ("pr", "acme/widget", 2)])]
    assert view["current"][0]["items"][0]["links"][0]["state"] == "CLOSED"
    assert view["backlog"][0]["links"][0]["state"] == "OPEN"
    assert view["hints"] == [{"item": "T-1", "message": "T-1: acme/widget#1 closed — mark done?"}]


def test_context_view_offline(ctx, fake_gh, alpha):
    task = items.create_item(ctx, "task", "Current", project_id=alpha, status="current")
    items.add_link(ctx, task.id, "issue", "acme/widget#1")
    view = context_view(ctx, get_project(ctx, "alpha"), offline=True)
    assert fake_gh.calls == []
    assert view["current"][0]["items"][0]["links"][0]["state"] is None


def test_context_view_warning(ctx, fake_gh, alpha):
    fake_gh.fail.add("states")
    task = items.create_item(ctx, "task", "Current", project_id=alpha, status="current")
    items.add_link(ctx, task.id, "issue", "acme/widget#1")
    assert context_view(ctx, get_project(ctx, "alpha"))["warnings"] == [
        "Could not refresh GitHub states: gh states failed"
    ]


def test_show_view_states(ctx, fake_gh, alpha):
    task = items.create_item(ctx, "task", "Task", project_id=alpha)
    items.add_link(ctx, task.id, "pr", "acme/widget#5")
    fake_gh.add_pr("acme/widget", 5, "MERGED")
    assert show_view(ctx, task.id, offline=True)["links"][0]["state"] is None
    assert show_view(ctx, task.id)["links"][0]["state"] == "MERGED"
    fake_gh.fail.add("states")
    view = show_view(ctx, task.id)
    assert (view["links"][0]["state"], "warnings" in view) == ("MERGED", False)
