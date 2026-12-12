import contextlib
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from tasker.core import items, plans
from tasker.core.context import Context
from tasker.tui.widgets.plans_table import PlansTable


@pytest.fixture
def editor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ctx: Context) -> Path:
    script = tmp_path / "editor.sh"
    log = tmp_path / "edited.txt"
    script.write_text(f'#!/bin/sh\necho "$1" >> "{log}"\nprintf "Edited by the editor\\n" >> "$1"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setitem(ctx.env, "EDITOR", str(script))
    return log


def without_terminal(app) -> None:
    app.suspend = contextlib.nullcontext


def test_edit_body_in_editor(run_app, ctx: Context, editor: Path):
    async def scenario(app, pilot):
        without_terminal(app)
        await pilot.press("E")
        await pilot.pause()
        assert items.get_item(ctx, 1).body == "Edited by the editor\n"
        assert "Edited by the editor" in app.query_one("#detail").source
        assert not Path(editor.read_text().strip()).exists()

    run_app(scenario)


def test_edit_context_creates_the_file(run_app, ctx: Context, editor: Path):
    async def scenario(app, pilot):
        without_terminal(app)
        await pilot.press("5", "E")
        await pilot.pause()
        path = ctx.data_root / "projects" / "alpha" / "context.md"
        assert path.read_text() == "# Alpha\n\nEdited by the editor\n"
        assert editor.read_text().strip() == str(path)

    run_app(scenario)


def test_open_plan_in_editor(run_app, ctx: Context, seeded, editor: Path):
    path = plans.new_plan(ctx, seeded["idea"], "Notes")

    async def scenario(app, pilot):
        without_terminal(app)
        app.query_one("#table-idea-plans", PlansTable).focus()
        await pilot.press("enter")
        await pilot.pause()
        assert path.read_text().endswith("Edited by the editor\n")

    run_app(scenario, global_view=True)


def test_failing_editor_keeps_the_body(run_app, ctx: Context, monkeypatch: pytest.MonkeyPatch):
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
