import pytest

from tasker.core import items
from tasker.core.errors import NotFound, TransitionNotAllowed, UsageError


def events(ctx, item_id):
    return [(event.action, event.data) for event in items.list_events(ctx, item_id)]


def make(ctx, kind="task", project_id=None, **kwargs):
    return items.create_item(ctx, kind, kwargs.pop("title", f"A {kind}"), project_id=project_id, **kwargs)


def test_create_task_defaults(ctx, alpha):
    item = make(ctx, project_id=alpha, title="  Fix login  ")
    assert item.ref == "T-1"
    assert (item.kind, item.status, item.type, item.priority, item.severity) == (
        "task",
        "backlog",
        "feature",
        "Medium",
        None,
    )
    assert item.title == "Fix login"
    assert item.created_at == "2026-12-11T09:00:00Z"
    assert events(ctx, item.id) == [("created", {"kind": "task", "status": "backlog"})]


def test_create_normalizes_choices(ctx, alpha):
    item = make(ctx, project_id=alpha, type="BUG", severity="critical", priority="high", group=" Server ")
    assert (item.type, item.severity, item.priority, item.group_name) == ("bug", "Critical", "High", "Server")


def test_create_current_task(ctx, alpha):
    assert make(ctx, project_id=alpha, status="current").status == "current"


def test_create_idea_defaults_to_open_and_global(ctx):
    idea = make(ctx, "idea")
    assert (idea.kind, idea.status, idea.project_id) == ("idea", "open", None)


@pytest.mark.parametrize(
    ("kind", "kwargs", "message"),
    [
        ("task", {}, "needs a project"),
        ("task", {"status": "done"}, "cannot start in status"),
        ("idea", {"status": "current"}, "cannot start in status"),
        ("task", {"type": "story"}, "Invalid type"),
        ("task", {"severity": "High"}, "only allowed for bugs"),
        ("task", {"type": "bug", "severity": "Huge"}, "Invalid severity"),
        ("task", {"priority": "Urgent"}, "Invalid priority"),
        ("task", {"title": "   "}, "must not be empty"),
        ("epic", {}, "Invalid kind"),
    ],
)
def test_create_rejects_invalid_input(ctx, alpha, kind, kwargs, message):
    project_id = None if kind == "task" and not kwargs else alpha
    with pytest.raises(UsageError, match=message):
        make(ctx, kind, project_id=project_id, **kwargs)


def test_create_checks_repository_project(ctx, alpha, beta, make_repo):
    repo = make_repo(beta, "server")
    with pytest.raises(UsageError, match="does not belong"):
        make(ctx, project_id=alpha, repository_id=repo)
    with pytest.raises(UsageError, match="Global ideas"):
        make(ctx, "idea", repository_id=repo)
    with pytest.raises(NotFound):
        make(ctx, project_id=alpha, repository_id=999)
    assert make(ctx, project_id=beta, repository_id=repo).repository_id == repo


def test_create_unknown_project(ctx):
    with pytest.raises(NotFound):
        make(ctx, project_id=42)


def test_create_discovered_from(ctx, alpha):
    parent = make(ctx, project_id=alpha)
    child = make(ctx, project_id=alpha, discovered_from="T-1")
    links = items.list_links(ctx, child.id)
    assert [(link.kind, link.target_item_id) for link in links] == [("discovered-from", parent.id)]
    assert [item.id for item in items.items_discovered_from(ctx, parent.id)] == [child.id]
    assert events(ctx, child.id)[-1] == ("linked", {"kind": "discovered-from", "ref": "T-1"})
    with pytest.raises(NotFound):
        make(ctx, project_id=alpha, discovered_from=99)


def test_get_item(ctx, alpha):
    make(ctx, project_id=alpha)
    assert items.get_item(ctx, "t-1").id == 1
    with pytest.raises(NotFound):
        items.get_item(ctx, "T-5")
    with pytest.raises(UsageError):
        items.get_item(ctx, "X-1")


