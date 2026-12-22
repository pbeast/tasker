# Attachments

Attachments are files that belong to an item (a task or an idea, open or closed): screenshots, exports, specs,
sample data. Each item has its own folder in the tasker data root; attaching copies a file there, and the original
stays where it was. Attachments never live in git.

- `tasker attachment add <id> <file>` copies the file; `--name <name>` names the copy. A taken name gets a number
  (`mockup-1.png`); `--force` replaces the existing attachment instead, so ask the user before using it.
- `tasker attachment list <id>` lists the files with their paths; `tasker show <id>` lists them too.
- `tasker attachment path <id> <name>` prints the absolute path, for reading the file.
- `tasker attachment move <id> <name> <other id>` moves an attachment to another item; a taken name gets a number.
- `tasker attachment remove <id> <name>` deletes the copy; it cannot be undone, so remove only what the user asked for.
- Attachments stay with their item when it moves to another project or becomes a task, an idea, or a project, and
  when it is closed, unless `tasker done` or `tasker cancel` gets `--delete-attachments` (ask the user first).
- Project-wide reference material that belongs to no item goes to the project's folder in the data root
  (`projects/<slug>/`) and is referenced by path from a memory (see `tasker instructions memory`).
