import os
from importlib.resources import files

import pytest

import tasker
from tasker.core.errors import NotFound, UsageError
from tasker.integrations import install as integrations
from tasker.integrations.blocks import BEGIN, END
from tasker.integrations.install import (
    INSTRUCTIONS_BLOCK,
    OWN_INSTRUCTIONS_FILE,
    detect,
    install,
    instructions_text,
    packaged_skill_dir,
    topics,
    uninstall,
)


def yes(question: str) -> bool:
    return True


def no(question: str) -> bool:
    return False


def by_name(reports):
    return {report["name"]: report for report in reports}


def statuses_by_name():
    return {status.name: status for status in detect()}


@pytest.fixture
def home(isolated_env):
    return isolated_env


def test_install_all_detected(home):
    (home / ".claude").mkdir()
    (home / ".copilot").mkdir()
    reports = by_name(install(hooks=False, confirm=no))
    assert set(reports) == {"claude", "copilot"}
    claude = reports["claude"]
    assert (claude["skill_action"], claude["instructions_action"]) == ("created", "created")
    assert claude["warnings"] == [] and claude["error"] is None
    skill = (home / ".claude/skills/tasker/SKILL.md").read_text()
    assert f'metadata:\n  tasker-version: "{tasker.__version__}"\n---' in skill
    assert skill.startswith("---\nname: tasker\n")
    assert (home / ".claude/CLAUDE.md").read_text() == f"{BEGIN}\n{INSTRUCTIONS_BLOCK}\n{END}\n"
    assert (home / ".copilot/instructions/tasker.instructions.md").read_text() == OWN_INSTRUCTIONS_FILE
    assert OWN_INSTRUCTIONS_FILE.startswith('---\napplyTo: "**"\n---\n')
    assert not (home / ".codex").exists()
    assert not (home / ".agents").exists()


def test_install_one_named_undetected(home):
    reports = install(["codex"], confirm=no)
    assert [report["name"] for report in reports] == ["codex"]
    assert reports[0]["warnings"] == ["Codex was not detected; installing anyway."]
    assert (home / ".agents/skills/tasker/SKILL.md").is_file()
    assert (home / ".codex/AGENTS.md").is_file()


def test_install_unknown_name(home):
    with pytest.raises(UsageError) as error:
        install(["claude", "cursor"], confirm=no)
    assert "cursor" in error.value.message
    assert "codex, claude, copilot, opencode" in error.value.hint
    assert not (home / ".claude").exists()


def test_install_nothing_detected():
    with pytest.raises(UsageError) as error:
        install(confirm=no)
    assert "tasker install claude" in error.value.hint


def test_install_without_instructions(home):
    report = install(["claude"], instructions=False, confirm=no)[0]
    assert report["instructions_action"] == "skipped"
    assert not (home / ".claude/CLAUDE.md").exists()


def test_link_install_and_switch_to_copy(home):
    path = home / ".claude/skills/tasker"
    assert install(["claude"], link=True, confirm=no)[0]["skill_action"] == "created"
    assert path.is_symlink()
    assert path.resolve() == packaged_skill_dir().resolve()
    assert install(["claude"], link=True, confirm=no)[0]["skill_action"] == "unchanged"
    assert install(["claude"], confirm=no)[0]["skill_action"] == "updated"
    assert not path.is_symlink()
    assert (path / "SKILL.md").is_file()
    assert (packaged_skill_dir() / "SKILL.md").is_file()
    assert install(["claude"], link=True, confirm=no)[0]["skill_action"] == "updated"
    assert path.is_symlink()


def test_reinstall_after_version_change(home, monkeypatch):
    install(["claude"], confirm=no)
    report = install(["claude"], confirm=no)[0]
    assert (report["skill_action"], report["instructions_action"]) == ("unchanged", "unchanged")
    monkeypatch.setattr(tasker, "__version__", "9.9.9")
    status = statuses_by_name()["claude"]
    assert status.installed_version != status.current_version == "9.9.9"
    assert install(["claude"], confirm=no)[0]["skill_action"] == "updated"
    assert 'tasker-version: "9.9.9"' in (home / ".claude/skills/tasker/SKILL.md").read_text()
    assert statuses_by_name()["claude"].installed_version == "9.9.9"


