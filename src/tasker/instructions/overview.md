# tasker

tasker is the central registry of tasks, ideas, plans, and project memory. Work with it through the `tasker`
CLI.

## 1. Orient

Run `tasker where` to see the project of the current directory and the rule that matched.

When the project is unknown, offer the user three choices:

- attach this repository to an existing project (`tasker project attach -p <slug>`); suggest likely matches by
  name from `tasker project list`;
- create a new project (see `tasker instructions projects`);
- continue with global ideas only.

## 2. Context and memory

- Run `tasker context` at the start of task-related work: the project's memory (Critical and High memories in full,
  an index of the others), current tasks, backlog summary, and hints about linked issues.
- tasker is the project memory: save what you learn about the project there, not in your own memory. Follow the
  memories of kind `instruction`. See `tasker instructions memory`.

## 3. Rules

- Use the CLI only; never read or write the tasker database directly.
- Add `--json` when you need to parse the output.
- Never commit tasker files or links (`docs/plans`, `.tasker`).
- After every write, report the item IDs (`T-<id>`) and what changed.
- Ask before guessing priority or severity.
- When the user asks for significant work that no item tracks (a feature or behaviour change, a fix beyond a
  one-liner, work that will need its own branch or pull request), offer to create a task for it before starting;
  see "Offering a task" in `tasker instructions items`.
- When tasker prints a `notice:` line about a new version, or `tasker context` reports `update`, tell the user once
  per session, with the upgrade command. Don't upgrade tasker unless the user asks.

## Topics

Run `tasker instructions <topic>` when the work needs it:

- `items`: add tasks and ideas, transitions, closing, ambiguous references.
- `projects`: start working on an idea, create projects, attach repositories, import workspaces.
- `plans`: create plans, file plans from `docs/plans`, research for global ideas, move plans between items.
- `memory`: save, change, search, and delete memories; optimization; converting `context.md`.
- `attachments`: copy files into an item's folder, list, read, and remove them.
- `github`: tasks from issues, issues from items, `Fixes #N` in pull requests.
- `migration`: one-time import of `CurrentWork.md` and `Backlog.md`.
