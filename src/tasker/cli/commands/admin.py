from pathlib import Path
from typing import Annotated

import typer

from tasker.cli.common import JsonOption, TaskerTyper, YesOption, current_context
from tasker.cli.output import confirm, emit
from tasker.core.errors import UsageError
from tasker.core.init import init_data_root, inspect_folder


def register(app: TaskerTyper) -> None:
    @app.command("init")
    def init(
        path: Annotated[
            Path | None, typer.Argument(help="Folder to use as the tasker data root. Default: the current folder.")
        ] = None,
        switch: Annotated[bool, typer.Option("--switch", help="Replace the configured data root.")] = False,
        yes: YesOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Make a folder the tasker data root (the tasker repository)."""
        ctx = current_context()
        target = (path or ctx.cwd).expanduser().resolve()
        state = inspect_folder(target)
        confirmed = yes
        if state.needs_confirmation and not yes:
            listing = ", ".join(state.entries[:10]) + (" …" if len(state.entries) > 10 else "")
            if not confirm(f"{target} is not empty ({listing}). Use it as the tasker data root?", yes=False):
                raise UsageError("Initialization cancelled.")
            confirmed = True
        result = init_data_root(ctx, target, switch=switch, confirmed=confirmed)

        lines = [f"Data root: {result.data_root} ({'adopted' if result.adopted else 'initialized'})"]
        if result.switched_from:
            lines.append(f"Switched from: {result.switched_from}")
        if result.created:
            lines.append("Created: " + ", ".join(result.created))
        lines.append("Next: run `tasker install` to add the tasker skill to your coding agents.")
        emit(result.to_dict(), "\n".join(lines), as_json)
