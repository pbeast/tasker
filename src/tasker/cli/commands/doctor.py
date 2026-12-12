import sys
from typing import Annotated

import typer

from tasker.cli.common import JsonOption, TaskerTyper, YesOption, current_context
from tasker.cli.output import confirm, emit
from tasker.core.doctor import forget_paths, missing_paths, run_checks

SYMBOLS = {"ok": "✓", "warn": "!", "error": "✗"}


def register(app: TaskerTyper) -> None:
    @app.command("doctor")
    def doctor(
        fix: Annotated[
            bool,
            typer.Option(
                "--fix",
                help="Create missing links, exclude entries, and project folders; forget clone paths and workspace "
                "files that no longer exist (asks first).",
            ),
        ] = False,
        yes: YesOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Check the database, data root, project folders, repository links, snapshots, and integrations.

        Exits with 1 when a check fails with an error; warnings keep the exit code 0.
        """
        ctx = current_context()
        lines = []
        forgotten = _forget_missing(ctx, yes, as_json, lines) if fix and ctx.initialized else None
        checks = run_checks(ctx, fix=fix)
        summary = {status: sum(check.status == status for check in checks) for status in SYMBOLS}
        for check in checks:
            lines.append(f"{SYMBOLS[check.status]} {check.name}: {check.message}")
            if check.hint:
                lines.append(f"  {check.hint}")
        lines.append(f"{summary['error']} error(s), {summary['warn']} warning(s).")
        data = {"checks": [check.to_dict() for check in checks], "summary": summary}
        if forgotten is not None:
            data["forgotten"] = forgotten
        emit(data, "\n".join(lines), as_json)
        if summary["error"]:
            raise typer.Exit(1)


def _forget_missing(ctx, yes: bool, as_json: bool, lines: list[str]) -> dict[str, list[str]]:
    missing = missing_paths(ctx)
    listed = missing["clones"] + missing["workspaces"]
    if not listed:
        return {"clones": [], "workspaces": []}
    question = "Forget these paths that no longer exist?\n" + "\n".join(f"  {path}" for path in listed)
    if not yes and (as_json or not sys.stdin.isatty()):
        lines.append(f"Not forgotten ({len(listed)} missing path(s)): re-run with --fix --yes to forget them.")
        return {"clones": [], "workspaces": []}
    if not confirm(question, yes):
        lines.append("Missing paths kept.")
        return {"clones": [], "workspaces": []}
    forget_paths(ctx, missing)
    lines.extend(f"Forgot {path}." for path in listed)
    return missing
