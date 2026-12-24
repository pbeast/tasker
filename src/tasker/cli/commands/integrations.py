from pathlib import Path
from typing import Annotated

import typer

from tasker.cli import completion
from tasker.cli.common import JsonOption, TaskerTyper, YesOption
from tasker.cli.output import confirm, emit
from tasker.core.errors import ExternalError, UsageError
from tasker.integrations import install as integrations
from tasker.integrations import upgrade as upgrade_module
from tasker.integrations.harnesses import harness_names

HarnessArgument = Annotated[
    list[str] | None,
    typer.Argument(help=f"Harnesses: {', '.join(harness_names())}.", autocompletion=completion.harnesses),
]


def _short(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home) :] if path == home or path.startswith(home + "/") else path


def _report_lines(reports: list[dict]) -> list[str]:
    lines = []
    for report in reports:
        lines.append(
            f"{report['display']}: skill {report['skill_action']} ({_short(report['skill_path'])}), "
            f"instructions {report['instructions_action']} ({_short(report['instructions_path'])})"
        )
        if report.get("hooks_action") is not None:
            line = f"{report['display']}: hooks {report['hooks_action']} ({_short(report['hooks_path'])})"
            if report.get("title_env_action") == "added":
                line += ", terminal title setting added"
            elif report.get("title_env_action") == "removed":
                line += ", terminal title setting removed"
            lines.append(line)
        lines.extend(f"  warning: {warning}" for warning in report["warnings"])
        if report["error"]:
            lines.append(f"  error: {report['error']}")
    return lines


def _exit_on_errors(reports: list[dict]) -> None:
    if any(report["error"] for report in reports):
        raise typer.Exit(UsageError.exit_code)


def register(app: TaskerTyper) -> None:
    @app.command("install")
    def install(
        harnesses: HarnessArgument = None,
        link: Annotated[bool, typer.Option("--link", help="Symlink the packaged skill instead of copying it.")] = False,
        no_instructions: Annotated[
            bool, typer.Option("--no-instructions", help="Do not add the tasker block to global instructions.")
        ] = False,
        no_hooks: Annotated[
            bool,
            typer.Option("--no-hooks", help="Do not add the Claude Code hooks that name sessions after the task."),
        ] = False,
        yes: YesOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Install the tasker skill, global instructions, and (Claude Code) session naming hooks into coding agents.

        Default: all detected agents. tasker asks before editing a file it did not create.
        """

        def ask(question: str) -> bool:
            try:
                return confirm(question, yes)
            except UsageError:
                return False

        reports = integrations.install(
            harnesses, link=link, instructions=not no_instructions, hooks=not no_hooks, confirm=ask
        )
        lines = _report_lines(reports)
        if not all(report["error"] for report in reports):
            lines.append("Next: start a new agent session so that it loads the tasker skill.")
        emit({"harnesses": reports}, "\n".join(lines), as_json)
        _exit_on_errors(reports)

    @app.command("uninstall")
    def uninstall(harnesses: HarnessArgument = None, as_json: JsonOption = False) -> None:
        """Remove the tasker skill, global instructions, and hooks from coding agents (default: wherever installed)."""
        reports = integrations.uninstall(harnesses)
        lines = _report_lines(reports) or ["tasker is not installed in any harness."]
        emit({"harnesses": reports}, "\n".join(lines), as_json)
        _exit_on_errors(reports)

    @app.command("upgrade", update_notice=False)
    def upgrade(as_json: JsonOption = False) -> None:
        """Upgrade tasker (`uv tool upgrade tasker`) and refresh the agent skills, instructions, and hooks it installed.

        Only integrations that are already installed are refreshed, each keeping its copy or --link mode. Then the new
        version upgrades the data folder to its format (`tasker doctor --migrate`).
        """
        result = upgrade_module.upgrade()
        if result.upgraded:
            lines = [f"Upgraded tasker {result.previous} -> {result.version}."]
        else:
            lines = [f"tasker {result.version} is already the latest version."]
        lines.extend(_report_lines(result.harnesses))
        if not result.harnesses:
            lines.append("No agent integrations to refresh; run `tasker install` to add them.")
        elif any(report["skill_action"] in ("created", "updated") for report in result.harnesses):
            lines.append("Next: start a new agent session so that it loads the updated tasker skill.")
        if result.migration:
            lines.append("Data folder upgraded:")
            lines.extend(f"  {line}" for line in result.migration)
        if result.migration_error:
            lines.append(f"Error: {result.migration_error}")
        emit(result.to_dict(), "\n".join(lines), as_json)
        _exit_on_errors(result.harnesses)
        if result.migration_error:
            raise typer.Exit(ExternalError.exit_code)

    @app.command("instructions")
    def instructions(
        topic: Annotated[
            str | None, typer.Argument(help="Topic. Default: the overview.", autocompletion=completion.topics)
        ] = None,
        as_json: JsonOption = False,
    ) -> None:
        """Print the agent workflow for tasker."""
        text = integrations.instructions_text(topic)
        emit({"topic": topic or "overview", "text": text, "topics": integrations.topics()}, text, as_json)
