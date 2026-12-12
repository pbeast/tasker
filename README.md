# tasker

A central registry of tasks, ideas, plans, and project context, shared by you and your coding agents across all
your repositories.

![tasker tui](docs/images/tui.svg)

Per-repository `TODO.md` files and backlog notes don't travel: they are scattered over many repositories, they
can't hold ideas that don't belong to any repository yet, and every agent session reads and rewrites them in its
own way. tasker keeps all of it in one place on your machine:

- **Tasks and ideas.** Tasks belong to a project; ideas belong to a project or are global. An item keeps its ID
  (`T-12`) and history when it moves: from the backlog to current work, from an idea to a task, from one project to
  another, from an idea to a new project, or back to a global idea.
- **Projects and repositories.** A project has zero or more repositories. tasker finds the project from the folder
  you are in (git remote, first commit, known clone paths, or a VS Code workspace).
- **Plans and context outside git.** Design documents, plans, and research notes live in one data folder and are
  linked to their items; every clone gets a `docs/plans` link to them. Each project has a `context.md` for what
  agents and you need to know but shouldn't commit.
- **Backed up with every change.** The database stays on the local disk; after every change, a consistent snapshot
  goes to the data folder. Put that folder in OneDrive, Dropbox, or iCloud Drive, and a new machine restores
  everything with `tasker init --restore`.
- **Built for agents.** `tasker install` adds a skill and a short global instruction to Codex, Claude Code, Copilot
  CLI, and opencode. Agents run `tasker context` at the start of work and record tasks through the CLI, with
  `--json` output and fixed exit codes.
- **GitHub.** Create a task from an issue or an issue from a task, close linked issues when a task is cancelled, see
  issue and pull request states, and create repositories for new projects (through `gh`).
- **A terminal UI** for browsing, triage, and editing, which refreshes live when agents change things.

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