def test_foreign_skill_folder_refused(home):
    (home / ".claude").mkdir()
    (home / ".copilot").mkdir()
    foreign = home / ".claude/skills/tasker"
    foreign.mkdir(parents=True)
    (foreign / "SKILL.md").write_text("---\nname: tasker\n---\nMine.\n")
    reports = by_name(install(confirm=yes))
    assert reports["claude"]["skill_action"] == "error"
    assert reports["claude"]["instructions_action"] == "skipped"
    assert str(foreign) in reports["claude"]["error"]
    assert (foreign / "SKILL.md").read_text() == "---\nname: tasker\n---\nMine.\n"
    assert not (home / ".claude/CLAUDE.md").exists()
    assert reports["copilot"]["skill_action"] == "created"
    assert reports["copilot"]["error"] is None


def test_foreign_symlink_refused(home, tmp_path):
    other = tmp_path / "other-skill"
    other.mkdir()
    path = home / ".claude/skills/tasker"
    path.parent.mkdir(parents=True)
    path.symlink_to(other)
    assert install(["claude"], confirm=no)[0]["skill_action"] == "error"
    assert path.resolve() == other


@pytest.mark.parametrize("link", [False, True])
def test_stale_tasker_link_is_replaced(home, tmp_path, link):
    path = home / ".claude/skills/tasker"
    path.parent.mkdir(parents=True)
    path.symlink_to(tmp_path / "moved-checkout" / "src" / "tasker" / "skill")
    assert integrations.skill_state(path) == ("link", None)
    assert install(["claude"], link=link, instructions=False, confirm=no)[0]["skill_action"] == "updated"
    assert integrations.skill_state(path)[1] == tasker.__version__


def test_existing_instructions_need_confirmation(home):
    path = home / ".claude/CLAUDE.md"
    path.parent.mkdir()
    path.write_text("# Mine\n")
    questions = []

    def refuse(question):
        questions.append(question)
        return False

    report = install(["claude"], confirm=refuse)[0]
    assert report["skill_action"] == "created"
    assert report["instructions_action"] == "skipped"
    assert report["warnings"] and str(path) in report["warnings"][0]
    assert path.read_text() == "# Mine\n"
    assert str(path) in questions[0] and INSTRUCTIONS_BLOCK in questions[0]

    report = install(["claude"], confirm=yes)[0]
    assert report["instructions_action"] == "updated"
    assert path.read_text() == f"# Mine\n\n{BEGIN}\n{INSTRUCTIONS_BLOCK}\n{END}\n"


def test_existing_block_updated_without_confirmation(home):
    path = home / ".claude/CLAUDE.md"
    path.parent.mkdir()
    before, after = "# Mine\r\n\r\n", "\r\n# After\r\nno newline at end"
    path.write_bytes(f"{before}{BEGIN}\r\nold text\r\n{END}\r\n{after}".encode())
    report = install(["claude"], confirm=no)[0]
    assert report["instructions_action"] == "updated"
    assert path.read_bytes() == f"{before}{BEGIN}\r\n{INSTRUCTIONS_BLOCK}\r\n{END}\r\n{after}".encode()
    assert install(["claude"], confirm=no)[0]["instructions_action"] == "unchanged"


def test_malformed_block_reported(home):
    path = home / ".claude/CLAUDE.md"
    path.parent.mkdir()
    path.write_text(f"{BEGIN}\nno end\n")
    report = install(["claude"], confirm=yes)[0]
    assert report["skill_action"] == "created"
    assert report["instructions_action"] == "error"
    assert str(path) in report["error"]
    assert path.read_text() == f"{BEGIN}\nno end\n"


def test_copilot_own_file_rewritten_without_asking(home):
    path = home / ".copilot/instructions/tasker.instructions.md"
    path.parent.mkdir(parents=True)
    path.write_text("stale\n")
    assert install(["copilot"], confirm=no)[0]["instructions_action"] == "updated"
    assert path.read_text() == OWN_INSTRUCTIONS_FILE


def test_detect_status(home):
    (home / ".claude").mkdir()
    install(["claude"], link=True, confirm=no)
    statuses = statuses_by_name()
    claude = statuses["claude"].to_dict()
    assert claude["detected"] and claude["installed"]
    assert claude["skill"] == "link"
    assert claude["instructions_present"]
    assert statuses["codex"].to_dict()["installed"] is False
    assert statuses["codex"].skill == "none"


