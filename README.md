# tasker

A central registry of tasks, ideas, plans, and project context, shared by you and your coding agents across all
repositories.

- Tasks belong to projects; ideas belong to a project or are global. An idea can become a task or a new project,
  and a task can become an idea again, keeping its ID and history.
- A project has zero or more repositories; tasker finds the project from the repository you are in.
- Plans and project context live in one data folder, outside git, and are linked into each repository.
- Agents (Codex, Claude Code, Copilot CLI, opencode) use it through a skill installed by `tasker install`.

## Install

```sh
uv tool install git+https://github.com/pbeast/tasker.git
```

For development: `uv tool install --editable .` in a clone.

## First steps

```sh
cd <folder that should hold tasker data>
tasker init
tasker install
```
