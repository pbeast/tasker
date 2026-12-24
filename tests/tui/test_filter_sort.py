import pytest
from textual.widgets import Button, Checkbox, DataTable, Input, Label, Tab, Tabs

from tasker.core import items
from tasker.core.config import load_config
from tasker.core.context import Context
from tasker.core.models import TYPES
from tasker.tui.screens.column_menu import ColumnMenu
from tasker.tui.widgets.item_table import DoneTable, ItemTable


@pytest.fixture
def backlog(ctx: Context, seeded) -> None:
    """Backlog of alpha by default order: T-4 (High, TUI), T-5 (Medium, no group), T-2 (Low, no group)."""
    items.create_item(ctx, "task", "Fix tabs", project_id=seeded["alpha"], priority="High", group="TUI")
    items.create_item(ctx, "task", "Tidy", project_id=seeded["alpha"])


def table(app, name: str) -> ItemTable:
    return app.query_one(f"#table-{name}", ItemTable)


def header(app, name: str, key: str) -> str:
    return table(app, name).columns[key].label.plain


def saved(ctx: Context):
    return load_config(ctx.config.home).tui


async def open_menu(app, pilot, name: str, key: str) -> ColumnMenu:
    """Click the header of `key` in the table `name` (sent as the header's message, like a mouse click)."""
    item_table = table(app, name)
    index = [column.key for column in item_table.column_spec].index(key)
    column = item_table.ordered_columns[index]
    item_table.post_message(DataTable.HeaderSelected(item_table, column.key, index, column.label))
    await pilot.pause()
    return app.screen


def box(screen: ColumnMenu, value: str) -> Checkbox:
    return next(checkbox for checkbox in screen.query(Checkbox) if checkbox.label.plain == value)


def test_saved_filter_applies_on_start(run_app, ctx: Context, backlog):
    ctx.config.tui.filter_backlog = "priority=Low"

    async def scenario(app, pilot):
        assert table(app, "backlog").keys() == ["T-2"]
        assert table(app, "backlog").border_title == "Filter: Priority Low"
        assert table(app, "current").border_title in ("", None)

    run_app(scenario)


def test_saved_sort_applies_on_start(run_app, ctx: Context, backlog):
    ctx.config.tui.sort_backlog = "priority asc"

    async def scenario(app, pilot):
        assert table(app, "backlog").keys() == ["T-2", "T-5", "T-4"]
        assert header(app, "backlog", "priority") == "Prio ▲"

    run_app(scenario)


def test_reload_keeps_sort_filter_and_selection(run_app, ctx: Context, seeded, backlog):
    ctx.config.tui.sort_backlog = "priority asc"
    ctx.config.tui.filter_backlog = "group=-"

    async def scenario(app, pilot):
        await pilot.press("2")
        backlog_table = table(app, "backlog")
        assert backlog_table.keys() == ["T-2", "T-5"]
        backlog_table.select_key("T-5")
        items.create_item(ctx, "task", "Later", project_id=seeded["alpha"], priority="High")
        app.reload()
        await pilot.pause()
        assert backlog_table.keys() == ["T-2", "T-5", "T-6"]
        assert backlog_table.selected_key == "T-5"
        items.edit_item(ctx, "T-5", group="Hidden")
        app.reload()
        await pilot.pause()
        assert backlog_table.keys() == ["T-2", "T-6"]
        assert backlog_table.selected_key in ("T-2", "T-6")

    run_app(scenario)


