# Items

A task belongs to a project. An idea belongs to a project or is global (`--global`). IDs are shown as `T-<id>`;
commands accept `T-12` and `12`.

## Offering a task

When the user asks for significant work and no item tracks it, offer to create a task before starting the work.

- Significant: a feature or behaviour change, a bug fix beyond a one-liner, or work that will need its own branch or
  pull request. Not significant: small edits, questions, and work a current item already covers.
- Search first (`tasker search "<text>"`). If an item matches, offer to start it (`tasker start <id>`) instead.
- Ask one question: offer the task, and ask only for the fields you can't derive (priority, and severity for bugs).
  When the user agrees, add it as below (`--current` when the work starts now) and report the ID.
- If the user declines, do the work without a task, and don't ask again about the same work.
- Work discovered while doing another item gets the same offer, with `--from <id>`.

## Adding

1. Search for duplicates first: `tasker search "<text>"`. If the item exists, update it with `tasker edit` instead.
2. Derive the fields from the conversation:
   - kind: `task` (work to do) or `idea` (not decided yet);
   - `--type`: `bug`, `feature`, `improvement`, or `chore`;
   - `--priority`: `High`, `Medium`, or `Low`;
   - `--severity`: `Critical`, `High`, `Medium`, or `Low`; bugs only;
   - `--group`: the section the task belongs to in the project (for example `Server`);
   - `--repo`: the repository, when the project has several.

   Ask when a field is unclear; never guess priority or severity.
3. Write a self-contained body: a reader without this conversation must understand the item. Pass it with
   `--body-file <file>` or `--body-file -` (standard input).
4. Run `tasker add task "<title>" …` (`--current` to start it right away) or `tasker add idea "<title>" …`.
5. Work discovered while doing another item: add `--from <id>`.
6. Report the new ID.

## Transitions

- `tasker start <id>`: backlog → current. `tasker defer <id>`: current → backlog.
- Run `tasker start <id>` whenever you pick up a task, also one that is already current: it names the terminal tab and
  the agent session after the task (`add task --current` and `to-task --current` do too). `tasker session name <id>`
  names them after any item without changing it. Where tasker has no hooks (Copilot CLI, opencode), tell the user:
  "Type `/rename <session_name>` to name this session" (`session_name` is in the `--json` output).
- `tasker done <id> --summary "<what was done>"`: always give a summary. Closes linked open issues as "completed" and
  asks first (see `tasker instructions github`). The item keeps its plans; its attachments stay too unless
  `--delete-attachments` deletes them (so does `cancel`); ask the user before passing it.
- `tasker cancel <id> --reason "<why not>"`: also closes linked open issues as "not planned". Check them with
  `tasker show <id>` and tell the user which issues will be closed before running it.
- `tasker reopen <id>`: done or cancelled → backlog (task) or open (idea).
- `tasker to-task <id> -p <project> [--current]`: idea → task.
- `tasker to-idea <id> [--global]`: task → idea; with `--global`, a task or an open project idea becomes a global
  idea.
- `tasker move <id> -p <project> [--repo <repo>]`: move to another project.
- Plans and attachments stay with their item in `to-task`, `to-idea`, and `move`.

## Changing items

- `tasker edit <id> [--title …] [--body-file …] [--type …] [--severity …] [--priority …] [--group …] [--repo …]`.
- `tasker link <id> issue|pr|branch|url <ref>` and `tasker unlink <id> <kind> <ref>`. Plans are not links; see
  `tasker instructions plans`.

## Finding items

`tasker list [task|idea] [--status <status>] [-p <project> | --global | --all]`, `tasker search "<text>"`,
`tasker show <id>`.

## Ambiguous references

When the user describes an item instead of giving its ID, search for it. If several items match (exit code 4,
`candidates` in the JSON output), list them and ask which one is meant. Never pick one silently.
