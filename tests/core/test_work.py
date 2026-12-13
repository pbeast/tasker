import shutil
from pathlib import Path

import pytest

from tasker.core import items, projects
from tasker.core.config import load_config
from tasker.core.errors import UsageError
from tasker.core.session_name import session_name
from tasker.core.work import (
    choose_harness,
    harness_choices,
    prepare_work,
    remember_harness,
    work_folder,
    work_prompt,
)


@pytest.fixture
def agents(tmp_path: Path, ctx):
    """Install fake agent commands on the context's PATH; returns a function taking their names."""
    bin_dir = tmp_path / "agents"
    bin_dir.mkdir()
    ctx.env = dict(ctx.env) | {"PATH": str(bin_dir)}

    def install(*names: str) -> None:
        for name in names:
            stub = bin_dir / name
            stub.write_text("#!/bin/sh\n")
            stub.chmod(0o755)

    return install


@pytest.fixture
def project(ctx):
    alpha = projects.create_project(ctx, "alpha", "Alpha")
    widget = projects.attach_repository(ctx, alpha, url="https://github.com/acme/widget")
    gadget = projects.attach_repository(ctx, alpha, url="https://github.com/acme/gadget")
    return alpha, widget, gadget


def clone(ctx, clock, tmp_path: Path, repository_id: int, name: str) -> Path:
    path = tmp_path / "clones" / name
    path.mkdir(parents=True)
    projects.record_path(ctx, repository_id, path)
    clock.advance(minutes=1)
    return path.resolve()


def test_task_prompt_discusses_first(ctx):
    task = items.create_item(ctx, "task", "Fix login", project_id=projects.create_project(ctx, "p", "P").id)
    prompt = work_prompt(task)
    for text in (f"tasker show {task.ref}", "tasker context", f"tasker start {task.ref}", "before changing any code"):
        assert text in prompt


def test_idea_prompt_offers_conversion(ctx):
    idea = items.create_item(ctx, "idea", "Maybe a plugin")
    prompt = work_prompt(idea)
    for text in (f"tasker show {idea.ref}", "tasker to-task", "tasker project new --from-idea", "tasker cancel"):
        assert text in prompt
    assert "tasker start" not in prompt


def test_folder_prefers_item_repository(ctx, clock, tmp_path, project):
    alpha, widget, gadget = project
    own = clone(ctx, clock, tmp_path, widget.id, "widget")
    clone(ctx, clock, tmp_path, gadget.id, "gadget")
    task = items.create_item(ctx, "task", "Fix", project_id=alpha.id, repository_id=widget.id)
    assert work_folder(ctx, task) == own


def test_folder_skips_missing_clones(ctx, clock, tmp_path, project):
    alpha, widget, gadget = project
    own = clone(ctx, clock, tmp_path, widget.id, "widget")
    other = clone(ctx, clock, tmp_path, gadget.id, "gadget")
    shutil.rmtree(own)
    task = items.create_item(ctx, "task", "Fix", project_id=alpha.id, repository_id=widget.id)
    assert work_folder(ctx, task) == other


def test_folder_uses_most_recent_project_clone(ctx, clock, tmp_path, project):
    alpha, widget, gadget = project
    clone(ctx, clock, tmp_path, widget.id, "widget")
    newer = clone(ctx, clock, tmp_path, gadget.id, "gadget")
    task = items.create_item(ctx, "task", "Fix", project_id=alpha.id)
    assert work_folder(ctx, task) == newer


def test_folder_falls_back_to_workspace(ctx, tmp_path, project):
    alpha, _, _ = project
    workspace = tmp_path / "ws"
    workspace.mkdir()
    with ctx.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (path, project_id, created_at) VALUES (?, ?, ?)",
            (str(workspace), alpha.id, ctx.now()),
        )
    task = items.create_item(ctx, "task", "Fix", project_id=alpha.id)
    assert work_folder(ctx, task) == workspace


def test_global_idea_uses_cwd(ctx):
    idea = items.create_item(ctx, "idea", "Somewhere")
    assert work_folder(ctx, idea) == ctx.cwd


def test_no_folder_is_usage_error(ctx, project):
    alpha, _, _ = project
    task = items.create_item(ctx, "task", "Fix", project_id=alpha.id)
    with pytest.raises(UsageError) as error:
        work_folder(ctx, task)
    assert "tasker project attach" in error.value.hint


def test_choose_harness_order(ctx, agents):
    agents("claude", "codex")
    with pytest.raises(UsageError) as error:
        choose_harness(ctx, None)
    assert "codex" in error.value.message and "claude" in error.value.message
    ctx.config.work.last_harness = "codex"
    assert choose_harness(ctx, None).name == "codex"
    ctx.config.work.harness = "claude"
    assert choose_harness(ctx, None).name == "claude"
    assert choose_harness(ctx, "codex").name == "codex"


def test_only_installed_harness_is_chosen(ctx, agents):
    agents("opencode")
    assert choose_harness(ctx, None).name == "opencode"


def test_configured_harness_not_installed(ctx, agents):
    agents("claude")
    ctx.config.work.harness = "codex"
    with pytest.raises(UsageError) as error:
        choose_harness(ctx, None)
    assert "claude" in error.value.message


def test_no_harness_installed(ctx, agents):
    with pytest.raises(UsageError):
        choose_harness(ctx, None)


def test_done_item_refused(ctx, agents):
    agents("claude")
    task = items.create_item(ctx, "task", "Old", project_id=projects.create_project(ctx, "p", "P").id)
    items.done(ctx, task.id, "finished")
    with pytest.raises(UsageError) as error:
        prepare_work(ctx, task.ref)
    assert f"tasker reopen {task.ref}" in error.value.hint


def test_prepare_work(ctx, agents):
    agents("claude")
    idea = items.create_item(ctx, "idea", "Think")
    launch = prepare_work(ctx, idea.ref)
    assert launch.harness.name == "claude"
    assert launch.argv == ["claude", work_prompt(idea)]
    assert launch.folder == ctx.cwd
    assert launch.name == session_name(idea, None, ctx.config.session)


def test_harness_choices_preselects_last(ctx, agents):
    agents("claude", "codex")
    ctx.config.work.last_harness = "claude"
    installed, selected = harness_choices(ctx)
    assert [harness.name for harness in installed] == ["codex", "claude"]
    assert selected == "claude"
    ctx.config.work.last_harness = "opencode"
    assert harness_choices(ctx)[1] == "codex"


def test_remember_harness_saves_config(ctx):
    remember_harness(ctx, "codex")
    assert load_config(ctx.config.home).work.last_harness == "codex"
