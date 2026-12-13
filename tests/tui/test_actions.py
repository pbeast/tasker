from pathlib import Path

import pytest
from textual.widgets import Button, Input, OptionList, Select, TabbedContent, TextArea

from tasker.core import items, plans, projects
from tasker.core.context import Context
from tasker.core.errors import NotFound
from tasker.tui.screens.choice import ChoiceScreen, ConfirmScreen
from tasker.tui.screens.form import FormScreen
from tasker.tui.widgets.item_table import ItemTable
from tasker.tui.widgets.plans_table import PlansTable
from tasker.tui.widgets.sidebar import GLOBAL


def table(app, name: str) -> ItemTable:
    return app.query_one(f"#table-{name}", ItemTable)


async def choose(pilot, option_id: str) -> None:
    screen = pilot.app.screen
    assert isinstance(screen, ChoiceScreen), screen
    options = screen.query_one(OptionList)
    options.highlighted = [key for key, _ in screen.options].index(option_id)
    await pilot.press("enter")
    await pilot.pause()


def test_add_task_via_modal(run_app, ctx: Context, submit_form):
    async def scenario(app, pilot):
        await pilot.press("a")
        await submit_form(pilot, title="Add retries", type="bug", severity="High", group="Server", repository=1)
        item = items.get_item(ctx, 4)
        assert (item.kind, item.status, item.type, item.severity, item.group_name) == (
            "task",
            "current",
            "bug",
            "High",
            "Server",
        )
        assert item.repository_id == 1
        assert table(app, "current").selected_key == "T-4"
        assert "Created T-4: Add retries" in app.messages

    run_app(scenario)


def test_add_with_a_body(run_app, ctx: Context, submit_form):
    async def scenario(app, pilot):
        await pilot.press("a")
        await submit_form(pilot, title="Write the guide", body="Cover setup and keys")
        assert items.get_item(ctx, 4).body == "Cover setup and keys"

    run_app(scenario)


