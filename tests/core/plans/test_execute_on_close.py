from tasker.core import files, issues, items, plans


def task(ctx, project_id, title="Task"):
    return items.create_item(ctx, "task", title, project_id=project_id)


def linked(ctx, item, home, write_plan, *names):
    for name in names:
        write_plan(home, name)
        plans.link_plan(ctx, item.id, name)


def test_done_moves_linked_plans(ctx, alpha, alpha_plans, write_plan):
    item = task(ctx, alpha)
    linked(ctx, item, alpha_plans, write_plan, "a.md", "b.md")
    report = {}
    assert items.done(ctx, item.id, report=report).status == "done"
    assert report == {"executed": ["a.md", "b.md"], "kept": [], "warnings": []}
    assert (alpha_plans / "executed" / "a.md").is_file()
    assert (alpha_plans / "executed" / "b.md").is_file()
    assert not (alpha_plans / "a.md").exists()
    assert [link.ref for link in items.list_links(ctx, item.id)] == ["a.md", "b.md"]


def test_done_without_report_still_moves(ctx, alpha, alpha_plans, write_plan):
    item = task(ctx, alpha)
    linked(ctx, item, alpha_plans, write_plan, "a.md")
    items.done(ctx, item.id)
    assert (alpha_plans / "executed" / "a.md").is_file()


def test_shared_plan_waits_for_the_last_item(ctx, alpha, alpha_plans, write_plan):
    first = task(ctx, alpha, "First")
    second = task(ctx, alpha, "Second")
    linked(ctx, first, alpha_plans, write_plan, "s.md")
    plans.link_plan(ctx, second.id, "s.md")
    report = {}
    items.done(ctx, first.id, report=report)
    assert report == {"executed": [], "kept": [{"name": "s.md", "items": [second.ref]}], "warnings": []}
    assert (alpha_plans / "s.md").is_file()
    report = {}
    items.done(ctx, second.id, report=report)
    assert report["executed"] == ["s.md"]
    assert (alpha_plans / "executed" / "s.md").is_file()


def test_already_executed_and_missing_plans_are_skipped(ctx, alpha, alpha_plans, write_plan):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "old.md", executed=True)
    plans.link_plan(ctx, item.id, "old.md")
    write_plan(alpha_plans, "gone.md")
    plans.link_plan(ctx, item.id, "gone.md")
    (alpha_plans / "gone.md").unlink()
    report = {}
    items.done(ctx, item.id, report=report)
    assert report == {"executed": [], "kept": [], "warnings": []}


def test_collision_is_a_warning(ctx, alpha, alpha_plans, write_plan):
    item = task(ctx, alpha)
    write_plan(alpha_plans, "a.md", executed=True, text="older\n")
    write_plan(alpha_plans, "a.md")
    plans.link_plan(ctx, item.id, "a.md")
    report = {}
    assert items.done(ctx, item.id, report=report).status == "done"
    assert report["executed"] == []
    assert len(report["warnings"]) == 1
    assert "a.md" in report["warnings"][0]
    assert (alpha_plans / "a.md").is_file()
    assert (alpha_plans / "executed" / "a.md").read_text() == "older\n"


def test_cancel_moves_plans_of_task_and_global_idea(ctx, alpha, alpha_plans, data_root, write_plan):
    item = task(ctx, alpha)
    linked(ctx, item, alpha_plans, write_plan, "t.md")
    idea = items.create_item(ctx, "idea", "Global")
    idea_plans = files.idea_plans_dir(data_root, idea.id)
    linked(ctx, idea, idea_plans, write_plan, "i.md")
    items.cancel(ctx, item.id, "not needed")
    report = {}
    items.cancel(ctx, idea.id, "not needed", report=report)
    assert (alpha_plans / "executed" / "t.md").is_file()
    assert (idea_plans / "executed" / "i.md").is_file()
    assert report["executed"] == ["i.md"]


def test_cancel_item_returns_plans_report(ctx, alpha, alpha_plans, write_plan):
    item = task(ctx, alpha)
    linked(ctx, item, alpha_plans, write_plan, "a.md")
    result = issues.cancel_item(ctx, item.id, "no", close_issues=False)
    assert result["plans"]["executed"] == ["a.md"]


def test_executed_plan_names(ctx, alpha, alpha_plans, write_plan):
    item = task(ctx, alpha)
    linked(ctx, item, alpha_plans, write_plan, "a.md")
    write_plan(alpha_plans, "other.md", executed=True)
    assert plans.executed_plan_names(ctx, item) == []
    items.done(ctx, item.id)
    assert plans.executed_plan_names(ctx, item) == ["a.md"]


def test_same_name_in_another_home_is_not_kept(ctx, alpha, beta, alpha_plans, beta_plans, write_plan):
    item = task(ctx, alpha)
    linked(ctx, item, alpha_plans, write_plan, "a.md")
    other = task(ctx, beta, "Other")
    linked(ctx, other, beta_plans, write_plan, "a.md")
    report = {}
    items.done(ctx, item.id, report=report)
    assert report == {"executed": ["a.md"], "kept": [], "warnings": []}
    assert (beta_plans / "a.md").is_file()


def test_cancel_project_idea_moves_plans(ctx, alpha, alpha_plans, write_plan):
    idea = items.create_item(ctx, "idea", "Project idea", project_id=alpha)
    linked(ctx, idea, alpha_plans, write_plan, "i.md")
    report = {}
    items.cancel(ctx, idea.id, "no", report=report)
    assert report["executed"] == ["i.md"]
    assert (alpha_plans / "executed" / "i.md").is_file()


def test_promoted_idea_does_not_keep_a_shared_plan(ctx, data_root):
    from tasker.core.promotion import promote_idea

    idea = items.create_item(ctx, "idea", "Big idea")
    path = plans.new_plan(ctx, idea.id, "Research")
    project = promote_idea(ctx, idea.id, "spun")
    work = task(ctx, project.id)
    plans.link_plan(ctx, work.id, path.name)
    report = {}
    items.done(ctx, work.id, report=report)
    assert report == {"executed": [path.name], "kept": [], "warnings": []}
    assert (files.project_plans_dir(data_root, "spun") / "executed" / path.name).is_file()


def test_unreadable_plans_folder_is_a_warning(ctx, alpha, alpha_plans, write_plan):
    item = task(ctx, alpha)
    linked(ctx, item, alpha_plans, write_plan, "a.md")
    alpha_plans.chmod(0)
    try:
        report = {}
        assert items.done(ctx, item.id, report=report).status == "done"
    finally:
        alpha_plans.chmod(0o755)
    assert report["executed"] == []
    assert len(report["warnings"]) == 1
    assert "a.md" in report["warnings"][0]
