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
