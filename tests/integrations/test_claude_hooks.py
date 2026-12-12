import json
from pathlib import Path

import pytest

from tasker.core.errors import UsageError
from tasker.integrations.claude_hooks import (
    EVENTS,
    HOOK_COMMAND,
    TITLE_ENV,
    hooks_state,
    install_hooks,
    remove_title_env,
    set_title_env,
    uninstall_hooks,
)

FOREIGN = {"type": "command", "command": "~/.claude/hooks/mine.sh"}


@pytest.fixture
def settings(tmp_path: Path) -> Path:
    return tmp_path / "claude" / "settings.json"


@pytest.fixture
def state(tmp_path: Path) -> Path:
    return tmp_path / "tasker" / "integrations.json"


def read(path: Path) -> dict:
    return json.loads(path.read_text())


def our_commands(data: dict) -> dict[str, list]:
    found = {}
    for event, groups in data.get("hooks", {}).items():
        for group in groups:
            for hook in group["hooks"]:
                if hook["command"] == HOOK_COMMAND:
                    found.setdefault(event, []).append(group.get("matcher"))
    return found


def test_install_into_missing_settings_creates_file(settings):
    assert hooks_state(settings) == "none"
    assert install_hooks(settings) == "created"
    assert our_commands(read(settings)) == {
        "PostToolUse": ["Bash"],
        "UserPromptSubmit": [None],
        "SessionStart": ["resume|fork"],
    }
    assert hooks_state(settings) == "installed"
    assert settings.read_text().endswith("}\n")


def test_install_keeps_foreign_hooks_and_keys(settings):
    settings.parent.mkdir(parents=True)
    original = {
        "model": "opus",
        "env": {"FOO": "1"},
        "hooks": {
            "UserPromptSubmit": [{"hooks": [FOREIGN]}],
            "Stop": [{"matcher": "", "hooks": [FOREIGN]}],
        },
    }
    settings.write_text(json.dumps(original))
    assert install_hooks(settings) == "updated"
    data = read(settings)
    assert data["model"] == "opus"
    assert data["env"] == {"FOO": "1"}
    assert data["hooks"]["Stop"] == original["hooks"]["Stop"]
    assert {"hooks": [FOREIGN]} in data["hooks"]["UserPromptSubmit"]
    assert our_commands(data)["UserPromptSubmit"] == [None]


def test_install_twice_is_unchanged(settings):
    install_hooks(settings)
    first = settings.read_bytes()
    assert install_hooks(settings) == "unchanged"
    assert settings.read_bytes() == first


def test_install_replaces_an_outdated_entry(settings):
    settings.parent.mkdir(parents=True)
    old = {"type": "command", "command": "tasker hook claude --old", "timeout": 60}
    settings.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [old]}]}}))
    assert hooks_state(settings) == "partial"
    install_hooks(settings)
    data = read(settings)
    assert len(data["hooks"]["UserPromptSubmit"]) == 1
    assert our_commands(data)["UserPromptSubmit"] == [None]


@pytest.mark.parametrize("content", ["{not json", "[]", '{"hooks": []}'])
def test_malformed_settings_is_left_untouched(settings, content):
    settings.parent.mkdir(parents=True)
    settings.write_text(content)
    with pytest.raises(UsageError):
        install_hooks(settings)
    assert settings.read_text() == content


def test_uninstall_removes_only_ours_and_empty_containers(settings):
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"model": "opus", "hooks": {"UserPromptSubmit": [{"hooks": [FOREIGN]}]}}))
    install_hooks(settings)
    assert uninstall_hooks(settings) == "removed"
    assert read(settings) == {"model": "opus", "hooks": {"UserPromptSubmit": [{"hooks": [FOREIGN]}]}}
    assert uninstall_hooks(settings) == "absent"


def test_uninstall_drops_hooks_object_when_empty(settings):
    install_hooks(settings)
    uninstall_hooks(settings)
    assert read(settings) == {}


def test_uninstall_without_settings_is_absent(settings):
    assert uninstall_hooks(settings) == "absent"
    assert not settings.exists()


def test_title_env_set_and_removed_when_tasker_added_it(settings, state):
    install_hooks(settings)
    assert set_title_env(settings, state) == "added"
    assert read(settings)["env"] == {TITLE_ENV: "1"}
    assert set_title_env(settings, state) == "unchanged"
    assert remove_title_env(settings, state) == "removed"
    assert "env" not in read(settings)
    assert read(state) == {"claude_title_env": {}}


def test_title_env_set_by_user_survives(settings, state):
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"env": {TITLE_ENV: "1"}}))
    assert set_title_env(settings, state) == "unchanged"
    assert remove_title_env(settings, state) == "kept"
    assert read(settings)["env"] == {TITLE_ENV: "1"}


def test_hook_command_fails_open(settings):
    install_hooks(settings)
    commands = {hook["command"] for groups in read(settings)["hooks"].values() for g in groups for hook in g["hooks"]}
    assert commands == {"tasker hook claude 2>/dev/null || true"}


def test_old_command_counts_as_partial_and_is_refreshed(settings):
    settings.parent.mkdir(parents=True)
    old = {"type": "command", "command": "tasker hook claude", "timeout": 5}
    settings.write_text(json.dumps({"hooks": {event: [{"hooks": [old]}] for event in EVENTS}}))
    assert hooks_state(settings) == "partial"
    install_hooks(settings)
    assert hooks_state(settings) == "installed"


def test_install_writes_through_a_symlink_and_keeps_the_mode(tmp_path):
    target = tmp_path / "dotfiles" / "settings.json"
    target.parent.mkdir()
    target.write_text('{"model": "opus"}')
    target.chmod(0o600)
    link = tmp_path / "claude" / "settings.json"
    link.parent.mkdir()
    link.symlink_to(target)
    install_hooks(link)
    assert link.is_symlink()
    assert read(target)["model"] == "opus"
    assert "hooks" in read(target)
    assert target.stat().st_mode & 0o777 == 0o600
    uninstall_hooks(link)
    assert link.is_symlink()
    assert read(target) == {"model": "opus"}