def test_uninstall_removes_only_managed(home, tmp_path):
    (home / ".claude").mkdir()
    (home / ".copilot").mkdir()
    (home / ".config/opencode").mkdir(parents=True)
    claude_md = home / ".claude/CLAUDE.md"
    claude_md.write_text("# Mine\n")
    install(confirm=yes)
    foreign = home / ".config/opencode/skills/tasker"
    integrations._remove(foreign)
    foreign.mkdir()
    (foreign / "SKILL.md").write_text("mine\n")

    reports = by_name(uninstall())
    assert set(reports) == {"claude", "copilot", "opencode"}
    assert reports["claude"]["skill_action"] == "removed"
    assert reports["claude"]["instructions_action"] == "removed"
    assert claude_md.read_text() == "# Mine\n"
    assert not (home / ".claude/skills/tasker").exists()
    assert not (home / ".copilot/instructions/tasker.instructions.md").exists()
    assert not (home / ".copilot/skills/tasker").exists()
    assert reports["opencode"]["skill_action"] == "skipped"
    assert (foreign / "SKILL.md").read_text() == "mine\n"
    assert not (home / ".config/opencode/AGENTS.md").exists()
    assert uninstall() == []


def test_uninstall_link_keeps_packaged_skill(home):
    install(["claude"], link=True, confirm=no)
    assert uninstall(["claude"])[0]["skill_action"] == "removed"
    assert not os.path.lexists(home / ".claude/skills/tasker")
    assert (packaged_skill_dir() / "SKILL.md").is_file()


def test_uninstall_named_not_installed(home):
    report = uninstall(["codex"])[0]
    assert (report["skill_action"], report["instructions_action"]) == ("absent", "absent")


def test_topics_and_text():
    assert topics() == ["overview", "attachments", "github", "items", "memory", "migration", "plans", "projects"]
    overview = instructions_text()
    assert overview == instructions_text("overview")
    for topic in topics():
        assert f"`{topic}`" in overview or topic == "overview"
        assert instructions_text(topic).startswith("# ")


def test_unknown_topic():
    with pytest.raises(NotFound) as error:
        instructions_text("../skill/SKILL")
    assert "overview" in error.value.hint


def test_package_data():
    root = files("tasker")
    assert (root / "skill" / "SKILL.md").is_file()
    for topic in ("overview", "items", "projects", "plans", "github", "migration"):
        assert (root / "instructions" / f"{topic}.md").is_file()


def test_opencode_uses_claude_md_while_it_has_no_agents_md(home):
    (home / ".config/opencode").mkdir(parents=True)
    claude_md = home / ".claude/CLAUDE.md"
    claude_md.parent.mkdir()
    claude_md.write_text("# Mine\n")
    report = install(["opencode"], confirm=yes)[0]
    assert report["instructions_path"] == str(claude_md)
    assert claude_md.read_text() == f"# Mine\n\n{BEGIN}\n{INSTRUCTIONS_BLOCK}\n{END}\n"
    assert not (home / ".config/opencode/AGENTS.md").exists()


def test_opencode_uses_its_own_agents_md_when_present(home):
    (home / ".claude").mkdir()
    (home / ".claude/CLAUDE.md").write_text("# Mine\n")
    agents_md = home / ".config/opencode/AGENTS.md"
    agents_md.parent.mkdir(parents=True)
    agents_md.write_text("# Opencode\n")
    install(["opencode"], confirm=yes)
    assert INSTRUCTIONS_BLOCK in agents_md.read_text()
    assert (home / ".claude/CLAUDE.md").read_text() == "# Mine\n"


@pytest.mark.parametrize("disable_fallback", [False, True])
def test_opencode_creates_agents_md_without_a_fallback(home, monkeypatch, disable_fallback):
    if disable_fallback:
        (home / ".claude").mkdir()
        (home / ".claude/CLAUDE.md").write_text("# Mine\n")
        monkeypatch.setenv("OPENCODE_DISABLE_CLAUDE_CODE_PROMPT", "1")
    install(["opencode"], confirm=yes)
    assert INSTRUCTIONS_BLOCK in (home / ".config/opencode/AGENTS.md").read_text()


def test_uninstall_keeps_a_block_another_harness_reads(home):
    claude_md = home / ".claude/CLAUDE.md"
    claude_md.parent.mkdir()
    claude_md.write_text("# Mine\n")
    install(["claude", "opencode"], confirm=yes)
    report = uninstall(["opencode"])[0]
    assert report["instructions_action"] == "shared"
    assert INSTRUCTIONS_BLOCK in claude_md.read_text()
    assert by_name(uninstall(["claude"]))["claude"]["instructions_action"] == "removed"
    assert claude_md.read_text() == "# Mine\n"
