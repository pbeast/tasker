from tasker.cli.common import ProjectOption, TaskerTyper, current_context
from tasker.core.errors import Ambiguous
from tasker.core.resolve import resolve_project


def register(app: TaskerTyper) -> None:
    @app.command("tui", update_notice=False)
    def tui(project: ProjectOption = None) -> None:
        """Open the terminal UI."""
        from tasker.tui.app import TaskerApp

        ctx = current_context()
        try:
            resolved = resolve_project(ctx, project).project
        except Ambiguous:
            resolved = None
        if resolved is None:
            TaskerApp(ctx, unresolved=ctx.cwd).run()
        else:
            TaskerApp(ctx, project=resolved.slug).run()
