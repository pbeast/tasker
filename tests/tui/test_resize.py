import pytest
from textual.events import MouseDown, MouseMove, MouseUp

from tasker.core.config import load_config
from tasker.core.context import Context
from tasker.tui.widgets.sidebar import Sidebar


def width(app) -> int:
    return app.query_one(Sidebar).region.width


def border(app) -> tuple[int, int]:
    region = app.query_one(Sidebar).region
    return region.right - 1, region.y + 3


async def drag(pilot, start: tuple[int, int], end: tuple[int, int]) -> None:
    """Press at `start`, move to `end` in two steps, and release there, with the events a terminal sends."""
    middle = ((start[0] + end[0]) // 2, end[1])
    steps = (
        (MouseMove, start, 0),
        (MouseDown, start, 1),
        (MouseMove, middle, 1),
        (MouseMove, end, 1),
        (MouseUp, end, 1),
    )
    for kind, (x, y), button in steps:
        pilot.app.post_message(kind(None, x, y, 0, 0, button, False, False, False, x, y))
        await pilot.pause()
    await pilot.pause()


def test_dragging_the_border_resizes_the_sidebar_and_saves_the_width(run_app, ctx: Context):
    async def scenario(app, pilot):
        x, y = border(app)
        await drag(pilot, (x, y), (x + 12, y))
        assert width(app) == 28 + 12
        assert app.query_one("#views").region.x == 40
        assert app.mouse_captured is None

    run_app(scenario)
    assert load_config(ctx.config.home).tui.sidebar_width == 40

    async def check(app, pilot):
        assert width(app) == 40

    run_app(check)


def test_drag_stops_at_the_limits_and_never_opens_a_project(run_app):
    async def scenario(app, pilot):
        sidebar = app.query_one(Sidebar)
        beta = sidebar.region.y + 4  # the row of the project that is not open
        x, y = border(app)
        await drag(pilot, (x, y), (4, beta))
        assert width(app) == 16
        assert app.view == ("project", "alpha")
        await drag(pilot, border(app), (150, beta))
        assert width(app) == 60
        await pilot.click(Sidebar, offset=(6, 4))
        await pilot.pause()
        assert app.view == ("project", "beta")

    run_app(scenario)


def test_dragging_inside_the_sidebar_does_not_resize(run_app, ctx: Context):
    async def scenario(app, pilot):
        x, y = border(app)
        await drag(pilot, (x - 5, y), (x + 10, y))
        assert width(app) == 28

    run_app(scenario)
    assert load_config(ctx.config.home).tui.sidebar_width is None


def test_border_shows_that_it_can_be_dragged(run_app):
    async def scenario(app, pilot):
        sidebar = app.query_one(Sidebar)
        x, y = border(app)
        await pilot.hover(offset=(x, y))
        assert sidebar.has_class("-resize-right") and sidebar.styles.pointer == "ew-resize"
        await pilot.hover(offset=(x - 5, y))
        assert not sidebar.has_class("-resize-right") and sidebar.styles.pointer == "default"
        await pilot.hover(offset=(x, y))
        await pilot.hover(offset=(x + 10, y))
        assert not sidebar.has_class("-resize-right")

    run_app(scenario)


def test_keys_resize_the_sidebar(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("right_square_bracket", "right_square_bracket", "left_square_bracket")
        await pilot.pause()
        assert width(app) == 30
        for _ in range(20):
            await pilot.press("left_square_bracket")
        await pilot.pause()
        assert width(app) == 16

    run_app(scenario)
    assert load_config(ctx.config.home).tui.sidebar_width == 16


def test_saved_width_leaves_room_for_the_lists_on_a_narrow_screen(run_app, ctx: Context):
    ctx.config.tui.sidebar_width = 60

    async def scenario(app, pilot):
        assert width(app) == 40
        await pilot.resize_terminal(160, 40)
        await pilot.pause()
        assert width(app) == 60

    run_app(scenario, size=(80, 40))
    assert ctx.config.tui.sidebar_width == 60


@pytest.mark.parametrize("global_view", [False, True])
@pytest.mark.parametrize(
    ("position", "panel", "edge", "move", "setting"),
    [
        ("right", "detail", "left", (-10, 0), "detail_width"),
        ("right", "files", "left", (-10, 0), "detail_width"),
        ("right", "files", "top", (0, -5), "files_height"),
        ("right", "detail", "bottom", (0, -5), "files_height"),
        ("bottom", "detail", "top", (0, 6), "detail_height"),
        ("bottom", "files", "top", (0, 6), "detail_height"),
        ("bottom", "files", "left", (-10, 0), "files_width"),
        ("bottom", "detail", "right", (-10, 0), "files_width"),
    ],
)
def test_details_and_files_borders_resize(run_app, ctx: Context, global_view, position, panel, edge, move, setting):
    ctx.config.tui.detail = ctx.config.tui.idea_detail = position
    ids = (
        {"detail": "#idea-detail", "files": "#idea-files"}
        if global_view
        else {"detail": "#detail", "files": "#detail-files"}
    )
    box = "#idea-detail-box" if global_view else "#detail-box"
    resized = box if setting.startswith("detail") else ids["files"]
    sizes = []

    def size(app) -> int:
        return getattr(app.query_one(resized).region, setting.rpartition("_")[2])

    async def scenario(app, pilot):
        focused = app.focused
        region = app.query_one(ids[panel]).region
        x = {"left": region.x, "right": region.right - 1}.get(edge, region.x + 12)
        y = {"top": region.y, "bottom": region.bottom - 1}.get(edge, region.y + 3)
        before = size(app)
        await drag(pilot, (x, y), (x + move[0], y + move[1]))
        assert size(app) == before - sum(move)
        assert app.focused is focused
        assert not app.screen.get_selected_text()
        sizes.append(size(app))

    run_app(scenario, global_view=global_view)
    assert getattr(load_config(ctx.config.home).tui, setting) == sizes[0]

    async def check(app, pilot):
        assert size(app) == sizes[0]

    run_app(check, global_view=global_view)


def test_sizes_belong_to_their_layout(run_app, ctx: Context):
    ctx.config.tui.detail_width = 70
    ctx.config.tui.files_height = 5

    async def scenario(app, pilot):
        box, files = app.query_one("#detail-box"), app.query_one("#detail-files")
        assert (box.region.width, files.region.height) == (70, 5)
        await pilot.press("L")
        await pilot.pause()
        assert box.region.width == app.query_one("#views").region.width
        assert files.region.height == box.region.height > 20
        await pilot.press("L")
        await pilot.pause()
        assert (box.region.width, files.region.height) == (70, 5)

    run_app(scenario)


def test_layout_button_on_the_draggable_border_still_works(run_app, ctx: Context):
    ctx.config.tui.detail = "bottom"

    async def scenario(app, pilot):
        region = app.query_one("#detail").region
        await pilot.hover(offset=(region.x + 20, region.y))
        assert "━" in app.query_one("#detail").border_title
        await pilot.click(offset=(region.right - 4, region.y))
        await pilot.pause()
        assert ctx.config.tui.detail == "right"

    run_app(scenario)
