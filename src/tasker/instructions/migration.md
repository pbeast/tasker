# Migration

One-time import of a project's `CurrentWork.md` and `Backlog.md` into tasker. Afterwards the files are deleted.

1. Run `tasker where`; the repository must belong to a project.
2. Read both files and build the mapping:
   - The `CurrentWork.md` header and its `## Reference` section → project memories, one per subject
     (see `tasker instructions memory`).
   - A `###` section whose checklist describes the steps of one piece of work → one current task; keep the
     checklist in the body.
   - A `###` section that lists independent items → one current task per item, with `--group` set to the section
     title.
   - `**#N**` in the text → an issue link on the item's repository (`tasker link <id> issue <ref>`).
   - `Backlog.md` records → backlog tasks with type (`bug` when a severity is given), severity, and priority.
   - Plans referenced from tasks → plan links (`tasker plan link <id> <file>`).
3. Present the full mapping to the user and wait for approval before writing anything.
4. Create the items and the memories, and add the links. Report the created IDs.
5. After the user confirms the result, delete `CurrentWork.md` and `Backlog.md`.
