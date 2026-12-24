import functools
import os
from collections.abc import Callable
from typing import Annotated, Any

import typer

import tasker
from tasker.cli import completion
from tasker.cli.output import emit_error
from tasker.core.backup import maybe_snapshot
from tasker.core.config import load_config, tasker_home
from tasker.core.context import Context, utc_now
from tasker.core.errors import TaskerError
from tasker.core.updates import UpdateChecker

JsonOption = Annotated[bool, typer.Option("--json", help="Print machine-readable JSON.")]
ProjectOption = Annotated[
    str | None,
    typer.Option(
        "--project",
        "-p",
        help="Project slug. Default: resolved from the current directory.",
        autocompletion=completion.projects,
    ),
]
_ITEM_HELP = "Item ID, for example T-12 or 12."
ItemArgument = Annotated[str, typer.Argument(help=_ITEM_HELP, autocompletion=completion.open_items)]
AnyItemArgument = Annotated[str, typer.Argument(help=_ITEM_HELP, autocompletion=completion.any_items)]
ClosedItemArgument = Annotated[str, typer.Argument(help=_ITEM_HELP, autocompletion=completion.closed_items)]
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
            for notice in _current.notices:
                typer.echo(f"notice: {notice}", err=True)
            _current.finish()
        finally:
            _current = None


def print_update_notice() -> None:
    """A line on stderr when a newer tasker is known, at most once per check interval; never fails the command."""
    try:
        home = tasker_home()
        config = load_config(home)
        checker = UpdateChecker(
            home=home,
            interval_minutes=config.updates.check_interval_minutes,
            current=tasker.__version__,
            env=os.environ,
            clock=utc_now,
        )
        notice = checker.notice()
    except Exception:
        return
    if notice:
        typer.echo(notice, err=True)


def run_command(fn: Callable[..., Any], update_notice: bool = True) -> Callable[..., Any]:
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
            if update_notice:
                print_update_notice()

    return wrapper


class TaskerTyper(typer.Typer):
    """Typer whose commands map TaskerError to exit codes and close the context after each command."""

    def command(
        self, *args: Any, update_notice: bool = True, **kwargs: Any
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """`update_notice=False` for commands whose stderr is not read by a person or an agent (hooks, the TUI), and
        for `upgrade`, which would announce the version it just installed."""
        register = super().command(*args, **kwargs)

        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            register(run_command(fn, update_notice))
            return fn

        return decorator
