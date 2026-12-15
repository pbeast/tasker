from pathlib import Path

import pytest

from tasker.core import attachments
from tasker.core.context import Context
from tasker.tui import attachment_actions
from tasker.tui.screens.choice import ConfirmScreen
from tasker.tui.screens.document import DocumentScreen
from tasker.tui.screens.form import FormScreen
from tasker.tui.widgets.attachments_table import EMPTY_HINT, KEYS_HINT, AttachmentsTable


@pytest.fixture
def mockup(tmp_path: Path) -> Path:
    path = tmp_path / "mockup.png"
    path.write_bytes(b"0123456789")
    return path


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    paths: list[Path] = []
    monkeypatch.setattr(attachment_actions, "open_with_system", paths.append)
    return paths


def files(app) -> AttachmentsTable:
    return app.files_table()


def test_files_panel_follows_the_selected_item(run_app, ctx: Context, seeded, mockup):
    attachments.add_attachment(ctx, seeded["crash"], str(mockup))

    async def scenario(app, pilot):
        table = files(app)
        assert table.display and table.item_ref == "T-1"
        assert table.border_title == "Attachments of T-1"
        assert table.keys() == ["mockup.png"] and table.border_subtitle == KEYS_HINT
        await pilot.press("2")
        await pilot.pause()
        assert table.item_ref == "T-2" and table.keys() == [] and table.border_subtitle == EMPTY_HINT
        await pilot.press("6")
        await pilot.pause()
        assert not table.display
        await pilot.press("5")
        await pilot.pause()
        assert not app.query_one("#detail-box").display

    run_app(scenario)


def test_global_ideas_have_a_files_panel(run_app, ctx: Context, seeded, mockup):
    attachments.add_attachment(ctx, seeded["idea"], str(mockup))

    async def scenario(app, pilot):
        table = app.query_one("#idea-files", AttachmentsTable)
        assert table is files(app)
        assert table.display and table.keys() == ["mockup.png"]

    run_app(scenario, global_view=True)


def test_attach_a_file(run_app, ctx: Context, seeded, mockup, submit_form):
    async def scenario(app, pilot):
        await pilot.press("A")
        await pilot.pause()
        assert isinstance(app.screen, FormScreen)
        await submit_form(pilot, file=str(mockup), name="screen.png")
        assert not isinstance(app.screen, FormScreen)
        assert files(app).keys() == ["screen.png"]
        assert "Attached screen.png to T-1." in app.messages
        await pilot.press("A")
        await pilot.pause()
        await submit_form(pilot, file=str(mockup), name="screen.png")
        assert not isinstance(app.screen, FormScreen)
        assert "Attached screen-1.png to T-1." in app.messages

    run_app(scenario)
    names = [entry["name"] for entry in attachments.list_attachments(ctx, seeded["crash"])]
    assert names == ["screen-1.png", "screen.png"]


def test_attach_needs_a_selected_item(run_app):
    async def scenario(app, pilot):
        await pilot.press("6")
        await pilot.press("A")
        await pilot.pause()
        assert not isinstance(app.screen, FormScreen)
        assert "Select an item to attach a file to." in app.warnings

    run_app(scenario)


def test_open_copy_and_delete(run_app, ctx: Context, seeded, mockup, opened):
    entry = attachments.add_attachment(ctx, seeded["crash"], str(mockup))
    copied: list[str] = []

    async def scenario(app, pilot):
        app.copy_to_clipboard = copied.append
        files(app).focus()
        await pilot.press("enter")
        await pilot.press("c")
        await pilot.press("x")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        await pilot.click("#confirm")
        await pilot.pause()
        assert files(app).keys() == []

    run_app(scenario)
    assert opened == [Path(entry["path"])]
    assert copied == [entry["path"]]
    assert not Path(entry["path"]).exists()


def test_mouse_opens_a_file_on_double_click_only(run_app, ctx: Context, seeded, mockup, opened):
    attachments.add_attachment(ctx, seeded["crash"], str(mockup))
    attachments.add_attachment(ctx, seeded["crash"], str(mockup), name="other.png")

    async def scenario(app, pilot):
        table = files(app)
        await pilot.click(table, offset=(3, 2))
        await pilot.pause(0.6)
        await pilot.click(table, offset=(3, 3))
        await pilot.pause(0.6)
        await pilot.click(table, offset=(3, 3))
        await pilot.pause(0.6)
        assert opened == [] and table.selected_key == "other.png"
        await pilot.click(table, offset=(3, 3), times=2)
        await pilot.pause()
        assert [path.name for path in opened] == ["other.png"]
        table.focus()
        await pilot.press("enter")
        await pilot.pause()
        assert [path.name for path in opened] == ["other.png", "other.png"]

    run_app(scenario)


def test_files_panel_names_its_keys(run_app):
    async def scenario(app, pilot):
        assert files(app).border_subtitle == "A attaches a file"

    run_app(scenario)


def test_markdown_opens_in_the_viewer(run_app, ctx: Context, seeded, tmp_path, opened):
    notes = tmp_path / "notes.md"
    notes.write_text("# Field notes\n\nSeen in the logs.\n")
    entry = attachments.add_attachment(ctx, seeded["crash"], str(notes))

    async def scenario(app, pilot):
        table = files(app)
        table.focus()
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.path == Path(entry["path"])
        await pilot.press("escape")
        await pilot.pause()
        await pilot.click(table, offset=(3, 2), times=2)
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)

    run_app(scenario)
    assert opened == []


def test_delete_can_be_cancelled(run_app, ctx: Context, seeded, mockup):
    entry = attachments.add_attachment(ctx, seeded["crash"], str(mockup))

    async def scenario(app, pilot):
        files(app).focus()
        await pilot.press("x")
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert files(app).keys() == ["mockup.png"]

    run_app(scenario)
    assert Path(entry["path"]).exists()


def test_files_panel_reloads_after_outside_changes(run_app, ctx: Context, seeded, mockup):
    async def scenario(app, pilot):
        assert files(app).keys() == []
        other = Context.create()
        try:
            attachments.add_attachment(other, seeded["crash"], str(mockup))
        finally:
            other.close()
        app.poll_changes()
        await pilot.pause()
        assert files(app).keys() == ["mockup.png"]

    run_app(scenario)
