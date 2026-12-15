import os
import sys
from typing import Annotated

import typer

from tasker.cli.common import JsonOption, TaskerTyper, YesOption, current_context
from tasker.cli.output import confirm, emit
from tasker.core import plans_migration
from tasker.core.doctor import forget_paths, missing_paths, run_checks
from tasker.core.plans_migration import data_root_format

SYMBOLS = {"ok": "✓", "warn": "!", "error": "✗"}
COLORS = {"ok": "green", "warn": "yellow", "error": "red"}


def _paint(text: str, status: str | None = None, **style) -> str:
    """Colored text; `typer.echo` drops the colors when stdout is not a terminal, and NO_COLOR turns them off."""
    if os.environ.get("NO_COLOR"):
        return text
    return typer.style(text, fg=COLORS.get(status or ""), **style)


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
        migrate: Annotated[
            bool,
            typer.Option(
                "--migrate",
                help="Upgrade the data folder to this version's format first and report what changed (other commands "
                "do it when needed; `tasker upgrade` runs this). Without it, doctor only warns.",
            ),
        ] = False,
        yes: YesOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Check the database, data root, project folders, repository links, snapshots, and integrations.

        Exits with 1 when a check fails with an error; warnings keep the exit code 0.
        """
        ctx = current_context()
        ctx.upgrade_data = migrate  # without --migrate, doctor only reports that the data folder needs upgrading
        lines = []
        migration = _migrate(ctx, lines) if migrate else None
        forgotten = _forget_missing(ctx, yes, as_json, lines) if fix and ctx.initialized else None
        checks = run_checks(ctx, fix=fix)
        summary = {status: sum(check.status == status for check in checks) for status in SYMBOLS}
        for check in checks:
            label = _paint(f"{SYMBOLS[check.status]} {check.name}", check.status, bold=True)
            lines.append(f"{label}: {check.message}")
            if check.hint:
                lines.append(_paint(f"  {check.hint}", dim=True))
        worst = "error" if summary["error"] else "warn" if summary["warn"] else "ok"
        lines.append(_paint(f"{summary['error']} error(s), {summary['warn']} warning(s).", worst, bold=True))
        data = {"checks": [check.to_dict() for check in checks], "summary": summary}
        if migration is not None:
            data["migration"] = migration
        if forgotten is not None:
            data["forgotten"] = forgotten
        emit(data, "\n".join(lines), as_json)
        if summary["error"]:
            raise typer.Exit(1)


def _migrate(ctx, lines: list[str]) -> list[str]:
    """Run the data folder upgrade now and report it here instead of as notices."""
    if not ctx.initialized:
        return []
    before = data_root_format(ctx.data_root)
    _ = ctx.conn  # opening the database upgrades the data folder when it needs it
    report, ctx.notices[:] = list(ctx.notices), []
    after = data_root_format(ctx.data_root)
    if report == [plans_migration.MISMATCH]:
        lines.append(_paint(f"Data folder not upgraded: {report[0]}", "error", bold=True))
    elif report:
        lines.append(_paint("Data folder upgraded:", "ok", bold=True))
        lines.extend(f"  {line}" for line in report)
    elif after != before:
        lines.append(_paint(f"Data folder upgraded to format {after}; nothing to move.", "ok", bold=True))
    else:
        lines.append(f"Data folder is up to date (format {after}).")
    return report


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
