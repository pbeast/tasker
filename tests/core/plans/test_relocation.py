import pytest

from tasker.core import files, items, plans
from tasker.core.errors import Ambiguous, TransitionNotAllowed, UsageError
from tasker.core.projects import get_project
from tasker.core.promotion import promote_idea


def task(ctx, project_id, title="Task"):
    return items.create_item(ctx, "task", title, project_id=project_id)


def idea(ctx, project_id=None, title="Idea", body=""):
    return items.create_item(ctx, "idea", title, project_id=project_id, body=body)


def plan_links(ctx, item):
    return [link.ref for link in items.list_links(ctx, item.id) if link.kind == "plan"]


def test_global_idea_to_task_moves_plans(ctx, alpha, alpha_plans, data_root, write_plan, link):
    item = idea(ctx)
    home = files.idea_plans_dir(data_root, item.id)
    write_plan(home, "a.md")
    write_plan(home, "old.md", executed=True)
    link(ctx, item, "a.md", "old.md")
    report = {}
    items.to_task(ctx, item.id, alpha, report=report)
    assert (alpha_plans / "a.md").is_file()
    assert (alpha_plans / "executed" / "old.md").is_file()
    assert not files.idea_dir(data_root, item.id).exists()
    assert report["moved"] == ["a.md", "old.md"]
    assert (report["from"], report["to"]) == (str(home), str(alpha_plans))
    action, data = [(e.action, e.data) for e in items.list_events(ctx, item.id)][-1]
    assert action == "plans"
    assert data == {
        "from": str(home),
        "to": str(alpha_plans),
        "moved": ["a.md", "old.md"],
        "copied": [],
        "unlinked": [],
    }
    assert (report["copied"], report["unlinked"], report["warnings"]) == ([], [], [])
    assert plan_links(ctx, item) == ["a.md", "old.md"]


def test_global_idea_without_plans_removes_empty_folder(ctx, alpha, data_root):
    item = idea(ctx)
    files.executed_dir(files.idea_plans_dir(data_root, item.id)).mkdir(parents=True)
    items.to_task(ctx, item.id, alpha)
    assert not files.idea_dir(data_root, item.id).exists()


def test_unlinked_idea_files_move_with_the_idea(ctx, alpha, alpha_plans, data_root, write_plan, link):
    item = idea(ctx)
    home = files.idea_plans_dir(data_root, item.id)
    write_plan(home, "linked.md")
    write_plan(home, "notes.md")
    write_plan(home, "old-notes.md", executed=True)
    write_plan(home, ".DS_Store")
    link(ctx, item, "linked.md")
    report = {}
    items.move(ctx, item.id, alpha, report=report)
    assert report["moved"] == ["linked.md", "notes.md", "old-notes.md"]
    assert (alpha_plans / "notes.md").is_file()
    assert (alpha_plans / "executed" / "old-notes.md").is_file()
    assert not files.idea_dir(data_root, item.id).exists()
    assert plan_links(ctx, item) == ["linked.md"]


def test_unlinked_idea_file_collision_aborts(ctx, alpha, alpha_plans, data_root, write_plan):
    item = idea(ctx)
    write_plan(files.idea_plans_dir(data_root, item.id), "notes.md", text="idea")
    write_plan(alpha_plans, "notes.md", text="project")
    with pytest.raises(UsageError, match="same name"):
        items.to_task(ctx, item.id, alpha)
    assert items.get_item(ctx, item.id).kind == "idea"
    assert (files.idea_plans_dir(data_root, item.id) / "notes.md").read_text(encoding="utf-8") == "idea"


def test_unlinked_project_files_stay(ctx, alpha, beta, alpha_plans, beta_plans, write_plan, link):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "mine.md")
    write_plan(alpha_plans, "loose.md")
    link(ctx, item, "mine.md")
    items.move(ctx, item.id, beta)
    assert (alpha_plans / "loose.md").is_file() and not (beta_plans / "loose.md").exists()
    assert (beta_plans / "mine.md").is_file()


def test_task_to_global_idea_moves_plans(ctx, alpha, alpha_plans, data_root, write_plan, link):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "a.md")
    write_plan(alpha_plans, "old.md", executed=True)
    write_plan(alpha_plans, "other.md")
    link(ctx, item, "a.md", "old.md")
    items.to_idea(ctx, item.id, make_global=True)
    home = files.idea_plans_dir(data_root, item.id)
    assert (home / "a.md").is_file()
    assert (home / "executed" / "old.md").is_file()
    assert not (alpha_plans / "a.md").exists()
    assert (alpha_plans / "other.md").is_file()


