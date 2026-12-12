import json
from pathlib import Path

import pytest

from tasker.integrations.blocks import BEGIN, END
from tasker.integrations.install import INSTRUCTIONS_BLOCK, topics


@pytest.fixture(autouse=True)
def empty_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "bin"
    path.mkdir()
    monkeypatch.setenv("PATH", str(path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)


def test_install_detected_before_init(cli, isolated_env):
    (isolated_env / ".claude").mkdir()
    result = cli("install")
    assert result.exit_code == 0, result.stderr
    assert "Claude Code: skill created (~/.claude/skills/tasker)" in result.stdout
    assert "instructions created" in result.stdout
    assert "Next:" in result.stdout
    assert (isolated_env / ".claude/skills/tasker/SKILL.md").is_file()
    assert not (isolated_env / ".tasker").exists()


def test_install_json(cli, isolated_env):
    result = cli("install", "codex", "--link", "--no-instructions", "--json")
    assert result.exit_code == 0
    report = result.json()["harnesses"][0]
    assert report["name"] == "codex"
    assert report["skill_action"] == "created"
    assert report["instructions_action"] == "skipped"
    assert report["warnings"] == ["Codex was not detected; installing anyway."]
    assert (isolated_env / ".agents/skills/tasker").is_symlink()


def test_install_nothing_detected(cli):
    result = cli("install", "--json")
    assert result.exit_code == 2
    assert result.json()["error"]["code"] == "usage"


def test_install_unknown_harness(cli):
    result = cli("install", "cursor")
    assert result.exit_code == 2
    assert "cursor" in result.stderr
    assert "codex, claude, copilot, opencode" in result.stderr


def test_install_existing_file_without_yes_skips_instructions(cli, isolated_env):
    claude_md = isolated_env / ".claude/CLAUDE.md"
    claude_md.parent.mkdir()
    claude_md.write_text("# Mine")
    result = cli("install", "claude")
    assert result.exit_code == 0
    assert "instructions skipped" in result.stdout
    assert "--yes" in result.stdout
    assert claude_md.read_text() == "# Mine"
    assert (isolated_env / ".claude/skills/tasker/SKILL.md").is_file()

    result = cli("install", "claude", "--yes")
    assert result.exit_code == 0
    assert claude_md.read_text() == f"# Mine\n\n{BEGIN}\n{INSTRUCTIONS_BLOCK}\n{END}\n"


def test_install_foreign_folder_exit_code(cli, isolated_env):
    (isolated_env / ".claude").mkdir()
    (isolated_env / ".copilot").mkdir()
    (isolated_env / ".claude/skills/tasker").mkdir(parents=True)
    result = cli("install", "--json")
    assert result.exit_code == 2
    reports = {report["name"]: report for report in result.json()["harnesses"]}
    assert reports["claude"]["skill_action"] == "error"
    assert reports["copilot"]["skill_action"] == "created"


def test_uninstall(cli, isolated_env):
    (isolated_env / ".claude").mkdir()
    cli("install")
    result = cli("uninstall")
    assert result.exit_code == 0
    assert "Claude Code: skill removed" in result.stdout
    assert not (isolated_env / ".claude/CLAUDE.md").exists()
    assert not (isolated_env / ".claude/skills/tasker").exists()
    again = cli("uninstall")
    assert again.exit_code == 0
    assert "not installed" in again.stdout


def test_instructions_overview_lists_topics(cli):
    result = cli("instructions")
    assert result.exit_code == 0
    for topic in topics()[1:]:
        assert f"`{topic}`" in result.stdout


def test_instructions_each_topic(cli):
    for topic in topics():
        result = cli("instructions", topic, "--json")
        assert result.exit_code == 0
        data = result.json()
        assert data["topic"] == topic
        assert data["text"].startswith("# ")
        assert data["topics"] == topics()


def test_instructions_unknown_topic(cli):
    result = cli("instructions", "nope")
    assert result.exit_code == 3
    assert "overview" in result.stderr


def claude_settings(home: Path) -> Path:
    return home / ".claude" / "settings.json"


def test_cli_install_without_yes_skips_hooks(cli, isolated_env):
    (isolated_env / ".claude").mkdir()
    result = cli("install", "claude", "--json")
    report = result.json()["harnesses"][0]
    assert report["hooks_action"] == "skipped"
    assert any("hooks" in warning and "--yes" in warning for warning in report["warnings"])
    assert not claude_settings(isolated_env).exists()


def test_cli_install_declined_hooks(cli, isolated_env, monkeypatch):
    answers = []

    def no(question, yes=False):
        answers.append(question)
        return "hooks" not in question and "terminal title" not in question

    monkeypatch.setattr("tasker.cli.commands.integrations.confirm", no)
    result = cli("install", "claude")
    assert "Claude Code: hooks skipped" in result.stdout
    assert any("hooks" in question for question in answers)
    assert not claude_settings(isolated_env).exists()


def test_cli_install_yes_adds_hooks_and_env(cli, isolated_env):
    result = cli("install", "claude", "--yes")
    assert result.exit_code == 0, result.stderr
    assert "Claude Code: hooks created (~/.claude/settings.json), terminal title setting added" in result.stdout
    data = json.loads(claude_settings(isolated_env).read_text())
    assert data["env"] == {"CLAUDE_CODE_DISABLE_TERMINAL_TITLE": "1"}
    assert "UserPromptSubmit" in data["hooks"]
    again = cli("install", "claude", "--yes", "--json").json()["harnesses"][0]
    assert again["hooks_action"] == "unchanged"


def test_cli_install_no_hooks_flag(cli, isolated_env):
    result = cli("install", "claude", "--yes", "--no-hooks", "--json")
    assert result.json()["harnesses"][0]["hooks_action"] == "skipped"
    assert not claude_settings(isolated_env).exists()


def test_cli_install_other_harness_has_no_hooks(cli):
    report = cli("install", "codex", "--yes", "--json").json()["harnesses"][0]
    assert report["hooks_action"] is None


def test_cli_install_malformed_settings_reports_error(cli, isolated_env):
    claude_settings(isolated_env).parent.mkdir()
    claude_settings(isolated_env).write_text("{broken")
    result = cli("install", "claude", "--yes", "--json")
    assert result.exit_code == 2
    report = result.json()["harnesses"][0]
    assert report["hooks_action"] == "error"
    assert claude_settings(isolated_env).read_text() == "{broken"


def test_cli_uninstall_removes_hooks_and_env(cli, isolated_env):
    cli("install", "claude", "--yes")
    report = cli("uninstall", "claude", "--json").json()["harnesses"][0]
    assert report["hooks_action"] == "removed"
    assert json.loads(claude_settings(isolated_env).read_text()) == {}


def add_fake_tasker(bin_dir: Path, exit_code: int) -> None:
    script = bin_dir / "tasker"
    script.write_text(f"#!/bin/sh\ncat >/dev/null\nexit {exit_code}\n")
    script.chmod(0o755)


def test_cli_install_warns_when_tasker_on_path_is_too_old(cli, tmp_path):
    add_fake_tasker(tmp_path / "bin", 2)
    report = cli("install", "claude", "--yes", "--json").json()["harnesses"][0]
    assert report["hooks_action"] == "created"
    assert any("does not support" in warning for warning in report["warnings"])


def test_cli_install_warns_when_tasker_is_not_on_path(cli):
    report = cli("install", "claude", "--yes", "--json").json()["harnesses"][0]
    assert any("not on PATH" in warning for warning in report["warnings"])


def test_cli_install_no_warning_when_tasker_supports_hooks(cli, tmp_path):
    add_fake_tasker(tmp_path / "bin", 0)
    report = cli("install", "claude", "--yes", "--json").json()["harnesses"][0]
    assert not [w for w in report["warnings"] if "PATH" in w or "does not support" in w]
