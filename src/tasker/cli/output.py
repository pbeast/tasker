import json
import sys
from typing import Any

import typer

from tasker.core.errors import TaskerError, UsageError


def print_json(data: Any) -> None:
    typer.echo(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def emit(data: Any, markdown: str, as_json: bool) -> None:
    if as_json:
        print_json(data)
    else:
        typer.echo(markdown.rstrip("\n"))


def emit_error(error: TaskerError, as_json: bool) -> None:
    if as_json:
        print_json(error.to_dict())
        return
    lines = [f"error: {error.message}"]
    for candidate in error.candidates:
        lines.append("  - " + ", ".join(f"{key}: {value}" for key, value in candidate.items()))
    if error.hint:
        lines.append(error.hint)
    typer.echo("\n".join(lines), err=True)


def warn(message: str) -> None:
    typer.echo(f"warning: {message}", err=True)


def interactive() -> bool:
    return sys.stdin.isatty()


def confirm(question: str, yes: bool) -> bool:
    if yes:
        return True
    if not interactive():
        raise UsageError(f"{question} Confirmation needed.", hint="Re-run with --yes to confirm.")
    return typer.confirm(question, default=False)
