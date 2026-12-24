from pathlib import Path

import pytest
from textual.widgets import Button, Input, Label, OptionList, Select, TabbedContent, TextArea

from tasker.core import attachments, items, plans, projects
from tasker.core.context import Context
from tasker.core.errors import ExternalError, NotFound, UsageError
from tasker.core.links import link_clone
from tasker.tui.screens.choice import ChoiceScreen, ConfirmScreen
from tasker.tui.screens.form import FormScreen
from tasker.tui.screens.issues import IssuePickerScreen
from tasker.tui.widgets.item_table import ItemTable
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


def severity_field(app) -> Select:
    return app.screen.query_one("#field-severity", Select)


def test_severity_is_only_enabled_for_bugs(run_app, ctx: Context, submit_form, fill_form):
    async def scenario(app, pilot):
        await pilot.press("a")
        assert severity_field(app).disabled
        await fill_form(pilot, type="bug", severity="High")
        assert not severity_field(app).disabled
        assert severity_field(app).value == "High"
        await fill_form(pilot, type="feature")
        assert severity_field(app).disabled
        assert severity_field(app).value is Select.NULL

    run_app(scenario)


def test_add_a_non_bug_after_choosing_a_severity(run_app, ctx: Context, submit_form, fill_form):
    async def scenario(app, pilot):
        await pilot.press("a")
        await fill_form(pilot, title="Faster startup", type="bug", severity="High")
        await submit_form(pilot, type="improvement")
        assert not isinstance(app.screen, FormScreen)
        item = items.get_item(ctx, 4)
        assert (item.title, item.type, item.severity) == ("Faster startup", "improvement", None)

    run_app(scenario)


def test_edit_form_disables_severity_when_the_type_is_not_a_bug(run_app, ctx: Context, submit_form, fill_form):
    items.edit_item(ctx, 1, type="bug", severity="Low")

    async def scenario(app, pilot):
        await pilot.press("e")
        assert severity_field(app).value == "Low"
        assert not severity_field(app).disabled
        await fill_form(pilot, type="chore")
        assert severity_field(app).disabled

    run_app(scenario)


def test_failed_add_keeps_the_form_open_with_the_error(run_app, ctx: Context, submit_form, form_error, monkeypatch):
    real_create = items.create_item

    def refuse(*args, **kwargs):
        raise UsageError("The database is busy.", hint="Try again.")

    monkeypatch.setattr(items, "create_item", refuse)

    async def scenario(app, pilot):
        await pilot.press("a")
        await submit_form(pilot, title="Add retries", group="Server", body="Details")
        assert form_error(app) == "The database is busy.\nTry again."
        assert app.screen.query_one("#field-title", Input).value == "Add retries"
        assert app.screen.query_one("#field-body", TextArea).text == "Details"
        assert not any("busy" in message for message in app.messages)
        monkeypatch.setattr(items, "create_item", real_create)
        await submit_form(pilot)
        assert not isinstance(app.screen, FormScreen)
        assert items.get_item(ctx, 4).title == "Add retries"

    run_app(scenario)


def test_failed_edit_keeps_the_form_open_with_the_error(run_app, ctx: Context, submit_form, form_error, monkeypatch):
    def refuse(*args, **kwargs):
        raise UsageError("The database is busy.")

    monkeypatch.setattr(items, "edit_item", refuse)

    async def scenario(app, pilot):
        await pilot.press("e")
        await submit_form(pilot, title="Renamed")
        assert form_error(app) == "The database is busy."
        assert app.screen.query_one("#field-title", Input).value == "Renamed"
        assert items.get_item(ctx, 1).title == "Crash on start"

    run_app(scenario)


def test_failed_background_operation_keeps_the_form_open(
    run_app, ctx: Context, fake_gh, submit_form, form_error, monkeypatch
):
    fake_gh.issues[("acme/widget", 7)] = "OPEN"
    items.add_link(ctx, 1, "issue", "acme/widget#7")

    def broken(*args, **kwargs):
        raise ExternalError("gh: connection refused")

    async def scenario(app, pilot):
        await pilot.press("d")
        await settle_and_check(pilot)
        monkeypatch.setattr(fake_gh, "issue_close", broken)
        await submit_form(pilot, summary="Fixed")
        assert form_error(app) == "gh: connection refused"
        assert app.screen.query_one("#field-summary", Input).value == "Fixed"
        assert not app.screen.query_one("#submit", Button).disabled
        assert items.get_item(ctx, 1).status == "current"
        await submit_form(pilot, keep_issues=True)
        assert not isinstance(app.screen, FormScreen)
        assert items.get_item(ctx, 1).status == "done"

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


