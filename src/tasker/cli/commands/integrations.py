from pathlib import Path
from typing import Annotated

import typer

from tasker.cli.common import JsonOption, TaskerTyper, YesOption
from tasker.cli.output import confirm, emit
from tasker.core.errors import UsageError
from tasker.integrations import install as integrations
from tasker.integrations.harnesses import harness_names

HarnessArgument = Annotated[list[str] | None, typer.Argument(help=f"Harnesses: {', '.join(harness_names())}.")]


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
        yes: YesOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Install the tasker skill and global instructions into coding agents (default: all detected)."""

        def ask(question: str) -> bool:
            try:
                return confirm(question, yes)
            except UsageError:
                return False

        reports = integrations.install(harnesses, link=link, instructions=not no_instructions, confirm=ask)
        lines = _report_lines(reports)
        if not all(report["error"] for report in reports):
            lines.append("Next: start a new agent session so that it loads the tasker skill.")
        emit({"harnesses": reports}, "\n".join(lines), as_json)
        _exit_on_errors(reports)

    @app.command("uninstall")
    def uninstall(harnesses: HarnessArgument = None, as_json: JsonOption = False) -> None:
        """Remove the tasker skill and global instructions from coding agents (default: wherever installed)."""
        reports = integrations.uninstall(harnesses)
        lines = _report_lines(reports) or ["tasker is not installed in any harness."]
        emit({"harnesses": reports}, "\n".join(lines), as_json)
        _exit_on_errors(reports)

    @app.command("instructions")
    def instructions(
        topic: Annotated[str | None, typer.Argument(help="Topic. Default: the overview.")] = None,
        as_json: JsonOption = False,
    ) -> None:
        """Print the agent workflow for tasker."""
        text = integrations.instructions_text(topic)
        emit({"topic": topic or "overview", "text": text, "topics": integrations.topics()}, text, as_json)