def test_edit_records_changed_fields(ctx, alpha, make_repo, clock):
    repo = make_repo(alpha, "server")
    item = make(ctx, project_id=alpha)
    clock.advance(minutes=1)
    edited = items.edit_item(
        ctx, item.id, title="New", body="Text", type="bug", severity="High", group="G", repository_id=repo
    )
    assert (edited.title, edited.body, edited.type, edited.severity, edited.group_name) == (
        "New",
        "Text",
        "bug",
        "High",
        "G",
    )
    assert edited.repository_id == repo
    assert edited.updated_at == "2026-12-11T09:01:00Z"
    assert events(ctx, item.id)[-1] == (
        "edited",
        {"fields": ["title", "body", "type", "severity", "group", "repository_id"]},
    )


def test_edit_noop_writes_nothing(ctx, alpha):
    item = make(ctx, project_id=alpha, title="Same")
    assert items.edit_item(ctx, item.id, title="Same", priority="medium") == item
    assert [action for action, _ in events(ctx, item.id)] == ["created"]


def test_edit_clears_values(ctx, alpha, make_repo):
    repo = make_repo(alpha, "server")
    item = make(ctx, project_id=alpha, type="bug", severity="Low", group="G", repository_id=repo)
    edited = items.edit_item(ctx, item.id, severity=None, group="", repository_id=None)
    assert (edited.severity, edited.group_name, edited.repository_id) == (None, None, None)


def test_edit_type_away_from_bug_clears_severity(ctx, alpha):
    item = make(ctx, project_id=alpha, type="bug", severity="Low")
    edited = items.edit_item(ctx, item.id, type="feature")
    assert edited.severity is None
    assert events(ctx, item.id)[-1] == ("edited", {"fields": ["type", "severity"]})


def test_edit_validates(ctx, alpha, beta, make_repo):
    item = make(ctx, project_id=alpha)
    with pytest.raises(UsageError, match="only allowed for bugs"):
        items.edit_item(ctx, item.id, severity="High")
    with pytest.raises(UsageError, match="does not belong"):
        items.edit_item(ctx, item.id, repository_id=make_repo(beta, "x"))
    with pytest.raises(UsageError, match="Cannot edit"):
        items.edit_item(ctx, item.id, status="done")
    with pytest.raises(UsageError):
        items.edit_item(ctx, item.id, title="")


def test_start_and_defer(ctx, alpha):
    item = make(ctx, project_id=alpha)
    assert items.start(ctx, item.id).status == "current"
    assert items.defer(ctx, item.id).status == "backlog"
    assert events(ctx, item.id)[1:] == [
        ("status", {"from": "backlog", "to": "current"}),
        ("status", {"from": "current", "to": "backlog"}),
    ]


@pytest.mark.parametrize("initial", ["backlog", "current"])
def test_done(ctx, alpha, clock, initial):
    item = make(ctx, project_id=alpha, status=initial)
    clock.advance(hours=1)
    closed = items.done(ctx, item.id, summary=" Shipped it ")
    assert (closed.status, closed.summary, closed.closed_at) == ("done", "Shipped it", "2026-12-11T10:00:00Z")
    assert events(ctx, item.id)[-1] == ("status", {"from": initial, "to": "done", "summary": "Shipped it"})


def test_done_without_summary(ctx, alpha):
    item = items.done(ctx, make(ctx, project_id=alpha).id)
    assert item.summary is None
    assert events(ctx, item.id)[-1] == ("status", {"from": "backlog", "to": "done"})


@pytest.mark.parametrize(("kind", "status"), [("task", "backlog"), ("task", "current"), ("idea", "open")])
def test_cancel(ctx, alpha, kind, status):
    item = make(ctx, kind, project_id=alpha, status=status)
    cancelled = items.cancel(ctx, item.id, "Not needed")
    assert (cancelled.status, cancelled.summary) == ("cancelled", "Not needed")
    assert cancelled.closed_at is not None
    assert events(ctx, item.id)[-1] == ("status", {"from": status, "to": "cancelled", "summary": "Not needed"})


