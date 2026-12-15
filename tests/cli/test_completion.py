import os
import subprocess
import sys
from pathlib import Path

import pytest
import typer
from typer._completion_classes import ZshComplete

from tasker.cli.app import app
from tasker.core import files
from tasker.core import items as core
from tasker.core.backup import snapshot
from tasker.core.context import Context
from tasker.core.plans import new_plan as plans_new


def complete(line: str) -> list[tuple[str, str | None]]:
    words = line.split(" ")
    shell = ZshComplete(typer.main.get_command(app), {}, "tasker", "_TASKER_COMPLETE")
    return [(item.value, item.help) for item in shell.get_completions(words[1:-1], words[-1])]


def values(line: str) -> list[str]:
    return [value for value, _ in complete(line)]


@pytest.fixture
def data(ctx: Context, make_project, make_git_repo, monkeypatch) -> dict[str, int]:
    alpha = make_project("alpha", "Alpha")
    beta = make_project("beta", "Beta")
    repo = make_git_repo("widget", {"origin": "git@github.com:acme/widget.git"})
    with ctx.write() as conn:
        conn.execute(
            "INSERT INTO repositories (project_id, canonical_remote, label, created_at) VALUES (?, ?, ?, ?)",
            (alpha, "github.com/acme/widget", "widget", ctx.now()),
        )
    found = {
        "open": core.create_item(ctx, "task", "Open task", project_id=alpha, group="CLI").id,
        "current": core.create_item(ctx, "task", "Current task", project_id=alpha, group="TUI").id,
        "done": core.create_item(ctx, "task", "Done task", project_id=alpha).id,
        "other": core.create_item(ctx, "task", "Other project", project_id=beta, group="Server").id,
        "idea": core.create_item(ctx, "idea", "Global idea").id,
    }
    core.start(ctx, found["current"])
    core.done(ctx, found["done"], summary="Finished")
    monkeypatch.chdir(repo)
    return found


def test_command_names():
    assert values("tasker sh") == ["show"]
    assert "attach" in values("tasker project at")


def test_options():
    assert "--priority" in values("tasker add task X --pri")


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("tasker add task X --type ", ["bug", "feature", "improvement", "chore"]),
        ("tasker add task X --type b", ["bug"]),
        ("tasker edit 1 --priority H", ["High"]),
        ("tasker edit 1 --severity ", ["Critical", "High", "Medium", "Low"]),
        ("tasker add ", ["task", "idea"]),
        ("tasker list ", ["task", "idea"]),
        ("tasker search x --kind i", ["idea"]),
        ("tasker list --status c", ["current", "cancelled"]),
        ("tasker link 1 p", ["pr"]),
        ("tasker work 1 --harness co", ["codex", "copilot"]),
        ("tasker install o", ["opencode"]),
        ("tasker instructions p", ["plans", "projects"]),
        ("tasker completions z", ["zsh"]),
    ],
)
def test_choices(line, expected):
    assert values(line) == expected


def test_items_of_current_project_and_global_ideas(data):
    assert complete("tasker start ") == [
        (f"T-{data['idea']}", "Global idea"),
        (f"T-{data['current']}", "Current task"),
        (f"T-{data['open']}", "Open task"),
    ]


def test_items_match_bare_numbers(data):
    assert values(f"tasker show {data['open']}") == [str(data["open"])]
    assert values(f"tasker edit T-{data['open']}") == [f"T-{data['open']}"]