def test_done_table_is_not_sorted(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("4")
        await pilot.press("o")
        assert saved(ctx).sort_current == saved(ctx).sort_backlog == ""

    run_app(scenario)


def reset_button(app, name: str = "reset-filter"):
    return app.query_one(f"#{name}", Button)


def test_reset_button_clears_filter_but_not_sort(run_app, ctx: Context, backlog):
    ctx.config.tui.sort_backlog = "priority desc"
    ctx.config.tui.filter_backlog = "group=X"

    async def scenario(app, pilot):
        await pilot.press("2")
        assert table(app, "backlog").keys() == []
        await pilot.click("#reset-filter")
        await pilot.pause()
        assert table(app, "backlog").keys() == ["T-4", "T-5", "T-2"]
        assert header(app, "backlog", "priority") == "Prio ▼"
        assert (saved(ctx).filter_backlog, saved(ctx).sort_backlog) == ("", "priority desc")
        assert not reset_button(app).display

    run_app(scenario)


def test_reset_button_sits_on_the_tab_row(run_app, ctx: Context, backlog):
    ctx.config.tui.filter_current = "priority=High"

    async def scenario(app, pilot):
        button = reset_button(app).region
        tabs = app.query_one(Tabs).region
        assert button.y == tabs.y
        assert button.right == app.query_one("#project-tabs").region.right
        assert reset_button(app).label.plain == "✕ Reset filter"

    run_app(scenario)


def test_reset_button_follows_the_active_tab(run_app, ctx: Context, backlog):
    ctx.config.tui.filter_backlog = "priority=High"

    async def scenario(app, pilot):
        assert not reset_button(app).display
        await pilot.press("2")
        assert reset_button(app).display
        await pilot.press("3")
        assert not reset_button(app).display

    run_app(scenario)


def test_filter_on_missing_group_shows_why(run_app, ctx: Context, backlog):
    ctx.config.tui.filter_backlog = "group=Nowhere"

    async def scenario(app, pilot):
        await pilot.press("2")
        assert table(app, "backlog").keys() == []
        assert table(app, "backlog").border_title == "Filter: Group Nowhere"
        assert reset_button(app).display

    run_app(scenario)


def test_global_ideas_filter_and_reset(run_app, ctx: Context):
    ctx.config.tui.filter_global = "priority=High"

    async def scenario(app, pilot):
        assert table(app, "global").keys() == []
        assert reset_button(app, "reset-filter-global").display
        await pilot.click("#reset-filter-global")
        await pilot.pause()
        assert table(app, "global").keys() == ["T-3"]
        assert not reset_button(app, "reset-filter-global").display
        assert saved(ctx).filter_global == ""

    run_app(scenario, global_view=True)


def test_done_tab_keeps_its_f(run_app):
    async def scenario(app, pilot):
        await pilot.press("4", "f")
        assert not isinstance(app.screen, ColumnMenu)
        assert app.query_one("#table-done", DoneTable).filter_name == "done"

    run_app(scenario)


@pytest.mark.parametrize("width", [80, 100, 120, 160])
def test_reset_button_never_covers_a_tab(run_app, ctx: Context, backlog, width):
    ctx.config.tui.filter_current = "priority=High"

    async def scenario(app, pilot):
        await pilot.pause()
        shown = [button for button in app.query("#reset-filter, #reset-filter-strip") if button.display]
        assert len(shown) == 1
        button = shown[0].region
        assert button.right == app.query_one("#project-tabs").region.right
        assert all(not tab.region.overlaps(button) for tab in app.query(Tab))

    run_app(scenario, size=(width, 40))


def test_sorted_header_is_drawn_whole(run_app, ctx: Context, backlog):
    ctx.config.tui.sort_backlog = "priority desc"
    ctx.config.tui.filter_backlog = "severity=-"

    async def scenario(app, pilot):
        await pilot.press("2")
        backlog_table = table(app, "backlog")
        assert backlog_table.columns["priority"].width >= len("Prio ▼")
        assert backlog_table.columns["severity"].width >= len("Sev ▾•")
        assert header(app, "backlog", "severity") == "Sev ▾•"

    run_app(scenario)


def test_o_and_f_do_nothing_on_the_lists(run_app, ctx: Context, backlog):
    async def scenario(app, pilot):
        await pilot.press("2", "o", "f")
        assert saved(ctx).sort_backlog == ""
        assert app.screen is app.screen_stack[0]

    run_app(scenario)


def test_header_click_opens_the_column_menu_under_the_header(run_app, ctx: Context, backlog):
    async def scenario(app, pilot):
        await pilot.press("2")
        menu = await open_menu(app, pilot, "backlog", "priority")
        assert isinstance(menu, ColumnMenu)
        assert menu.query_one(".menu-title", Label).content == "Priority"
        assert [checkbox.label.plain for checkbox in menu.query(Checkbox)] == ["High", "Medium", "Low", "(blank)"]
        cell = table(app, "backlog").header_region("priority")
        frame = menu.query_one("#column-menu").region
        assert (frame.x, frame.y) == (cell.x, cell.bottom)

    run_app(scenario)


def test_title_header_opens_no_menu(run_app, ctx: Context, backlog):
    async def scenario(app, pilot):
        await pilot.press("2")
        assert not isinstance(await open_menu(app, pilot, "backlog", "title"), ColumnMenu)

    run_app(scenario)


def test_menu_sorts_and_another_column_replaces_the_sort(run_app, ctx: Context, backlog):
    async def scenario(app, pilot):
        await pilot.press("2")
        await open_menu(app, pilot, "backlog", "priority")
        await pilot.click("#sort-asc")
        await pilot.pause()
        assert table(app, "backlog").keys() == ["T-2", "T-5", "T-4"]
        assert header(app, "backlog", "priority") == "Prio ▲"
        assert saved(ctx).sort_backlog == "priority asc"
        await pilot.press("escape")
        await open_menu(app, pilot, "backlog", "group")
        await pilot.click("#sort-desc")
        await pilot.pause()
        assert (header(app, "backlog", "priority"), header(app, "backlog", "group")) == ("Prio ▾", "Group ▼")
        await pilot.click("#sort-off")
        await pilot.pause()
        assert saved(ctx).sort_backlog == ""
        assert table(app, "backlog").keys() == ["T-4", "T-5", "T-2"]

    run_app(scenario)


def test_menu_checkboxes_filter_at_once(run_app, ctx: Context, backlog):
    async def scenario(app, pilot):
        await pilot.press("2")
        menu = await open_menu(app, pilot, "backlog", "priority")
        box(menu, "High").value = True
        await pilot.pause()
        assert table(app, "backlog").keys() == ["T-4"]
        assert header(app, "backlog", "priority") == "Prio ▼•"  # still the default order, dimmed
        assert saved(ctx).filter_backlog == "priority=High"
        assert table(app, "backlog").border_title == "Filter: Priority High"
        box(menu, "Low").value = True
        await pilot.pause()
        assert table(app, "backlog").keys() == ["T-4", "T-2"]
        box(menu, "High").value = False
        box(menu, "Low").value = False
        await pilot.pause()
        assert saved(ctx).filter_backlog == ""
        assert table(app, "backlog").keys() == ["T-4", "T-5", "T-2"]

    run_app(scenario)


def test_group_menu_offers_groups_and_blank(run_app, ctx: Context, backlog):
    ctx.config.tui.filter_backlog = "group=Elsewhere"

    async def scenario(app, pilot):
        await pilot.press("2")
        menu = await open_menu(app, pilot, "backlog", "group")
        assert [checkbox.label.plain for checkbox in menu.query(Checkbox)] == ["Elsewhere", "TUI", "(blank)"]
        assert box(menu, "Elsewhere").value is True

    run_app(scenario)


def test_group_menu_scrolls_and_narrows(run_app, ctx: Context, seeded, backlog):
    for number in range(15):
        items.create_item(ctx, "task", f"Task {number}", project_id=seeded["alpha"], group=f"Area {number:02}")

    async def scenario(app, pilot):
        await pilot.press("2")
        menu = await open_menu(app, pilot, "backlog", "group")
        assert menu.query_one("#menu-values").region.height <= 10
        menu.query_one("#menu-search", Input).value = "ui"
        await pilot.pause()
        assert [checkbox.label.plain for checkbox in menu.query(Checkbox) if checkbox.display] == ["TUI"]

    run_app(scenario)


def test_escape_or_a_click_outside_closes_the_menu(run_app, ctx: Context, backlog):
    async def scenario(app, pilot):
        await pilot.press("2")
        await open_menu(app, pilot, "backlog", "priority")
        await pilot.press("escape")
        assert not isinstance(app.screen, ColumnMenu)
        await open_menu(app, pilot, "backlog", "priority")
        await pilot.click(offset=(app.size.width - 2, app.size.height - 3))
        await pilot.pause()
        assert not isinstance(app.screen, ColumnMenu)

    run_app(scenario)


def test_ideas_menu_sorts_ideas(run_app, ctx: Context, seeded):
    items.create_item(ctx, "idea", "Maybe", project_id=seeded["alpha"])

    async def scenario(app, pilot):
        await pilot.press("3")
        await open_menu(app, pilot, "ideas", "priority")
        await pilot.click("#sort-desc")
        await pilot.pause()
        assert saved(ctx).sort_ideas == "priority desc"

    run_app(scenario)


def test_settings_follow_to_another_project(run_app, ctx: Context, backlog):
    ctx.config.tui.sort_backlog = "priority desc"

    async def scenario(app, pilot):
        await pilot.press("2")
        app.open_view(("project", "beta"))
        await pilot.pause()
        assert header(app, "backlog", "priority") == "Prio ▼"

    run_app(scenario)


def test_filter_hiding_every_row_clears_details(run_app, ctx: Context, backlog):
    async def scenario(app, pilot):
        await pilot.press("2")
        assert "# T-4" in app.detail_pane().source
        menu = await open_menu(app, pilot, "backlog", "group")
        box(menu, "TUI").value = True  # only T-4 (High) is left
        await pilot.press("escape")
        menu = await open_menu(app, pilot, "backlog", "priority")
        box(menu, "Low").value = True  # no TUI item is Low
        await pilot.pause()
        assert table(app, "backlog").keys() == []
        assert "# T-" not in app.detail_pane().source

    run_app(scenario)


def test_list_keeps_focus_after_reset(run_app, ctx: Context, backlog):
    ctx.config.tui.filter_backlog = "priority=High"

    async def scenario(app, pilot):
        await pilot.press("2")
        await pilot.click("#reset-filter")
        await pilot.pause()
        assert app.focused is table(app, "backlog")

    run_app(scenario)


def test_menu_checkboxes_show_a_tick_only_when_checked(run_app, ctx: Context, backlog):
    ctx.config.tui.filter_backlog = "priority=High"

    async def scenario(app, pilot):
        await pilot.press("2")
        menu = await open_menu(app, pilot, "backlog", "priority")
        assert "✓" in box(menu, "High").render().plain
        assert "✓" not in box(menu, "Low").render().plain
        assert "X" not in box(menu, "Low").render().plain
        box(menu, "Low").value = True
        await pilot.pause()
        assert "✓" in box(menu, "Low").render().plain

    run_app(scenario)


def test_default_order_and_clickable_headers_are_marked(run_app, ctx: Context, backlog):
    async def scenario(app, pilot):
        heads = [header(app, "backlog", key) for key in ("severity", "priority", "group")]
        assert heads == ["Sev ▾", "Prio ▼", "Group ▾"]
        assert [header(app, "current", key) for key in ("severity", "priority", "group")] == [
            "Sev ▾",
            "Prio ▾",
            "Group ▾",
        ]
        assert header(app, "backlog", "title") == "Title"
        assert header(app, "done", "title") == "Title"

    run_app(scenario)


@pytest.fixture
def typed(ctx: Context, seeded, backlog) -> None:
    """Adds T-6 (chore) and T-7 (bug) to the backlog, both Medium."""
    items.create_item(ctx, "task", "Sweep", project_id=seeded["alpha"], type="chore")
    items.create_item(ctx, "task", "Crash", project_id=seeded["alpha"], type="bug")


def types_shown(app, ctx: Context, name: str = "backlog") -> list[str]:
    shown = table(app, name).keys()
    return [items.get_item(ctx, key).type for key in shown]


def test_icon_header_opens_the_type_menu(run_app, ctx: Context, backlog):
    async def scenario(app, pilot):
        assert header(app, "current", "type") == "▾"
        await pilot.press("2")
        assert header(app, "backlog", "type") == "▾"
        cell = table(app, "backlog").header_region("type")
        await pilot.click(offset=(cell.x + 1, cell.y))
        await pilot.pause()
        menu = app.screen
        assert isinstance(menu, ColumnMenu)
        assert menu.query_one(".menu-title", Label).content == "Type"
        assert [checkbox.label.plain for checkbox in menu.query(Checkbox)] == [
            "🪲 bug",
            "✨ feature",
            "📈 improvement",
            "🔧 chore",
        ]

    run_app(scenario)


def test_type_menu_sorts(run_app, ctx: Context, typed):
    async def scenario(app, pilot):
        await pilot.press("2")
        await open_menu(app, pilot, "backlog", "type")
        await pilot.click("#sort-desc")
        await pilot.pause()
        shown = types_shown(app, ctx)
        assert shown == sorted(shown, key=TYPES.index)
        assert (shown[0], shown[-1]) == ("bug", "chore")
        assert header(app, "backlog", "type") == "▼"
        assert saved(ctx).sort_backlog == "type desc"
        await pilot.click("#sort-asc")
        await pilot.pause()
        assert types_shown(app, ctx)[0] == "chore"

    run_app(scenario)


@pytest.mark.parametrize("icons", [True, False])
def test_type_menu_filters_and_header_is_drawn_whole(run_app, ctx: Context, typed, icons):
    ctx.config.tui.icons = icons
    ctx.config.tui.sort_backlog = "type desc"

    async def scenario(app, pilot):
        await pilot.press("2")
        menu = await open_menu(app, pilot, "backlog", "type")
        box(menu, "🔧 chore" if icons else "C chore").value = True
        await pilot.pause()
        assert table(app, "backlog").keys() == ["T-6"]
        assert table(app, "backlog").border_title == "Filter: Type chore"
        assert saved(ctx).filter_backlog == "type=chore"
        assert header(app, "backlog", "type") == "▼•"
        assert table(app, "backlog").columns["type"].width == 2

    run_app(scenario)


def test_idea_and_done_icon_headers_open_no_menu(run_app, ctx: Context):
    async def scenario(app, pilot):
        for name in ("ideas", "done", "global"):
            assert header(app, name, "icon") == ""

    run_app(scenario)
