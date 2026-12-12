# Development

## Setup

```sh
git clone https://github.com/pbeast/tasker.git
cd tasker
uv sync
uv run tasker --help
uv tool install --editable .     # a `tasker` command that runs this checkout
tasker install --link            # agent skills that follow this checkout
```

## Checks

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

All three must pass before a commit. Tests never touch your real `~/.tasker`, data root, agent configuration, or
GitHub: an autouse fixture points `HOME` and `TASKER_HOME` at temporary folders, isolates git configuration, and
replaces the GitHub adapter with one that refuses every call; tests that need GitHub use a fake.

## Code layout

```
src/tasker/
  core/            all rules: models, database, items, projects, resolution, plans, links, backup, GitHub
  cli/             Typer commands: parse input, call the core, print Markdown or JSON
  integrations/    agent harness table, skill installation, managed instruction blocks
  instructions/    the agent workflow printed by `tasker instructions`
  skill/           the SKILL.md template
  tui/             the Textual application (imported only by `tasker tui`)
tests/             mirrors src/: core/, cli/, integrations/, github/, tui/
scripts/           tui_screenshot.py renders docs/images/tui.svg
docs/              this documentation
```

### Core

- **Context** (`core/context.py`): one object per command with the configuration, the database connection, the
  clock, and the GitHub adapter. Tests replace any of them.
- **Writes** go through `with ctx.write() as conn:`, a transaction that also marks the command as a write, so that the
  automatic snapshot runs when it finishes. A status change and its history event are written in the same
  transaction.
- **Errors** are `TaskerError` subclasses that carry the exit code, a hint, and candidates
  (`core/errors.py`); the CLI turns them into messages or JSON.
- **The database** (`core/migrations/*.sql`) enforces the model's rules with constraints and triggers as well; the
  schema version is `PRAGMA user_version`, and migrations run on connect.
- **GitHub** is reached through a small protocol (`core/github.py`) implemented by `GhCli` with the `gh` command.

### CLI

Commands are registered by the modules listed in `cli/commands/__init__.py`. `TaskerTyper` wraps every command so
that `TaskerError` becomes the right exit code and the context is closed (and snapshotted) afterwards. Every command
takes `--json`.

Plain commands must start fast: the TUI imports Textual only inside `tasker tui`, and a test checks that importing the
CLI doesn't import Textual.

### Instructions and references

- `instructions/*.md` must only mention commands and options that exist; a test parses every `tasker …` in them,
  in the skill, and in the instruction block, and checks it against the Typer application.
- `docs/cli.md` is generated from the Typer application; a test fails when it is out of date. Regenerate it with:

  ```sh
  uv run python -m typer tasker.cli.app utils docs --name tasker --output docs/cli.md
  ```

- `docs/images/tui.svg` is rendered by `uv run python scripts/tui_screenshot.py`.

## Conventions

- Python 3.12, ruff with a line length of 120.
- Comments only where the code can't say why; none in tests.
- Business rules live in `tasker.core`; the CLI and the TUI only call it.