def test_cancel_requires_reason(ctx, alpha):
    item = make(ctx, project_id=alpha)
    with pytest.raises(UsageError, match="reason"):
        items.cancel(ctx, item.id, "  ")


@pytest.mark.parametrize(
    ("kind", "close", "expected"),
    [("task", "done", "backlog"), ("task", "cancel", "backlog"), ("idea", "cancel", "open")],
)
def test_reopen(ctx, alpha, kind, close, expected):
    item = make(ctx, kind, project_id=alpha)
    if close == "done":
        items.done(ctx, item.id, "Old summary")
    else:
        items.cancel(ctx, item.id, "Old summary")
    reopened = items.reopen(ctx, item.id)
    assert (reopened.status, reopened.summary, reopened.closed_at) == (expected, None, None)
    closed_status = "done" if close == "done" else "cancelled"
    assert events(ctx, item.id)[-1] == (
        "reopened",
        {"from": closed_status, "to": expected, "summary": "Old summary"},
    )


def test_promote(ctx, alpha):
    idea = make(ctx, "idea", project_id=alpha)
    promoted = items.promote(ctx, idea.id)
    assert promoted.status == "promoted"
    assert promoted.closed_at is not None
    assert events(ctx, idea.id)[-1][0] == "promoted"


def test_to_task_from_project_idea_keeps_fields_and_repository(ctx, alpha, make_repo):
    repo = make_repo(alpha, "server")
    idea = make(
        ctx, "idea", project_id=alpha, type="bug", severity="High", priority="Low", group="G", repository_id=repo
    )
    task = items.to_task(ctx, idea.id, alpha, current=True)
    assert (task.kind, task.status, task.project_id, task.repository_id) == ("task", "current", alpha, repo)
    assert (task.type, task.severity, task.priority, task.group_name) == ("bug", "High", "Low", "G")
    assert events(ctx, idea.id)[-1] == ("kind", {"from": "idea", "to": "task", "status": "current"})


def test_to_task_from_other_project_clears_repository(ctx, alpha, beta, make_repo):
    idea = make(ctx, "idea", project_id=alpha, repository_id=make_repo(alpha, "server"))
    task = items.to_task(ctx, idea.id, beta)
    assert (task.status, task.project_id, task.repository_id) == ("backlog", beta, None)
    assert events(ctx, idea.id)[-2:] == [
        ("kind", {"from": "idea", "to": "task", "status": "backlog"}),
        ("moved", {"from_project": "alpha", "to_project": "beta"}),
    ]


def test_to_task_from_global_idea(ctx, alpha):
    idea = make(ctx, "idea")
    task = items.to_task(ctx, idea.id, alpha)
    assert task.project_id == alpha
    assert events(ctx, idea.id)[-1] == ("moved", {"from_project": None, "to_project": "alpha"})


def test_to_task_requires_project(ctx):
    idea = make(ctx, "idea")
    with pytest.raises(UsageError, match="needs a project"):
        items.to_task(ctx, idea.id, None)


@pytest.mark.parametrize("status", ["backlog", "current"])
def test_to_idea_in_project(ctx, alpha, make_repo, status):
    repo = make_repo(alpha, "server")
    task = make(ctx, project_id=alpha, status=status, repository_id=repo, priority="High")
    idea = items.to_idea(ctx, task.id)
    assert (idea.kind, idea.status, idea.project_id, idea.repository_id, idea.priority) == (
        "idea",
        "open",
        alpha,
        repo,
        "High",
    )
    assert events(ctx, task.id)[-1] == ("kind", {"from": "task", "to": "idea", "status": "open"})


