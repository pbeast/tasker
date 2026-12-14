"""Generate docs/cli.md from the Typer application.

    cli_docs.py [OUTPUT]                              write the reference to OUTPUT (default docs/cli.md)

Typer's `utils docs` output, except that each command list entry links to the command's section and shows the
command's whole summary instead of its first 45 characters. See docs/development.md.
"""

import re
import sys
from pathlib import Path

import typer
from typer._click import Context
from typer.cli import MARKUP_MODE_KEY, _parse_html, get_docs_for_click
from typer.core import TyperGroup

from tasker.cli.app import app

NAME = "tasker"
OUTPUT = Path(__file__).resolve().parent.parent / "docs" / "cli.md"
_HEADING = re.compile(r"^#+ `([^`]+)`$")
_ENTRY = re.compile(r"^\* `([^`]+)`: ")


def anchor(path: str) -> str:
    return re.sub(r"[^a-z0-9 _-]", "", path.lower()).replace(" ", "-")


def render() -> str:
    root = typer.main.get_command(app)
    with Context(root, info_name=NAME, obj={MARKUP_MODE_KEY: app.rich_markup_mode}) as ctx:
        text = get_docs_for_click(obj=root, ctx=ctx, name=NAME)
        rich = app.rich_markup_mode == "rich"
        lines, group, path = [], None, ""
        for line in text.strip().splitlines():
            if heading := _HEADING.match(line):
                path = heading.group(1)
                group = root
                for name in path.split()[1:]:
                    group = group.commands[name] if isinstance(group, TyperGroup) else None
            elif (entry := _ENTRY.match(line)) and isinstance(group, TyperGroup) and entry.group(1) in group.commands:
                name = entry.group(1)
                help_text = _parse_html(rich, group.commands[name].get_short_help_str(limit=sys.maxsize))
                line = f"* [`{name}`](#{anchor(f'{path} {name}')}): {help_text}"
            lines.append(line)
    return "\n".join(lines) + "\n"


def main() -> None:
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else OUTPUT
    output.write_text(render(), encoding="utf-8")


if __name__ == "__main__":
    main()
