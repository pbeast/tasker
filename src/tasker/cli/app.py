import importlib
from typing import Annotated

import typer
from typer.completion import completion_init

from tasker import __version__
from tasker.cli.commands import MODULES
from tasker.cli.common import TaskerTyper

app = TaskerTyper(
    name="tasker",
    help="Central registry of tasks, ideas, plans, and project context.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"tasker {__version__}")
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show the version and exit.")
    ] = False,
) -> None:
    pass


completion_init()

for _name in MODULES:
    importlib.import_module(f"tasker.cli.commands.{_name}").register(app)


def main() -> None:
    app(prog_name="tasker")