def test_to_idea_global(ctx, alpha, make_repo):
    task = make(ctx, project_id=alpha, repository_id=make_repo(alpha, "server"))
    idea = items.to_idea(ctx, task.id, make_global=True)
    assert (idea.project_id, idea.repository_id) == (None, None)
    assert events(ctx, task.id)[-1] == ("moved", {"from_project": "alpha", "to_project": None})


def test_project_idea_to_global(ctx, alpha, make_repo):
    idea = make(ctx, "idea", project_id=alpha, repository_id=make_repo(alpha, "server"), priority="High")
    moved = items.to_idea(ctx, idea.id, make_global=True)
    assert (moved.kind, moved.status, moved.project_id, moved.repository_id, moved.priority) == (
        "idea",
        "open",
        None,
        None,
        "High",
    )
    assert [action for action, _ in events(ctx, idea.id)] == ["created", "moved"]
    assert events(ctx, idea.id)[-1] == ("moved", {"from_project": "alpha", "to_project": None})


@pytest.mark.parametrize("status", ["cancelled", "promoted"])
def test_closed_project_idea_cannot_go_global(ctx, alpha, status):
    item_id = _closed(ctx, alpha, "idea", status)
    with pytest.raises(TransitionNotAllowed, match=f"Cannot make T-1 global: it is an idea with status {status}"):
        items.to_idea(ctx, item_id, make_global=True)
    assert items.get_item(ctx, item_id).project_id == alpha


def test_ideas_need_global_and_a_project(ctx, alpha):
    project_idea = make(ctx, "idea", project_id=alpha)
    with pytest.raises(TransitionNotAllowed, match="already an idea") as error:
        items.to_idea(ctx, project_idea.id)
    assert "--global" in error.value.hint
    global_idea = make(ctx, "idea")
    with pytest.raises(TransitionNotAllowed, match="already a global idea"):
        items.to_idea(ctx, global_idea.id, make_global=True)
    assert [action for action, _ in events(ctx, global_idea.id)] == ["created"]


@pytest.mark.parametrize(("kind", "status"), [("task", "backlog"), ("task", "current"), ("idea", "open")])
def test_move(ctx, alpha, beta, make_repo, kind, status):
    item = make(ctx, kind, project_id=alpha, status=status, repository_id=make_repo(alpha, "a"), group="G")
    moved = items.move(ctx, item.id, beta)
    assert (moved.kind, moved.status, moved.project_id, moved.repository_id, moved.group_name) == (
        kind,
        status,
        beta,
        None,
        "G",
    )
    assert events(ctx, item.id)[-1] == ("moved", {"from_project": "alpha", "to_project": "beta"})


def test_move_sets_repository_of_target(ctx, alpha, beta, make_repo):
    item = make(ctx, project_id=alpha)
    target_repo = make_repo(beta, "b")
    assert items.move(ctx, item.id, beta, target_repo).repository_id == target_repo
    with pytest.raises(UsageError, match="does not belong"):
        items.move(ctx, item.id, alpha, target_repo)


def test_move_global_idea_into_project(ctx, alpha):
    idea = make(ctx, "idea")
    assert items.move(ctx, idea.id, alpha).project_id == alpha


def test_move_same_project(ctx, alpha):
    item = make(ctx, project_id=alpha)
    with pytest.raises(UsageError, match="already in this project"):
        items.move(ctx, item.id, alpha)


def _closed(ctx, project_id, kind, status):
    item = make(ctx, kind, project_id=project_id)
    if status == "done":
        items.done(ctx, item.id)
    elif status == "cancelled":
        items.cancel(ctx, item.id, "no")
    elif status == "promoted":
        items.promote(ctx, item.id)
    elif status == "current":
        items.start(ctx, item.id)
    return item.id