def test_items_everywhere_outside_a_project(data, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert f"T-{data['other']}" in values("tasker start ")
    assert f"T-{data['done']}" not in values("tasker start ")


def test_item_options(data):
    assert values("tasker plan new X --item ") == values("tasker start ")
    assert values("tasker add task X --from ") == values("tasker start ")


def test_show_offers_closed_items_and_reopen_only_closed(data):
    assert f"T-{data['done']}" in values("tasker show ")
    assert values("tasker reopen ") == [f"T-{data['done']}"]


def test_projects(data):
    assert values("tasker list -p ") == ["alpha", "beta"]
    assert complete("tasker project show b") == [("beta", "Beta")]


def test_groups_of_the_resolved_or_given_project(data):
    assert values("tasker add task X --group ") == ["CLI", "TUI"]
    assert values("tasker list -p beta --group ") == ["Server"]


def test_repositories(data):
    assert values("tasker add task X --repo ") == ["widget"]
    assert values("tasker project detach ") == ["widget"]


def test_plan_files(ctx, data):
    plans = files.project_plans_dir(ctx.data_root, "alpha")
    plans.mkdir(parents=True, exist_ok=True)
    (plans / "2026-12-14-design.md").write_text("# Design\n")
    (plans / ".hidden").write_text("")
    assert values(f"tasker plan link T-{data['open']} ") == ["2026-12-14-design.md"]
    assert values(f"tasker plan path T-{data['open']} ") == []
    plans_new(ctx, data["open"], "Notes")
    assert values(f"tasker plan path T-{data['open']} ") == ["2026-12-11-notes.md"]


def test_snapshots(ctx, data):
    path = snapshot(ctx)
    assert values("tasker restore ") == [path.name]


def test_nothing_when_not_initialized(isolated_env):
    assert values("tasker show ") == []
    assert values("tasker list -p ") == []


def test_nothing_when_the_database_is_broken(ctx, data):
    ctx.close()
    ctx.config.db_path.write_text("not a database")
    assert values("tasker show ") == []


def test_completion_does_not_migrate_an_older_database(ctx, data):
    ctx.conn.execute("PRAGMA user_version = 1")
    assert values("tasker show ") == []
    assert ctx.conn.execute("PRAGMA user_version").fetchone()[0] == 1


@pytest.mark.parametrize(
    ("shell", "marker"),
    [("zsh", "compdef _tasker_completion tasker"), ("bash", "complete "), ("fish", "complete --command tasker")],
)
def test_completions_prints_the_script(cli, shell, marker):
    result = cli("completions", shell)
    assert result.exit_code == 0, result.stderr
    assert marker in result.stdout


def test_zsh_script_loads_compinit_when_needed(cli):
    script = cli("completions", "zsh").stdout
    assert script.index("compinit") < script.index("compdef _tasker_completion")


def test_completions_uses_the_login_shell(cli, monkeypatch):
    monkeypatch.setenv("SHELL", "/bin/zsh")
    assert "compdef" in cli("completions").stdout


def test_completions_unknown_shell(cli, monkeypatch):
    assert cli("completions", "tcsh").exit_code == 2
    monkeypatch.setenv("SHELL", "/bin/tcsh")
    assert cli("completions").exit_code == 2


def run_completion(env: dict[str, str]) -> subprocess.CompletedProcess:
    code = "from tasker.cli.app import main; main()"
    return subprocess.run(
        [sys.executable, "-c", code], env={**os.environ, **env}, capture_output=True, text=True, check=False
    )


def test_zsh_completion_end_to_end(data):
    result = run_completion({"_TASKER_COMPLETE": "complete_zsh", "_TYPER_COMPLETE_ARGS": "tasker start "})
    assert result.returncode == 0, result.stderr
    assert f'"T-{data["open"]}":"Open task"' in result.stdout
    assert result.stderr == ""


def test_bash_completion_end_to_end(data):
    result = run_completion({"_TASKER_COMPLETE": "complete_bash", "COMP_WORDS": "tasker sho", "COMP_CWORD": "1"})
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["show"]


def test_completion_shows_no_update_notice(data, monkeypatch, tmp_path: Path):
    monkeypatch.delenv("TASKER_NO_UPDATE_CHECK")
    result = run_completion({"_TASKER_COMPLETE": "complete_zsh", "_TYPER_COMPLETE_ARGS": "tasker sh"})
    assert result.stderr == ""
