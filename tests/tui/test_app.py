from textual.widgets import TabbedContent

from tasker.core import items
from tasker.core.context import Context
from tasker.tui.screens.search import SearchScreen
from tasker.tui.widgets.item_table import ItemTable
from tasker.tui.widgets.sidebar import Sidebar


def labels(app) -> list[str]:
    def walk(node):
        for child in node.children:
            yield child.label.plain
            yield from walk(child)

    return list(walk(app.query_one(Sidebar).root))


def table(app, name: str) -> ItemTable:
    return app.query_one(f"#table-{name}", ItemTable)


def detail(app) -> str:
    return app.detail_pane().source


def test_starts_with_projects_and_counts(run_app):
    async def scenario(app, pilot):
        assert labels(app) == ["Global ideas 1", "Active", "alpha 1·1·0", "beta 0·0·0"]
        assert app.sub_title == "Alpha (alpha, active)"
        assert table(app, "current").keys() == ["T-1"]
        assert "# T-1 Crash on start" in detail(app)
        assert "Group: Server" in detail(app)

    run_app(scenario)


def test_shift_tab_cycles_tabs(run_app):
    async def scenario(app, pilot):
        visited = []
        for _ in range(7):
            await pilot.press("shift+tab")
            visited.append(app.query_one(TabbedContent).active)
        assert visited == ["backlog", "ideas", "done", "context", "plans", "current", "backlog"]
        app.query_one(Sidebar).focus()
        await pilot.press("shift+tab")
        assert app.query_one(TabbedContent).active == "ideas"

    run_app(scenario)


def test_tabs_and_sidebar_navigation(run_app, ctx: Context, seeded):
    items.create_item(ctx, "task", "Old", project_id=seeded["alpha"])
    items.done(ctx, 4, "Finished")

    async def scenario(app, pilot):
        await pilot.press("2")
        assert app.query_one(TabbedContent).active == "backlog"
        assert table(app, "backlog").keys() == ["T-2"]
        assert "# T-2 Write docs" in detail(app)
        await pilot.press("4")
        assert table(app, "done").keys() == ["T-4"]
        assert "Finished" in detail(app)
        await pilot.press("f")
        assert table(app, "done").keys() == ["T-4"]
        await pilot.press("f")
        assert table(app, "done").keys() == []
        sidebar = app.query_one(Sidebar)
        sidebar.focus()
        sidebar.move_cursor(sidebar.root.children[0])
        await pilot.pause()
        assert app.view == ("global", None)
        assert table(app, "global").keys() == ["T-3"]
        assert "# T-3 Global research" in detail(app)
        await pilot.press("down", "down", "enter")
        await pilot.pause()
        assert app.view == ("project", "alpha")
        assert app.focused is table(app, "done")

    run_app(scenario)


def test_search_jumps_to_the_item(run_app):
    async def scenario(app, pilot):
        await pilot.press("slash")
        assert isinstance(app.screen, SearchScreen)
        await pilot.press(*"docs")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert app.query_one(TabbedContent).active == "backlog"
        assert table(app, "backlog").selected_key == "T-2"
        assert "# T-2 Write docs" in detail(app)
        await pilot.press("slash", *"research", "enter")
        await pilot.pause()
        assert app.view == ("global", None)
        assert table(app, "global").selected_key == "T-3"

    run_app(scenario)


def test_search_finds_an_item_by_its_id(run_app):
    async def scenario(app, pilot):
        await pilot.press("slash", *"t-2")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert table(app, "backlog").selected_key == "T-2"
        assert "# T-2 Write docs" in detail(app)

    run_app(scenario)


def test_external_write_is_picked_up(run_app, ctx: Context, seeded):
    async def scenario(app, pilot):
        await pilot.press("2")
        other = Context.create()
        try:
            items.create_item(other, "task", "From an agent", project_id=seeded["alpha"], priority="High")
        finally:
            other.close()
        app.poll_changes()
        await pilot.pause()
        assert table(app, "backlog").keys() == ["T-4", "T-2"]
        assert table(app, "backlog").selected_key == "T-2"
        assert "alpha 1·2·0" in labels(app)

    run_app(scenario)


def test_errors_become_notifications(run_app):
    async def scenario(app, pilot):
        await pilot.press("s")
        await pilot.pause()
        assert app.messages[-1].startswith("Cannot start T-1: it is a task with status current.")

    run_app(scenario)


def test_write_hooks_run_after_each_action(run_app, ctx: Context):
    calls = []
    ctx.after_write.append(lambda context: calls.append(context.wrote))

    async def scenario(app, pilot):
        await pilot.press("2", "s")
        await pilot.pause()
        assert calls == [True]
        assert ctx.wrote is False

    run_app(scenario)
