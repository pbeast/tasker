from typing import Annotated

import typer

from tasker.cli.common import JsonOption, TaskerTyper, current_context
from tasker.cli.output import emit
from tasker.core import items as core
from tasker.core.session_name import name_session
from tasker.core.views import item_dicts


def register(app: TaskerTyper) -> None:
    session = TaskerTyper(
        name="session", help="Name the terminal tab and the agent session after an item.", no_args_is_help=True
    )
    app.add_typer(session)

    @session.command("name")
    def name(
        item_id: Annotated[str, typer.Argument(help="Item ID, for example T-12 or 12.")],
        as_json: JsonOption = False,
    ) -> None:
        """Name the terminal tab and the agent session after an item, without changing the item."""
        ctx = current_context()
        item = core.get_item(ctx, item_id)
        result = name_session(ctx, item, force=True)
        renamed = result["renamed"]
        line = f'Session named "{result["session_name"]}"'
        if renamed and renamed["ok"]:
            line += f" (tab renamed via {renamed['via']})"
        elif renamed:
            line += f" (renaming the tab via {renamed['via']} failed: {renamed['error']})"
        emit(result | {"item": item_dicts(ctx, [item])[0]}, line, as_json)
