# Plans

A plan is a Markdown file: a design, research notes, or an implementation plan. Every plan belongs to one item and
lives in the item's plans folder in the tasker data root, never in git.

- When the work needs a plan and none exists, offer to create one: `tasker plan new "<title>" --item <id>` creates
  `YYYY-MM-DD-<title>.md` in the item's plans folder and prints its path; write the plan there.
- Research for a global idea goes to the idea's plans the same way: `tasker plan new "<title>" --item <idea id>`.
- In a linked repository, `docs/plans/` is the project's inbox. A plan written there (for example by another tool,
  as `docs/plans/YYYY-MM-DD-<topic>-design.md`) belongs to no item until you file it:
  `tasker plan link <id> <file>` moves it into the item's plans folder (a taken name gets a number). Do that right
  after writing it. `tasker plan list` lists the inbox; `tasker context` mentions files waiting there.
- `tasker show <id>` and `tasker plan list <id>` list an item's plans with their paths; `tasker plan path <id> <name>`
  prints one, for reading or editing it.
- `tasker plan move <id> <name> <other id>` moves a plan to another item; `tasker plan remove <id> <name>` deletes
  it (ask the user first; it cannot be undone).
- Plans stay with their item when it moves to another project, becomes a task, an idea, or a project, and when it is
  closed.
- Never commit plans.
