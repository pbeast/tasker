import re
from importlib.resources import files

import pytest
import typer.main

from tasker.cli.app import app
from tasker.integrations.install import INSTRUCTIONS_BLOCK, instructions_text, topics

COMMAND_SPAN = re.compile(r"`(tasker [^`]+)`")
ROOT = typer.main.get_command(app)


def documents() -> dict[str, str]:
    texts = {f"instructions/{topic}.md": instructions_text(topic) for topic in topics()}
    texts["skill/SKILL.md"] = (files("tasker") / "skill" / "SKILL.md").read_text(encoding="utf-8")
    texts["instructions block"] = INSTRUCTIONS_BLOCK
    return texts


def mentioned_commands() -> list[tuple[str, str]]:
    return [(name, span) for name, text in documents().items() for span in COMMAND_SPAN.findall(text)]


def options_of(command) -> set[str]:
    return {opt for param in command.params for opt in [*param.opts, *getattr(param, "secondary_opts", [])]}


def check(span: str) -> list[str]:
    words = re.sub(r"[\[\]…]", " ", span).split()[1:]
    commands = [ROOT]
    position = 0
    while position < len(words) and all(hasattr(command, "commands") for command in commands):
        names = words[position].split("|")
        if not all(name in commands[0].commands for name in names):
            break
        commands = [commands[0].commands[name] for name in names]
        position += 1
    problems = []
    if commands == [ROOT]:
        return [f"unknown command in `{span}`"]
    group_reached = any(hasattr(command, "commands") for command in commands)
    if group_reached and position < len(words) and not words[position].startswith(("-", "<")):
        return [f"unknown subcommand {words[position]} in `{span}`"]
    for word in words[position:]:
        for option in re.findall(r"(?<![\w-])(--?[a-z][\w-]*)", word):
            if not all(option in options_of(command) for command in commands):
                problems.append(f"unknown option {option} in `{span}`")
    if [command.name for command in commands] == ["instructions"]:
        topic = next((word for word in words[position:] if not word.startswith(("<", "-"))), None)
        if topic is not None and topic not in topics():
            problems.append(f"unknown topic {topic} in `{span}`")
    return problems


def test_documents_mention_commands():
    assert len(mentioned_commands()) > 50


@pytest.mark.parametrize(("document", "span"), mentioned_commands())
def test_mentioned_command_exists(document, span):
    assert check(span) == [], document


def test_overview_lists_every_topic():
    overview = instructions_text("overview")
    assert [topic for topic in topics() if topic != "overview" and f"`{topic}`" not in overview] == []
