import json
from pathlib import Path

import pytest

from tasker.core import files, items, plans
from tasker.core.errors import NotFound, UsageError
from tasker.core.projects import create_project


@pytest.fixture
def task(ctx):
    project = create_project(ctx, "app")
    return items.create_item(ctx, "task", "Thing", project_id=project.id)


@pytest.fixture
def inbox(data_root: Path) -> Path:
    return files.project_plans_dir(data_root, "app")


def events(ctx, item_id, action):
    rows = ctx.conn.execute("SELECT data FROM events WHERE item_id = ? AND action = ?", (item_id, action))
    return [json.loads(row["data"]) for row in rows]


def test_slugify():
    assert plans.slugify("Tasker design: v2!") == "tasker-design-v2"
    assert plans.slugify("Ünïcode") == "unicode"
    assert len(plans.slugify("x" * 100)) == plans.SLUG_LIMIT


def test_new_plan_goes_to_the_item_folder(ctx, data_root, task):
    entry = plans.new_plan(ctx, task.ref, "Tasker design")
    path = data_root / "items" / f"T-{task.id}" / "plans" / "2026-12-11-tasker-design.md"
    assert entry["path"] == str(path)
    assert path.read_text() == f"# Tasker design\n\nItem: {task.ref}\n"
    assert events(ctx, task.id, "plan added") == [{"name": path.name}]
    with pytest.raises(UsageError, match="already has a plan"):
        plans.new_plan(ctx, task.id, "Tasker design")
    with pytest.raises(UsageError):
        plans.new_plan(ctx, task.id, "  ")


def test_new_plan_for_a_global_idea(ctx, data_root):
    idea = items.create_item(ctx, "idea", "Research")
    entry = plans.new_plan(ctx, idea.id, "Notes")
    assert entry["path"] == str(data_root / "items" / f"T-{idea.id}" / "plans" / "2026-12-11-notes.md")


def test_link_moves_a_plan_from_the_inbox(ctx, task, inbox):
    (inbox / "design.md").write_text("# Design\n")
    entry = plans.link_plan(ctx, task.id, "design.md")
    assert Path(entry["path"]).read_text() == "# Design\n"
    assert not (inbox / "design.md").exists()
    assert events(ctx, task.id, "plan added") == [{"name": "design.md", "source": "inbox"}]


def test_link_numbers_a_taken_name(ctx, task, inbox):
    (inbox / "design.md").write_text("one")
    plans.link_plan(ctx, task.id, "design.md")
    (inbox / "design.md").write_text("two")
    assert plans.link_plan(ctx, task.id, "design.md")["name"] == "design-1.md"


def test_link_accepts_a_path_into_the_inbox(ctx, task, inbox, tmp_path):
    (inbox / "design.md").write_text("x")
    clone = tmp_path / "work" / "docs"
    clone.mkdir()
    (clone / "plans").symlink_to(inbox)
    ctx.cwd = tmp_path / "work"
    assert plans.link_plan(ctx, task.id, "docs/plans/design.md")["name"] == "design.md"


def test_link_only_takes_inbox_files(ctx, task, tmp_path):
    outside = tmp_path / "work" / "design.md"
    outside.write_text("x")
    ctx.cwd = tmp_path / "work"
    with pytest.raises(NotFound, match="inbox"):
        plans.link_plan(ctx, task.id, str(outside))
    assert outside.exists()


def test_link_for_a_global_idea_is_refused(ctx):
    idea = items.create_item(ctx, "idea", "Research")
    with pytest.raises(UsageError, match="global idea"):
        plans.link_plan(ctx, idea.id, "design.md")


def test_list_path_remove_and_move(ctx, task):
    other = items.create_item(ctx, "idea", "Later")
    plans.new_plan(ctx, task.id, "Design")
    plans.new_plan(ctx, other.id, "Design")
    assert [entry["name"] for entry in plans.list_plans(ctx, task.id)] == ["2026-12-11-design.md"]
    path = plans.plan_path(ctx, task.id, "2026-12-11-design.md")
    assert path == plans.plans_dir(ctx, task.id) / "2026-12-11-design.md"
    moved = plans.move_plan(ctx, task.id, "2026-12-11-design.md", other.id)
    assert moved["name"] == "2026-12-11-design-1.md"
    assert plans.list_plans(ctx, task.id) == []
    plans.remove_plan(ctx, other.id, "2026-12-11-design.md")
    assert [entry["name"] for entry in plans.list_plans(ctx, other.id)] == ["2026-12-11-design-1.md"]
    with pytest.raises(NotFound):
        plans.plan_path(ctx, task.id, "2026-12-11-design.md")


def test_plans_stay_when_the_item_moves_or_closes(ctx, task):
    other = create_project(ctx, "other")
    plans.new_plan(ctx, task.id, "Design")
    items.move(ctx, task.id, other.id)
    items.done(ctx, task.id)
    assert [entry["name"] for entry in plans.list_plans(ctx, task.id)] == ["2026-12-11-design.md"]


def test_inbox_listing(ctx, task, inbox):
    (inbox / "b.md").write_text("x")
    (inbox / "a.md").write_text("x")
    (inbox / ".hidden").write_text("x")
    data = plans.list_inbox(ctx, "app")
    assert data["project"] == "app" and data["inbox"] == str(inbox)
    assert [entry["name"] for entry in data["files"]] == ["a.md", "b.md"]
    assert plans.inbox_names(ctx, "app") == ["a.md", "b.md"]
