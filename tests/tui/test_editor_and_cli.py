import subprocess
import sys
from pathlib import Path

import pytest
from textual.widgets import Button, Static, TextArea

from tasker.core import items, memories, plans
from tasker.core.context import Context
from tasker.tui.screens.form import FormScreen
from tasker.tui.widgets.files_table import FilesTable


def test_edit_body_in_editor(run_app, ctx: Context, editor: Path, without_terminal):
    async def scenario(app, pilot):
        without_terminal(app)
        await pilot.press("E")
        await pilot.pause()
        assert items.get_item(ctx, 1).body == "Edited by the editor\n"
        assert "Edited by the editor" in app.query_one("#detail").source
        assert not Path(editor.read_text().strip()).exists()

    run_app(scenario)


def test_form_opens_body_in_editor(run_app, ctx: Context, editor: Path, without_terminal, settle):
    async def scenario(app, pilot):
        without_terminal(app)
        await pilot.press("e")
        app.screen.query_one("#editor-body", Button).press()
        await pilot.pause()
        assert app.screen.query_one("#field-body", TextArea).text == "Edited by the editor\n"
        assert items.get_item(ctx, 1).body == ""
        app.screen.action_submit()
        await settle(pilot)
        assert items.get_item(ctx, 1).body == "Edited by the editor\n"

    run_app(scenario)


def test_form_editor_failure_keeps_the_text(run_app, ctx: Context, monkeypatch: pytest.MonkeyPatch, without_terminal):
    monkeypatch.setitem(ctx.env, "EDITOR", "false")

    async def scenario(app, pilot):
        without_terminal(app)
        await pilot.press("e")
        app.screen.query_one("#field-body", TextArea).text = "draft"
        app.screen.query_one("#editor-body", Button).press()
        await pilot.pause()
        assert isinstance(app.screen, FormScreen)
        assert app.screen.query_one("#field-body", TextArea).text == "draft"
        assert "The editor exited with code 1" in str(app.screen.query_one("#form-error", Static).render())

    run_app(scenario)


def test_edit_memory_body_in_editor(run_app, ctx: Context, seeded, editor: Path, without_terminal, settle):
    memories.add_memory(ctx, seeded["alpha"], "Deploys", body="Old\n")

    async def scenario(app, pilot):
        without_terminal(app)
        await pilot.press("5")
        await settle(pilot)
        await pilot.press("E")
        await settle(pilot)
        assert memories.get_memory(ctx, "M-1").body == "Old\nEdited by the editor\n"
        assert "Edited by the editor" in app.query_one("#detail").source

    run_app(scenario)


def test_open_plan_in_editor(run_app, ctx: Context, seeded, editor: Path, without_terminal):
    path = Path(plans.new_plan(ctx, seeded["idea"], "Notes")["path"])

    async def scenario(app, pilot):
        without_terminal(app)
        app.query_one("#idea-files", FilesTable).focus()
        await pilot.press("E")
        await pilot.pause()
        assert path.read_text().endswith("Edited by the editor\n")

    run_app(scenario, global_view=True)


def test_failing_editor_keeps_the_body(run_app, ctx: Context, monkeypatch: pytest.MonkeyPatch, without_terminal):
    monkeypatch.setitem(ctx.env, "EDITOR", "false")

    async def scenario(app, pilot):
        without_terminal(app)
        await pilot.press("E")
        await pilot.pause()
        assert items.get_item(ctx, 1).body == ""
        assert app.messages[-1].startswith("The editor exited with code 1")

    run_app(scenario)


def test_editor_needs_a_terminal(run_app, ctx: Context):
    async def scenario(app, pilot):
        await pilot.press("E")
        await pilot.pause()
        assert app.messages[-1] == "The editor cannot be opened from this terminal."

    run_app(scenario)


def test_cli_import_does_not_load_textual():
    code = "import sys, tasker.cli.app; print('textual' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"


def test_tui_help(cli):
    result = cli("tui", "--help")
    assert result.exit_code == 0
    assert "Open the terminal UI." in result.stdout


def test_tui_needs_initialization(cli):
    result = cli("tui")
    assert result.exit_code == 2
    assert "not initialized" in result.stderr


def test_tui_opens_global_ideas_when_no_project_resolves(cli, initialized, monkeypatch: pytest.MonkeyPatch):
    seen = []
    monkeypatch.setattr("tasker.tui.app.TaskerApp.run", lambda app: seen.append((app.view, app.no_project_for)))
    assert cli("tui").exit_code == 0
    assert cli("project", "new", "alpha").exit_code == 0
    assert cli("tui", "-p", "alpha").exit_code == 0
    assert seen == [(("global", None), Path.cwd().resolve()), (("project", "alpha"), None)]