def test_project_idea_to_global_moves_plans(ctx, alpha, alpha_plans, data_root, write_plan, link):
    item = idea(ctx, alpha)
    write_plan(alpha_plans, "a.md")
    write_plan(alpha_plans, "old.md", executed=True)
    write_plan(alpha_plans, "other.md")
    link(ctx, item, "a.md", "old.md")
    report = {}
    items.to_idea(ctx, item.id, make_global=True, report=report)
    home = files.idea_plans_dir(data_root, item.id)
    assert (home / "a.md").is_file()
    assert (home / "executed" / "old.md").is_file()
    assert (alpha_plans / "other.md").is_file() and not (alpha_plans / "a.md").exists()
    assert report["moved"] == ["a.md", "old.md"]
    action, data = [(e.action, e.data) for e in items.list_events(ctx, item.id)][-1]
    assert (action, data["from"], data["to"]) == ("plans", str(alpha_plans), str(home))


def test_project_idea_to_global_without_plans(ctx, alpha, data_root):
    item = idea(ctx, alpha)
    report = {}
    items.to_idea(ctx, item.id, make_global=True, report=report)
    assert report["moved"] == []
    assert not files.idea_dir(data_root, item.id).exists()
    assert "plans" not in [e.action for e in items.list_events(ctx, item.id)]


def test_project_idea_with_shared_plan(ctx, alpha, alpha_plans, data_root, write_plan, link):
    item = idea(ctx, alpha, "Going global")
    other = task(ctx, alpha, "Staying")
    write_plan(alpha_plans, "shared.md")
    link(ctx, item, "shared.md")
    link(ctx, other, "shared.md")
    with pytest.raises(Ambiguous) as error:
        items.to_idea(ctx, item.id, make_global=True)
    assert {"plan": "shared.md", "also_linked_by": "T-2"} in error.value.candidates
    assert items.get_item(ctx, item.id).project_id == alpha
    items.to_idea(ctx, item.id, make_global=True, plans="copy")
    assert (files.idea_plans_dir(data_root, item.id) / "shared.md").is_file()
    assert (alpha_plans / "shared.md").is_file()
    assert plan_links(ctx, other) == ["shared.md"]


def test_project_idea_to_global_refuses_collisions(ctx, alpha, alpha_plans, data_root, write_plan, link):
    item = idea(ctx, alpha)
    write_plan(alpha_plans, "a.md")
    link(ctx, item, "a.md")
    write_plan(files.idea_plans_dir(data_root, item.id), "a.md")
    with pytest.raises(UsageError, match="same name"):
        items.to_idea(ctx, item.id, make_global=True)
    assert items.get_item(ctx, item.id).project_id == alpha
    assert (alpha_plans / "a.md").is_file()


def test_move_between_projects(ctx, alpha, beta, alpha_plans, beta_plans, write_plan, link):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "a.md", text="content")
    link(ctx, item, "a.md")
    items.move(ctx, item.id, beta)
    assert (beta_plans / "a.md").read_text(encoding="utf-8") == "content"
    assert not (alpha_plans / "a.md").exists()


def test_unchanged_home_is_a_noop(ctx, alpha, alpha_plans, write_plan, link):
    item = idea(ctx, alpha)
    write_plan(alpha_plans, "a.md")
    link(ctx, item, "a.md")
    report = {}
    items.to_task(ctx, item.id, alpha, report=report)
    assert (alpha_plans / "a.md").is_file()
    assert report["moved"] == [] and report["from"] == report["to"]
    assert "plans" not in [e.action for e in items.list_events(ctx, item.id)]
    items.to_idea(ctx, item.id)
    assert (alpha_plans / "a.md").is_file()


def test_missing_plan_files_are_reported(ctx, alpha, beta, link_missing):
    item = task(ctx, alpha)
    link_missing(ctx, item, "gone.md")
    report = {}
    items.move(ctx, item.id, beta, report=report)
    assert report["missing"] == ["gone.md"]
    assert plan_links(ctx, item) == ["gone.md"]


def test_shared_plan_requires_mode(ctx, alpha, beta, alpha_plans, write_plan, link):
    item = task(ctx, alpha, "Moving")
    other = task(ctx, alpha, "Staying")
    write_plan(alpha_plans, "shared.md")
    link(ctx, item, "shared.md")
    link(ctx, other, "shared.md")
    with pytest.raises(Ambiguous) as error:
        items.move(ctx, item.id, beta)
    assert {"plan": "shared.md", "also_linked_by": "T-2"} in error.value.candidates
    assert {candidate.get("option") for candidate in error.value.candidates} >= {"move", "copy"}
    assert "--plans" in error.value.hint
    assert items.get_item(ctx, item.id).project_id == alpha
    assert (alpha_plans / "shared.md").is_file()


