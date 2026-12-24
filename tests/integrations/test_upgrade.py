import subprocess
import sys
from pathlib import Path

import pytest

import tasker
from tasker.core import files, updates
from tasker.integrations import upgrade
from tasker.integrations.harnesses import get_harness
from tasker.integrations.install import managed_version


@pytest.fixture
def uv_upgrade(monkeypatch: pytest.MonkeyPatch, cli, add_command):
    """Fakes `uv tool upgrade tasker` (to `state["version"]`) and runs the upgraded tasker in-process."""
    add_command("uv")
    monkeypatch.setattr(tasker, "__version__", "0.2.0")
    state = {"version": "0.3.0", "uv_code": 0, "calls": []}

    def run(args: list[str], timeout: int) -> subprocess.CompletedProcess:
        state["calls"].append(args)
        if args[1:] == ["tool", "upgrade", "tasker"]:
            if state["uv_code"]:
                return subprocess.CompletedProcess(args, state["uv_code"], "", "error: tasker is not installed\n")
            monkeypatch.setattr(tasker, "__version__", state["version"])
            return subprocess.CompletedProcess(args, 0, "", "")
        assert args[:3] == [sys.executable, "-m", "tasker"]
        if args[3:] == ["--version"]:
            return subprocess.CompletedProcess(args, 0, f"tasker {tasker.__version__}\n", "")
        result = cli(*args[3:])
        return subprocess.CompletedProcess(args, result.exit_code, result.stdout, result.stderr)

    monkeypatch.setattr(upgrade, "_run", run)
    return state


def test_upgrade_refreshes_installed_integrations_keeping_their_mode(cli, isolated_env: Path, uv_upgrade):
    assert cli("install", "claude", "--yes").exit_code == 0
    assert cli("install", "codex", "--link", "--no-instructions").exit_code == 0
    claude_skill = isolated_env / ".claude/skills/tasker"
    assert managed_version(claude_skill / "SKILL.md") == "0.2.0"

    result = cli("upgrade", "--json")

    assert result.exit_code == 0, result.stderr
    data = result.json()
    assert (data["previous"], data["version"], data["upgraded"]) == ("0.2.0", "0.3.0", True)
    reports = {report["name"]: report for report in data["harnesses"]}
    assert set(reports) == {"claude", "codex"}
    assert reports["claude"]["skill_action"] == "updated"
    assert reports["claude"]["instructions_action"] == "unchanged"
    assert reports["claude"]["hooks_action"] == "unchanged"
    assert reports["codex"]["skill_action"] == "unchanged"
    assert reports["codex"]["instructions_action"] == "skipped"
    assert managed_version(claude_skill / "SKILL.md") == "0.3.0"
    assert get_harness("codex").skill_dir().is_symlink()
    assert not get_harness("codex").instructions_file().exists()
    assert not get_harness("copilot").skill_dir().exists()
    assert uv_upgrade["calls"][0][1:] == ["tool", "upgrade", "tasker"]


def test_upgrade_text_output(cli, uv_upgrade):
    assert cli("install", "claude", "--no-instructions", "--no-hooks").exit_code == 0
    result = cli("upgrade")
    assert result.exit_code == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0] == "Upgraded tasker 0.2.0 -> 0.3.0."
    assert lines[1].startswith("Claude Code: skill updated")
    assert lines[-1] == "Next: start a new agent session so that it loads the updated tasker skill."


def test_upgrade_prints_no_update_notice(cli, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("TASKER_NO_UPDATE_CHECK")
    monkeypatch.setattr(tasker, "__version__", "0.2.0")  # the running process stays the old version
    monkeypatch.setattr(updates, "fetch_latest_release", lambda: "0.3.0")
    monkeypatch.setattr(upgrade, "upgrade", lambda: upgrade.UpgradeResult("0.2.0", "0.3.0", []))
    result = cli("upgrade")
    assert result.exit_code == 0, result.stderr
    assert result.stdout.startswith("Upgraded tasker 0.2.0 -> 0.3.0.")
    assert "notice:" not in result.stderr


def test_upgrade_when_already_latest(cli, uv_upgrade):
    uv_upgrade["version"] = "0.2.0"
    assert cli("install", "claude", "--no-instructions", "--no-hooks").exit_code == 0
    result = cli("upgrade")
    assert result.exit_code == 0, result.stderr
    assert result.stdout.splitlines()[0] == "tasker 0.2.0 is already the latest version."
    assert "Next:" not in result.stdout


def test_upgrade_without_integrations(cli, isolated_env: Path, uv_upgrade):
    (isolated_env / ".claude").mkdir()
    result = cli("upgrade")
    assert result.exit_code == 0, result.stderr
    assert "No agent integrations to refresh; run `tasker install` to add them." in result.stdout
    assert not get_harness("claude").skill_dir().exists()


def test_upgrade_failure_refreshes_nothing(cli, uv_upgrade):
    assert cli("install", "claude", "--no-instructions", "--no-hooks").exit_code == 0
    uv_upgrade["uv_code"] = 2
    result = cli("upgrade", "--json")
    assert result.exit_code == 6
    assert result.json()["error"]["message"] == "uv tool upgrade tasker failed: error: tasker is not installed"
    assert len(uv_upgrade["calls"]) == 1


def test_upgrade_without_uv(cli):
    result = cli("upgrade")
    assert result.exit_code == 2
    assert "uv is not on PATH." in result.stderr


def test_refresh_commands_only_keep_what_is_installed(cli, uv_upgrade):
    assert cli("install", "claude", "--yes").exit_code == 0
    assert cli("install", "codex", "--link", "--no-instructions").exit_code == 0
    assert cli("install", "copilot", "--no-instructions").exit_code == 0
    assert upgrade.refresh_commands() == [
        ["install", "codex", "--link", "--no-instructions", "--no-hooks", "--json"],
        ["install", "claude", "--json"],
        ["install", "copilot", "--no-instructions", "--no-hooks", "--json"],
    ]


def test_upgrade_migrates_the_data_folder(cli, initialized: Path, uv_upgrade):
    assert cli("project", "new", "alpha").exit_code == 0
    (initialized / "projects" / "alpha" / "plans" / "stray.md").write_text("x")
    marker = files.marker_path(initialized)
    marker.write_text(marker.read_text().replace(f"format = {files.FORMAT_VERSION}", "format = 1"))
    result = cli("upgrade")
    assert result.exit_code == 0, result.stderr
    assert "Data folder upgraded:\n  Moved 1 plan(s) into item folders" in result.stdout
    assert ["doctor", "--migrate", "--json"] in [call[3:] for call in uv_upgrade["calls"]]
    assert f"format = {files.FORMAT_VERSION}" in marker.read_text()
    assert cli("upgrade", "--json").json()["migration"] == []


def test_upgrade_reports_a_failed_migration(cli, uv_upgrade, monkeypatch: pytest.MonkeyPatch):
    def fail() -> list[str]:
        raise upgrade.ExternalError("Could not upgrade the data folder: boom")

    monkeypatch.setattr(upgrade, "migrate_data", fail)
    result = cli("upgrade", "--json")
    assert result.exit_code == 6
    assert result.json()["migration_error"].startswith("Could not upgrade the data folder: boom")
