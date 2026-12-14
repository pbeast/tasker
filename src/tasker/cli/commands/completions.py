import os
from typing import Annotated

import typer

from tasker.cli import completion
from tasker.cli.common import TaskerTyper


def register(app: TaskerTyper) -> None:
    @app.command("completions", update_notice=False)
    def completions(
        shell: Annotated[
            str | None,
            typer.Argument(
                help=f"{', '.join(completion.SHELLS)}. Default: the login shell ($SHELL).",
                autocompletion=completion.shells,
            ),
        ] = None,
    ) -> None:
        """Print the shell completion script, for example for `eval "$(tasker completions zsh)"` in ~/.zshrc."""
        typer.echo(completion.script(shell or completion.default_shell(os.environ.get("SHELL"))))