def test_same_name_in_another_home_is_not_shared(
    ctx, alpha, beta, alpha_plans, beta_plans, data_root, write_plan, link
):
    item = task(ctx, alpha)
    other = task(ctx, beta)
    write_plan(alpha_plans, "a.md")
    write_plan(beta_plans, "a.md")
    link(ctx, item, "a.md")
    link(ctx, other, "a.md")
    items.to_idea(ctx, item.id, make_global=True)
    assert (files.idea_plans_dir(data_root, item.id) / "a.md").is_file()
    assert plan_links(ctx, other) == ["a.md"]


def test_shared_plan_copy(ctx, alpha, beta, alpha_plans, beta_plans, write_plan, link):
    item = task(ctx, alpha, "Moving")
    other = task(ctx, alpha, "Staying")
    write_plan(alpha_plans, "shared.md", executed=True)
    write_plan(alpha_plans, "own.md")
    link(ctx, item, "shared.md", "own.md")
    link(ctx, other, "shared.md")
    report = {}
    items.move(ctx, item.id, beta, plans="copy", report=report)
    assert (alpha_plans / "executed" / "shared.md").is_file()
    assert (beta_plans / "executed" / "shared.md").is_file()
    assert (beta_plans / "own.md").is_file() and not (alpha_plans / "own.md").exists()
    assert (report["copied"], report["moved"]) == (["shared.md"], ["own.md"])
    plans_event = [e.data for e in items.list_events(ctx, item.id) if e.action == "plans"][0]
    assert (plans_event["copied"], plans_event["moved"]) == (["shared.md"], ["own.md"])
    assert plan_links(ctx, other) == ["shared.md"]
    assert plans.locate_plan(ctx, other, "shared.md")[0] == alpha_plans / "executed" / "shared.md"
    assert plans.locate_plan(ctx, items.get_item(ctx, item.id), "shared.md")[0] == beta_plans / "executed" / "shared.md"


def test_shared_plan_move_unlinks_others(ctx, alpha, beta, alpha_plans, beta_plans, write_plan, link):
    item = task(ctx, alpha, "Moving")
    other = task(ctx, alpha, "Staying")
    write_plan(alpha_plans, "shared.md")
    link(ctx, item, "shared.md")
    link(ctx, other, "shared.md")
    report = {}
    items.move(ctx, item.id, beta, plans="move", report=report)
    assert (beta_plans / "shared.md").is_file() and not (alpha_plans / "shared.md").exists()
    assert plan_links(ctx, other) == []
    assert report["unlinked"] == [{"item": "T-2", "name": "shared.md"}]
    plans_event = [e.data for e in items.list_events(ctx, item.id) if e.action == "plans"]
    assert plans_event == [
        {
            "from": str(alpha_plans),
            "to": str(beta_plans),
            "moved": ["shared.md"],
            "copied": [],
            "unlinked": [{"item": "T-2", "name": "shared.md"}],
        }
    ]
    action, data = [(e.action, e.data) for e in items.list_events(ctx, other.id)][-1]
    assert action == "unlinked"
    assert data["ref"] == "shared.md" and "T-1" in data["reason"]


def test_collision_aborts_without_changes(ctx, alpha, beta, alpha_plans, beta_plans, write_plan, link):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "a.md", text="mine")
    write_plan(alpha_plans, "b.md")
    write_plan(beta_plans, "a.md", executed=True, text="theirs")
    link(ctx, item, "b.md", "a.md")
    with pytest.raises(UsageError, match="same name"):
        items.move(ctx, item.id, beta)
    assert items.get_item(ctx, item.id).project_id == alpha
    assert (alpha_plans / "a.md").read_text(encoding="utf-8") == "mine"
    assert (alpha_plans / "b.md").is_file() and not (beta_plans / "b.md").exists()
    assert [e.action for e in items.list_events(ctx, item.id)][-1] == "linked"


def test_invalid_mode(ctx, alpha, beta):
    with pytest.raises(UsageError, match="plans mode"):
        items.move(ctx, task(ctx, alpha).id, beta, plans="link")


