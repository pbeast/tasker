import asyncio
import contextlib
import stat
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path

import pytest
from textual.widgets import Checkbox, Input, Select, Static, TextArea

from tasker.core import items, projects
from tasker.core.context import Context
from tasker.core.errors import ExternalError
from tasker.tui.app import TaskerApp
from tasker.tui.screens.form import FormScreen


class FakeGitHub:
    def __init__(self) -> None:
        self.issues: dict[tuple[str, int], str] = {}
        self.calls: list[tuple] = []
        self.next_number = 100

    def _call(self, name: str, *args) -> None:
        self.calls.append((name, *args))

    def names(self) -> list[str]:
        return [call[0] for call in self.calls]

    def states(self, refs) -> dict:
        refs = list(refs)
        self._call("states", refs)
        return {(kind, repo, n): self.issues[(repo, n)] for kind, repo, n in refs if (repo, n) in self.issues}

    def issue_list(self, repo: str, limit: int = 200) -> list[dict]:
        self._call("issue_list", repo, limit)
        numbers = sorted((n for (r, n), state in self.issues.items() if r == repo and state == "OPEN"), reverse=True)
        return [
            {"number": n, "title": f"Issue {n}", "labels": [], "url": f"https://github.com/{repo}/issues/{n}"}
            for n in numbers[:limit]
        ]

    def issue_create(self, repo: str, title: str, body: str, labels: Iterable[str]) -> dict:
        self._call("issue_create", repo, title, body, list(labels))
        number = self.next_number
        self.next_number += 1
        self.issues[(repo, number)] = "OPEN"
        return {"number": number, "url": f"https://github.com/{repo}/issues/{number}"}

    def issue_close(self, repo: str, number: int, reason: str = "not planned", comment: str | None = None) -> None:
        self._call("issue_close", repo, number, reason, comment)
        self.issues[(repo, number)] = "CLOSED"

    def repo_create(self, full_name: str, private: bool = True) -> str:
        self._call("repo_create", full_name, private)
        return f"https://github.com/{full_name}"

    def repo_clone(self, full_name: str, dest: Path) -> None:
        self._call("repo_clone", full_name, dest)
        subprocess.run(["git", "init", "-q", str(dest)], check=True)
        subprocess.run(
            ["git", "-C", str(dest), "remote", "add", "origin", f"https://github.com/{full_name}.git"], check=True
        )

    def __getattr__(self, name: str):
        def refuse(*args, **kwargs):
            raise ExternalError(f"gh {name} is not faked.")

        return refuse


class RecordingApp(TaskerApp):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.animation_level = "none"  # animations only make pilot presses wait
        self.messages: list[str] = []
        self.warnings: list[str] = []

    def notify(self, message: str, **kwargs) -> None:
        self.messages.append(message)
        if kwargs.get("severity") == "warning":
            self.warnings.append(message)
        super().notify(message, **kwargs)


@pytest.fixture
def fake_gh(ctx: Context) -> FakeGitHub:
    fake = FakeGitHub()
    ctx.github = fake
    return fake


@pytest.fixture
def seeded(ctx: Context) -> dict[str, int]:
    alpha = projects.create_project(ctx, "alpha", "Alpha")
    projects.create_project(ctx, "beta", "Beta")
    projects.attach_repository(ctx, alpha, url="https://github.com/acme/widget")
    crash = items.create_item(ctx, "task", "Crash on start", project_id=alpha.id, group="Server", status="current")
    docs = items.create_item(ctx, "task", "Write docs", project_id=alpha.id, priority="Low")
    idea = items.create_item(ctx, "idea", "Global research", body="Look around")
    return {"alpha": alpha.id, "crash": crash.id, "docs": docs.id, "idea": idea.id}


@pytest.fixture
def run_app(ctx: Context, fake_gh: FakeGitHub, seeded) -> Callable:
    def run(
        scenario,
        project: str | None = "alpha",
        global_view: bool = False,
        size: tuple[int, int] = (160, 50),
        unresolved: Path | None = None,
    ) -> RecordingApp:
        app = RecordingApp(ctx, project=project, unresolved=unresolved)

        async def main() -> None:
            async with app.run_test(size=size) as pilot:
                await pilot.pause()
                if global_view:
                    app.open_view(("global", None))
                    await pilot.pause()
                await scenario(app, pilot)

        asyncio.run(main())
        return app

    return run


async def _settle(pilot) -> None:
    await pilot.pause()
    await pilot.app.workers.wait_for_complete()
    await pilot.pause()


async def _fill_form(pilot, **values) -> None:
    """Set the open form's fields, in order, letting each change take effect (dependent fields)."""
    screen = pilot.app.screen
    assert isinstance(screen, FormScreen), screen
    for name, value in values.items():
        widget = screen.query_one(f"#field-{name}")
        if isinstance(widget, Select):
            widget.value = Select.NULL if value is None else value
        elif isinstance(widget, Checkbox):
            widget.value = bool(value)
        elif isinstance(widget, TextArea):
            widget.text = value
        else:
            assert isinstance(widget, Input)
            widget.value = value
        await pilot.pause()


async def _submit_form(pilot, **values) -> None:
    await _fill_form(pilot, **values)
    pilot.app.screen.action_submit()
    await _settle(pilot)


def _form_error(app) -> str:
    """The message the open form shows under its fields (it stays open after a failed submit)."""
    screen = app.screen
    assert isinstance(screen, FormScreen), screen
    return str(screen.query_one("#form-error", Static).render())


@pytest.fixture
def fill_form() -> Callable:
    return _fill_form


@pytest.fixture
def form_error() -> Callable:
    return _form_error


@pytest.fixture
def settle() -> Callable:
    return _settle


@pytest.fixture
def submit_form() -> Callable:
    return _submit_form


@pytest.fixture
def editor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ctx: Context) -> Path:
    script = tmp_path / "editor.sh"
    log = tmp_path / "edited.txt"
    script.write_text(f'#!/bin/sh\necho "$1" >> "{log}"\nprintf "Edited by the editor\\n" >> "$1"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setitem(ctx.env, "EDITOR", str(script))
    return log


@pytest.fixture
def without_terminal() -> Callable:
    """Run the editor without suspending the app (tests have no terminal)."""

    def apply(app) -> None:
        app.suspend = contextlib.nullcontext

    return apply
