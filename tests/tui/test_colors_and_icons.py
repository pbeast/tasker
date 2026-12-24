import pytest
from rich.style import Style
from textual.theme import BUILTIN_THEMES
from textual.widgets import Static

from tasker.core import items
from tasker.core.config import load_config, save_config
from tasker.core.context import Context
from tasker.tui.render import cell, value_style
from tasker.tui.widgets.item_table import ItemTable

THEME = BUILTIN_THEMES["textual-dark"]


def looks(style: Style) -> tuple:
    return style.color.get_truecolor(), bool(style.bold)


def row_cells(app, name: str, key: str):
    table = app.query_one(f"#table-{name}", ItemTable)
    return table.get_row(key)


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("severity", "Crit", f"bold {THEME.error}"),
        ("severity", "High", THEME.error),
        ("severity", "Med", ""),
        ("severity", "Low", "dim"),
        ("priority", "High", f"bold {THEME.warning}"),
        ("priority", "Med", ""),
        ("priority", "Low", "dim"),
        ("title", "High", ""),
    ],
)
def test_value_style(key, value, expected):
    assert value_style(key, value, THEME) == expected


@pytest.mark.parametrize(
    ("entry", "layout", "icons", "expected"),
    [
        ({"kind": "task", "type": "bug"}, "backlog", True, "🪲"),
        ({"kind": "task", "type": "feature"}, "current", True, "✨"),
        ({"kind": "task", "type": "improvement"}, "backlog", True, "📈"),
        ({"kind": "task", "type": "chore"}, "done", True, "🔧"),
        ({"kind": "idea", "type": "feature"}, "done", True, "💡"),
        ({"kind": "idea", "type": "bug"}, "ideas", True, "🪲"),
        ({"kind": "idea", "type": "chore"}, "global", False, "C"),
        ({"kind": "idea", "type": "feature"}, "done", False, "?"),
        ({"kind": "task", "type": "improvement"}, "backlog", False, "I"),
    ],
)
def test_icon_cell(entry, layout, icons, expected):
    assert cell(entry, "icon", layout, icons) == expected


def test_list_cells_carry_icons_and_colours(run_app, ctx: Context, seeded):
    alpha = seeded["alpha"]
    items.create_item(ctx, "task", "Severe", project_id=alpha, type="bug", severity="Critical", priority="High")

    async def scenario(app, pilot):
        await pilot.press("2")
        icon, _, title, severity, priority, *_ = row_cells(app, "backlog", "T-4")
        assert (icon.plain, title.plain, severity.plain, priority.plain) == ("🪲", "Severe", "Crit", "High")
        theme = app.current_theme
        assert str(severity.style) == f"bold {theme.error}"
        assert str(priority.style) == f"bold {theme.warning}"
        low = row_cells(app, "backlog", "T-2")
        assert (low[0].plain, low[4].plain, str(low[4].style)) == ("✨", "Low", "dim")

    run_app(scenario)


def test_icons_can_be_turned_off(run_app, ctx: Context):
    ctx.config.tui.icons = False

    async def scenario(app, pilot):
        assert row_cells(app, "current", "T-1")[0].plain == "F"

    run_app(scenario)


def test_detail_header_colours_severity_and_priority(run_app, ctx: Context, seeded):
    items.create_item(ctx, "task", "Severe", project_id=seeded["alpha"], type="bug", severity="High", priority="High")

    async def scenario(app, pilot):
        await pilot.press("2")
        app.query_one("#table-backlog", ItemTable).select_key("T-4")
        await pilot.pause()
        header = app.detail_pane().query_one("#detail-header", Static).render()
        assert header.plain == "T-4 Severe\ntask · backlog · bug · severity High · priority High"
        highlighted = [
            looks(Style.parse(str(span.style)))
            for span in header.spans
            if header.plain[span.start : span.end] == "High"
        ]
        theme = app.current_theme
        assert highlighted == [looks(Style.parse(theme.error)), looks(Style.parse(f"bold {theme.warning}"))]

    run_app(scenario)


def test_tui_settings_round_trip(ctx: Context):
    ctx.config.tui.icons = False
    save_config(ctx.config)
    assert load_config(ctx.config.home).tui.icons is False


def test_detail_positions_round_trip_and_ignore_unknown_values(ctx: Context):
    ctx.config.tui.detail = "bottom"
    save_config(ctx.config)
    assert '[tui]\ndetail = "bottom"\n' in ctx.config.path.read_text()
    loaded = load_config(ctx.config.home).tui
    assert (loaded.detail, loaded.idea_detail) == ("bottom", "right")
    ctx.config.path.write_text('[tui]\ndetail = "left"\nidea_detail = "bottom"\n')
    loaded = load_config(ctx.config.home).tui
    assert (loaded.detail, loaded.idea_detail) == ("right", "bottom")


def test_theme_is_remembered(run_app, ctx: Context):
    async def change(app, pilot):
        app.theme = "nord"
        await pilot.pause()

    run_app(change)
    assert load_config(ctx.config.home).tui.theme == "nord"

    async def check(app, pilot):
        assert app.theme == "nord"

    run_app(check)


def test_unknown_stored_theme_is_ignored(run_app, ctx: Context):
    ctx.config.tui.theme = "no-such-theme"

    async def check(app, pilot):
        assert app.theme == "textual-dark"

    run_app(check)
