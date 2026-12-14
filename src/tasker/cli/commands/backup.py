from typing import Annotated

import typer

from tasker.cli import completion
from tasker.cli.common import JsonOption, TaskerTyper, YesOption, current_context, run_command
from tasker.cli.output import confirm, emit
from tasker.core import backup, files
from tasker.core.errors import UsageError


@run_command
def _snapshot_now(as_json: bool = False) -> None:
    ctx = current_context()
    path = backup.snapshot(ctx)
    if path is None:
        emit({"snapshot": None}, "Nothing to back up: the database does not exist yet.", as_json)
    else:
        emit({"snapshot": str(path)}, f"Snapshot: {path}", as_json)


def register(app: TaskerTyper) -> None:
    backup_app = TaskerTyper(name="backup", help="Snapshot the database.", invoke_without_command=True)
    app.add_typer(backup_app)

    @backup_app.callback()
    def snapshot(typer_ctx: typer.Context, as_json: JsonOption = False) -> None:
        """Create a database snapshot now; `backup list` shows existing snapshots."""
        if typer_ctx.invoked_subcommand is None:
            _snapshot_now(as_json=as_json)

    @backup_app.command("list")
    def list_snapshots(as_json: JsonOption = False) -> None:
        """List database snapshots, newest first."""
        ctx = current_context()
        snapshots = [item.to_dict() for item in backup.list_snapshots(ctx.data_root)]
        folder = files.backup_dir(ctx.data_root)
        lines = [f"Snapshots in {folder}:"] if snapshots else [f"No snapshots in {folder}."]
        lines += [f"- {item['name']}  {item['created_at']}  {item['size']} bytes" for item in snapshots]
        emit({"backup_dir": str(folder), "snapshots": snapshots}, "\n".join(lines), as_json)

    @app.command("restore")
    def restore(
        snapshot: Annotated[
            str,
            typer.Argument(
                help="Snapshot file path, or a file name in the backup folder.", autocompletion=completion.snapshots
            ),
        ],
        yes: YesOption = False,
        as_json: JsonOption = False,
    ) -> None:
        """Replace the database with a snapshot; the current database is kept as a pre-restore copy."""
        ctx = current_context()
        path = backup.resolve_snapshot(ctx, snapshot)
        backup.check_snapshot(path)
        question = (
            f"Replace the database {ctx.config.db_path} with {path}? "
            f"The current database will be copied to {ctx.config.home}/pre-restore-<timestamp>.db."
        )
        if not confirm(question, yes):
            raise UsageError("Restore cancelled.")
        result = backup.restore(ctx, path)
        lines = [f"Restored {result['database']} from {result['snapshot']}."]
        if result["pre_restore"]:
            lines.append(f"Previous database: {result['pre_restore']}")
        emit(result, "\n".join(lines), as_json)
