import pytest

from tasker.integrations.harnesses import HARNESSES, get_harness, harness_names, installed_harnesses


def test_table_names():
    assert harness_names() == ["codex", "claude", "copilot", "opencode"]
    assert get_harness("unknown") is None


def test_nothing_detected_in_empty_home():
    assert [harness.detected_by() for harness in HARNESSES] == [[], [], [], []]


def test_default_locations(isolated_env):
    home = isolated_env
    expected = {
        "codex": (home / ".agents/skills/tasker", home / ".codex/AGENTS.md"),
        "claude": (home / ".claude/skills/tasker", home / ".claude/CLAUDE.md"),
        "copilot": (home / ".copilot/skills/tasker", home / ".copilot/instructions/tasker.instructions.md"),
        "opencode": (home / ".config/opencode/skills/tasker", home / ".config/opencode/AGENTS.md"),
    }
    for name, (skill, instructions) in expected.items():
        harness = get_harness(name)
        assert harness.skill_dir() == skill
        assert harness.instructions_file() == instructions


def test_detection_by_folder(isolated_env):
    (isolated_env / ".claude").mkdir()
    (isolated_env / ".config" / "opencode").mkdir(parents=True)
    detected = [harness.name for harness in HARNESSES if harness.detected_by()]
    assert detected == ["claude", "opencode"]
    assert get_harness("claude").detected_by() == [f"folder {isolated_env / '.claude'}"]


def test_detection_by_command(add_command):
    add_command("codex")
    add_command("copilot")
    detected = [harness.name for harness in HARNESSES if harness.detected_by()]
    assert detected == ["codex", "copilot"]
    assert get_harness("codex").detected_by() == ["command codex"]


def test_env_overrides(tmp_path, monkeypatch):
    codex = tmp_path / "codex-home"
    claude = tmp_path / "claude-home"
    copilot = tmp_path / "copilot-home"
    xdg = tmp_path / "xdg"
    for path in (codex, claude, copilot, xdg / "opencode"):
        path.mkdir(parents=True)
    monkeypatch.setenv("CODEX_HOME", str(codex))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    monkeypatch.setenv("COPILOT_HOME", str(copilot))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))

    assert all(harness.detected_by() for harness in HARNESSES)
    assert get_harness("codex").instructions_file() == codex / "AGENTS.md"
    assert get_harness("claude").skill_dir() == claude / "skills" / "tasker"
    assert get_harness("claude").instructions_file() == claude / "CLAUDE.md"
    assert get_harness("copilot").skill_dir() == copilot / "skills" / "tasker"
    assert get_harness("copilot").instructions_file() == copilot / "instructions" / "tasker.instructions.md"
    assert get_harness("opencode").skill_dir() == xdg / "opencode" / "skills" / "tasker"
    assert get_harness("opencode").instructions_file() == xdg / "opencode" / "AGENTS.md"


@pytest.mark.parametrize(
    ("name", "argv"),
    [
        ("claude", ["claude", "hi there"]),
        ("codex", ["codex", "hi there"]),
        ("copilot", ["copilot", "-i", "hi there"]),
        ("opencode", ["opencode", "--prompt", "hi there"]),
    ],
)
def test_prompt_args(name, argv):
    assert get_harness(name).prompt_args("hi there") == argv


def test_installed_harnesses_reads_path(tmp_path):
    stub = tmp_path / "codex"
    stub.write_text("#!/bin/sh\n")
    stub.chmod(0o755)
    assert [harness.name for harness in installed_harnesses({"PATH": str(tmp_path)})] == ["codex"]
