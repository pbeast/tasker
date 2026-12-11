import os
import shutil
from collections.abc import Callable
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


@dataclass(frozen=True)
class Harness:
    name: str
    display: str
    command: str
    home: Callable[[], Path]
    skill_dir: Callable[[], Path]
    instructions_file: Callable[[], Path]
    owns_instructions_file: bool = False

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
    ),
    Harness(
        "opencode",
        "opencode",
        "opencode",
        opencode_home,
        lambda: opencode_home() / "skills" / "tasker",
        lambda: opencode_home() / "AGENTS.md",
    ),
)


def harness_names() -> list[str]:
    return [harness.name for harness in HARNESSES]


def get_harness(name: str) -> Harness | None:
    return next((harness for harness in HARNESSES if harness.name == name), None)
