import os
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from tasker.cli import completion
from tasker.cli.common import ItemArgument, JsonOption, TaskerTyper, _finish_context, current_context
from tasker.cli.output import emit
from tasker.core.views import item_dicts
from tasker.core.work import name_tab_here, prepare_work, remember_harness
from tasker.integrations.terminals import detect_launcher, launcher_label, open_tab


def exec_agent(folder: Path, argv: list[str]) -> NoReturn:
    """Replace tasker with the agent, in the item's folder."""
    os.chdir(folder)
    os.execvp(argv[0], argv)


def _home_relative(path: Path) -> str:
    try:
        return f"~/{path.relative_to(Path.home())}"
    except ValueError:
        return str(path)


def register(app: TaskerTyper) -> None:
    @app.command("work")
    def work(
        item_id: ItemArgument,
        harness: Annotated[
            str | None,
            typer.Option(
                "--harness",
                autocompletion=completion.harnesses,
                help="claude, codex, copilot, or opencode. Default: [work] harness, else the "
                "last one used, else the only one installed.",
            ),
        ] = None,
        here: Annotated[
            bool, typer.Option("--here", help="Run the agent in this terminal instead of a new tab.")
        ] = False,
        as_json: JsonOption = False,
    ) -> None:
        """Open a coding agent on an item: in a new Rex or cmux tab, else in this terminal.

        The agent starts in the item's repository with a prompt that loads the item and discusses it with you
        before any code changes.
        """
        ctx = current_context()
        launch = prepare_work(ctx, item_id, harness)
        launcher = "here" if here else detect_launcher(ctx.env)
        remember_harness(ctx, launch.harness.name)
        if launcher == "here":
            name_tab_here(ctx, launch)
            _finish_context()
            exec_agent(launch.folder, launch.argv)
            return
        open_tab(launcher, launch, ctx.env)
        data = {
            "item": item_dicts(ctx, [launch.item])[0],
            "launcher": launcher,
            "harness": launch.harness.name,
            "folder": str(launch.folder),
            "session_name": launch.name,
        }
        line = (
            f"Opened {launch.item.ref} in {launcher_label(launcher)} with {launch.harness.display} "
            f"({_home_relative(launch.folder)})"
        )
        emit(data, line, as_json)
