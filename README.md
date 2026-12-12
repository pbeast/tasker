# tasker

A central registry of tasks, ideas, plans, and project context, shared by you and your coding agents across all
your repositories.

## The problem

Coding agents do a lot of planning: they keep a backlog, write design documents and implementation plans, and need
to know things about a project that aren't in its code. Where that ends up today:

- **Scattered across repositories.** A `TODO.md` or `docs/plans` folder per repository means there is no single place
  to see what is going on across your projects, and nowhere to put an idea that doesn't belong to a repository yet.
- **Committed by accident.** Plans, backlog notes, and personal context ("the staging database is on host X") get
  committed alongside the code, or stay untracked and get lost.
- **Different every session.** Each agent (Codex, Claude Code, Copilot CLI, opencode) and each session reads and
  rewrites those files in its own way, so the next session starts from an unclear state.
- **Stuck on one machine.** Notes that live in a clone don't follow you to a new laptop.

## How tasker solves it

tasker is one registry on your machine, outside git, that you and your agents share through a CLI and a terminal UI.

| Problem | tasker |
|---|---|
| Scattered across repositories | One registry of projects, each with zero or more repositories. Tasks belong to a project; ideas belong to a project or are global. tasker finds the project from the folder you are in (git remote, first commit, known clone paths, or a VS Code workspace). |
| Committed by accident | Plans, design documents, and each project's `context.md` live in tasker's data folder, linked to their items. Every clone gets a `docs/plans` link to them that git ignores. |
| Different every session | Agents know how to use tasker as soon as it is installed: `tasker install` gives Codex, Claude Code, Copilot CLI, and opencode a skill and a short global instruction, so every agent follows the same workflow (see [Coding agents](docs/agents.md)). Agents record tasks and plans through the CLI, with `--json` output and fixed exit codes. Items keep their ID (`T-12`) and history when they move: backlog to current, idea to task, one project to another, idea to a new project. |
| Stuck on one machine | After every change, a consistent snapshot of the database goes to the data folder. Put that folder in OneDrive, Dropbox, or iCloud Drive, and `tasker init --restore` restores everything on a new machine. |

It also connects to GitHub through `gh`: create a task from an issue or an issue from a task, close linked issues
when a task is cancelled, see issue and pull request states, and create repositories for new projects. The terminal
UI is for browsing, triage, and editing, and refreshes live when agents change things.

![tasker tui](docs/images/tui.svg)

## Install

tasker needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/). GitHub features need the
[GitHub CLI](https://cli.github.com/) (`gh`).

```sh
uv tool install git+https://github.com/pbeast/tasker.git
```

## Quick start

```sh
# 1. Choose the folder that holds tasker's data (plans, context, backups); a synced folder works well.
mkdir -p ~/tasker-data && cd ~/tasker-data
tasker init

# 2. Connect your coding agents.
tasker install

# 3. Create a project and attach a repository.
tasker project new webshop --name "Web shop"
cd ~/code/storefront
tasker project attach -p webshop

# 4. Add work and look at it.
tasker add task "Checkout fails when the cart has a gift card" --type bug --severity Critical --priority High
tasker add idea "Gift wrapping as an add-on"
tasker context
tasker tui
```

From then on, an agent started in `~/code/storefront` reads the project context and records its work in tasker
instead of in repository files.

## Documentation

- [Getting started](docs/getting-started.md): installation, the data folder, agents, projects and repositories.
- [Concepts](docs/concepts.md): tasks and ideas, statuses, projects, plans, context, storage.
- [Coding agents](docs/agents.md): what `tasker install` changes and how agents use tasker.
- [GitHub](docs/github.md): issues, pull requests, and repositories.
- [Terminal UI](docs/tui.md): layout, keys, icons, and colours.
- [Configuration](docs/configuration.md): settings, environment variables, files, and `tasker doctor`.
- [CLI reference](docs/cli.md): every command and option.
- [Development](docs/development.md): code layout, tests, and conventions.

## License

[MIT](LICENSE)
