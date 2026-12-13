import subprocess
from pathlib import Path

import pytest
from textual.widgets import OptionList

from tasker.core import items, projects
from tasker.core.context import Context
from tasker.tui.screens.choice import ChoiceScreen
from tasker.tui.widgets.item_table import ItemTable


@pytest.fixture
def work_env(tmp_path: Path, ctx: Context, seeded) -> dict:
    """Fake `claude`, `codex` and a logging `rex` on the context's PATH, and a clone of alpha's repository."""
    bin_dir = tmp_path / "work-bin"
    bin_dir.mkdir()
    log = tmp_path / "rex.log"
    for name, script in (
        ("claude", ""),
        ("codex", ""),
        ("rex", f'for a in "$@"; do printf "%s\\n" "$a" >> "{log}"; done\n'),
    ):
        path = bin_dir / name
        path.write_text("#!/bin/sh\n" + script)
        path.chmod(0o755)
    clone = tmp_path / "widget"
    clone.mkdir()
    projects.record_path(ctx, 1, clone)
    ctx.env = dict(ctx.env) | {"PATH": str(bin_dir), "REX_BLOCK": "block:test"}
    ctx.config.work.last_harness = "claude"
    return {"log": log, "clone": clone.resolve()}


def rex_calls(log: Path) -> list[str]:
    return log.read_text().splitlines() if log.exists() else []


async def open_on_crash(app, pilot, key: str = "enter") -> None:
    table = app.query_one("#table-current", ItemTable)
    table.select_key(f"T-{1}")
    table.focus()
    await pilot.pause()
    await pilot.press(key)
    await pilot.pause()


def test_enter_asks_then_opens_tab(run_app, work_env):
    async def scenario(app, pilot):
        await open_on_crash(app, pilot)
        screen = app.screen
        assert isinstance(screen, ChoiceScreen)
        assert str(work_env["clone"]).replace(str(Path.home()), "~") in screen.note
        assert "a new Rex tab" in screen.note
        options = screen.query_one(OptionList)
        assert [key for key, _ in screen.options][options.highlighted] == "claude"
        await pilot.press("enter")
        await pilot.pause()
        assert rex_calls(work_env["log"])[:2] == ["window", "new"]
        assert not isinstance(app.screen, ChoiceScreen)

    run_app(scenario)


def test_w_does_the_same(run_app, work_env):
    async def scenario(app, pilot):
        await open_on_crash(app, pilot, "w")
        assert isinstance(app.screen, ChoiceScreen)

    run_app(scenario)


def test_escape_cancels(run_app, work_env):
    async def scenario(app, pilot):
        await open_on_crash(app, pilot)
        await pilot.press("escape")
        await pilot.pause()
        assert rex_calls(work_env["log"]) == []

    run_app(scenario)


def test_other_harness_is_remembered(run_app, ctx, work_env):
    async def scenario(app, pilot):
        await open_on_crash(app, pilot)
        options = app.screen.query_one(OptionList)
        options.highlighted = [key for key, _ in app.screen.options].index("codex")
        await pilot.press("enter")
        await pilot.pause()
        assert "codex" in rex_calls(work_env["log"])
        assert ctx.config.work.last_harness == "codex"

    run_app(scenario)


def test_done_item_shows_message(run_app, ctx, work_env, seeded):
    items.done(ctx, seeded["docs"], "written")

    async def scenario(app, pilot):
        await pilot.press("4")
        await pilot.pause()
        table = app.query_one("#table-done", ItemTable)
        table.select_key(f"T-{seeded['docs']}")
        table.focus()
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert not isinstance(app.screen, ChoiceScreen)
        assert any("reopen" in message for message in app.messages)

    run_app(scenario)


def test_here_runs_in_suspended_app(run_app, ctx, work_env, without_terminal, monkeypatch):
    ctx.env = {key: value for key, value in ctx.env.items() if key != "REX_BLOCK"}
    runs = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kwargs: runs.append((argv, kwargs)))

    async def scenario(app, pilot):
        without_terminal(app)
        await open_on_crash(app, pilot)
        assert "this terminal" in app.screen.note
        await pilot.press("enter")
        await pilot.pause()

    run_app(scenario)
    [(argv, kwargs)] = runs
    assert argv[0] == "claude"
    assert kwargs["cwd"] == work_env["clone"]
