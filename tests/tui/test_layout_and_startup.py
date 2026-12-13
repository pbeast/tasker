from pathlib import Path

import pytest
from textual.widgets import Static

from tasker.core import items, plans, projects
from tasker.core.context import Context
from tasker.tui.keys import KEYS
from tasker.tui.render import COLUMNS
from tasker.tui.screens.choice import ChoiceScreen
from tasker.tui.screens.help import HelpScreen
from tasker.tui.widgets.detail import DetailPane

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


@pytest.mark.parametrize("size", [(160, 48), (120, 40)])
def test_all_list_columns_fit(run_app, busy, size):
    async def scenario(app, pilot):
        for tab, layout in zip("1234", ("current", "backlog", "ideas", "done"), strict=True):
            await pilot.press(tab)
            await pilot.pause()
            table = app.item_table()
            assert table.max_scroll_x == 0
            assert [column.label.plain for column in table.ordered_columns] == [c.label for c in COLUMNS[layout]]
            title = next(index for index, column in enumerate(COLUMNS[layout]) if column.key == "title")
            titles = [row[title].plain for row in (table.get_row_at(i) for i in range(table.row_count))]
            if layout in ("ideas", "done"):
                assert titles[0].endswith("…") and LONG.startswith(titles[0][:-1])
        detail = app.query_one(DetailPane).outer_size.width
        assert detail < app.item_table().outer_size.width
        assert 30 <= detail <= 46

    run_app(scenario, size=size)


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


def test_creating_a_project_for_a_folder_without_git_changes_nothing(run_app, ctx: Context, tmp_path, submit_form):
    folder = tmp_path / "plain"
    folder.mkdir()

    async def scenario(app, pilot):
        await pilot.press("p")
        await choose(pilot, "new_here")
        await submit_form(pilot)
        assert [p["slug"] for p in projects.list_projects(ctx)] == ["alpha", "beta"]
        assert "is not inside a git repository" in app.messages[-1]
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
