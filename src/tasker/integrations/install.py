import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from importlib.resources import files
from pathlib import Path

import tasker
from tasker.core.config import tasker_home
from tasker.core.errors import NotFound, UsageError
from tasker.integrations import claude_hooks
from tasker.integrations.blocks import MalformedBlock, has_block, remove_block, render_block, upsert_block
from tasker.integrations.harnesses import HARNESSES, Harness, claude_home, get_harness, harness_names

INSTRUCTIONS_BLOCK = (
    "In a git repository, run `tasker context` at the start of task-related work. Record tasks, ideas, and plans "
    "with the `tasker` skill (`tasker instructions`), not in repository files. tasker is the project memory: save what "
    "you learn about a project there (`tasker instructions memory`), not in your own memory, which keeps only the "
    "user's personal preferences. When asked for significant work that no item tracks, offer to create a task for it "
    "first."
)
OWN_INSTRUCTIONS_FILE = f'---\napplyTo: "**"\n---\n\n{INSTRUCTIONS_BLOCK}\n'

_VERSION_LINE = re.compile(r"^[ \t]+tasker-version:[ \t]*[\"']?([^\"'\r\n]+?)[\"']?[ \t]*$", re.MULTILINE)


def claude_settings_file() -> Path:
    return claude_home() / "settings.json"


def integrations_state_file() -> Path:
    return tasker_home() / "integrations.json"


def current_version() -> str:
    return tasker.__version__


def packaged_skill_dir() -> Path:
    return Path(str(files("tasker") / "skill"))


def _instructions_dir() -> Path:
    return Path(str(files("tasker") / "instructions"))


def topics() -> list[str]:
    names = sorted(path.stem for path in _instructions_dir().glob("*.md"))
    return ["overview", *(name for name in names if name != "overview")]


def instructions_text(topic: str | None = None) -> str:
    topic = topic or "overview"
    available = topics()
    if topic not in available:
        raise NotFound(f"Unknown instructions topic: {topic}.", hint=f"Topics: {', '.join(available)}.")
    return (_instructions_dir() / f"{topic}.md").read_text(encoding="utf-8")


def render_skill(version: str) -> str:
    lines = (packaged_skill_dir() / "SKILL.md").read_text(encoding="utf-8").split("\n")
    closing = lines.index("---", 1)
    lines[closing:closing] = ["metadata:", f'  tasker-version: "{version}"']
    return "\n".join(lines)


def _front_matter(text: str) -> str | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "\n".join(lines[1:index])
    return None


def managed_version(skill_md: Path) -> str | None:
    if not skill_md.is_file():
        return None
    front = _front_matter(skill_md.read_text(encoding="utf-8", errors="replace"))
    if front is None or not re.search(r"^metadata:[ \t]*$", front, re.MULTILINE):
        return None
    match = _VERSION_LINE.search(front)
    return match.group(1) if match else None


