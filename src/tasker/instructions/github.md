# GitHub

tasker uses `gh` and its authentication. Nothing is linked or closed automatically.

- **Task from an issue**: `tasker add task --from-issue <url | owner/repo#N | #N> [--priority …] [--severity …]`
  (`#N` is an issue of the current repository; the title comes from the issue). Ask for priority and severity. An
  issue that is already tracked is reported. If its repository is not attached to a project, the command fails
  with similar projects: ask the user, then re-run with `-p <project>` to attach it.
- **Issue from an item**: run `tasker issue create <id> [--repo owner/repo] [--label <label>] --dry-run` first and
  show the preview to the user: item bodies can hold personal operational details. Create the issue (without
  `--dry-run`) only after approval.
- **Link existing**: `tasker link <id> issue <ref>`, `tasker link <id> pr <ref>`.
- **Pull requests**: when you open a pull request for a task with a linked issue, add `Fixes #N` to its body.
- `tasker done` never touches GitHub; issues are closed by pull requests. `tasker cancel` closes linked open
  issues as "not planned" and asks first; tell the user which issues will be closed, then pass `--yes`, or
  `--keep-issues` to leave them open.
- `tasker context` lists tasks whose issue is already closed or whose pull request is merged. Ask before marking
  them done. `--offline` skips GitHub in `context` and `show`.