def test_done_keeps_attachments_by_default(run_app, ctx: Context, seeded, submit_form, tmp_path):
    (tmp_path / "shot.png").write_bytes(b"x")
    attachments.add_attachment(ctx, seeded["crash"], str(tmp_path / "shot.png"))
    plan = plans.new_plan(ctx, seeded["crash"], "Fix design")

    async def scenario(app, pilot):
        await pilot.press("1", "d")
        assert "Delete its attachments: shot.png" in app.screen.query_one("#field-delete_attachments").label.plain
        await submit_form(pilot, summary="Fixed")
        assert items.get_item(ctx, seeded["crash"]).status == "done"
        assert [e["name"] for e in attachments.list_attachments(ctx, seeded["crash"])] == ["shot.png"]
        assert Path(plan["path"]).is_file()
        assert "Kept attachments: shot.png" in app.messages[-1]

    run_app(scenario)


def test_cancel_can_delete_attachments(run_app, ctx: Context, seeded, submit_form, tmp_path):
    (tmp_path / "shot.png").write_bytes(b"x")
    attachments.add_attachment(ctx, seeded["docs"], str(tmp_path / "shot.png"))

    async def scenario(app, pilot):
        await pilot.press("2", "x")
        await submit_form(pilot, reason="Not needed", delete_attachments=True)
        assert items.get_item(ctx, seeded["docs"]).status == "cancelled"
        assert attachments.list_attachments(ctx, seeded["docs"]) == []
        assert "Deleted attachments: shot.png" in app.messages[-1]

    run_app(scenario)


def test_closing_without_attachments_has_no_checkbox(run_app, ctx: Context, seeded):
    async def scenario(app, pilot):
        await pilot.press("1", "d")
        await pilot.pause()
        assert not app.screen.query("#field-delete_attachments")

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
    plan = plans.new_plan(ctx, seeded["idea"], "Research")

    async def scenario(app, pilot):
        await pilot.press("t")
        await submit_form(pilot, project="alpha", current=True)
        task = items.get_item(ctx, seeded["idea"])
        assert (task.kind, task.status, task.project_id) == ("task", "current", seeded["alpha"])
        assert Path(plan["path"]).is_file()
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


def test_promote_with_invalid_repository_changes_nothing(run_app, ctx: Context, fake_gh, submit_form, form_error):
    async def scenario(app, pilot):
        await pilot.press("P")
        await submit_form(pilot, slug="research", repo="not a repo")
        assert items.get_item(ctx, 3).status == "open"
        assert form_error(app).startswith("Invalid GitHub repository")
        assert app.screen.query_one("#field-repo").value == "not a repo"
        assert fake_gh.calls == []
        await submit_form(pilot, repo="")
        assert not isinstance(app.screen, FormScreen)
        assert items.get_item(ctx, 3).status == "promoted"

    run_app(scenario, global_view=True)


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
        assert (
            "[issue acme/widget#100](https://github.com/acme/widget/issues/100) (open)"
            in app.query_one("#detail").source
        )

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
        assert (
            "[issue acme/widget#7](https://github.com/acme/widget/issues/7) (closed)" in app.query_one("#detail").source
        )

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


def test_project_menu_edits_name_and_description(run_app, ctx: Context, submit_form):
    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "edit")
        assert app.screen.values() == {"name": "Alpha", "slug": "alpha", "description": ""}
        await submit_form(pilot, name="First", description="The first one")
        project = projects.get_project(ctx, "alpha")
        assert (project.name, project.description) == ("First", "The first one")
        assert app.view == ("project", "alpha")
        assert app.sub_title == "First (alpha, active)"

    run_app(scenario)


def test_project_menu_changes_the_slug(run_app, ctx: Context, submit_form, make_git_repo, data_root: Path):
    clone = make_git_repo("widget")
    alpha = projects.get_project(ctx, "alpha")
    projects.attach_repository(ctx, alpha, path=clone)
    link_clone(ctx, alpha, clone)

    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "edit")
        await submit_form(pilot, slug="omega")
        assert projects.get_project(ctx, "omega").name == "Alpha"
        assert app.view == ("project", "omega")
        assert table(app, "current").keys() == ["T-1"]
        assert (clone / ".tasker").resolve() == (data_root / "projects" / "omega").resolve()

    run_app(scenario)


def test_project_edit_with_a_taken_slug_changes_nothing(run_app, ctx: Context, submit_form, form_error):
    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "edit")
        await submit_form(pilot, name="First", slug="beta")
        assert "Project 'beta' already exists." in form_error(app)
        assert projects.get_project(ctx, "alpha").name == "Alpha"
        assert app.view == ("project", "alpha")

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
        await pilot.press("3", "s")  # alpha has no ideas
        await pilot.pause()
        assert app.messages[-1] == "Select an item first."

    run_app(scenario)