def test_file_errors_become_warnings(ctx, alpha, beta, alpha_plans, beta_plans, write_plan, link, monkeypatch):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "a.md")
    link(ctx, item, "a.md")

    def fail(*args, **kwargs):
        raise OSError("disk gone")

    monkeypatch.setattr(plans.shutil, "move", fail)
    report = {}
    items.move(ctx, item.id, beta, report=report)
    assert items.get_item(ctx, item.id).project_id == beta
    assert report["moved"] == []
    assert "disk gone" in report["warnings"][0]


def test_relocate_plans_directly(ctx, alpha, beta, alpha_plans, beta_plans, write_plan, link):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "a.md")
    link(ctx, item, "a.md")
    report = plans.relocate_plans(ctx, item, alpha_plans, beta_plans)
    assert report["moved"] == ["a.md"]
    assert (beta_plans / "a.md").is_file()


def test_promote_global_idea(ctx, data_root, write_plan, link):
    item = idea(ctx, title="Big thing", body="Why it matters")
    home = files.idea_plans_dir(data_root, item.id)
    write_plan(home, "r.md")
    write_plan(home, "done.md", executed=True)
    link(ctx, item, "r.md", "done.md")
    report = {}
    project = promote_idea(ctx, item.id, "big", report=report)
    assert (project.slug, project.name, project.description) == ("big", "Big thing", "Why it matters")
    assert project.created_from_item == item.id
    promoted = items.get_item(ctx, item.id)
    assert promoted.status == "promoted"
    assert [e.action for e in items.list_events(ctx, item.id)][-2:] == ["promoted", "plans"]
    target = files.project_plans_dir(data_root, "big")
    assert (target / "r.md").is_file() and (target / "executed" / "done.md").is_file()
    assert not files.idea_dir(data_root, item.id).exists()
    assert report["moved"] == ["r.md", "done.md"]
    assert plans.plans_home(ctx, promoted) == target
    assert plans.locate_plan(ctx, promoted, "r.md") == (target / "r.md", "active")


def test_promote_with_name_and_description(ctx):
    item = idea(ctx, body="Body")
    project = promote_idea(ctx, item.id, "new", "New one", description="Other")
    assert (project.name, project.description) == ("New one", "Other")


def test_promote_project_idea_with_shared_plan(ctx, alpha, alpha_plans, data_root, write_plan, link):
    item = idea(ctx, alpha)
    other = task(ctx, alpha)
    write_plan(alpha_plans, "shared.md")
    link(ctx, item, "shared.md")
    link(ctx, other, "shared.md")
    with pytest.raises(Ambiguous):
        promote_idea(ctx, item.id, "spin")
    assert ctx.conn.execute("SELECT count(*) FROM projects WHERE slug = 'spin'").fetchone()[0] == 0
    project = promote_idea(ctx, item.id, "spin", plans="copy")
    assert (files.project_plans_dir(data_root, "spin") / "shared.md").is_file()
    assert (alpha_plans / "shared.md").is_file()
    assert items.get_item(ctx, item.id).project_id == alpha
    assert get_project(ctx, "spin").created_from_item == item.id == project.created_from_item


@pytest.mark.parametrize("setup", ["task", "cancelled", "promoted"])
def test_promote_rejects_non_open_ideas(ctx, alpha, setup):
    if setup == "task":
        item = task(ctx, alpha)
    else:
        item = idea(ctx)
        if setup == "cancelled":
            items.cancel(ctx, item.id, "no")
        else:
            promote_idea(ctx, item.id, "first")
    with pytest.raises(TransitionNotAllowed):
        promote_idea(ctx, item.id, "second")
    assert ctx.conn.execute("SELECT count(*) FROM projects WHERE slug = 'second'").fetchone()[0] == 0


def test_promote_failure_in_callback_changes_nothing(ctx, data_root, write_plan, link):
    item = idea(ctx)
    write_plan(files.idea_plans_dir(data_root, item.id), "r.md")
    link(ctx, item, "r.md")

    def fail(project):
        raise UsageError("attach failed")

    with pytest.raises(UsageError, match="attach failed"):
        promote_idea(ctx, item.id, "big", on_created=fail)
    assert items.get_item(ctx, item.id).status == "open"
    assert (files.idea_plans_dir(data_root, item.id) / "r.md").is_file()


def test_promote_rejects_bad_or_taken_slug(ctx, alpha):
    item = idea(ctx)
    with pytest.raises(UsageError):
        promote_idea(ctx, item.id, "Bad Slug")
    with pytest.raises(UsageError, match="already exists"):
        promote_idea(ctx, item.id, "alpha")
    assert items.get_item(ctx, item.id).status == "open"
