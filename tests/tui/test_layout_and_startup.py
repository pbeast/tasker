from pathlib import Path

import pytest
from textual.widgets import Static

from tasker.core import items, plans, projects
from tasker.core.config import load_config
from tasker.core.context import Context
from tasker.tui.keys import KEYS
from tasker.tui.render import COLUMNS
from tasker.tui.screens.choice import ChoiceScreen
from tasker.tui.screens.help import HelpScreen

LONG = "Reorganize the release checklist before the next quarter and write down every single step for everyone"


@pytest.fixture
def busy(ctx: Context, seeded) -> None:
    alpha = seeded["alpha"]
    long = items.create_item(
        ctx,
        "task",
        LONG,
        project_id=alpha,
        type="improvement",
        priority="High",
        group="Infrastructure and build agents",
        repository_id=1,
    )
    items.create_item(
        ctx,
        "task",
        "Crash when the cache server is down",
        project_id=alpha,
        type="bug",
        severity="Critical",
        group="Release process",
        repository_id=1,
        status="current",
    )
    items.create_item(ctx, "idea", LONG, project_id=alpha, group="Security", repository_id=1)
    items.done(ctx, long.id, "Reorganized the checklist and wrote the runbook for the next release in the wiki")


async def choose(pilot, option_id: str) -> None:
    screen = pilot.app.screen
    assert isinstance(screen, ChoiceScreen), screen
    screen.query_one("#choices").highlighted = [key for key, _ in screen.options].index(option_id)
    await pilot.press("enter")
    await pilot.pause()


@pytest.mark.parametrize("position", ["right", "bottom"])
@pytest.mark.parametrize("size", [(160, 48), (120, 40)])
def test_all_list_columns_fit(run_app, ctx: Context, busy, size, position):
    ctx.config.tui.detail = position

    async def scenario(app, pilot):
        for tab, layout in zip("1234", ("current", "backlog", "ideas", "done"), strict=True):
            await pilot.press(tab)
            await pilot.pause()
            table = app.item_table()
            assert table.max_scroll_x == 0
            labels = [column.label.plain for column in table.ordered_columns]
            assert [label.removesuffix(" ▾").removesuffix(" ▼") for label in labels] == [
                c.label for c in COLUMNS[layout]
            ]
            title = next(index for index, column in enumerate(COLUMNS[layout]) if column.key == "title")
            titles = [row[title].plain for row in (table.get_row_at(i) for i in range(table.row_count))]
            if layout in ("ideas", "done") and position == "right":
                assert titles[0].endswith("…") and LONG.startswith(titles[0][:-1])
        detail = app.query_one("#detail-box").region
        pane = app.detail_pane().region
        files = app.query_one("#detail-files").region
        tabs = app.query_one("#project-tabs").region
        if position == "right":
            assert detail.x >= tabs.right and detail.y == tabs.y
            assert 30 <= detail.width <= 46
            assert (files.x, files.width) == (pane.x, pane.width) and files.y == pane.bottom
            assert files.bottom == detail.bottom and abs(files.height - detail.height / 3) <= 1
        else:
            assert detail.y == tabs.bottom == app.item_table().region.bottom
            assert (detail.x, detail.width) == (tabs.x, tabs.width)
            assert abs(detail.height - 0.7 * (detail.height + tabs.height)) < 1
            assert (files.y, files.height) == (pane.y, pane.height) and files.x == pane.right
            assert files.right == detail.right and files.width == 34

    run_app(scenario, size=size)


def layout_button(app) -> tuple[int, int]:
    detail = app.detail_pane().region
    return detail.right - 4, detail.y


def project_detail_below_tabs(app) -> bool:
    return app.detail_pane().region.y >= app.query_one("#project-tabs").region.bottom


def idea_detail_below_ideas(app) -> bool:
    return app.detail_pane().region.y >= app.query_one("#table-global").region.bottom


def test_layout_button_sits_at_the_right_of_the_details_frame(run_app):
    async def scenario(app, pilot):
        title = app.detail_pane().border_title
        assert title.startswith("Details ") and title.endswith("⇵[/@click=app.toggle_layout]")
        await pilot.click(offset=layout_button(app))
        await pilot.pause()
        assert project_detail_below_tabs(app)
        await pilot.click(offset=layout_button(app))
        await pilot.pause()
        assert not project_detail_below_tabs(app)

    run_app(scenario)


def test_layout_key_moves_project_details_and_saves_the_setting(run_app, ctx: Context):
    async def toggle(app, pilot):
        assert not project_detail_below_tabs(app)
        await pilot.press("L")
        await pilot.pause()
        assert project_detail_below_tabs(app)

    run_app(toggle)
    assert (load_config(ctx.config.home).tui.detail, load_config(ctx.config.home).tui.idea_detail) == (
        "bottom",
        "right",
    )

    async def check(app, pilot):
        assert project_detail_below_tabs(app)
        app.open_view(("global", None))
        await pilot.pause()
        assert not idea_detail_below_ideas(app)

    run_app(check)


def test_context_tab_hides_project_details(run_app):
    async def scenario(app, pilot):
        detail = app.query_one("#detail-box")
        app.query_one("#detail").focus()
        await pilot.press("5")
        await pilot.pause()
        assert not detail.display and app.focused is not app.query_one("#detail")
        assert app.query_one("#project-tabs-box").region.right == app.query_one("#project-view").region.right
        await pilot.press("L")
        await pilot.pause()
        assert not detail.display
        await pilot.press("1")
        await pilot.pause()
        assert detail.display and project_detail_below_tabs(app)

    run_app(scenario)


