"""Claude Code hooks that name the session and the terminal tab after the task (see `tasker hook claude`).

settings.json is merged, never replaced: entries are ours when their command starts with `tasker hook `.
"""

import json
import shutil
from pathlib import Path
from typing import Any

from tasker.core.errors import UsageError

# Fail-open: an older tasker on PATH without `hook` exits 2, which Claude Code treats as "block the prompt".
HOOK_COMMAND = "tasker hook claude 2>/dev/null || true"
OUR_PREFIX = "tasker hook "
HOOK_TIMEOUT = 5
TITLE_ENV = "CLAUDE_CODE_DISABLE_TERMINAL_TITLE"
STATE_KEY = "claude_title_env"

# event -> matcher (None: the event takes no matcher)
EVENTS: dict[str, str | None] = {
    "PostToolUse": "Bash",
    "UserPromptSubmit": None,
    "SessionStart": "resume|fork",
}


def _entry(matcher: str | None) -> dict[str, Any]:
    group: dict[str, Any] = {} if matcher is None else {"matcher": matcher}
    group["hooks"] = [{"type": "command", "command": HOOK_COMMAND, "timeout": HOOK_TIMEOUT}]
    return group


def _is_ours(hook: Any) -> bool:
    return isinstance(hook, dict) and str(hook.get("command", "")).startswith(OUR_PREFIX)


def _read_json(path: Path, what: str) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except json.JSONDecodeError as error:
        raise UsageError(f"{path} is not valid JSON: {error}.", hint=f"Fix {what}, then re-run.") from None
    if not isinstance(data, dict):
        raise UsageError(f"{path} does not hold a JSON object.", hint=f"Fix {what}, then re-run.")
    return data


def _read_settings(path: Path) -> dict[str, Any]:
    data = _read_json(path, "the file")
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict) or not all(isinstance(groups, list) for groups in hooks.values()):
        raise UsageError(f"{path} has an unexpected `hooks` value.", hint="Fix the file, then re-run.")
    return data


def check_settings(settings: Path) -> None:
    """Raise UsageError when settings.json cannot be merged, so that the user is not asked in vain."""
    _read_settings(settings)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """Atomic write that follows a symlink (dotfile repositories) and keeps the file's permissions."""
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tasker-tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if target.exists():
        shutil.copymode(target, tmp)
    tmp.replace(target)


def _without_ours(groups: list[Any]) -> list[Any]:
    """Drop our hooks from each matcher group, and groups left empty by that."""
    kept = []
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            kept.append(group)
            continue
        hooks = [hook for hook in group["hooks"] if not _is_ours(hook)]
        if hooks:
            kept.append({**group, "hooks": hooks})
        elif len(hooks) == len(group["hooks"]):
            kept.append(group)
    return kept


def _our_groups(groups: list[Any]) -> list[Any]:
    return [
        group
        for group in groups
        if isinstance(group, dict) and isinstance(group.get("hooks"), list) and any(map(_is_ours, group["hooks"]))
    ]


def hooks_state(settings: Path) -> str:
    """`none`, `partial` (some or outdated entries), or `installed`."""
    try:
        hooks = _read_settings(settings).get("hooks", {})
    except UsageError:
        return "none"
    found = {event: _our_groups(groups) for event, groups in hooks.items()}
    if not any(found.values()):
        return "none"
    complete = all(found.get(event) == [_entry(matcher)] for event, matcher in EVENTS.items())
    return "installed" if complete else "partial"


def install_hooks(settings: Path) -> str:
    """Add or refresh our hooks; returns `created`, `updated`, or `unchanged`."""
    existed = settings.exists()
    data = _read_settings(settings)
    hooks = dict(data.get("hooks", {}))
    for event, matcher in EVENTS.items():
        hooks[event] = [*_without_ours(hooks.get(event, [])), _entry(matcher)]
    updated = {**data, "hooks": hooks}
    if existed and updated == data:
        return "unchanged"
    _write_json(settings, updated)
    return "updated" if existed else "created"


def uninstall_hooks(settings: Path) -> str:
    """Remove our hooks and the containers they leave empty; returns `removed` or `absent`."""
    if not settings.exists():
        return "absent"
    data = _read_settings(settings)
    hooks = data.get("hooks", {})
    if not any(_our_groups(groups) for groups in hooks.values()):
        return "absent"
    remaining = {event: kept for event, groups in hooks.items() if (kept := _without_ours(groups))}
    updated = {key: value for key, value in data.items() if key != "hooks"}
    if remaining:
        updated["hooks"] = remaining
    _write_json(settings, updated)
    return "removed"


def _state(state_file: Path) -> dict[str, Any]:
    state = _read_json(state_file, "or remove the file")
    if not isinstance(state.get(STATE_KEY), dict):
        state[STATE_KEY] = {}
    return state


def set_title_env(settings: Path, state_file: Path) -> str:
    """Stop Claude Code from changing the terminal title; tasker remembers that it added the setting."""
    data = _read_settings(settings)
    env = data.get("env", {})
    if not isinstance(env, dict):
        raise UsageError(f"{settings} has an unexpected `env` value.", hint="Fix the file, then re-run.")
    if TITLE_ENV in env:
        return "unchanged"
    _write_json(settings, {**data, "env": {**env, TITLE_ENV: "1"}})
    state = _state(state_file)
    state[STATE_KEY][str(settings)] = True
    _write_json(state_file, state)
    return "added"


def remove_title_env(settings: Path, state_file: Path) -> str:
    """Remove the setting only when tasker added it; returns `removed`, `kept`, or `absent`."""
    if not settings.exists():
        return "absent"
    data = _read_settings(settings)
    env = data.get("env", {})
    if not isinstance(env, dict) or TITLE_ENV not in env:
        return "absent"
    state = _state(state_file) if state_file.exists() else {STATE_KEY: {}}
    if not state[STATE_KEY].get(str(settings)):
        return "kept"
    rest = {key: value for key, value in env.items() if key != TITLE_ENV}
    updated = {key: value for key, value in data.items() if key != "env"}
    if rest:
        updated["env"] = rest
    _write_json(settings, updated)
    del state[STATE_KEY][str(settings)]
    _write_json(state_file, state)
    return "removed"