def picker_options(app) -> list[str]:
    options = app.screen.query_one("#issues", OptionList)
    return [str(options.get_option_at_index(index).prompt) for index in range(options.option_count)]


async def open_picker(pilot) -> None:
    await pilot.press("i")
    await choose(pilot, "link")
    await pilot.app.workers.wait_for_complete()
    await pilot.pause()
    assert isinstance(pilot.app.screen, IssuePickerScreen), pilot.app.screen


async def filter_issues(pilot, text: str) -> None:
    pilot.app.screen.query_one("#filter", Input).value = text
    await pilot.pause()


async def pick(pilot) -> None:
    await pilot.press("enter")
    await pilot.app.workers.wait_for_complete()
    await pilot.pause()


def test_link_existing_issue_from_the_picker(run_app, ctx: Context, fake_gh):
    for number in (5, 12, 13):
        fake_gh.issues[("acme/widget", number)] = "OPEN"
    fake_gh.issues[("acme/widget", 9)] = "CLOSED"
    items.add_link(ctx, 1, "issue", "acme/widget#13")
    items.add_link(ctx, 2, "issue", "acme/widget#5")

    async def scenario(app, pilot):
        await open_picker(pilot)
        assert fake_gh.calls == [("issue_list", "acme/widget", 200)]
        assert picker_options(app) == ["#12 Issue 12", "#5 Issue 5  · tracked by T-2"]
        await filter_issues(pilot, "issue 1")
        assert picker_options(app) == ["#12 Issue 12"]
        await filter_issues(pilot, "5")
        assert picker_options(app) == ["#5 Issue 5  · tracked by T-2"]
        await filter_issues(pilot, "nothing")
        assert picker_options(app) == []
        await filter_issues(pilot, "12")
        await pick(pilot)
        assert [(link.display, link.state) for link in items.list_links(ctx, 1)] == [
            ("acme/widget#13", None),
            ("acme/widget#12", "OPEN"),
        ]
        assert "Linked acme/widget#12 to T-1: https://github.com/acme/widget/issues/12" in app.messages
        assert (
            "[issue acme/widget#12](https://github.com/acme/widget/issues/12) (open)" in app.query_one("#detail").source
        )

    run_app(scenario)


def test_picker_warns_about_other_items_tracking_the_issue(run_app, ctx: Context, fake_gh):
    fake_gh.issues[("acme/widget", 5)] = "OPEN"
    items.add_link(ctx, 2, "issue", "acme/widget#5")

    async def scenario(app, pilot):
        await open_picker(pilot)
        await pick(pilot)
        assert [link.display for link in items.list_links(ctx, 1)] == ["acme/widget#5"]
        assert app.warnings == [
            "Linked acme/widget#5 to T-1: https://github.com/acme/widget/issues/5\nAlso tracked by T-2."
        ]

    run_app(scenario)


@pytest.mark.parametrize(
    ("typed", "linked"),
    [
        ("#9", "acme/widget#9"),
        ("acme/gizmo#4", "acme/gizmo#4"),
        ("https://github.com/acme/gizmo/issues/4", "acme/gizmo#4"),
    ],
)
def test_picker_links_a_typed_reference(run_app, ctx: Context, fake_gh, typed, linked):
    fake_gh.issues[("acme/widget", 9)] = "CLOSED"
    fake_gh.issues[("acme/gizmo", 4)] = "OPEN"

    async def scenario(app, pilot):
        await open_picker(pilot)
        await filter_issues(pilot, typed)
        assert "Enter links" in str(app.screen.query_one("#picker-status", Label).render())
        await pick(pilot)
        assert [link.display for link in items.list_links(ctx, 1)] == [linked]

    run_app(scenario)


def test_picker_reports_unknown_typed_issue(run_app, ctx: Context, fake_gh):
    async def scenario(app, pilot):
        await open_picker(pilot)
        await filter_issues(pilot, "#77")
        await pick(pilot)
        assert items.list_links(ctx, 1) == []
        assert any("acme/widget#77 was not found on GitHub" in message for message in app.messages)

    run_app(scenario)


def test_picker_asks_for_the_repository_when_unknown(run_app, ctx: Context, fake_gh, submit_form):
    fake_gh.issues[("acme/gizmo", 4)] = "OPEN"

    async def scenario(app, pilot):
        app.open_view(("global", None))
        await pilot.pause()
        await pilot.press("i")
        await choose(pilot, "link")
        assert isinstance(app.screen, FormScreen)
        await submit_form(pilot, repo="acme/gizmo")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        assert picker_options(app) == ["#4 Issue 4"]
        await pick(pilot)
        assert [link.display for link in items.list_links(ctx, 3)] == ["acme/gizmo#4"]

    run_app(scenario, global_view=True)


