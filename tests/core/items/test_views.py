from tasker.core import files, items
from tasker.core.projects import get_project
from tasker.core.views import context_view, list_view, show_view


def task(ctx, project_id, title, **kwargs):
    return items.create_item(ctx, "task", title, project_id=project_id, **kwargs)


def test_context_view_groups_current_tasks(ctx, alpha, clock):
    first_server = task(ctx, alpha, "Server one", group="Server")
    loose = task(ctx, alpha, "Loose", status="current")
    client = task(ctx, alpha, "Client one", group="Client", status="current")
    server = task(ctx, alpha, "Server two", group="Server", status="current")
    items.done(ctx, first_server.id)
    items.add_link(ctx, server.id, "branch", "server-two")

    view = context_view(ctx, get_project(ctx, "alpha"))
    assert [(g["group"], [i["id"] for i in g["items"]]) for g in view["current"]] == [
        ("Server", [server.ref]),
        ("Client", [client.ref]),
        (None, [loose.ref]),
    ]
    assert view["current"][0]["items"][0]["links"][0]["display"] == "server-two"
    assert view["project"]["slug"] == "alpha"
    assert view["context"] == ""
    assert view["hints"] == []


def test_context_view_backlog_sort(ctx, alpha, clock):
    low = task(ctx, alpha, "Low", priority="Low")
    clock.advance(minutes=1)
    medium_old = task(ctx, alpha, "Medium old")
    clock.advance(minutes=1)
    bug_low = task(ctx, alpha, "Bug low", type="bug", severity="Low", priority="High")
    clock.advance(minutes=1)
    plain_high = task(ctx, alpha, "High plain", priority="High")
    clock.advance(minutes=1)
    bug_critical = task(ctx, alpha, "Bug critical", type="bug", severity="Critical", priority="High")
    clock.advance(minutes=1)
    medium_new = task(ctx, alpha, "Medium new")

    view = context_view(ctx, get_project(ctx, "alpha"))
    assert [entry["id"] for entry in view["backlog"]] == [
        item.ref for item in (bug_critical, bug_low, plain_high, medium_old, medium_new, low)
    ]


def test_context_view_reads_context_file_and_counts_ideas(ctx, alpha, beta):
    path = files.context_path(ctx.data_root, "alpha")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("Deployed on prod.\n", encoding="utf-8")
    items.create_item(ctx, "idea", "One", project_id=alpha)
    items.create_item(ctx, "idea", "Two", project_id=alpha)
    cancelled = items.create_item(ctx, "idea", "Three", project_id=alpha)
    items.cancel(ctx, cancelled.id, "no")
    items.create_item(ctx, "idea", "Elsewhere", project_id=beta)
    items.create_item(ctx, "idea", "Global")

    view = context_view(ctx, get_project(ctx, "alpha"))
    assert view["context"] == "Deployed on prod.\n"
    assert view["context_path"] == str(path)
    assert view["ideas_open"] == 2


def test_show_view(ctx, alpha, make_repo, data_root):
    repo = make_repo(alpha, "widget", "github.com/acme/widget")
    parent = task(ctx, alpha, "Parent", repository_id=repo, body="Body")
    child = task(ctx, alpha, "Child", discovered_from=parent.id)
    plans = files.project_plans_dir(data_root, "alpha")
    plans.mkdir(parents=True)
    (plans / "parent.md").write_text("x")
    items.add_link(ctx, parent.id, "plan", "docs/plans/parent.md")
    items.add_link(ctx, parent.id, "issue", "#4")
    items.start(ctx, parent.id)

    view = show_view(ctx, parent.ref)
    assert view["item"]["id"] == parent.ref
    assert view["item"]["body"] == "Body"
    assert (view["project"], view["repository"]) == ("alpha", "widget")
    assert [link["display"] for link in view["links"]] == ["parent.md", "acme/widget#4"]
    assert [plan["ref"] for plan in view["plans"]] == ["parent.md"]
    assert [entry["id"] for entry in view["discovered"]] == [child.ref]
    assert [event["action"] for event in view["events"]] == ["created", "linked", "linked", "status"]

    child_view = show_view(ctx, child.id)
    assert child_view["links"][0]["target_item_id"] == parent.ref
    assert child_view["links"][0]["target_title"] == "Parent"


def test_list_view_adds_project_slug(ctx, alpha):
    task(ctx, alpha, "One")
    items.create_item(ctx, "idea", "Global")
    view = list_view(ctx, scope="all")
    assert [(entry["title"], entry["project"]) for entry in view["items"]] == [("One", "alpha"), ("Global", None)]
    assert view["scope"] == "all"
