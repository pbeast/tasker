from typing import Annotated

import typer

from tasker.cli.common import JsonOption, TaskerTyper, current_context
from tasker.cli.output import emit
from tasker.core.doctor import run_checks

SYMBOLS = {"ok": "✓", "warn": "!", "error": "✗"}


def register(app: TaskerTyper) -> None:
    @app.command("doctor")
    def doctor(
        fix: Annotated[
            bool, typer.Option("--fix", help="Create missing links, exclude entries, and project folders.")
        ] = False,
        as_json: JsonOption = False,
    ) -> None:
        """Check the database, data root, project folders, repository links, snapshots, and integrations.

        Exits with 1 when a check fails with an error; warnings keep the exit code 0.
        """
        checks = run_checks(current_context(), fix=fix)
        summary = {status: sum(check.status == status for check in checks) for status in SYMBOLS}
        lines = []
        for check in checks:
            lines.append(f"{SYMBOLS[check.status]} {check.name}: {check.message}")
            if check.hint:
                lines.append(f"  {check.hint}")
        lines.append(f"{summary['error']} error(s), {summary['warn']} warning(s).")
        emit({"checks": [check.to_dict() for check in checks], "summary": summary}, "\n".join(lines), as_json)
        if summary["error"]:
            raise typer.Exit(1)