def test_picker_shows_load_errors(run_app, ctx: Context, fake_gh, monkeypatch):
    def broken(repo, limit=200):
        raise ExternalError("gh issue list failed")

    monkeypatch.setattr(fake_gh, "issue_list", broken, raising=False)

    async def scenario(app, pilot):
        await pilot.press("i")
        await choose(pilot, "link")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        assert not isinstance(app.screen, IssuePickerScreen)
        assert "gh issue list failed" in app.messages

    run_app(scenario)


def test_unlink_issue_from_the_menu(run_app, ctx: Context, fake_gh):
    items.add_link(ctx, 1, "issue", "acme/widget#7")

    async def scenario(app, pilot):
        await pilot.press("i")
        assert [key for key, _ in app.screen.options] == ["create", "link", "open:0", "unlink:0"]
        await choose(pilot, "unlink:0")
        assert isinstance(app.screen, ConfirmScreen)
        await pilot.click("#confirm")
        await pilot.pause()
        assert items.list_links(ctx, 1) == []
        assert "Unlinked acme/widget#7 from T-1." in app.messages
        assert fake_gh.calls == []

    run_app(scenario)


def test_done_closes_open_issues(run_app, ctx: Context, fake_gh, submit_form):
    fake_gh.issues[("acme/widget", 7)] = "OPEN"
    items.add_link(ctx, 1, "issue", "acme/widget#7")

    async def scenario(app, pilot):
        await pilot.press("d")
        await settle_and_check(pilot)
        assert app.screen.note == "This will close acme/widget#7 on GitHub as completed."
        await submit_form(pilot, summary="Fixed")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        assert items.get_item(ctx, 1).status == "done"
        assert ("issue_close", "acme/widget", 7, "completed", "Fixed") in fake_gh.calls
        assert any("Closed as completed: acme/widget#7" in message for message in app.messages)

    run_app(scenario)


def test_done_can_keep_issues(run_app, ctx: Context, fake_gh, submit_form):
    fake_gh.issues[("acme/widget", 7)] = "OPEN"
    items.add_link(ctx, 1, "issue", "acme/widget#7")

    async def scenario(app, pilot):
        await pilot.press("d")
        await settle_and_check(pilot)
        await submit_form(pilot, summary="Fixed", keep_issues=True)
        assert items.get_item(ctx, 1).status == "done"
        assert "issue_close" not in fake_gh.names()

    run_app(scenario)


def unreachable(fake_gh, monkeypatch) -> None:
    def broken(refs):
        raise ExternalError("gh: connection refused")

    monkeypatch.setattr(fake_gh, "states", broken)


@pytest.mark.parametrize(
    ("key", "values", "status"), [("d", {"summary": "Fixed"}, "done"), ("x", {"reason": "Dropped"}, "cancelled")]
)
def test_closing_offline_asks_and_tracks_dangling_issues(
    run_app, ctx: Context, fake_gh, submit_form, monkeypatch, key, values, status
):
    items.add_link(ctx, 1, "issue", "acme/widget#7")
    unreachable(fake_gh, monkeypatch)

    async def scenario(app, pilot):
        await pilot.press(key)
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        assert app.screen.title_text == "Close T-1 without closing its linked issues?"
        assert "gh: connection refused" in app.screen.markdown
        await pilot.click("#confirm")
        await pilot.pause()
        await submit_form(pilot, **values)
        assert items.get_item(ctx, 1).status == status
        dangling = items.get_item(ctx, 4)
        assert (dangling.title, dangling.status) == ("Close dangling issues", "backlog")
        assert [link.display for link in items.list_links(ctx, 4)] == ["acme/widget#7", "T-1"]
        assert any("Left open: acme/widget#7, tracked in T-4" in message for message in app.warnings)

    run_app(scenario)


def test_closing_offline_can_be_called_off(run_app, ctx: Context, fake_gh, monkeypatch):
    items.add_link(ctx, 1, "issue", "acme/widget#7")
    unreachable(fake_gh, monkeypatch)

    async def scenario(app, pilot):
        await pilot.press("d")
        await pilot.app.workers.wait_for_complete()
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        await pilot.click("#cancel")
        await pilot.pause()
        assert not isinstance(app.screen, (ConfirmScreen, FormScreen))
        assert items.get_item(ctx, 1).status == "current"
        assert [item.id for item in items.list_items(ctx, project_id=1)] == [1, 2]

    run_app(scenario)