def test_add_requires_a_title(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("a")
        app.screen.action_submit()
        await pilot.pause()
        assert isinstance(app.screen, FormScreen)
        await pilot.press("escape")
        assert not isinstance(app.screen, FormScreen)

    run_app(scenario)


def test_add_global_idea_from_global_view(run_app, ctx: Context, submit_form):
    async def scenario(app, pilot):
        await pilot.press("a")
        await submit_form(pilot, title="Another idea")
        assert items.get_item(ctx, 4).project_id is None
        assert table(app, "global").keys() == ["T-3", "T-4"]
        assert table(app, "global").selected_key == "T-4"

    run_app(scenario, global_view=True)


def test_edit_fields(run_app, ctx: Context, submit_form):
    async def scenario(app, pilot):
        await pilot.press("e")
        await submit_form(pilot, title="Crash on boot", type="bug", severity="Critical", group="", repository=None)
        item = items.get_item(ctx, 1)
        assert (item.title, item.severity, item.group_name) == ("Crash on boot", "Critical", None)
        await pilot.press("e")
        await submit_form(pilot, type="chore")
        assert items.get_item(ctx, 1).severity is None

    run_app(scenario)


def test_edit_body_in_the_form(run_app, ctx: Context, submit_form):
    async def scenario(app, pilot):
        await pilot.press("e")
        await submit_form(pilot, body="Steps to reproduce\n\n1. Start")
        assert items.get_item(ctx, 1).body == "Steps to reproduce\n\n1. Start"

    run_app(scenario)


def test_edit_fields_keeps_an_unchanged_body(run_app, ctx: Context, submit_form):
    items.edit_item(ctx, 1, body="Keep me")

    async def scenario(app, pilot):
        await pilot.press("e")
        await submit_form(pilot, title="Crash on boot")
        assert items.get_item(ctx, 1).body == "Keep me"

    run_app(scenario)


def test_clear_body_in_the_form(run_app, ctx: Context, submit_form):
    items.edit_item(ctx, 1, body="Old")

    async def scenario(app, pilot):
        await pilot.press("e")
        await submit_form(pilot, body="")
        assert items.get_item(ctx, 1).body == ""

    run_app(scenario)


def test_ctrl_s_submits_from_the_body(run_app, ctx: Context, settle):
    async def scenario(app, pilot):
        await pilot.press("e")
        app.screen.query_one("#field-body", TextArea).focus()
        await pilot.press("x", "enter", "y", "ctrl+s")
        await settle(pilot)
        assert not isinstance(app.screen, FormScreen)
        assert items.get_item(ctx, 1).body == "x\ny"

    run_app(scenario)


def test_ctrl_s_respects_required_fields(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("e")
        app.screen.query_one("#field-title", Input).value = ""
        await pilot.press("ctrl+s")
        await pilot.pause()
        assert isinstance(app.screen, FormScreen)

    run_app(scenario)


def test_closing_an_unchanged_form_does_not_ask(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("e")
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, (FormScreen, ConfirmScreen))

    run_app(scenario)


def test_closing_a_changed_form_asks_and_can_keep_editing(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("e")
        app.screen.query_one("#field-body", TextArea).text = "Half-written notes"
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        assert app.screen.focused.id == "cancel"
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, FormScreen)
        assert app.screen.query_one("#field-body", TextArea).text == "Half-written notes"

    run_app(scenario)


def test_cancel_button_on_a_changed_form_asks_and_can_discard(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("e")
        app.screen.query_one("#field-title", Input).value = "Renamed"
        app.screen.query_one("#cancel", Button).press()
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        await pilot.click("#confirm")
        await pilot.pause()
        assert not isinstance(app.screen, (FormScreen, ConfirmScreen))
        assert items.get_item(ctx, 1).title == "Crash on start"

    run_app(scenario)


def test_closing_after_changing_a_select_asks(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("e")
        app.screen.query_one("#field-priority", Select).value = "High"
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)

    run_app(scenario)


def test_start_defer_done_and_reopen(run_app, ctx: Context, submit_form):
    async def scenario(app, pilot):
        await pilot.press("2", "s")
        await pilot.pause()
        assert items.get_item(ctx, 2).status == "current"
        await pilot.press("1")
        assert table(app, "current").keys() == ["T-1", "T-2"]
        await pilot.press("d")
        await submit_form(pilot, summary="Fixed the null check")
        done = items.get_item(ctx, 1)
        assert (done.status, done.summary) == ("done", "Fixed the null check")
        await pilot.press("b")
        await pilot.pause()
        assert items.get_item(ctx, 2).status == "backlog"
        await pilot.press("4", "r")
        await pilot.pause()
        assert items.get_item(ctx, 1).status == "backlog"

    run_app(scenario)


def test_done_moves_plans_and_says_so(run_app, ctx: Context, seeded, submit_form):
    path = plans.new_plan(ctx, seeded["crash"], "Fix design")

    async def scenario(app, pilot):
        await pilot.press("1", "d")
        await submit_form(pilot, summary="Fixed")
        assert items.get_item(ctx, seeded["crash"]).status == "done"
        assert (path.parent / "executed" / path.name).is_file()
        assert f"Plans moved to executed/: {path.name}" in app.messages[-1]

    run_app(scenario)


def test_cancel_moves_plans_and_says_so(run_app, ctx: Context, seeded, submit_form):
    path = plans.new_plan(ctx, seeded["docs"], "Docs outline")

    async def scenario(app, pilot):
        await pilot.press("2", "x")
        await submit_form(pilot, reason="Not needed")
        assert items.get_item(ctx, seeded["docs"]).status == "cancelled"
        assert (path.parent / "executed" / path.name).is_file()
        assert f"Plans moved to executed/: {path.name}" in app.messages[-1]

    run_app(scenario)


def test_plan_warnings_are_shown_as_warnings(run_app, ctx: Context, seeded, submit_form):
    path = plans.new_plan(ctx, seeded["crash"], "Fix design")
    (path.parent / "executed").mkdir(exist_ok=True)
    (path.parent / "executed" / path.name).write_text("older\n")

    async def scenario(app, pilot):
        await pilot.press("1", "d")
        await submit_form(pilot, summary="Fixed")
        assert items.get_item(ctx, seeded["crash"]).status == "done"
        assert len(app.warnings) == 1
        assert path.name in app.warnings[0]
        assert path.name not in app.messages[-1] or app.messages[-1] == app.warnings[0]

    run_app(scenario)


def test_cancel_closes_open_issues(run_app, ctx: Context, fake_gh, submit_form):
    fake_gh.issues[("acme/widget", 7)] = "OPEN"
    items.add_link(ctx, 1, "issue", "acme/widget#7")

    async def scenario(app, pilot):
        await pilot.press("x")
        await settle_and_check(pilot)
        assert "This will close acme/widget#7" in app.screen.note
        await submit_form(pilot, reason="Not reproducible")
        cancelled = items.get_item(ctx, 1)
        assert (cancelled.status, cancelled.summary) == ("cancelled", "Not reproducible")
        assert ("issue_close", "acme/widget", 7, "not planned", "Not reproducible") in fake_gh.calls
        assert any("Closed as not planned: acme/widget#7" in message for message in app.messages)

    run_app(scenario)


async def settle_and_check(pilot) -> None:
    await pilot.app.workers.wait_for_complete()
    await pilot.pause()
    assert isinstance(pilot.app.screen, FormScreen)


def test_cancel_can_keep_issues(run_app, ctx: Context, fake_gh, submit_form):
    fake_gh.issues[("acme/widget", 7)] = "OPEN"
    items.add_link(ctx, 1, "issue", "acme/widget#7")

    async def scenario(app, pilot):
        await pilot.press("x")
        await settle_and_check(pilot)
        await submit_form(pilot, reason="Duplicate", keep_issues=True)
        assert items.get_item(ctx, 1).status == "cancelled"
        assert "issue_close" not in fake_gh.names()
        assert fake_gh.issues[("acme/widget", 7)] == "OPEN"

    run_app(scenario)


def test_cancel_without_issues_does_not_call_github(run_app, ctx: Context, fake_gh, submit_form):
    async def scenario(app, pilot):
        await pilot.press("x")
        await settle_and_check(pilot)
        assert app.screen.note == ""
        await submit_form(pilot, reason="Not needed")
        assert items.get_item(ctx, 1).status == "cancelled"
        assert fake_gh.calls == []

    run_app(scenario)


def test_global_idea_to_task(run_app, ctx: Context, seeded, submit_form):
    plans.new_plan(ctx, seeded["idea"], "Research")

    async def scenario(app, pilot):
        await pilot.press("t")
        await submit_form(pilot, project="alpha", current=True)
        task = items.get_item(ctx, seeded["idea"])
        assert (task.kind, task.status, task.project_id) == ("task", "current", seeded["alpha"])
        assert (ctx.data_root / "projects" / "alpha" / "plans" / "2026-12-11-research.md").is_file()
        assert table(app, "global").keys() == []

    run_app(scenario, global_view=True)


def test_task_to_global_idea(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("G")
        await pilot.pause()
        idea = items.get_item(ctx, 1)
        assert (idea.kind, idea.project_id) == ("idea", None)

    run_app(scenario)


def test_promote_idea_with_new_repository(run_app, ctx: Context, fake_gh, seeded, submit_form, tmp_path: Path):
    ctx.config.clone_dir = tmp_path / "clones"

    async def scenario(app, pilot):
        await pilot.press("P")
        assert app.screen.query_one("#field-slug").value == "global-research"
        await submit_form(pilot, slug="research", repo="acme/research", private=False, clone=True)
        project = projects.get_project(ctx, "research")
        assert project.created_from_item == seeded["idea"]
        assert items.get_item(ctx, seeded["idea"]).status == "promoted"
        assert ("repo_create", "acme/research", False) in fake_gh.calls
        details = projects.project_details(ctx, project)
        assert [repo["canonical_remote"] for repo in details["repositories"]] == ["github.com/acme/research"]
        assert details["repositories"][0]["paths"] == [str((tmp_path / "clones" / "research").resolve())]
        assert app.view == ("project", "research")

    run_app(scenario, global_view=True)


def test_promote_with_invalid_repository_changes_nothing(run_app, ctx: Context, fake_gh, submit_form):
    async def scenario(app, pilot):
        await pilot.press("P")
        await submit_form(pilot, slug="research", repo="not a repo")
        assert items.get_item(ctx, 3).status == "open"
        assert any(message.startswith("Invalid GitHub repository") for message in app.messages)
        assert fake_gh.calls == []

    run_app(scenario, global_view=True)


def test_move_with_shared_plan_asks_move_or_copy(run_app, ctx: Context, seeded, submit_form):
    path = plans.new_plan(ctx, seeded["crash"], "Shared design")
    plans.link_plan(ctx, seeded["docs"], path.name)

    async def scenario(app, pilot):
        await pilot.press("m")
        await submit_form(pilot, project="beta")
        assert isinstance(app.screen, ChoiceScreen)
        assert "also linked to other items" in app.screen.note
        await choose(pilot, "copy")
        moved = items.get_item(ctx, seeded["crash"])
        assert moved.project_id == projects.get_project(ctx, "beta").id
        assert (ctx.data_root / "projects" / "beta" / "plans" / path.name).is_file()
        assert path.is_file()
        assert table(app, "current").keys() == []

    run_app(scenario)


def test_move_asks_for_the_target_repository(run_app, ctx: Context, submit_form):
    beta = projects.get_project(ctx, "beta")
    repository = projects.attach_repository(ctx, beta, url="https://github.com/acme/gadget")

    async def scenario(app, pilot):
        await pilot.press("m")
        await submit_form(pilot, project="beta")
        await submit_form(pilot, repository=repository.id)
        assert items.get_item(ctx, 1).repository_id == repository.id

    run_app(scenario)


def test_create_issue_shows_the_draft_first(run_app, ctx: Context, fake_gh, submit_form):
    async def scenario(app, pilot):
        await pilot.press("i")
        await choose(pilot, "create")
        assert app.screen.query_one("#field-repo").value == "acme/widget"
        await submit_form(pilot, labels="bug, ui")
        assert isinstance(app.screen, ConfirmScreen)
        assert "**Title:** Crash on start" in app.screen.markdown
        assert fake_gh.calls == []
        await pilot.click("#confirm")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        assert fake_gh.names() == ["issue_create"]
        assert [link.display for link in items.list_links(ctx, 1)] == ["acme/widget#100"]
        assert "issue acme/widget#100 (open)" in app.query_one("#detail").source

    run_app(scenario)


def test_issue_menu_opens_linked_issues(run_app, ctx: Context, monkeypatch):
    items.add_link(ctx, 1, "issue", "acme/widget#7")
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)

    async def scenario(app, pilot):
        await pilot.press("i")
        await choose(pilot, "open:0")
        assert opened == ["https://github.com/acme/widget/issues/7"]

    run_app(scenario)


def test_refresh_github_states(run_app, ctx: Context, fake_gh):
    items.add_link(ctx, 1, "issue", "acme/widget#7")
    fake_gh.issues[("acme/widget", 7)] = "CLOSED"

    async def scenario(app, pilot):
        await pilot.press("g")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        assert fake_gh.names() == ["states"]
        assert "Refreshed 1 GitHub link." in app.messages
        assert "issue acme/widget#7 (closed)" in app.query_one("#detail").source

    run_app(scenario)


def test_plans_tab_marks_done_and_links(run_app, ctx: Context, seeded, submit_form):
    path = plans.new_plan(ctx, seeded["crash"], "Design")

    async def scenario(app, pilot):
        await pilot.press("6")
        plans_table = app.query_one("#table-plans", PlansTable)
        assert app.focused is plans_table
        assert plans_table.keys() == [f"active/{path.name}"]
        await pilot.press("l")
        await submit_form(pilot, item="T-2")
        assert [link.ref for link in items.list_links(ctx, seeded["docs"])] == [path.name]
        await pilot.press("d")
        await pilot.pause()
        assert plans_table.keys() == [f"executed/{path.name}"]
        assert items.get_item(ctx, seeded["crash"]).status == "current"

    run_app(scenario)


def test_project_menu_creates_and_archives_projects(run_app, ctx: Context, submit_form):
    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "new")
        await submit_form(pilot, slug="gamma", name="Gamma", description="Third")
        assert app.view == ("project", "gamma")
        await pilot.press("p")
        await choose(pilot, "attach")
        await submit_form(pilot, target="https://github.com/acme/gamma")
        gamma = projects.get_project(ctx, "gamma")
        assert [r["label"] for r in projects.project_details(ctx, gamma)["repositories"]] == ["gamma"]
        await pilot.press("p")
        await choose(pilot, "detach")
        await choose(pilot, "gamma")
        assert projects.project_details(ctx, gamma)["repositories"] == []
        await pilot.press("p")
        await choose(pilot, "status:archived")
        assert projects.get_project(ctx, "gamma").status == "archived"
        assert app.query_one(TabbedContent).active == "current"

    run_app(scenario)


def test_project_menu_deletes_archived_project(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "delete")
        await choose(pilot, "archive")
        assert projects.get_project(ctx, "alpha").status == "archived"
        await pilot.press("p")
        await choose(pilot, "delete")
        assert isinstance(app.screen, ConfirmScreen)
        assert app.screen.focused.id == "cancel"
        await pilot.press("enter")
        await pilot.pause()
        assert projects.get_project(ctx, "alpha").status == "archived"
        await pilot.press("p")
        await choose(pilot, "delete")
        assert "2 task(s) and 0 idea(s)" in app.screen.markdown
        await pilot.click("#confirm")
        await pilot.pause()
        with pytest.raises(NotFound):
            projects.get_project(ctx, "alpha")
        assert app.view == GLOBAL

    run_app(scenario)


def test_project_menu_deletes_active_project_anyway(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "delete")
        await choose(pilot, "delete")
        assert isinstance(app.screen, ConfirmScreen)
        await pilot.click("#confirm")
        await pilot.pause()
        with pytest.raises(NotFound):
            projects.get_project(ctx, "alpha")

    run_app(scenario)


def test_item_actions_need_a_selected_item(run_app):
    async def scenario(app, pilot):
        await pilot.press("5", "s")
        await pilot.pause()
        assert app.messages[-1] == "Select an item first."

    run_app(scenario)
