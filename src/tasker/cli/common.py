import functools
from collections.abc import Callable
from typing import Annotated, Any

import typer

from tasker.cli.output import emit_error
from tasker.core.backup import maybe_snapshot
from tasker.core.context import Context
from tasker.core.errors import TaskerError

JsonOption = Annotated[bool, typer.Option("--json", help="Print machine-readable JSON.")]
ProjectOption = Annotated[
    str | None, typer.Option("--project", "-p", help="Project slug. Default: resolved from the current directory.")
]
YesOption = Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")]

context_factory: Callable[[], Context] = Context.create
context_setup: list[Callable[[Context], None]] = [lambda ctx: ctx.after_write.append(maybe_snapshot)]
_current: Context | None = None


def current_context() -> Context:
    global _current
    if _current is None:
        _current = context_factory()
        for setup in context_setup:
            setup(_current)
    return _current


def _finish_context() -> None:
    global _current
    if _current is not None:
        try:
            _current.finish()
        finally:
            _current = None


def _run_command(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        as_json = bool(kwargs.get("as_json"))
        try:
            return fn(*args, **kwargs)
        except TaskerError as error:
            emit_error(error, as_json)
            raise typer.Exit(error.exit_code) from None
        finally:
            _finish_context()

    return wrapper


class TaskerTyper(typer.Typer):
    """Typer whose commands map TaskerError to exit codes and close the context after each command."""

    def command(self, *args: Any, **kwargs: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        register = super().command(*args, **kwargs)

        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            register(_run_command(fn))
            return fn

        return decorator
