import os

import pytest

from tasker.core import files, items, plans
from tasker.core.errors import NotFound, UsageError
from tasker.core.projects import ensure_context_file, get_project
from tasker.core.views import context_view, show_view


def task(ctx, project_id, title="Task"):
    return items.create_item(ctx, "task", title, project_id=project_id)


def events(ctx, item_id):
    return [(event.action, event.data) for event in items.list_events(ctx, item_id)]


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Tasker design", "tasker-design"),
        ("  Über   Plan: v2!  ", "uber-plan-v2"),
        ("!!!", ""),
        ("word " * 30, ("word-" * 12).rstrip("-")),
    ],
)
def test_slugify(title, slug):
    assert plans.slugify(title) == slug


def test_plans_home(ctx, alpha, data_root):
    assert plans.plans_home(ctx, task(ctx, alpha)) == data_root / "projects" / "alpha" / "plans"
    project_idea = items.create_item(ctx, "idea", "Scoped", project_id=alpha)
    assert plans.plans_home(ctx, project_idea) == data_root / "projects" / "alpha" / "plans"
    idea = items.create_item(ctx, "idea", "Free")
    assert plans.plans_home(ctx, idea) == data_root / "ideas" / f"T-{idea.id}" / "plans"


def test_new_plan_for_project_task(ctx, alpha, alpha_plans):
    item = task(ctx, alpha)
    path = plans.new_plan(ctx, item.id, "Tasker design")
    assert path == alpha_plans / "2026-12-11-tasker-design.md"
    assert path.read_text(encoding="utf-8") == "# Tasker design\n\nItem: T-1\n"
    assert [link.ref for link in items.list_links(ctx, item.id)] == ["2026-12-11-tasker-design.md"]
    assert events(ctx, item.id)[-1] == ("linked", {"kind": "plan", "ref": "2026-12-11-tasker-design.md"})


def test_new_plan_for_global_idea(ctx, data_root):
    idea = items.create_item(ctx, "idea", "Free")
    path = plans.new_plan(ctx, idea.id, "Research")
    assert path == data_root / "ideas" / "T-1" / "plans" / "2026-12-11-research.md"
    assert path.is_file()


def test_new_plan_errors(ctx, alpha, alpha_plans, write_plan):
    item = task(ctx, alpha)
    plans.new_plan(ctx, item.id, "Design")
    with pytest.raises(UsageError, match="already exists"):
        plans.new_plan(ctx, item.id, "Design")
    write_plan(alpha_plans, "2026-12-11-old.md", executed=True)
    with pytest.raises(UsageError, match="already exists"):
        plans.new_plan(ctx, item.id, "Old")
    with pytest.raises(UsageError):
        plans.new_plan(ctx, item.id, "   ")
    assert plans.new_plan(ctx, item.id, "???").name == "2026-12-11-plan.md"


def test_new_plan_reuses_dangling_link(ctx, alpha, link_missing):
    item = task(ctx, alpha)
    link_missing(ctx, item, "2026-12-11-design.md")
    plans.new_plan(ctx, item.id, "Design")
    assert len(items.list_links(ctx, item.id)) == 1


def test_link_and_unlink(ctx, alpha, alpha_plans, write_plan):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "a.md")
    write_plan(alpha_plans, "b.md", executed=True)
    assert plans.link_plan(ctx, item.id, "a.md").ref == "a.md"
    assert plans.link_plan(ctx, item.id, str(alpha_plans / "executed" / "b.md")).ref == "b.md"
    with pytest.raises(UsageError, match="already linked"):
        plans.link_plan(ctx, item.id, "a.md")
    with pytest.raises(NotFound) as error:
        plans.link_plan(ctx, item.id, "missing.md")
    assert str(alpha_plans) in error.value.hint
    assert plans.unlink_plan(ctx, item.id, "docs/plans/a.md").ref == "a.md"
    assert [link.ref for link in items.list_links(ctx, item.id)] == ["b.md"]
    with pytest.raises(NotFound):
        plans.unlink_plan(ctx, item.id, "a.md")


def test_link_through_repository_symlink(ctx, alpha, alpha_plans, write_plan, tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    alpha_plans.mkdir(parents=True)
    os.symlink(alpha_plans, repo / "docs" / "plans")
    (repo / "docs" / "plans" / "design.md").write_text("x", encoding="utf-8")
    monkeypatch.chdir(repo)
    item = task(ctx, alpha)
    assert plans.link_plan(ctx, item.id, "docs/plans/design.md").ref == "design.md"
    assert plans.locate_plan(ctx, item, "design.md") == (alpha_plans / "design.md", "active")


def test_link_requires_file_in_item_home(ctx, alpha, beta, beta_plans, write_plan):
    write_plan(beta_plans, "b.md")
    with pytest.raises(NotFound):
        plans.link_plan(ctx, task(ctx, alpha).id, "b.md")


def test_done_plan(ctx, alpha, alpha_plans, write_plan, monkeypatch):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "a.md")
    write_plan(alpha_plans, "b.md")
    write_plan(alpha_plans, "c.md")
    plans.link_plan(ctx, item.id, "a.md")
    target = plans.done_plan(ctx, "a.md", item_id=item.id)
    assert target == alpha_plans / "executed" / "a.md"
    assert not (alpha_plans / "a.md").exists()
    assert [link.ref for link in items.list_links(ctx, item.id)] == ["a.md"]
    assert plans.locate_plan(ctx, item, "a.md") == (target, "executed")
    assert plans.done_plan(ctx, "b.md", project="alpha").is_file()
    monkeypatch.setitem(ctx.env, "TASKER_PROJECT", "alpha")
    assert plans.done_plan(ctx, "c.md").is_file()


