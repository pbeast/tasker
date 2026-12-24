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

Tests run in parallel on every CPU core (`pytest-xdist`, `-n auto` in `pyproject.toml`), so each test must keep its
state in its own temporary folders, as the fixtures above do. Pass `-n 0` to run them in one process, for example
with `--pdb`. TUI tests turn Textual's animations off, because pilot key presses wait for them to finish.

## Releases

Every pull request into `master` that changes more than documentation is a release:

1. Add one of the labels `major`, `minor`, or `patch`.
2. The **Version bump** workflow (`.github/workflows/version-bump.yml`) commits `Bump version to X.Y.Z` to the
   branch: master's version bumped by the label, in `pyproject.toml` and `uv.lock`. It pushes with the
   `VERSION_BUMP_TOKEN` secret, a fine-grained token with contents: write on this repository, because commits pushed
   with `GITHUB_TOKEN` don't start CI. When the token expires the workflow fails; replace the secret.
3. The **Version** workflow (`.github/workflows/version.yml`) reports the commit status `version`, which `master`
   requires: pending until the branch has exactly one bump label and that version, then success. It never fails for a
   missing bump, so nobody is mailed. Changing the label, or updating the branch after master's version changed, makes
   the Version bump workflow commit again. The Version workflow always runs from `master`, so a pull request that
   changes it doesn't test it.
4. When the pull request is merged, the **Release** workflow (`.github/workflows/release.yml`) creates the tag
   `vX.Y.Z` and a GitHub release with generated notes. Merges that keep the version create nothing.

Pull requests that only touch `README.md`, `AGENTS.md`, `docs/`, `LICENSE`, `SECURITY.md`, or `.github/CODEOWNERS` need no label.
Pull requests into other branches need no label either and are never bumped: work that spans several tasks and ships
as one release collects its pull requests on an umbrella branch, and the umbrella's pull request into `master` takes
the label.
Pull requests from forks are not bumped by the workflow: run `uv run python scripts/bump_version.py set X.Y.Z`. When
updating a branch conflicts on the version in `pyproject.toml` or `uv.lock`, take master's side; the workflow bumps
again.

Installed tasker checks for new releases; see [Update check](configuration.md#update-check).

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
scripts/           tui_screenshot.py renders the docs/images/tui*.svg screenshots; bump_version.py sets the version (see Releases)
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
- `docs/cli.md` is generated from the Typer application by `scripts/cli_docs.py` (Typer's `utils docs` output with
  full command summaries that link to their sections); a test fails when it is out of date. Regenerate it with:

  ```sh
  uv run python scripts/cli_docs.py
  ```

- `docs/images/tui.svg`, `tui-bottom.svg`, and `tui-memory.svg` are rendered by `uv run python scripts/tui_screenshot.py`.

## Conventions

- Python 3.12, ruff with a line length of 120.
- Comments only where the code can't say why; none in tests.
- Business rules live in `tasker.core`; the CLI and the TUI only call it.
