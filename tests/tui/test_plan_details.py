import os

from textual.widgets import Markdown

from tasker.core import plans
from tasker.tui.links import LinkOwner, TaskerMarkdown
from tasker.tui.screens.document import DocumentScreen


def _detail(app) -> str:
    return app.query_one("#detail").query_one(TaskerMarkdown).source


def test_plans_tab_details_show_the_highlighted_plan(run_app, ctx, seeded):
    first = plans.new_plan(ctx, seeded["crash"], "Alpha spec")
    first.write_text("# Alpha\n\nFirst plan")
    second = plans.new_plan(ctx, seeded["docs"], "Beta spec")
    second.write_text("# Beta\n\nSecond plan")

    async def scenario(app, pilot):
        await pilot.press("6")
        await pilot.pause()
        assert _detail(app) == "# Alpha\n\nFirst plan"
        assert not app.query_one("#detail-header").display
        await pilot.press("down")
        await pilot.pause()
        assert _detail(app) == "# Beta\n\nSecond plan"
        await pilot.press("1")
        await pilot.pause()
        assert app.query_one("#detail-header").display
        assert _detail(app).startswith("Project: alpha")

    run_app(scenario)


def test_plans_tab_details_without_plans(run_app):
    async def scenario(app, pilot):
        await pilot.press("6")
        await pilot.pause()
        assert _detail(app) == "*No plan selected.*"

    run_app(scenario)


def test_plans_tab_details_of_unreadable_plan(run_app, ctx, seeded):
    plans.new_plan(ctx, seeded["crash"], "Bin").write_bytes(b"\xff\xfe")

    async def scenario(app, pilot):
        await pilot.press("6")
        await pilot.pause()
        assert "UTF-8" in _detail(app)

    run_app(scenario)


def test_plans_tab_details_follow_edits_of_the_file(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")
    path.write_text("Before")

    async def scenario(app, pilot):
        await pilot.press("6")
        await pilot.pause()
        assert _detail(app) == "Before"
        path.write_text("After the edit")
        stat = path.stat()
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
        app.poll_changes()
        await pilot.pause()
        assert _detail(app) == "After the edit"

    run_app(scenario)


def test_plans_tab_details_follow_plan_marked_done(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")
    path.write_text("Plan text")

    async def scenario(app, pilot):
        await pilot.press("6")
        await pilot.pause()
        await pilot.press("d")
        await pilot.pause()
        assert app.query_one("#table-plans").keys() == [f"executed/{path.name}"]
        assert _detail(app) == "Plan text"

    run_app(scenario)


def test_link_in_plan_details_resolves_from_the_plan(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")
    other = plans.new_plan(ctx, seeded["docs"], "Other")

    async def scenario(app, pilot):
        await pilot.press("6")
        await pilot.pause()
        md = app.query_one("#detail").query_one(TaskerMarkdown)
        md.post_message(Markdown.LinkClicked(md, other.name))
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.path == other
        assert app.screen.owner == LinkOwner(project="alpha", base=path.parent)

    run_app(scenario)