def skill_state(path: Path) -> tuple[str, str | None]:
    """Return (`none` | `copy` | `link` | `foreign`, installed version).

    A symlink to another tasker checkout's `tasker/skill` folder (moved or removed editable install) is still a
    tasker link, with no version, so that `install` can replace it.
    """
    if path.is_symlink():
        if path.resolve() == packaged_skill_dir().resolve():
            return "link", current_version()
        target = Path(os.readlink(path))
        if target.parts[-2:] == ("tasker", "skill"):
            return "link", None
        return "foreign", None
    if not path.exists():
        return "none", None
    version = managed_version(path / "SKILL.md") if path.is_dir() else None
    return ("copy", version) if version else ("foreign", None)


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _block_present(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        return has_block(_read(path))
    except MalformedBlock:
        return True


@dataclass
class HarnessStatus:
    name: str
    display: str
    detected: bool
    detected_by: list[str]
    skill_path: str
    skill: str
    installed_version: str | None
    current_version: str
    instructions_path: str
    instructions_present: bool
    hooks: str | None = None

    @property
    def installed(self) -> bool:
        return self.skill in ("copy", "link") or self.instructions_present

    def to_dict(self) -> dict:
        return {**asdict(self), "installed": self.installed}


def harness_status(harness: Harness) -> HarnessStatus:
    reasons = harness.detected_by()
    skill_path = harness.skill_dir()
    skill, version = skill_state(skill_path)
    instructions_path = harness.instructions_file()
    present = instructions_path.is_file() if harness.owns_instructions_file else _block_present(instructions_path)
    return HarnessStatus(
        name=harness.name,
        display=harness.display,
        detected=bool(reasons),
        detected_by=reasons,
        skill_path=str(skill_path),
        skill=skill,
        installed_version=version,
        current_version=current_version(),
        instructions_path=str(instructions_path),
        instructions_present=present,
        hooks=claude_hooks.hooks_state(claude_settings_file()) if harness.name == "claude" else None,
    )


def detect() -> list[HarnessStatus]:
    return [harness_status(harness) for harness in HARNESSES]


@dataclass
class HarnessReport:
    name: str
    display: str
    detected: bool
    skill_path: str
    instructions_path: str
    skill_action: str = "skipped"
    instructions_action: str = "skipped"
    hooks_path: str | None = None
    hooks_action: str | None = None
    title_env_action: str | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    @classmethod
    def for_harness(cls, harness: Harness) -> "HarnessReport":
        has_hooks = harness.name == "claude"
        return cls(
            name=harness.name,
            display=harness.display,
            detected=bool(harness.detected_by()),
            skill_path=str(harness.skill_dir()),
            instructions_path=str(harness.instructions_file()),
            hooks_path=str(claude_settings_file()) if has_hooks else None,
            hooks_action="skipped" if has_hooks else None,
        )

    def fail(self, error: Exception) -> None:
        if isinstance(error, UsageError):
            self.error = " ".join(part for part in (error.message, error.hint) if part)
        else:
            self.error = str(error)


def _named(names: list[str]) -> list[Harness]:
    unknown = [name for name in names if get_harness(name) is None]
    if unknown:
        raise UsageError(
            f"Unknown harness: {', '.join(unknown)}.", hint=f"Known harnesses: {', '.join(harness_names())}."
        )
    return [get_harness(name) for name in dict.fromkeys(names)]


def _skill_files(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _install_skill(path: Path, link: bool) -> str:
    state, _ = skill_state(path)
    if state == "foreign":
        raise UsageError(
            f"{path} exists and was not installed by tasker.", hint="Remove or rename it, then re-run `tasker install`."
        )
    source = packaged_skill_dir()
    if link:
        if state == "link" and path.resolve() == source.resolve():
            return "unchanged"
        _remove(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(source, target_is_directory=True)
    else:
        wanted = _skill_files(source)
        wanted["SKILL.md"] = render_skill(current_version()).encode("utf-8")
        if state == "copy" and _skill_files(path) == wanted:
            return "unchanged"
        _remove(path)
        for name, content in wanted.items():
            target = path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    return "created" if state == "none" else "updated"


def _malformed(path: Path, error: MalformedBlock) -> UsageError:
    return UsageError(f"{path} has a malformed tasker block: {error}.", hint="Fix or remove the markers, then re-run.")


def _install_instructions(harness: Harness, confirm: Callable[[str], bool], report: HarnessReport) -> str:
    path = harness.instructions_file()
    if harness.owns_instructions_file:
        if path.is_file() and _read(path) == OWN_INSTRUCTIONS_FILE:
            return "unchanged"
        action = "updated" if path.exists() else "created"
        _write(path, OWN_INSTRUCTIONS_FILE)
        return action
    if not path.exists():
        _write(path, upsert_block("", INSTRUCTIONS_BLOCK))
        return "created"
    text = _read(path)
    try:
        present = has_block(text)
        updated = upsert_block(text, INSTRUCTIONS_BLOCK)
    except MalformedBlock as error:
        raise _malformed(path, error) from None
    if updated == text:
        return "unchanged"
    if not present and not confirm(f"Add this block to {path}?\n\n{render_block(INSTRUCTIONS_BLOCK)}\n"):
        report.warnings.append(f"{path} was not edited: adding the tasker block needs confirmation (--yes).")
        return "skipped"
    _write(path, updated)
    return "updated"


HOOKS_QUESTION = "Add tasker hooks to {path} so that the session and the terminal tab are named after the task?"
TITLE_ENV_QUESTION = "Stop Claude Code from changing the terminal title, so that the tab keeps the task name?"


def _check_hook_command(report: HarnessReport) -> None:
    """The hooks run the `tasker` found on PATH; warn when it is missing or too old to have `tasker hook`."""
    found = shutil.which("tasker")
    if found is None:
        report.warnings.append("tasker is not on PATH, so the hooks do nothing until it is.")
        return
    try:
        result = subprocess.run(
            [found, "hook", "claude"], input="", capture_output=True, text=True, timeout=10, check=False
        )
        works = result.returncode == 0 and not result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        works = False
    if not works:
        report.warnings.append(
            f"The tasker on PATH ({found}) does not support `tasker hook`; the hooks do nothing until it is upgraded."
        )


def _install_claude_hooks(confirm: Callable[[str], bool], report: HarnessReport) -> None:
    """Ask before adding the hooks; hooks that are already there are refreshed without asking."""
    settings = claude_settings_file()
    if claude_hooks.hooks_state(settings) == "none":
        claude_hooks.check_settings(settings)
        if not confirm(HOOKS_QUESTION.format(path=settings)):
            report.warnings.append(f"{settings} was not edited: adding the hooks needs confirmation (--yes).")
            return
        report.hooks_action = claude_hooks.install_hooks(settings)
        if confirm(TITLE_ENV_QUESTION):
            report.title_env_action = claude_hooks.set_title_env(settings, integrations_state_file())
        return
    report.hooks_action = claude_hooks.install_hooks(settings)


def install(
    names: list[str] | None = None,
    *,
    link: bool = False,
    instructions: bool = True,
    hooks: bool = True,
    confirm: Callable[[str], bool],
) -> list[dict]:
    if names:
        selected = _named(names)
    else:
        selected = [harness for harness in HARNESSES if harness.detected_by()]
        if not selected:
            raise UsageError(
                "No coding agent harness was detected.",
                hint=f"Name one explicitly, for example `tasker install claude`. Known harnesses: "
                f"{', '.join(harness_names())}.",
            )
    reports = []
    for harness in selected:
        report = HarnessReport.for_harness(harness)
        if not report.detected:
            report.warnings.append(f"{harness.display} was not detected; installing anyway.")
        reports.append(report)
        try:
            report.skill_action = _install_skill(harness.skill_dir(), link)
        except (UsageError, OSError) as error:
            report.fail(error)
            report.skill_action = "error"
            continue
        if instructions:
            try:
                report.instructions_action = _install_instructions(harness, confirm, report)
            except (UsageError, OSError) as error:
                report.fail(error)
                report.instructions_action = "error"
        if hooks and report.hooks_action is not None:
            try:
                _install_claude_hooks(confirm, report)
            except (UsageError, OSError) as error:
                report.fail(error)
                report.hooks_action = "error"
            if report.hooks_action not in ("skipped", "error"):
                _check_hook_command(report)
    return [asdict(report) for report in reports]


def _uninstall_skill(path: Path, report: HarnessReport) -> str:
    state, _ = skill_state(path)
    if state == "none":
        return "absent"
    if state == "foreign":
        report.warnings.append(f"{path} was not installed by tasker; left in place.")
        return "skipped"
    _remove(path)
    return "removed"


def _uninstall_instructions(harness: Harness) -> str:
    path = harness.instructions_file()
    if not path.is_file():
        return "absent"
    if harness.owns_instructions_file:
        path.unlink()
        return "removed"
    text = _read(path)
    try:
        remaining = remove_block(text)
    except MalformedBlock as error:
        raise _malformed(path, error) from None
    if remaining == text:
        return "absent"
    if remaining.strip():
        _write(path, remaining)
    else:
        path.unlink()
    return "removed"


def _sharing_harness(harness: Harness, leaving: list[Harness]) -> Harness | None:
    """Another installed harness that reads the same instructions file, so its block must stay."""
    path = harness.instructions_file()
    for other in HARNESSES:
        if other in leaving or other.instructions_file() != path:
            continue
        if skill_state(other.skill_dir())[0] in ("copy", "link"):
            return other
    return None


def uninstall(names: list[str] | None = None) -> list[dict]:
    selected = _named(names) if names else [harness for harness in HARNESSES if harness_status(harness).installed]
    reports = []
    for harness in selected:
        report = HarnessReport.for_harness(harness)
        reports.append(report)
        try:
            report.skill_action = _uninstall_skill(harness.skill_dir(), report)
        except OSError as error:
            report.fail(error)
            report.skill_action = "error"
        if report.hooks_action is not None:
            try:
                settings = claude_settings_file()
                report.hooks_action = claude_hooks.uninstall_hooks(settings)
                report.title_env_action = claude_hooks.remove_title_env(settings, integrations_state_file())
            except (UsageError, OSError) as error:
                report.fail(error)
                report.hooks_action = "error"
        sharing = _sharing_harness(harness, selected)
        if sharing is not None:
            report.warnings.append(
                f"{harness.instructions_file()} also serves {sharing.display}; the tasker block was left in place."
            )
            report.instructions_action = "shared"
            continue
        try:
            report.instructions_action = _uninstall_instructions(harness)
        except (UsageError, OSError) as error:
            report.fail(error)
            report.instructions_action = "error"
    return [asdict(report) for report in reports]
