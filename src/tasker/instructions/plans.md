# Plans

A plan is a Markdown file: a design, research notes, or an implementation plan. Plans live in the tasker data
root, never in git, and are linked to items.

- In a linked repository, `docs/plans/` points to the project's plans folder. After writing a plan there (for
  example `docs/plans/YYYY-MM-DD-<topic>-design.md`), link it: `tasker plan link <id> <file>`.
- When the work needs a plan and none exists, offer to create one: `tasker plan new "<title>" --item <id>`
  creates the file in the item's plans folder and links it.
- Research for a global idea goes to the idea's plans folder: `tasker plan new "<title>" --item <idea id>`.
- `tasker plan list` lists plans; `tasker plan unlink <id> <file>` removes a link; `tasker plan path <file>` prints
  the absolute path of a plan, for reading or editing it.
- Closing an item (`tasker done`, `tasker cancel`) moves its linked plans to `executed/`, except plans that another
  open item still links. `tasker plan done <file>` moves any other plan by hand.
- Plans follow their item: `move`, `to-task`, `to-idea --global`, and `project new --from-idea` move linked plan files
  to the new plans folder. If a plan is also linked to other items, the command fails and lists them; ask the user,
  then re-run with `--plans move` (other items lose the link) or `--plans copy`.
- Never commit plans.
