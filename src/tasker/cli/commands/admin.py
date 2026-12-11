import shlex
import sys
from pathlib import Path
from typing import Annotated

import typer

from tasker.cli.common import JsonOption, TaskerTyper, YesOption, current_context
from tasker.cli.output import confirm, emit
from tasker.core.backup import restore as restore_snapshot
from tasker.core.errors import UsageError
from tasker.core.init import init_data_root, inspect_folder


def register(app: TaskerTyper) -> None:
    @app.command("init")
    def init(
        path: Annotated[
            Path | None, typer.Argument(help="Folder to use as the tasker data root. Default: the current folder.")
        ] = None,
        switch: Annotated[bool, typer.Option("--switch", help="Replace the configured data root.")] = False,
        restore: Annotated[
            bool | None,
            typer.Option("--restore/--no-restore", help="Restore the newest snapshot when the local database is new."),
        ] = None,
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

        data = result.to_dict()
        lines = [f"Data root: {result.data_root} ({'adopted' if result.adopted else 'initialized'})"]
        if result.switched_from:
            lines.append(f"Switched from: {result.switched_from}")
        if result.created:
            lines.append("Created: " + ", ".join(result.created))
        candidate = result.restore_candidate
        if candidate:
            if restore is None and not as_json and sys.stdin.isatty():
                restore = confirm(f"The data root has snapshots. Restore the newest one ({candidate.name})?", yes=False)
            data["restored"] = None
            if restore:
                data["restored"] = restore_snapshot(ctx, candidate)
                lines.append(f"Restored the database from {candidate}.")
            elif restore is False:
                lines.append(f"Kept the new empty database; newest snapshot: {candidate}.")
            else:
                data["hint"] = f"Run `tasker init {shlex.quote(str(result.data_root))} --restore` to restore it."
                lines.append(f"The data root has snapshots (newest: {candidate.name}). {data['hint']}")
        elif restore:
            data["restored"] = None
            lines.append("Nothing restored: the local database already has data or the data root has no snapshots.")
        lines.append("Next: run `tasker install` to add the tasker skill to your coding agents.")
        emit(data, "\n".join(lines), as_json)