def test_global_ideas_swap_details_and_plans(run_app, ctx: Context):
    async def scenario(app, pilot):
        ideas = app.query_one("#table-global").region
        plans = app.query_one("#table-idea-plans").region
        detail = app.query_one("#idea-detail-box").region
        assert plans.y >= ideas.bottom and detail.x >= ideas.right
        await pilot.press("L")
        await pilot.pause()
        ideas = app.query_one("#table-global").region
        plans = app.query_one("#table-idea-plans").region
        detail = app.query_one("#idea-detail-box").region
        assert detail.y >= ideas.bottom and (detail.x, detail.width) == (ideas.x, ideas.width)
        assert abs(detail.height - 0.7 * (detail.height + ideas.height)) < 1
        assert plans.x >= ideas.right and plans.y == ideas.y and plans.bottom == detail.bottom
        assert 30 <= plans.width <= 46
        assert "# T-3 Global research" in app.detail_pane().source
        app.open_view(("project", "alpha"))
        await pilot.pause()
        assert not project_detail_below_tabs(app)

    run_app(scenario, global_view=True)
    assert (ctx.config.tui.detail, ctx.config.tui.idea_detail) == ("right", "bottom")


def test_palette_offers_the_layout_command(run_app):
    async def scenario(app, pilot):
        commands = {command.title: command for command in app.get_system_commands(app.screen)}
        commands["Details layout"].callback()
        await pilot.pause()
        assert project_detail_below_tabs(app)

    run_app(scenario)


def test_footer_shows_the_main_keys_within_the_screen(run_app):
    async def scenario(app, pilot):
        shown = app.query("FooterKey")
        assert [key.description for key in shown][:-1] == [
            "Search",
            "Add",
            "Work",
            "Start",
            "Done",
            "Cancel",
            "Project",
            "Help",
            "Quit",
        ]
        assert all(key.region.right <= 120 for key in shown)

    run_app(scenario, size=(120, 40))


def test_help_lists_every_key(run_app):
    async def scenario(app, pilot):
        await pilot.press("question_mark")
        assert isinstance(app.screen, HelpScreen)
        text = str(app.screen.query_one("#help-text", Static).render())
        for area in ("Navigation", "Items", "Plans", "Projects", "GitHub"):
            assert area in text
        for key in KEYS:
            assert key.help in text
        await pilot.press("escape")
        assert not isinstance(app.screen, HelpScreen)

    run_app(scenario)


def banner(app) -> Static:
    return app.query_one("#no-project", Static)


def test_unknown_folder_opens_global_ideas_with_a_banner(run_app, tmp_path: Path):
    folder = tmp_path / "somewhere"

    async def scenario(app, pilot):
        assert app.view == ("global", None)
        assert banner(app).display
        assert str(banner(app).render()) == (
            f"No project for {folder}. Press p to attach this folder to a project or create one."
        )
        await pilot.press("p")
        assert [key for key, _ in app.screen.options][:3] == ["attach_here", "new_here", "new"]

    run_app(scenario, project=None, unresolved=folder)


def test_known_project_has_no_banner(run_app):
    async def scenario(app, pilot):
        assert app.view == ("project", "alpha")
        assert not banner(app).display

    run_app(scenario)


def test_attach_the_folder_to_an_existing_project(run_app, ctx: Context, make_git_repo, submit_form):
    clone = make_git_repo("gadget", {"origin": "https://github.com/acme/gadget.git"})

    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "attach_here")
        await choose(pilot, "beta")
        beta = projects.get_project(ctx, "beta")
        repos = projects.project_details(ctx, beta)["repositories"]
        assert [(repo["canonical_remote"], repo["paths"]) for repo in repos] == [
            ("github.com/acme/gadget", [str(clone.resolve())])
        ]
        assert app.view == ("project", "beta")
        assert not banner(app).display
        assert (clone / "docs" / "plans").is_symlink()

    run_app(scenario, project=None, unresolved=clone)


def test_create_a_project_for_the_folder(run_app, ctx: Context, make_git_repo, submit_form):
    clone = make_git_repo("Gadget Tool", {"origin": "https://github.com/acme/gadget.git"})

    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "new_here")
        assert app.screen.query_one("#field-slug").value == "gadget-tool"
        await submit_form(pilot)
        project = projects.get_project(ctx, "gadget-tool")
        assert project.name == "Gadget Tool"
        assert [r["label"] for r in projects.project_details(ctx, project)["repositories"]] == ["gadget"]
        assert app.view == ("project", "gadget-tool")
        assert app.sub_title == "Gadget Tool (gadget-tool, active)"

    run_app(scenario, project=None, unresolved=clone)


def test_creating_a_project_for_a_folder_without_git_changes_nothing(
    run_app, ctx: Context, tmp_path, submit_form, form_error
):
    folder = tmp_path / "plain"
    folder.mkdir()

    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "new_here")
        await submit_form(pilot, name="Plain folder")
        assert [p["slug"] for p in projects.list_projects(ctx)] == ["alpha", "beta"]
        assert "is not inside a git repository" in form_error(app)
        assert app.screen.query_one("#field-name").value == "Plain folder"
        assert banner(app).display

    run_app(scenario, project=None, unresolved=folder)


def test_project_idea_to_global(run_app, ctx: Context, seeded):
    idea = items.create_item(ctx, "idea", "Local idea", project_id=seeded["alpha"])
    path = plans.new_plan(ctx, idea.id, "Sketch")

    async def scenario(app, pilot):
        await pilot.press("3", "G")
        await pilot.pause()
        moved = items.get_item(ctx, idea.id)
        assert (moved.kind, moved.project_id) == ("idea", None)
        assert (ctx.data_root / "ideas" / idea.ref / "plans" / path.name).is_file()
        assert app.item_table().keys() == []
        assert app.messages[-1].startswith(f"Turned into a global idea {idea.ref}")

    run_app(scenario)