DISALLOWED = [
    ("start", "task", "current"),
    ("start", "task", "done"),
    ("start", "task", "cancelled"),
    ("start", "idea", "open"),
    ("defer", "task", "backlog"),
    ("defer", "task", "done"),
    ("defer", "idea", "open"),
    ("done", "task", "done"),
    ("done", "task", "cancelled"),
    ("done", "idea", "open"),
    ("cancel", "task", "done"),
    ("cancel", "task", "cancelled"),
    ("cancel", "idea", "cancelled"),
    ("cancel", "idea", "promoted"),
    ("reopen", "task", "backlog"),
    ("reopen", "task", "current"),
    ("reopen", "idea", "open"),
    ("reopen", "idea", "promoted"),
    ("to_task", "task", "backlog"),
    ("to_task", "idea", "cancelled"),
    ("to_task", "idea", "promoted"),
    ("to_idea", "idea", "open"),
    ("to_idea", "task", "done"),
    ("to_idea", "task", "cancelled"),
    ("move", "task", "done"),
    ("move", "task", "cancelled"),
    ("move", "idea", "promoted"),
    ("promote", "task", "backlog"),
    ("promote", "idea", "cancelled"),
    ("promote", "idea", "promoted"),
]


@pytest.mark.parametrize(("action", "kind", "status"), DISALLOWED)
def test_disallowed_transitions(ctx, alpha, beta, action, kind, status):
    item_id = _closed(ctx, alpha, kind, status)
    calls = {
        "start": lambda: items.start(ctx, item_id),
        "defer": lambda: items.defer(ctx, item_id),
        "done": lambda: items.done(ctx, item_id),
        "cancel": lambda: items.cancel(ctx, item_id, "why"),
        "reopen": lambda: items.reopen(ctx, item_id),
        "to_task": lambda: items.to_task(ctx, item_id, alpha),
        "to_idea": lambda: items.to_idea(ctx, item_id),
        "move": lambda: items.move(ctx, item_id, beta),
        "promote": lambda: items.promote(ctx, item_id),
    }
    before = events(ctx, item_id)
    with pytest.raises(TransitionNotAllowed, match=f"status {status}"):
        calls[action]()
    assert events(ctx, item_id) == before


def test_list_items_filters_and_order(ctx, alpha, beta):
    low = make(ctx, project_id=alpha, priority="Low", group="Server")
    high = make(ctx, project_id=alpha, priority="High")
    bug = make(ctx, project_id=alpha, priority="High", type="bug", severity="Critical")
    current = make(ctx, project_id=alpha, status="current", priority="Low", group="server")
    done = make(ctx, project_id=alpha)
    items.done(ctx, done.id)
    idea = make(ctx, "idea", project_id=alpha)
    other = make(ctx, project_id=beta)
    global_idea = make(ctx, "idea")

    def ids(**kwargs):
        return [item.id for item in items.list_items(ctx, **kwargs)]

    assert ids(project_id=alpha) == [current.id, bug.id, high.id, low.id, idea.id]
    assert ids(project_id=alpha, kind="task") == [current.id, bug.id, high.id, low.id]
    assert ids(project_id=alpha, statuses=["done"]) == [done.id]
    assert ids(project_id=alpha, statuses=["current", "open"]) == [current.id, idea.id]
    assert ids(project_id=alpha, group="SERVER") == [current.id, low.id]
    assert ids(scope="global") == [global_idea.id]
    assert ids(scope="all", kind="task") == [current.id, bug.id, high.id, other.id, low.id]


def test_list_items_validation(ctx, alpha):
    with pytest.raises(UsageError):
        items.list_items(ctx)
    with pytest.raises(UsageError, match="Invalid status"):
        items.list_items(ctx, project_id=alpha, statuses=["closed"])
    with pytest.raises(UsageError, match="Invalid scope"):
        items.list_items(ctx, scope="everything")


def test_start_allow_current_returns_current_task_unchanged(ctx, alpha):
    item = make(ctx, project_id=alpha, status="current")
    before = events(ctx, item.id)
    assert items.start(ctx, item.id, allow_current=True) == item
    assert events(ctx, item.id) == before