def test_done_plan_errors(ctx, alpha, alpha_plans, write_plan):
    write_plan(alpha_plans, "a.md")
    write_plan(alpha_plans, "a.md", executed=True)
    write_plan(alpha_plans, "b.md", executed=True)
    with pytest.raises(UsageError, match="already exists"):
        plans.done_plan(ctx, "a.md", project="alpha")
    with pytest.raises(NotFound) as error:
        plans.done_plan(ctx, "b.md", project="alpha")
    assert "already executed" in error.value.hint
    with pytest.raises(NotFound):
        plans.done_plan(ctx, "zzz.md", project="alpha")
    with pytest.raises(UsageError):
        plans.done_plan(ctx, "a.md", item_id=1, project="alpha")


def test_plan_path(ctx, alpha, alpha_plans, write_plan):
    write_plan(alpha_plans, "a.md", executed=True)
    assert plans.plan_path(ctx, "a.md", project="alpha") == (alpha_plans / "executed" / "a.md", "executed")
    with pytest.raises(NotFound):
        plans.plan_path(ctx, "b.md", project="alpha")


def test_list_plans(ctx, alpha, beta, alpha_plans, beta_plans, write_plan, link, link_missing):
    first = task(ctx, alpha, "First")
    second = task(ctx, alpha, "Second")
    other = task(ctx, beta, "Other")
    write_plan(alpha_plans, "a.md")
    write_plan(alpha_plans, "free.md")
    write_plan(alpha_plans, ".DS_Store")
    write_plan(alpha_plans, "old.md", executed=True)
    write_plan(beta_plans, "a.md")
    link(ctx, first, "a.md", "old.md")
    link_missing(ctx, first, "gone.md")
    link(ctx, second, "a.md")
    link(ctx, other, "a.md")

    data = plans.list_plans(ctx, project="alpha")
    assert data["project"] == "alpha"
    assert data["idea"] is None
    assert data["home"] == str(alpha_plans)
    assert data["active"] == [
        {"name": "a.md", "path": str(alpha_plans / "a.md"), "items": ["T-1", "T-2"], "unlinked": False},
        {"name": "free.md", "path": str(alpha_plans / "free.md"), "items": [], "unlinked": True},
    ]
    assert data["executed"] == [
        {"name": "old.md", "path": str(alpha_plans / "executed" / "old.md"), "items": ["T-1"], "unlinked": False}
    ]
    assert data["dangling"] == [{"item": "T-1", "name": "gone.md"}]


def test_list_plans_of_global_idea(ctx, data_root, write_plan, link):
    idea = items.create_item(ctx, "idea", "Free")
    home = files.idea_plans_dir(data_root, idea.id)
    write_plan(home, "r.md")
    link(ctx, idea, "r.md")
    data = plans.list_plans(ctx, idea_id=idea.ref)
    assert (data["project"], data["idea"], data["home"]) == (None, "T-1", str(home))
    assert data["active"][0]["items"] == ["T-1"]
    assert data["executed"] == []


def test_list_plans_requires_project(ctx, alpha):
    with pytest.raises(NotFound):
        plans.list_plans(ctx)
    with pytest.raises(UsageError):
        plans.list_plans(ctx, project="alpha", idea_id=1)


def test_show_view_plan_state(ctx, alpha, alpha_plans, write_plan, link, link_missing):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "a.md")
    write_plan(alpha_plans, "b.md", executed=True)
    link(ctx, item, "a.md", "b.md")
    link_missing(ctx, item, "c.md")
    view = show_view(ctx, item.id)
    states = [(plan["ref"], plan["state"], plan["path"]) for plan in view["plans"]]
    assert states == [
        ("a.md", "active", str(alpha_plans / "a.md")),
        ("b.md", "executed", str(alpha_plans / "executed" / "b.md")),
        ("c.md", "missing", str(alpha_plans / "c.md")),
    ]
    assert view["links"][0]["state"] == "active"


def test_context_view_lists_active_plans(ctx, alpha, alpha_plans, write_plan):
    write_plan(alpha_plans, "b.md")
    write_plan(alpha_plans, "a.md")
    write_plan(alpha_plans, "old.md", executed=True)
    assert context_view(ctx, get_project(ctx, "alpha"))["plans"] == ["a.md", "b.md"]


def test_ensure_context_file(ctx, alpha, data_root):
    project = get_project(ctx, "alpha")
    path = ensure_context_file(ctx, project)
    assert path == data_root / "projects" / "alpha" / "context.md"
    assert path.read_text(encoding="utf-8") == "# Alpha\n\n"
    path.write_text("kept", encoding="utf-8")
    assert ensure_context_file(ctx, project).read_text(encoding="utf-8") == "kept"
