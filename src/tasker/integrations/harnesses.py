import os
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path


def _env_dir(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else default


def codex_home() -> Path:
    return _env_dir("CODEX_HOME", Path.home() / ".codex")


def claude_home() -> Path:
    return _env_dir("CLAUDE_CONFIG_DIR", Path.home() / ".claude")


def copilot_home() -> Path:
    return _env_dir("COPILOT_HOME", Path.home() / ".copilot")


def opencode_home() -> Path:
    return _env_dir("XDG_CONFIG_HOME", Path.home() / ".config") / "opencode"


def opencode_instructions_file() -> Path:
    """opencode reads ~/.claude/CLAUDE.md as its global instructions while its own AGENTS.md does not exist.

    Creating that AGENTS.md would silently replace the user's CLAUDE.md instructions, so the block goes into
    CLAUDE.md instead.
    """
    own = opencode_home() / "AGENTS.md"
    fallback = Path.home() / ".claude" / "CLAUDE.md"
    if own.exists() or os.environ.get("OPENCODE_DISABLE_CLAUDE_CODE_PROMPT") or not fallback.is_file():
        return own
    return fallback


@dataclass(frozen=True)
class Harness:
    name: str
    display: str
    command: str
    home: Callable[[], Path]
    skill_dir: Callable[[], Path]
    instructions_file: Callable[[], Path]
    owns_instructions_file: bool = False
    prompt_flag: str | None = None

    def prompt_args(self, prompt: str) -> list[str]:
        """The argv that starts the interactive agent with `prompt` as its first message."""
        return [self.command, *([self.prompt_flag] if self.prompt_flag else []), prompt]

    def detected_by(self) -> list[str]:
        reasons = []
        if self.home().exists():
            reasons.append(f"folder {self.home()}")
        if shutil.which(self.command):
            reasons.append(f"command {self.command}")
        return reasons


HARNESSES: tuple[Harness, ...] = (
    Harness(
        "codex",
        "Codex",
        "codex",
        codex_home,
        lambda: Path.home() / ".agents" / "skills" / "tasker",
        lambda: codex_home() / "AGENTS.md",
    ),
    Harness(
        "claude",
        "Claude Code",
        "claude",
        claude_home,
        lambda: claude_home() / "skills" / "tasker",
        lambda: claude_home() / "CLAUDE.md",
    ),
    Harness(
        "copilot",
        "Copilot CLI",
        "copilot",
        copilot_home,
        lambda: copilot_home() / "skills" / "tasker",
        lambda: copilot_home() / "instructions" / "tasker.instructions.md",
        owns_instructions_file=True,
        prompt_flag="-i",
    ),
    Harness(
        "opencode",
        "opencode",
        "opencode",
        opencode_home,
        lambda: opencode_home() / "skills" / "tasker",
        opencode_instructions_file,
        prompt_flag="--prompt",
    ),
)


def harness_names() -> list[str]:
    return [harness.name for harness in HARNESSES]


def get_harness(name: str) -> Harness | None:
    return next((harness for harness in HARNESSES if harness.name == name), None)


def installed_harnesses(env: Mapping[str, str]) -> list[Harness]:
    """Harnesses whose command is on the PATH of `env`, in table order."""
    return [harness for harness in HARNESSES if shutil.which(harness.command, path=env.get("PATH"))]
